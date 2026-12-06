# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Inspect output types once through the paid BIRD tool before the first submitted query."""

import argparse
import re
from pathlib import Path

from . import bird_interact
from .bird_output_precision import decimal_output_sql, output_type_probe

FLOAT_REQUEST = re.compile(r"\b(?:float[48]?|double precision|single[- ]precision|floating[- ]point|(?:type|as|cast to)\s+real)\b", re.I)


def prepare_projection(sql, question, wallet):
    from sqlglot.errors import SqlglotError

    if wallet < 4 or FLOAT_REQUEST.search(question):
        return None
    try:
        return output_type_probe(sql)
    except SqlglotError:
        return None


def after_observation(original_sql, response):
    from sqlglot import parse_one

    lines = response.splitlines() if isinstance(response, str) else []
    if len(lines) != 3 or lines[0].strip() != "output_types":
        return original_sql
    return decimal_output_sql(parse_one(original_sql, read="postgres"), lines[2].strip().split("|")) or original_sql


def add_projection_inspection(model):
    from system_agent import callbacks

    original_after = model.after_model_callback
    original_tool = model.after_tool_callback
    original_before = model.before_model_callback

    def action(name, sql):
        part = callbacks.genai_types.Part.from_function_call(name=name, args={"sql": sql})
        return callbacks.LlmResponse(content=callbacks.genai_types.Content(role="model", parts=[part]))

    async def after_model(callback_context, llm_response):
        if original_after:
            response = await original_after(callback_context, llm_response)
            if response is not None:
                return response
        state = callback_context.state
        parts = getattr(llm_response.content, "parts", None) or []
        calls = [p.function_call for p in parts if p.function_call]
        if (len(calls) != 1 or calls[0].name != "submit_sql" or state.get("current_phase") != 1
                or state.get("task_done") or state.get("ontograph_projection_checked")
                or state.get("model_turns", 0) >= callbacks.MAX_MODEL_TURNS
                or any(e.get("tool") == "submit_sql" for e in state.get("tool_trajectory", ()))):
            return None
        sql = (calls[0].args or {}).get("sql")
        if not isinstance(sql, str):
            return None
        prepared = prepare_projection(sql, state.get("user_query", ""), state.get("budget_remaining", 0))
        if not prepared:
            return None
        state["ontograph_projection_checked"] = True
        state["ontograph_projection_original"] = sql
        state["ontograph_projection_probe"] = prepared[1]
        return action("execute_sql", prepared[1])

    async def after_tool(tool, args, tool_context, tool_response):
        state = tool_context.state
        pending = state.get("ontograph_projection_original")
        if pending and tool.name == "execute_sql" and args.get("sql") == state.get("ontograph_projection_probe"):
            state["ontograph_projection_ready"] = after_observation(pending, tool_response)
            state["ontograph_projection_original"] = ""
        return await original_tool(tool, args, tool_context, tool_response)

    async def before_model(callback_context, llm_request):
        response = await original_before(callback_context, llm_request)
        state = callback_context.state
        sql = state.get("ontograph_projection_ready")
        if response is not None or not sql:
            return response
        state["ontograph_projection_ready"] = ""
        return action("submit_sql", sql)

    model.after_model_callback = after_model
    model.after_tool_callback = after_tool
    model.before_model_callback = before_model


def main():
    import uvicorn
    from shared.config import settings
    from system_agent import agent

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    args = parser.parse_args()
    bird_interact.install_adapter(bird_interact.load_catalog(args.catalog))
    original = agent.build_agent

    def build(mode="a-interact"):
        model = original(mode)
        add_projection_inspection(model)
        return model

    agent.build_agent = build
    uvicorn.run("system_agent.server:app", host="127.0.0.1", port=settings.system_agent_port)


if __name__ == "__main__":
    main()
