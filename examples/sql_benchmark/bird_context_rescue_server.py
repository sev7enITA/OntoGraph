# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Submit one compact terminal proposal when the submitted agent runs out of model tokens."""

import argparse
import json
from pathlib import Path

from . import bird_interact
from .bird_context_rescue import FINAL_ACTION, concise_observations


def add_length_rescue(model, generate):
    from system_agent import callbacks

    original_after_tool = model.after_tool_callback
    original_after_model = model.after_model_callback

    async def after_tool(tool, args, tool_context, tool_response):
        if tool.name == "get_schema" and isinstance(tool_response, str) and "TABLE" in tool_response:
            tool_context.state["ontograph_last_paid_schema"] = tool_response
        return await original_after_tool(tool, args, tool_context, tool_response)

    async def after_model(callback_context, llm_response):
        if original_after_model is not None:
            override = await original_after_model(callback_context, llm_response)
            if override is not None:
                return override
        state = callback_context.state
        parts = getattr(llm_response.content, "parts", None) or []
        if (llm_response.finish_reason != callbacks.genai_types.FinishReason.MAX_TOKENS
                or state.get("current_phase") != 1 or state.get("task_done")
                or state.get("ontograph_context_rescue_tried")
                or state.get("budget_remaining", 0) < callbacks.TOOL_COSTS["submit_sql"]
                or state.get("model_turns", 0) >= callbacks.MAX_MODEL_TURNS
                or any(part.function_call for part in parts)):
            return None
        history = state.get("tool_trajectory", ())
        if any(event.get("tool") == "submit_sql" for event in history):
            return None
        state["ontograph_context_rescue_tried"] = True
        state["model_turns"] = state.get("model_turns", 0) + 1
        context = concise_observations(state.get("user_query", ""), history, state.get("ontograph_last_paid_schema"))
        sql = await generate(context)
        if not sql or not bird_interact.readonly_query(sql):
            return None
        call = callbacks.genai_types.Part.from_function_call(name="submit_sql", args={"sql": sql})
        return callbacks.LlmResponse(content=callbacks.genai_types.Content(role="model", parts=[call]))

    model.after_tool_callback = after_tool
    model.after_model_callback = after_model


async def generate_terminal_sql(context, *, direct=False):
    import httpx
    from shared.config import settings

    model = settings.system_agent_model.removeprefix("openai/")
    schema = {"type":"object", "properties":{"sql":{"type":"string"}}, "required":["sql"], "additionalProperties":False}
    payload = {"model":model, "temperature":0, "max_tokens":4096,
               "messages":[{"role":"system","content":FINAL_ACTION},{"role":"user","content":context}],
               "response_format":{"type":"json_schema","json_schema":{"name":"sql_submission","strict":True,"schema":schema}}}
    if direct:
        payload["reasoning_effort"] = "none"
    async with httpx.AsyncClient(timeout=1200, trust_env=False) as client:
        response = await client.post(settings.litellm_api_base.rstrip("/")+"/chat/completions",
                                     headers={"Authorization":"Bearer "+settings.litellm_api_key}, json=payload)
        response.raise_for_status()
        result = response.json()
    if result.get("model") != model:
        raise ValueError("Unexpected model in terminal recovery")
    if direct and result.get("usage", {}).get("completion_tokens_details", {}).get("reasoning_tokens") != 0:
        raise ValueError("Provider did not confirm direct decoding")
    choice = result["choices"][0]
    if choice.get("finish_reason") != "stop":
        return None
    try:
        value = json.loads(choice["message"]["content"])
    except (TypeError, ValueError):
        return None
    return value["sql"] if isinstance(value, dict) and isinstance(value.get("sql"), str) else None


def main():
    import uvicorn
    from shared.config import settings
    from system_agent import agent

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("--direct-rescue", action="store_true", help="Request direct SQL decoding on the final recovery call.")
    args = parser.parse_args()
    bird_interact.install_adapter(bird_interact.load_catalog(args.catalog))
    original = agent.build_agent

    async def generate(context):
        return await generate_terminal_sql(context, direct=args.direct_rescue)

    def build(mode="a-interact"):
        model = original(mode)
        add_length_rescue(model, generate)
        return model

    agent.build_agent = build
    uvicorn.run("system_agent.server:app", host="127.0.0.1", port=settings.system_agent_port)


if __name__ == "__main__":
    main()
