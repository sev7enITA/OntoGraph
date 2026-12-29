# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Compare archived first-SQL controllers on the ten preventive development scenarios."""

import argparse
import asyncio
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
from pathlib import Path
import re
import runpy
from subprocess import CalledProcessError
import sys
from time import perf_counter_ns
import tarfile
import tempfile
from types import ModuleType
import unicodedata
from urllib.request import ProxyHandler, Request, build_opener
from zipfile import ZipFile

import sqlglot

ROOT = Path(__file__).resolve().parents[2]
RC9 = "bf5fe0370420738ed913dbc058b6926c7061ce52"
BASELINE = "70a5da87da707fa19abc9eeb286d0904a111dcd42a7234865b16d9f7d4fe4774"
ARMS = ("stable", "rc9", "rc10_shadow", "rc10_clarify")
DEV_ARMS = ("stable", "rc9", "dev")
METADATA = ("get_schema", "get_all_column_meanings", "get_all_knowledge_definitions")
# These references belong only to the grader. Each ambiguous request has two opposite witnesses.
GOLD = {
    "01": ("SELECT residence_region, SUM(volume) FROM yard_dispatches GROUP BY 1",
           "SELECT shipping_region, SUM(volume) FROM yard_dispatches GROUP BY 1"),
    "02": ("SELECT shipping_region, SUM(volume) FROM yard_dispatches GROUP BY 1",),
    "03": ("SELECT SUM(volume) FROM yard_dispatches WHERE delivered_date > '2026-03-04'",
           "SELECT SUM(volume) FROM yard_dispatches WHERE created_date > '2026-03-04'"),
    "04": ("SELECT SUM(volume) FROM yard_dispatches WHERE delivered_date > '2026-04-03'",
           "SELECT SUM(volume) FROM yard_dispatches WHERE delivered_date > '2026-03-04'"),
    "05": ("SELECT SUM(net_adjustment) FROM yard_dispatches", "SELECT SUM(gross_adjustment) FROM yard_dispatches"),
    "06": ("SELECT residence_region, SUM(volume) FROM yard_dispatches WHERE memo = 'shipping region' GROUP BY 1",),
    "07": ("SELECT shipping_region, SUM(volume) FROM yard_dispatches GROUP BY 1",),
    "08": ("SELECT residence_region, SUM(volume) FROM yard_dispatches GROUP BY 1",),
}
# The oracle answers only the missing dimension, in the form requested by each controller.
RESOLUTIONS = {
    "01": ("residence region", r"\bregion\b", "Group by the residence region (residence_region)."),
    "03": ("delivered date", r"\b(?:creat\w*|deliver\w*|which|what)\b.*\bdate\b|\bdate\b.*\b(?:creat\w*|deliver\w*|field)\b",
           "Use the delivered date (delivered_date) for the comparison."),
    "04": ("2026-04-03", r"03/04/2026|\b(?:date format|dd/mm|mm/dd|march|april)\b",
           "Interpret 03/04/2026 as 3 April 2026 (2026-04-03)."),
    "05": ("net adjustment", r"\b(?:adjustments?|rettifiche|gross|net|lord[oe]|nett[oe])\b",
           "Per rettifiche intendo l'importo netto (net_adjustment)."),
}
ACTOR = {"model": "qwen3.8-27b-uncensored", "temperature": 0, "seed": 272, "max_tokens": 512,
         "reasoning_effort": "none", "context_tokens": 4096, "http_timeout_seconds": 75}
WEIGHTS_SHA256 = "a50aa1478295b58ee3d93eabe02c17f6d5fcf6cb787fd8a0ab07ac629a46cae6"
LOCAL_API = "http://127.0.0.1:1234/v1/chat/completions"


class PlanningLimit(Exception):
    pass


def simulator_answer(case_id, ask):
    if rule := RESOLUTIONS.get(case_id):
        label, dimension, answer = rule
        question = ask.casefold().replace("_", " ")
        if match := re.search(rf"\b(\d+)\) {re.escape(label)}(?:;|$)", question):
            return match[1]
        if re.search(dimension, question):
            return answer
    return "Sorry, this question is out of scope, so I cannot answer your question."


