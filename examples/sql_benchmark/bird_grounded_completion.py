# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""One paid final submission grounded in the current request and the agent's own observations."""
import json
import re

from .bird_context_rescue import concise_observations
from .bird_first_projection import after_observation
from .bird_interact import readonly_query

VERSION = "grounded-completion/1"
SYSTEM = (
    "Complete this PostgreSQL task with one final read-only SQL statement. The user's clarifications and "
    "retrieved domain definitions determine population, units, numerator, denominator and time window. "
    "An earlier SQL statement or agent draft may just be a diagnostic. Check the requested output grain, "
    "labels, order, ties and PostgreSQL numeric types. Use the actual observed column and JSON key spellings. "
    "When a prior answer was rejected, fix a concrete semantic mismatch. Return only a JSON object with the sql field."
)


def probe_query(statement):
    prefix = "SELECT concat_ws('|',pg_typeof(q.og_0)::text"
    if not statement.startswith(prefix):
        return None
    _, join, rest = statement.partition(" LEFT JOIN (")
    sql, alias, columns = rest.rpartition(") AS q(")
    if join and alias and re.fullmatch(r"og_0(?:,og_\d+)*\) ON FALSE", columns):
        return sql
    return None


def eligible_evidence(history):
    return any(e.get("tool") == "ask_user" and isinstance(e.get("result"), str)
               and e["result"].strip() and not e["result"].startswith(("Error:", "No response", "Budget exhausted"))
               for e in history)


def projection_alternative(history):
    """Restore the agent's own type-preserving proposal after a rejected adapter conversion."""
    seen = {e.get("args", {}).get("sql") for e in history if e.get("tool") == "submit_sql"}
    rejected = {e.get("args", {}).get("sql") for e in history if e.get("tool") == "submit_sql" and
                str(e.get("result", "")).startswith("SQL failed Phase 1.")}
    for e in reversed(history):
        if e.get("tool") == "ask_user":
            break
        if e.get("tool") != "execute_sql":
            continue
        sql = probe_query(str(e.get("args", {}).get("sql", "")))
        if sql is None:
            continue
        if sql not in seen and readonly_query(sql) and after_observation(sql, e.get("result", "")) in rejected:
            return sql
    return None


def completion_context(question, history, terminal_text, schema):
    non_submissions = [e for e in history if e.get("tool") != "submit_sql"]
    observations = concise_observations(question, non_submissions, schema)
    previous = [e["args"]["sql"] for e in history if e.get("tool") == "submit_sql"]
    last = next((e.get("args", {}).get("sql", "") for e in reversed(non_submissions)
                 if e.get("tool") == "execute_sql" and probe_query(e.get("args", {}).get("sql", "")) is None), "")
    return (observations + "\nLast SQL explored (may be a diagnostic):\n" + last[:2800]
            + "\nMost recent rejected proposal:\n" + (previous[-1][:3500] if previous else "(none)")
            + "\nAgent's unfinished response (verify against the request):\n" + terminal_text[-3800:])


async def generate_sql(context):
    import httpx
    from shared.config import settings

    model = settings.system_agent_model.removeprefix("openai/")
    body = {"model": model, "temperature": 0, "reasoning_effort": "none", "max_tokens": 1800,
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": context}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "strict": True,
                                "schema": {"type": "object", "properties": {"sql": {"type": "string"}},
                                           "required": ["sql"], "additionalProperties": False}}}}
    async with httpx.AsyncClient(timeout=600, trust_env=False) as client:
        response = await client.post(settings.litellm_api_base.rstrip("/") + "/chat/completions",
                                     headers={"Authorization": "Bearer " + settings.litellm_api_key}, json=body)
        response.raise_for_status()
        out = response.json()
    if out.get("model") != model or out.get("usage", {}).get("completion_tokens_details", {}).get("reasoning_tokens") != 0:
        raise RuntimeError("The model endpoint did not confirm the requested model and direct decoding")
    choice = out["choices"][0]
    if choice.get("finish_reason") != "stop":
        return None
    data = json.loads(choice["message"]["content"])
    sql = data.get("sql")
    return sql if isinstance(sql, str) and readonly_query(sql) else None


def install_grounded_completion(model, generate=generate_sql):
    from system_agent import callbacks

    previous_tool = model.after_tool_callback
    previous_model = model.after_model_callback

    async def after_tool(tool, args, tool_context, tool_response):
        if tool.name == "get_schema" and isinstance(tool_response, str):
            tool_context.state["ontograph_completion_schema"] = tool_response
        return await previous_tool(tool, args, tool_context, tool_response)

    async def after_model(callback_context, llm_response):
        if previous_model:
            prior = await previous_model(callback_context, llm_response)
            if prior is not None:
                return prior
        state = callback_context.state
        parts = getattr(llm_response.content, "parts", None) or []
        text = "\n".join(p.text for p in parts if p.text and not getattr(p, "thought", False))
        if (not text or any(p.function_call for p in parts) or getattr(llm_response, "partial", False)
                or getattr(llm_response, "error_code", None) or state.get("task_done")
                or state.get("current_phase") != 1 or state.get("ontograph_completion_attempted")
                or state.get("budget_remaining", 0) < callbacks.TOOL_COSTS["submit_sql"]
                or state.get("model_turns", 0) >= callbacks.MAX_MODEL_TURNS):
            return None
        history = state.get("tool_trajectory", ())
        sql = projection_alternative(history)
        if not sql and not eligible_evidence(history):
            return None
        state["ontograph_completion_attempted"] = VERSION
        if not sql:
            state["model_turns"] = state.get("model_turns", 0) + 1
            context = completion_context(state.get("user_query", ""), history, text, state.get("ontograph_completion_schema"))
            sql = await generate(context)
        if not sql or any(e.get("tool") == "submit_sql" and e.get("args", {}).get("sql") == sql for e in history):
            return None
        call = callbacks.genai_types.Part.from_function_call(name="submit_sql", args={"sql": sql})
        return callbacks.LlmResponse(content=callbacks.genai_types.Content(role="model", parts=[call]))

    model.after_tool_callback = after_tool
    model.after_model_callback = after_model
