# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Fresh Qwen candidate for BIRD Query. Only charged observations enter a prompt."""

import json
import re
from examples.sql_benchmark.bird_grounded_server import stress_budget_prompt
from examples.sql_benchmark.bird_identifiers import physical_identifiers
from examples.sql_benchmark.bird_interact_grounded import (
    SYSTEM,
    compact_schema,
    action_parts,
    semantic_context,
    extract_statement,
)
from ontograph.model import digest


async def run_candidate(state, record, tool, complete, *, use_glossary=True):
    from system_agent.callbacks import TOOL_COSTS

    schema = compact_schema(await tool("get_schema", {}))
    live = json.loads(await tool("get_all_column_meanings", {}))
    if digest(live) != record["column_meanings_sha256"]:
        raise ValueError("Frozen column catalog mismatch")
    knowledge = json.loads(await tool("get_all_knowledge_definitions", {}))
    events = []
    seen = {}
    info = {}
    errors = {}
    attempts = {}
    for _ in range(14):
        phase = state["current_phase"]
        budget = state["budget_remaining"]
        if (
            state.get("task_done")
            or budget < TOOL_COSTS["submit_sql"]
            or attempts.get(phase, 0) >= 2
        ):
            break
        allowed = (
            not info.get(phase)
            and budget
            >= TOOL_COSTS["submit_sql"]
            + max(TOOL_COSTS["ask_user"], TOOL_COSTS["execute_sql"])
            and not errors.get(phase)
        )
        evidence = {
            "request": state["user_query"],
            "schema_and_sample": schema,
            "semantics": semantic_context(
                record,
                state["user_query"]
                + "\n"
                + "\n".join(val for tag, val in events if tag in ("User", "Task")),
                knowledge,
                use_glossary,
            ),
            "history": events,
        }
        first = (
            (
                "If an essential definition, output choice or threshold is unspecified, return ASK followed by one concise question. "
                "For unknown stored values you may instead return PROBE followed by one read-only SQL inspection. "
            )
            if allowed
            else ""
        )
        directive = (
            first
            + "Otherwise return only one read-only PostgreSQL query. Before writing SQL, decide which columns the user actually requests and what a row represents. "
            "Use intermediate expressions for filters and calculations. Project only requested columns. Check denominators, distinct entities, ties and ordering. "
            "For a follow-up start from the accepted query. After rejection reconsider the business interpretation and revise the query."
        )
        prompt = stress_budget_prompt(
            state,
            TOOL_COSTS,
            directive
            + "\n"
            + json.dumps(evidence, ensure_ascii=False, separators=(",", ":")),
        )
        state["model_turns"] = state.get("model_turns", 0) + 1
        response = (await complete(SYSTEM + " /no_think", prompt)).strip()
        option = action_parts(response)
        if allowed and option:
            info[phase] = True
            intent, detail = option[0], option[1].strip()
            if intent == "ASK" and len(detail) <= 1000:
                reply = await tool("ask_user", {"question": detail})
                events.extend([("Question", detail), ("User", reply)])
                continue
            probe = extract_statement(detail) if intent == "PROBE" else None
            if probe:
                probe = physical_identifiers(probe, record["physical_columns"])
                observed = await tool("execute_sql", {"sql": probe})
                events.extend([("Probe", probe), ("Observed", observed[:2400])])
                continue
        sql = extract_statement(response)
        if sql:
            sql = physical_identifiers(sql, record["physical_columns"])
        tried = seen.setdefault(phase, set())
        if not sql or sql in tried:
            errors[phase] = errors.get(phase, 0) + 1
            if errors[phase] > 1:
                break
            events.append(
                (
                    "Protocol",
                    "Return one valid PostgreSQL query. An earlier identical rejected query cannot be submitted again.",
                )
            )
            continue
        tried.add(sql)
        attempts[phase] = attempts.get(phase, 0) + 1
        result = await tool("submit_sql", {"sql": sql})
        events.extend([("SQL", sql), ("Task", result)])
