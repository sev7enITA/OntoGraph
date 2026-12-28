# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Run the frozen first-SQL controller in a separate interpreter for each arm."""

import argparse
import asyncio
import json
import sys
from types import ModuleType
from urllib.request import ProxyHandler, Request, build_opener

import sqlglot

from examples.sql_benchmark.bird_contract_agent import run_recovery_contract
from examples.sql_benchmark.bird_interact import physical_columns
from ontograph import __version__
from ontograph.model import digest


METADATA = ("get_schema", "get_all_column_meanings", "get_all_knowledge_definitions")
BASELINE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["action", "value"],
                   "properties": {"action": {"type": "string", "enum": ["SUBMIT"]}, "value": {"type": "string"},
                                  **{name: {"type": "string"} for name in ("grain", "outputs", "measure")}}}


class OneGenerationSpent(Exception):
    pass


def match_local_actor(system, prompt, actor, schema):
    payload = {"model": actor["model"], "temperature": actor["temperature"], "seed": actor["seed"],
               "max_tokens": actor["max_tokens"], "chat_template_kwargs": {"enable_thinking": False},
               "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
               "response_format": {"type": "json_schema", "json_schema": {
                   "name": "first_submit", "strict": True, "schema": schema}}}
    request = Request("http://127.0.0.1:1234/v1/chat/completions", data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"})
    with build_opener(ProxyHandler({})).open(request, timeout=actor["http_timeout_seconds"]) as result:
        response = json.load(result)
    if response["model"] != actor["model"]:
        raise ValueError(f"Unexpected actor identity: {response['model']}")
    usage = response["usage"]
    if usage["prompt_tokens"] + actor["max_tokens"] > actor["context_tokens"]:
        raise ValueError("Structured request exceeded the frozen context envelope")
    choice = response["choices"][0]
    raw = choice["message"].get("content") or ""
    return raw, {"prompt_sha256": digest(payload), "response_sha256": digest(raw),
                 "finish_reason": choice["finish_reason"], "usage": usage}


async def evaluate(arm, recorded, inputs):
    expected, fixture, envelope = (inputs[name] for name in ("expected_engine", "fixture", "envelope"))
    if (__version__, sqlglot.__version__) != (expected["version"], expected["sqlglot"]):
        raise ValueError("The interpreter imported the wrong engine or dependency")
    costs = envelope["costs"]
    observed = dict(zip(METADATA, (fixture["schema"], json.dumps(fixture["column_meanings"], ensure_ascii=False),
                                   json.dumps(fixture["definitions"], ensure_ascii=False)), strict=True))
    glossary = {"release": digest(fixture["glossary"]), "terms": fixture["glossary"]}
    record = {"glossary": glossary, "column_meanings_sha256": digest(fixture["column_meanings"]),
              "physical_columns": tuple(physical_columns(fixture["schema"]).values())}
    wallet = envelope["wallet"]
    state = {"user_query": inputs["question"], "current_phase": 1,
             "initial_budget": wallet, "budget_remaining": wallet}
    trajectory, generation = [], {}

    async def tool(action, args):
        if action in METADATA:
            if tuple(trajectory) != METADATA[:METADATA.index(action)]:
                raise ValueError("Metadata action is outside the frozen sequence")
            trajectory.append(action)
            state["budget_remaining"] -= costs[action]
            return observed[action]
        if action != "submit_sql" or tuple(trajectory) != METADATA:
            raise ValueError(f"Action outside the first-SQL envelope: {action}")
        trajectory.append(action)
        state["budget_remaining"] -= costs[action]
        state["task_done"] = True
        state["first_sql"] = args["sql"]
        return "First SQL captured for independent local scoring"

    async def complete(system, prompt):
        if generation:
            raise OneGenerationSpent
        if json.loads(prompt.split("\n", 1)[1])["allowed_actions"] != ["SUBMIT"]:
            raise ValueError("First planning turn permits an action outside the envelope")
        if recorded:
            raw = (json.dumps({"action": "SUBMIT", "value": "SELECT weight FROM pilot_probe"}) if arm == "A"
                   else json.dumps({"action": "SUBMIT", "value": {"project": [
                       {"name": "weight", "expr": "pilot_probe.weight"}]}}))
            generation.update(response_sha256=digest(raw), recorded_fixture=True)
            return raw
        if arm == "A":
            schema = BASELINE_SCHEMA
        else:
            from examples.sql_benchmark.bird_plan_sql import planner_response_schema

            evidence = json.loads(prompt.split("\n", 1)[1])["plan_evidence"]
            schema = planner_response_schema(evidence=evidence)
        text, metadata = match_local_actor(system, prompt, envelope["actor"], schema)
        generation.update(metadata)
        return text

    options = {}
    if arm == "A":
        # Supply only the historical controller's injected coin-tariff interface.
        adapter = ModuleType("system_agent")
        callbacks = ModuleType("system_agent.callbacks")
        callbacks.TOOL_COSTS = costs
        adapter.callbacks = callbacks
        sys.modules["system_agent"] = adapter
        sys.modules["system_agent.callbacks"] = callbacks
    else:
        options = dict(tool_costs=costs, p1_plan_first=True, p1_deterministic_plan=True, p1_plan_fallback=True,
                       p1_intent_profile="contrastive", p1_zero_shot=True)
    reason = None
    try:
        await run_recovery_contract(state, record, tool, complete, **options)
    except OneGenerationSpent:
        reason = "first_generation_no_dispatch"
    if tuple(trajectory[:3]) != METADATA or not generation:
        raise ValueError("Engine did not consume the frozen first-turn input")
    return {"engine": __version__, "sqlglot": sqlglot.__version__, "generation": generation,
            "trajectory": trajectory, "initial_metadata_sha256": digest(tuple(observed.values())),
            "actor_input_sha256": digest((inputs["question"], fixture)), "sql": state.get("first_sql"),
            "state": "submitted" if state.get("first_sql") else "no_submit",
            "reason": state.get("p1_intent", {}).get("reason", reason)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=("A", "B"))
    parser.add_argument("--recorded-probe", action="store_true")
    args = parser.parse_args()
    print(json.dumps(asyncio.run(evaluate(args.arm, args.recorded_probe, json.load(sys.stdin))), ensure_ascii=False))