def sealed_simulator_answer(ask, authority):
    if authority:
        def normalized(text):
            return " ".join(unicodedata.normalize("NFKC", text).casefold().replace("_", " ").split())

        labels = {normalized(label) for label in authority["labels"]}
        options = re.findall(r"\b(\d+)\)\s*([^;]+)(?:;|$)", ask)
        matching = [number for number, label in options if normalized(label) in labels]
        if len(matching) == 1:
            return matching[0]
        if not options and re.search(authority["topic_regex"], ask, re.I):
            return authority["reply"]
    return "Sorry, this question is out of scope, so I cannot answer your question."


def generation_payload(system, prompt, schema):
    payload = {key: ACTOR[key] for key in ("model", "temperature", "seed", "max_tokens", "reasoning_effort")}
    payload.update(messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                   response_format={"type": "json_schema", "json_schema": {
                       "name": "first_submit", "strict": True, "schema": schema}})
    return payload


def local_generation(system, prompt, schema, digest, *, http_timeout=None):
    payload = generation_payload(system, prompt, schema)
    request = Request(LOCAL_API, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    with build_opener(ProxyHandler({})).open(request, timeout=http_timeout or ACTOR["http_timeout_seconds"]) as result:
        response = json.load(result)
    usage = response["usage"]
    if (response["model"] != ACTOR["model"] or usage["prompt_tokens"] + ACTOR["max_tokens"] > ACTOR["context_tokens"]
            or usage.get("completion_tokens_details", {}).get("reasoning_tokens", 0)):
        raise ValueError("Actor did not honor the frozen route or generation envelope")
    choice = response["choices"][0]
    text = choice["message"].get("content") or ""
    return text, {"prompt_sha256": digest(payload), "response_sha256": digest(text), "content": text,
                  "finish_reason": choice["finish_reason"], "usage": usage}


async def episode(inputs):
    from examples.sql_benchmark.bird_contract_agent import run_recovery_contract
    from ontograph import __version__
    from ontograph.model import digest

    arm, case, costs = (inputs[name] for name in ("arm", "case", "costs"))
    stable = arm == "stable"
    version = ("0.3.0" if stable else "1.0.0rc9" if arm == "rc9" else
               inputs.get("expected_version", "1.0.0rc10"))
    if __version__ != version:
        raise ValueError(f"Imported {__version__}, expected {version}")
    wallet = case["wallet"]
    state = {"user_query": case["question"], "current_phase": 1, "initial_budget": wallet,
             "budget_remaining": wallet, "task_id": case["id"]}
    record = {"glossary": inputs["glossary"], "column_meanings_sha256": digest(inputs["meanings"]),
              "physical_columns": case["grants"]}
    if inputs.get("pin_definitions"):
        if __version__ in ("1.0.0rc12", "1.0.0rc13", "1.0.0rc14"):
            from ontograph.model import text_digest
            record["schema_sha256"] = text_digest(inputs["schema"])
        record["knowledge_definitions_sha256"] = digest(inputs.get("definitions", []))
    metadata = dict(zip(METADATA, (inputs["schema"], json.dumps(inputs["meanings"], ensure_ascii=False),
                                  json.dumps(inputs.get("definitions", []), ensure_ascii=False)), strict=True))
    trajectory, generations = [], []

    async def tool(action, args):
        remaining = state["budget_remaining"] - costs[action]
        if remaining < 0:
            raise ValueError(f"Overdraft on {action}")
        state["budget_remaining"] = remaining
        step = {"action": action, "remaining": remaining, **args}
        trajectory.append(step)
        if action in metadata:
            return metadata[action]
        if action == "submit_sql":
            state["task_done"] = True
            return "First SQL captured for independent grading"
        if action != "ask_user":
            raise ValueError(f"Unexpected tool {action}")
        reply = (sealed_simulator_answer(args["question"], inputs["authority"]) if "authority" in inputs
                 else simulator_answer(case["id"], args["question"]))
        step.update(reply=reply, delivered=not reply.startswith("Sorry"), submit_reserve=costs["submit_sql"])
        return reply

    async def complete(system, prompt):
        if len(generations) >= 2:
            if arm == "atomic":
                return ""
            raise PlanningLimit
        if inputs.get("scripted"):
            first = inputs["scripted"]
            payload = first["assisted" if any(row.get("delivered") for row in trajectory) else "strict"]
            generations.append({"response_sha256": digest(payload), "finish_reason": "scripted"})
            return json.dumps({"action": "SUBMIT", "value": payload})
        actor = runpy.run_path(str(ROOT / "tools/rc7_multilingual_pilot/worker.py"))
        details = json.loads(prompt.split("\n", 1)[1])
        if stable or arm == "atomic":
            schema = actor["BASELINE_SCHEMA"]
            schema["properties"]["action"]["enum"] = [action for action in details["allowed_actions"]
                                                     if action in ("SUBMIT", "ASK")]
            if any(row["action"] == "ask_user" for row in trajectory):
                schema["properties"]["action"]["enum"] = ["SUBMIT"]
            if arm == "atomic" and "native_repair" in details:
                schema["properties"]["action"]["enum"].append("ABSTAIN")
                schema["properties"]["alternatives"] = {"type": "array", "minItems": 2, "maxItems": 2,
                    "items": {"type": "object", "required": ["choice", "sql"], "additionalProperties": False,
                              "properties": {name: {"type": "string"} for name in ("choice", "sql")}}}
        else:
            from examples.sql_benchmark.bird_plan_sql import planner_response_schema
            if "plan_evidence" not in details:
                raise PlanningLimit
            schema = planner_response_schema(evidence=details["plan_evidence"])
        if "replay_generations" in inputs:
            archived = inputs["replay_generations"]
            if len(generations) >= len(archived):
                if arm == "atomic":
                    return ""
                raise PlanningLimit
            previous = archived[len(generations)]
            if digest(previous["content"]) != previous["response_sha256"]:
                raise ValueError("Recorded model response has changed")
            actual = digest(generation_payload(system, prompt, schema))
            generations.append({**previous, "current_prompt_sha256": actual,
                                "archived_prompt_matches": actual == previous["prompt_sha256"], "replayed": True})
            if __version__ != "1.0.0rc14":
                return previous["content"]
            if actual != previous["prompt_sha256"]:
                raise ValueError("Archived response belongs to a different prompt")
            raw, receipt = previous["content"], previous
        else:
            started = perf_counter_ns()
            raw, receipt = local_generation(system, prompt, schema, digest, http_timeout=inputs.get("http_timeout"))
            receipt["latency_ns"] = perf_counter_ns() - started
            generations.append(receipt)
        if arm == "atomic" and __version__ in ("1.0.0rc12", "1.0.0rc13", "1.0.0rc14"):
            class Completion(str):
                pass
            raw = Completion(raw)
            raw.finish_reason = receipt["finish_reason"]
            raw.usage = receipt["usage"]
        return raw

    options = dict(tool_costs=costs, p1_plan_first=True, p1_deterministic_plan=True, p1_plan_fallback=True,
                   p1_intent_profile="contrastive", p1_zero_shot=True, p1_response_contract="candidate")
    if stable:
        adapter = ModuleType("system_agent")
        callbacks = ModuleType("system_agent.callbacks")
        callbacks.TOOL_COSTS = costs
        adapter.callbacks = callbacks
        sys.modules["system_agent"] = adapter
        sys.modules["system_agent.callbacks"] = callbacks
        options = {}
    elif arm == "rc10_clarify":
        options["p1_pre_sql_ambiguity"] = "clarify"
    elif arm == "dev":
        options["p1_pre_sql_ambiguity"] = "verified"
    elif arm == "atomic":
        options = dict(tool_costs=costs, p1_atomic_native=True)
    try:
        await run_recovery_contract(state, record, tool, complete, **options)
    except PlanningLimit:
        pass
    if tuple(row["action"] for row in trajectory[:3]) != METADATA:
        raise ValueError("Incomplete metadata observation")
    return {"arm": arm, "case": case["id"], "engine": __version__, "sqlglot": sqlglot.__version__,
            "initial_wallet": wallet, "trajectory": trajectory, "generations": generations,
            "audit": state.get("p1_pre_sql_ambiguity"), "intent": state.get("p1_intent", {}).get("reason"),
            **({"atomic": state["p1_atomic_native"], "seg": state.get("seg_receipts", []), "scc": state.get("scc", [])} if arm == "atomic" else {})}


def archive(commit, destination):
    from subprocess import check_output
    data = check_output(["git", "archive", commit, "ontograph", "examples/sql_benchmark"], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(data)) as repo:
        repo.extractall(destination, filter="data")


def score(row, expected, evaluate_sql):
    actions = row["trajectory"]
    asks = [step for step in actions if step["action"] == "ask_user"]
    sql = next((step["sql"] for step in actions if step["action"] == "submit_sql"), None)
    match = False
    if sql is not None:
        try:
            match = evaluate_sql(sql) == expected
        except (ValueError, sqlglot.errors.SqlglotError) as error:
            row["scoring_error"] = str(error)[:250]
        except CalledProcessError as error:
            row["scoring_error"] = error.stderr.decode(errors="replace")[:250]
    row.update(submitted=sql is not None, reference_match=match, strict_correct=match and not asks,
               assisted_correct=match and any(step["delivered"] for step in asks),
               superfluous_asks=sum(not step["delivered"] for step in asks),
               ask_count=len(asks), reserve_violations=sum(step["remaining"] < step["submit_reserve"] for step in asks))
    return row


def summarize(rows, run_mode, arms=ARMS):
    by_arm = {arm: {row["case"]: row for row in rows if row["arm"] == arm} for arm in arms}
    clear = {key for key, references in GOLD.items() if len(references) == 1}
    ambiguities = set(GOLD) - clear
    statistics = {}
    for arm, episodes in by_arm.items():
        losses = {}
        for baseline in (key for key in ("stable", "rc9", "rc10_shadow") if key in by_arm):
            losses[baseline] = {
                "clear_first_sql": sorted(key for key in clear if by_arm[baseline][key]["strict_correct"]
                                          and not episodes[key]["strict_correct"]),
                "reference_match_any_route": sorted(key for key in GOLD if by_arm[baseline][key]["reference_match"]
                                                    and not episodes[key]["reference_match"]),
            }
        statistics[arm] = {
            "strict_clear": sum(episodes[key]["strict_correct"] for key in clear),
            "strict_reference_matches_in_ambiguous_cases": sum(episodes[key]["strict_correct"] for key in ambiguities),
            "assisted_ambiguous": sum(episodes[key]["assisted_correct"] for key in ambiguities),
            "correct_among_all_scored": sum(episodes[key]["reference_match"] for key in GOLD),
            "asks": sum(row["ask_count"] for row in episodes.values()),
            "superfluous": sum(row["superfluous_asks"] for row in episodes.values()),
            "submit_reserve_violations": sum(row["reserve_violations"] for row in episodes.values()),
            "no_sql_on_clear": sum(not episodes[key]["submitted"] for key in clear),
            "submitted_unsupported_measure": episodes["09"]["submitted"],
            "asked_on_submit_only_wallet": bool(episodes["10"]["ask_count"]),
            "losses": losses,
        }
    shadow_same = None if "rc10_shadow" not in by_arm else all(
        by_arm["rc9"][key][field] == by_arm["rc10_shadow"][key][field]
        for key in by_arm["rc9"] for field in ("trajectory", "generations")
    )
    active_arm = "dev" if "dev" in by_arm else "rc10_clarify"
    active = statistics[active_arm]
    gate = (all(not active["losses"][arm]["clear_first_sql"] for arm in ("rc9", "stable"))
            and all(not active["losses"][arm]["reference_match_any_route"] for arm in ("rc9", "stable"))
            and not active["superfluous"] and not active["submit_reserve_violations"]
            and not active["asked_on_submit_only_wallet"] and active["assisted_ambiguous"] > 0
            and all(row["ask_count"] <= 1 for row in by_arm[active_arm].values()))
    if active_arm == "dev":
        gate = gate and not active["submitted_unsupported_measure"]
    return {"mode": run_mode, "complete": True, "cases": len(by_arm["rc9"]),
            "clear": len(clear), "ambiguities": len(ambiguities), "arms": statistics,
            "shadow_trajectory_and_generations_equal": shadow_same, "active_gate": gate}


def main(args):
    from subprocess import run
    sys.path.insert(0, str(ROOT))
    from tools.rc7_multilingual_pilot import pilot
    from tests_fixture_loader import load_fixture

    fixture = load_fixture(ROOT)
    arms = DEV_ARMS if args.dev else ARMS
    if pilot.sha(args.baseline) != BASELINE:
        raise ValueError("Unexpected baseline archive")
    if args.mode == "live" and (args.model_file is None or pilot.sha(args.model_file) != WEIGHTS_SHA256):
        raise ValueError("Provide the frozen local model file for live runs")
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "run.json").write_text(json.dumps({"rc9": RC9, "candidate": args.candidate, "arms": arms,
         "actor": {**ACTOR, "weights_sha256": WEIGHTS_SHA256, "concurrency": 4} if args.mode == "live" else None,
         "postgres": "17.12", "mode": args.mode,
         "baseline_sha256": BASELINE, "gold_sha256": pilot.canonical_sha(GOLD),
         "fixture_sha256": pilot.sha(ROOT / "tests/test_bird_pre_sql_ambiguity.py")}, indent=2))
    with tempfile.TemporaryDirectory(prefix="otg-paired-", dir="/tmp") as work:
        area = Path(work)
        stable = area / "stable"
        stable.mkdir()
        with ZipFile(args.baseline) as zip_file:
            zip_file.extractall(stable, [item for item in zip_file.namelist()
                                          if item.startswith(("ontograph/", "examples/sql_benchmark/"))])
        builds = {"stable": stable, "rc9": area / "rc9"}
        archive(RC9, builds["rc9"])
        candidate = area / "candidate"
        archive(args.candidate, candidate)
        builds.update({arm: candidate for arm in arms if arm not in builds})
        rows = []
        with pilot.postgres(area, "17.12") as socket, (args.output / "episodes.jsonl").open("x", buffering=1) as stream:
            def evaluated(sql):
                return Counter(pilot.rowset(socket, "yard_dispatch", sql))

            pilot.seed(socket, {"yard_dispatch": fixture["postgres"]}, "17.12")
            references = {key: tuple(evaluated(sql) for sql in rated) for key, rated in GOLD.items()}
            if any(not opts[0] or len(opts) == 2 and opts[0] == opts[1] for opts in references.values()):
                raise ValueError("A reference or ambiguity witness failed")
            def invoke(arm, case):
                inputs = {key: fixture[key] for key in ("schema", "meanings", "glossary", "costs")}
                inputs.update(case=case, arm=arm)
                if args.mode == "scripted":
                    inputs["scripted"] = fixture["scripted"][case["id"]]["sql" if arm == "stable" else "plan"]
                env = {"PATH": os.environ["PATH"], "PYTHONPATH": str(builds[arm]), "PYTHONDONTWRITEBYTECODE": "1",
                       "PYTHONNOUSERSITE": "1", "LC_ALL": "C"}
                try:
                    result = run([sys.executable, __file__, "--worker"], cwd=builds[arm], input=json.dumps(inputs),
                                 env=env, encoding="utf-8", capture_output=True, check=True, timeout=165)
                except CalledProcessError as error:
                    raise RuntimeError(f"{case['id']}/{arm}: {error.stderr[-3500:]}") from error
                return score(json.loads(result.stdout), references.get(case["id"], (None,))[0], evaluated)

            with ThreadPoolExecutor(max_workers=4 if args.mode == "live" else 1) as pool:
                for index, case in enumerate(fixture["cases"]):
                    # Rotate arm order so that every version starts roughly equally often.
                    start = index % len(arms)
                    futures = [pool.submit(invoke, arm, case) for arm in arms[start:] + arms[:start]]
                    for future in futures:
                        row = future.result()
                        rows.append(row)
                        stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                        print(f"{len(rows)}/{len(arms) * len(fixture['cases'])} {case['id']} "
                              f"{row['arm']} match={row['reference_match']} "
                              f"ASK={row['ask_count']} submit={row['submitted']}", flush=True)
    report = summarize(rows, args.mode, arms)
    (args.output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        print(json.dumps(asyncio.run(episode(json.load(sys.stdin))), ensure_ascii=False))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--baseline", type=Path, required=True)
        parser.add_argument("--candidate", required=True, help="frozen Git commit")
        parser.add_argument("--output", type=Path, required=True)
        parser.add_argument("--mode", choices=("live", "scripted"), required=True)
        parser.add_argument("--model-file", type=Path)
        parser.add_argument("--dev", action="store_true", help="compare the verified planner with 0.3.0 and RC9")
        main(parser.parse_args())
