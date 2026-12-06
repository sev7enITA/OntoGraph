# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Ask once about a missing term named in the question or an observed business definition."""

import json
import re


def mentions_term(text, name):
    stem, opening, suffix = name.partition("(")
    short = stem.rstrip() if opening and suffix.endswith(")") and ")" not in suffix[:-1] and len(suffix) > 1 else name
    parts = {name, short, *re.findall(r"\(([A-Z][A-Z0-9]{1,10})\)", name)}
    return any(len(term.strip()) >= 2 and re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text, re.I)
               for term in parts)


def grounded_lookup_miss(name, state):
    if (not isinstance(name, str) or not 2 <= len(name.strip()) <= 160
            or state.get("current_phase") != 1 or state.get("ontograph_formula_asked")):
        return False

    evidence = [state.get("user_query", "")]
    for event in state.get("tool_trajectory", ()):
        if event.get("tool") == "submit_sql":
            return False
        if event.get("tool") == "ask_user" and mentions_term(event.get("args", {}).get("question", ""), name):
            return False
        if event.get("tool") == "get_knowledge_definition":
            try:
                entry = json.loads(event["result"])
            except (TypeError, ValueError, KeyError):
                continue
            if isinstance(entry, dict):
                evidence.extend(entry[field] for field in ("description", "definition")
                                if isinstance(entry.get(field), str))
    return any(mentions_term(text, name) for text in evidence)


def add_formula_clarification(model):
    from system_agent import callbacks

    original_after = model.after_tool_callback
    original_before = model.before_model_callback
    reserve = callbacks.TOOL_COSTS["ask_user"] + callbacks.TOOL_COSTS["submit_sql"]

    async def after_tool(tool, args, tool_context, tool_response):
        state = tool_context.state
        name = args.get("knowledge_name")
        if (tool.name == "get_knowledge_definition" and tool_response == "Knowledge not found."
                and state.get("budget_remaining", 0) >= reserve and not state.get("ontograph_pending_formula")
                and grounded_lookup_miss(name, state)):
            state["ontograph_pending_formula"] = name
        return await original_after(tool, args, tool_context, tool_response)

    async def before_model(callback_context, llm_request):
        response = await original_before(callback_context, llm_request)
        state = callback_context.state
        name = state.get("ontograph_pending_formula")
        if response is not None or not name:
            return response
        state["ontograph_pending_formula"] = ""
        if state.get("budget_remaining", 0) < reserve or not grounded_lookup_miss(name, state):
            return None
        state["ontograph_formula_asked"] = True
        question = f"What definition or calculation should I use for {name} in this request?"
        call = callbacks.genai_types.Part.from_function_call(name="ask_user", args={"question": question})
        return callbacks.LlmResponse(content=callbacks.genai_types.Content(role="model", parts=[call]))

    model.after_tool_callback = after_tool
    model.before_model_callback = before_model
