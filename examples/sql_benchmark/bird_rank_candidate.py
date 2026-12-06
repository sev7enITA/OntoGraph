# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Start the research candidate built from the deposited BIRD first-submission adapter."""
import argparse
import json
from pathlib import Path

from . import bird_interact
from .bird_context_rescue import compact_schema
from .bird_first_projection import add_projection_inspection
from .bird_first_sql import install_first_sql_policy
from .bird_missing_formula import add_formula_clarification


def compact_paid_result(name, text):
    if len(text) < 1500:
        return text
    value, suffix, wallet = text.partition("\n\n[SYSTEM NOTE:")
    if name == "get_schema":
        compacted = compact_schema(value)
    elif name in {"get_all_column_meanings", "get_all_knowledge_definitions", "get_knowledge_definition"}:
        try:
            compacted = json.dumps(json.loads(value), ensure_ascii=False, separators=(",", ":"))
        except (ValueError, RecursionError):
            return text
    else:
        return text
    if not compacted or len(compacted) >= len(value):
        return text
    return compacted + suffix + wallet


def compact_tool_history(request):
    entries = []
    size = 0
    for i, message in enumerate(request.contents or ()):
        for j, part in enumerate(message.parts or ()):
            response = part.function_response
            if response is None or not isinstance(response.response, dict):
                continue
            for key, value in response.response.items():
                if isinstance(value, str):
                    size += len(value)
                    entries.append((i, j, key, response.name, value))
    if size < 24000:
        return
    contents = list(request.contents)
    copied = set()
    for i, j, key, name, value in entries:
        reduced = compact_paid_result(name, value)
        if reduced != value:
            if i not in copied:
                contents[i] = contents[i].model_copy(deep=True)
                copied.add(i)
            contents[i].parts[j].function_response.response[key] = reduced
    if copied:
        request.contents = contents


def attach_candidate(model):
    add_formula_clarification(model)
    add_projection_inspection(model)
    previous = model.before_model_callback

    async def before_model(callback_context, llm_request):
        response = await previous(callback_context, llm_request)
        if response is None and callback_context.state.get("current_phase") == 1:
            compact_tool_history(llm_request)
        return response

    model.before_model_callback = before_model


def main():
    import uvicorn
    from shared.config import settings
    from system_agent import agent

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    policy = parser.add_mutually_exclusive_group()
    policy.add_argument("--recover-executed-answer", action="store_true",
                        help="Submit an eligible, previously executed answer if Phase 1 would end silently.")
    policy.add_argument("--grounded-completion", action="store_true",
                        help="Use paid clarification evidence or restore a rejected projection once at a terminal turn.")
    args = parser.parse_args()
    install_first_sql_policy(bird_interact.load_catalog(args.catalog))
    prior = agent.build_agent

    def build(mode="a-interact"):
        model = prior(mode)
        attach_candidate(model)
        if args.recover_executed_answer and mode == "a-interact":
            from .bird_answer_recovery import install_answer_recovery
            install_answer_recovery(model)
        if args.grounded_completion and mode == "a-interact":
            from .bird_grounded_completion import install_grounded_completion
            install_grounded_completion(model)
        return model

    agent.build_agent = build
    uvicorn.run("system_agent.server:app", host="127.0.0.1", port=settings.system_agent_port)


if __name__ == "__main__":
    main()
