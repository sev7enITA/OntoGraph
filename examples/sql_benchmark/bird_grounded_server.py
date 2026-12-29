# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Serve the budgeted OnToGraPh Query candidate to the BIRD a-Interact orchestrator."""

import argparse
import asyncio
import os
from pathlib import Path
from types import SimpleNamespace

from .bird_interact import load_catalog
from .bird_seg import ExecutionGate
from .bird_simulator_evidence import ask_simulator


def stress_budget_prompt(state, costs, prompt):
    initial = state["initial_budget"]
    remaining = state["budget_remaining"]
    options = ", ".join(f"{name} {costs[name]:g}" for name in ("ask_user", "execute_sql", "submit_sql"))
    return (f"Stress Mode budget: {remaining:g} of {initial:g} bird-coins remaining. "
            f"Action costs in bird-coins: {options}.\n{prompt}")


def build_service(catalog, complete, *, episode_runner=None, simulator_delivery=False):
    from fastapi import FastAPI, HTTPException
    from system_agent import callbacks, tools
    from system_agent.server import SessionInitRequest, SessionRunRequest

    app = FastAPI(title="OnToGraPh grounded PostgreSQL Query candidate")
    sessions = {}

    @app.get("/health")
    async def health():
        return {"status": "healthy", "adk_available": True, "service": "system_agent"}

    @app.post("/init_session")
    async def initialize(req: SessionInitRequest):
        if req.mode != "a-interact" or req.state.get("db_name") not in catalog or req.state.get("task_id") != req.task_id:
            raise HTTPException(400, "Invalid Query session")
        existing = sessions.get(req.task_id)
        if existing and existing[1].locked():
            raise HTTPException(409, "Task is running")
        if not existing or req.reset:
            sessions[req.task_id] = (dict(req.state), asyncio.Lock(), {})
        return {"status": "ok", "task_id": req.task_id}

    @app.post("/run_session")
    async def run(req: SessionRunRequest):
        if req.mode != "a-interact" or req.task_id not in sessions:
            raise HTTPException(404, "Initialize an a-Interact session first")
        state, lock, completed = sessions[req.task_id]
        async with lock:
            if "result" in completed:
                return completed["result"]
            if completed.get("interrupted"):
                raise HTTPException(409, "Reset evaluator and agent together before retrying")
            completed["interrupted"] = True
            context = SimpleNamespace(state=state)

            async def tool(name, args):
                if state["budget_remaining"] < callbacks.TOOL_COSTS[name]:
                    raise RuntimeError("Insufficient budget for action")
                spec = SimpleNamespace(name=name)
                payload = dict(args)
                context_pin = guarded.scope()
                def assert_current():
                    if name == "submit_sql" and (
                            payload != args or context_pin != guarded.scope() or spec.name != name
                            or catalog.get(state["db_name"]) is not record or state.get("task_done")):
                        raise PermissionError("Changed SQL or authorization after budget callback")

                denied = await callbacks.before_tool_callback(spec, args, context)
                if denied is not None:
                    raise RuntimeError("Action refused by the official budget callback")
                assert_current()
                if (simulator_delivery and name == "ask_user" and state.get("current_phase") == 1
                        and "p1_obligation_recovery" in state):
                    reply = await asyncio.to_thread(ask_simulator, tools._user_url("/ask"), state, args["question"])
                else:
                    def dispatch():
                        assert_current()
                        return getattr(tools, name)(tool_context=context, **payload)
                    reply = await asyncio.to_thread(dispatch)
                if reply.startswith(("Error:", "Error calling DB environment:", "No response from user.",
                                     "SQL Error: Server returned status", "Budget remaining:")):
                    raise RuntimeError("Benchmark service failed on " + name)
                await callbacks.after_tool_callback(spec, args, context, reply)
                return reply

            from .bird_native_controller import run_atomic_native

            record = catalog[state["db_name"]]
            guarded = ExecutionGate(tool, state, record, callbacks.TOOL_COSTS)
            if episode_runner is None:
                await run_atomic_native(state, record, guarded, complete, callbacks.TOOL_COSTS)
            else:
                async def observations(name, args):
                    return await guarded(name, args)
                await episode_runner(state, record, observations, complete)
            completed["result"] = {"state": state, "response": "Episode finished."}
            return completed["result"]

    return app


def main():
    import httpx
    import uvicorn
    from shared.config import settings

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("--model", default="z-ai/glm-5.3")
    parser.add_argument("--base-url", default="https://openrouter.ai/api/v1")
    parser.add_argument("--provider", help="Pin one OpenRouter endpoint, e.g. wafer/us")
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    key = os.environ.get("BIRD_AGENT_API_KEY")
    headers = {"Authorization": "Bearer " + key} if key else {}

    async def complete(system, prompt):
        payload = {"model": args.model, "messages": [{"role": "system", "content": system},
                   {"role": "user", "content": prompt}], "reasoning_effort": "high", "max_tokens": 6000}
        if args.provider:
            payload["provider"] = {"only": [args.provider], "allow_fallbacks": False}
        async with httpx.AsyncClient(timeout=180) as client:
            response = await client.post(base + "/chat/completions", headers=headers, json=payload)
            response.raise_for_status()
            choice = response.json()["choices"][0]
            if choice.get("finish_reason") != "stop":
                return ""
            return choice["message"].get("content") or ""

    uvicorn.run(build_service(load_catalog(args.catalog), complete), host="127.0.0.1",
                port=settings.system_agent_port)


if __name__ == "__main__":
    main()
