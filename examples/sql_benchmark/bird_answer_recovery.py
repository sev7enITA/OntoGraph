# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Recover a previously executed Phase 1 answer when the agent would end without SQL."""
import re

from .bird_interact import readonly_query


POLICY_VERSION = "executed-answer/1"
RANK = re.compile(r"\b(top|bottom|rank(?:ed|ing)?|first|last|highest|lowest|most|least|latest|earliest|largest|smallest|best|worst)\b", re.I)
SCALAR = re.compile(r"\b(how many|number of|single (?:number|integer|value)|what (?:percentage|ratio|proportion)|what is the (?:total|average))\b", re.I)
GROUP = re.compile(r"\b(each|per|grouped by|broken down|breakdown)\b", re.I)
METADATA = re.compile(r"\b(information_schema|pg_catalog|pg_typeof|jsonb?_object_keys|jsonb?_each(?:_text)?|typeof)\b", re.I)
UPDATED_EVIDENCE = {"ask_user", "get_knowledge_definition", "get_all_knowledge_definitions", "get_column_meaning", "get_all_column_meanings"}


def has_rows(result):
    if not isinstance(result, str):
        return False
    lines = result.partition("\n\n[SYSTEM NOTE:")[0].strip().splitlines()
    if len(lines) < 3 or not re.fullmatch(r"[\s|+\-]+", lines[1]):
        return False
    return any(value.strip().lower() not in {"", "null", "none", "(null)"}
               for line in lines[2:] for value in line.split("|"))


def eligible_sql(sql, request):
    from sqlglot import exp, parse_one

    if not isinstance(sql, str) or not readonly_query(sql) or METADATA.search(sql):
        return False
    stmt = parse_one(sql, dialect="postgres")
    if not isinstance(stmt, exp.Select) or not stmt.find(exp.Table):
        return False
    if any(field.is_star for field in stmt.expressions):
        return False
    limit = stmt.args.get("limit")
    if limit and (not RANK.search(request) or not stmt.args.get("order")):
        return False
    if SCALAR.search(request) and not GROUP.search(request) and len(stmt.expressions) != 1:
        return False
    # Plain value samples and DISTINCT enumerations are common pre-answer probes.
    return bool(stmt.args.get("group") or stmt.args.get("joins") or stmt.args.get("where")
                or stmt.args.get("order") or stmt.find(exp.AggFunc))


def recover_executed_answer(request, history):
    if any(event.get("tool") == "submit_sql" for event in history):
        return None
    clarifications = [e["result"] for e in history if e.get("tool") == "ask_user" and isinstance(e.get("result"), str)]
    wording = "\n".join([request, *clarifications])
    for event in reversed(history):
        tool = event.get("tool")
        if tool in UPDATED_EVIDENCE:
            break
        if tool != "execute_sql" or not has_rows(event.get("result")):
            continue
        sql = (event.get("args") or {}).get("sql")
        if eligible_sql(sql, wording):
            return sql
    return None


def install_answer_recovery(model):
    from system_agent import callbacks

    previous = model.after_model_callback

    async def after_model(callback_context, llm_response):
        if previous:
            prior = await previous(callback_context, llm_response)
            if prior is not None:
                return prior
        state = callback_context.state
        parts = getattr(llm_response.content, "parts", None) or []
        if (state.get("current_phase") != 1 or state.get("task_done")
                or state.get("ontograph_answer_recovery") or state.get("budget_remaining", 0) < callbacks.TOOL_COSTS["submit_sql"]
                or state.get("model_turns", 0) >= callbacks.MAX_MODEL_TURNS
                or getattr(llm_response, "partial", False) or getattr(llm_response, "error_code", None)
                or any(part.function_call for part in parts)
                or not any(part.text and not getattr(part, "thought", False) for part in parts)):
            return None
        sql = recover_executed_answer(state.get("user_query", ""), state.get("tool_trajectory", ()))
        if not sql:
            return None
        state["ontograph_answer_recovery"] = POLICY_VERSION
        part = callbacks.genai_types.Part.from_function_call(name="submit_sql", args={"sql": sql})
        return callbacks.LlmResponse(content=callbacks.genai_types.Content(role="model", parts=[part]))

    model.after_model_callback = after_model
