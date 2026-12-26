# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Replay the frozen BIRD P1 pilot evidence without model calls or database services."""

import argparse
import asyncio
from collections import deque
from copy import deepcopy
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

from ontograph.model import digest

from .bird_contract_agent import (
    FIRST_REJECTION_REVIEW,
    P1_TRUNCATION_COMPACT_SYSTEM,
    P1TruncationPilotAbort,
    SYSTEM,
    TARGETED_REJECTION_REVIEW,
    run_recovery_contract,
)
from .bird_interact import load_catalog
from .bird_p1_compact_pilot import INVARIANTS, PROTOCOL
from .bird_p1_compact_transport import (
    CheckpointMismatch,
    PrefixCompletion,
    PrefixTool,
    completion_text,
    message_digest,
    run_paired_p1_arm,
)


DATA = Path(__file__).with_name("data")
FREEZE_SHA256 = "548dbcf9e000c6db08b445fda8704bc129b50cb6430cf4cdd0ad093aed55ae69"
ARMS = {"A": "generic", "B": "compact"}
SCHEMA_TOOLS = ("get_schema", "get_all_column_meanings", "get_all_knowledge_definitions")
ARCHIVED_REJECTION_REVIEW = (
    "Check the requested output columns and row grain against the observed result. "
    "Verify units, arithmetic, filters and order against the user clarification. Return the corrected action."
)


class RetryReached(P1TruncationPilotAbort):
    """Stop offline at the first unarchived model request."""


def checked_bytes(path, expected):
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise CheckpointMismatch(f"Artifact digest differs: {path.name}")
    return data


def load_freeze():
    freeze = json.loads(checked_bytes(DATA / "bird_p1_compact_pilot_freeze.json", FREEZE_SHA256))
    checked_bytes(DATA / "bird_p1_compact_pilot_gate.json", freeze["gate_sha256"])
    return freeze


def milli_coins(value):
    scaled = Decimal(str(value)) * 1000
    if not scaled.is_finite() or scaled != int(scaled):
        raise CheckpointMismatch("Wallet must be an exact number of milli-coins")
    return int(scaled)


def require(condition, message):
    if not condition:
        raise CheckpointMismatch(message)


def evidence_tools(events):
    return [{"name": event["action"], "arguments": event["arguments"],
             "observation": event["observation"], "coins_before_milli": milli_coins(event["budget_before"]),
             "coins_after_milli": milli_coins(event["budget_after_raw"])} for event in events]


def replay_tool(state, event, name, arguments, tariffs):
    remaining = milli_coins(state["budget_remaining"])
    require((name, arguments, remaining) ==
            (event["action"], event["arguments"], milli_coins(event["budget_before"])),
            "Archived tool name, arguments or starting wallet changed")
    fee = tariffs[name]
    require(fee == milli_coins(event["bird_coins"]) and remaining >= fee, "Archived tool tariff changed")
    expected = remaining - fee
    observed = milli_coins(event["budget_after_raw"])
    # The ADK uses -1 coin as a terminal marker on an exact-budget submission.
    require(observed == (-1000 if name == "submit_sql" and expected == 0 else expected),
            "Archived tool wallet does not reconcile")
    state["budget_remaining"] = event["budget_after_raw"]
    observation = event["observation"]
    if name == "submit_sql" and observation.startswith("Phase 1 correct!"):
        state.update(current_phase=2, task_done=True)
    return observation


@dataclass(frozen=True)
class Case:
    spec: dict
    events: tuple
    question: str
    record: dict

    def state(self):
        initial_budget = self.spec["archive_initial_wallet_milli"] / 1000
        return dict(task_id=self.spec["episode_id"], db_name=self.spec["database"], user_query=self.question,
                    current_phase=1, initial_budget=initial_budget, budget_remaining=initial_budget, task_done=False)

    def prefix(self):
        tools = tuple(PrefixTool(row["action"], row["arguments"], digest(row["observation"]),
                                 row["budget_before"], row["budget_after_raw"]) for row in self.events[:3])
        return (*tools, PrefixCompletion(self.spec["first_actor_messages_sha256"], self.events[4]["response"]))


def load_case(spec, archive, tasks, catalog, freeze):
    episode_id = spec["episode_id"]
    episode = json.loads(checked_bytes(archive / "episodes" / f"{episode_id}.json", spec["archive_episode_sha256"]))
    traces = checked_bytes(archive / "traces" / f"actor-{episode_id}.jsonl", spec["archive_actor_trace_sha256"])
    require(episode["captured_attempt"] == spec["recorded_attempt"], "Frozen attempt differs")
    rows = (json.loads(row) for row in traces.splitlines() if row.strip())
    events = tuple(row for row in rows if row["attempt"] == spec["recorded_attempt"])
    require(len(events) >= 6 and all(row["instance_id"] == episode_id for row in events), "Invalid recorded events")
    observations = events[:3]
    request, response = events[3:5]
    actor = freeze["route"]["actor"]
    require(tuple(row.get("action") for row in observations) == SCHEMA_TOOLS and
            digest(evidence_tools(observations)) == spec["prefork_observations_sha256"] and
            milli_coins(observations[0]["budget_before"]) == spec["archive_initial_wallet_milli"] and
            milli_coins(observations[-1]["budget_after_raw"]) == spec["archive_checkpoint_wallet_milli"],
            "Frozen initial observations or wallets differ")
    require(request["event"] == "provider_request" and response["event"] == "provider_response" and
            request["request_index"] == response["request_index"] == 1 and response["status"] == 200 and
            response["response"]["provider"] == actor["expected_serving_provider"] and
            response["response"]["model"] == actor["model"] and
            digest(request["payload"]["messages"]) == spec["first_actor_messages_sha256"] and
            digest(response["response"]) == spec["first_p1_provider_envelope_sha256"],
            "Frozen initial provider exchange differs")
    require(completion_text(response["response"]).finish_reason == spec["archive_first_finish_reason"],
            "Frozen finish reason differs")
    question, database = tasks[episode_id]
    require(database == spec["database"] == episode["database"], "Frozen database assignment differs")
    return Case(spec, events, question, catalog[database])


async def certify_trigger(case, arm, tariffs, *, tamper=False):
    state = case.state()
    events = deque(case.events[:3])
    record = {}

    async def replay(name, arguments):
        result = replay_tool(state, events.popleft(), name, arguments, tariffs)
        return result + " altered" if tamper else result

    async def unexpected_tool(*_):
        raise CheckpointMismatch("Live tool requested during offline checkpoint certification")

    def reached(current):
        require(not events and milli_coins(current["budget_remaining"]) == case.spec["archive_checkpoint_wallet_milli"],
                "Checkpoint wallet or initial tools differ")
        record["wallet_milli"] = milli_coins(current["budget_remaining"])
        record["trigger_turn"] = current["p1_truncation_pilot"]["trigger_turn"]
        record["retry_turn"] = current["p1_truncation_pilot"]["retry_turn"]

    async def verification_only(system, prompt):
        standard = SYSTEM if arm == "generic" else P1_TRUNCATION_COMPACT_SYSTEM
        require(system.startswith(standard), "Unexpected instruction in the measured retry")
        record["messages_sha256"] = message_digest(system, prompt)
        record["ordinary_messages_sha256"] = message_digest(SYSTEM + system[len(standard):], prompt)
        record["action_permissions"] = json.loads(prompt.split("\n", 1)[1])["allowed_actions"]
        raise RetryReached()

    try:
        await run_paired_p1_arm(state, case.record, arm=arm, prefix=case.prefix(), replay_tool=replay,
                               live_tool=unexpected_tool, fetch_completion=verification_only, on_checkpoint=reached,
                               tool_costs={name: fee / 1000 for name, fee in tariffs.items()})
    except RetryReached:
        require(not tamper and record["trigger_turn"] == 1 and record["retry_turn"] == 2,
                "Unexpected retry boundary")
        return record
    except CheckpointMismatch:
        if tamper and not record:
            return None
        raise
    raise CheckpointMismatch("No measured retry reached")


def p1_stop(state, tariffs):
    if state["current_phase"] == 2:
        return "p1_passed"
    if milli_coins(state["budget_remaining"]) < tariffs["submit_sql"]:
        return "p1_budget_exhausted"
    return "p1_retry_exhausted"


def only_existing_review_changed(archived, current):
    """The two pilot arms already share this pre-pilot instruction migration."""
    old_wallet, _, old_body = archived.partition("\n")
    new_wallet, _, new_body = current.partition("\n")
    if old_wallet != new_wallet:
        return False
    before, after = json.loads(old_body), json.loads(new_body)
    old_history, new_history = before["history"], after["history"]
    for index, entry in enumerate(new_history):
        if entry == {"revision": FIRST_REJECTION_REVIEW} and len(new_history) == len(old_history) + 1:
            new_history.pop(index)
            return before == after
        if (len(new_history) == len(old_history) and "rejected_query_output_sample" in entry
                and entry.get("revision") in (FIRST_REJECTION_REVIEW, TARGETED_REJECTION_REVIEW)
                and old_history[index].get("revision") == ARCHIVED_REJECTION_REVIEW):
            entry["revision"] = ARCHIVED_REJECTION_REVIEW
            return before == after
    return False


async def certify_control(case, arm, tariffs):
    state = case.state()
    events = deque(case.events)
    history = []
    migrated_turns = []
    calls = probes = submissions = 0

    async def replay(name, arguments):
        nonlocal probes, submissions
        require(bool(events) and events[0]["event"] == "tool_action", "Unrecorded control tool action")
        event = events.popleft()
        observation = replay_tool(state, event, name, arguments, tariffs)
        history.append((name, digest(arguments), digest(observation), event["budget_after_raw"]))
        probes += name == "execute_sql"
        submissions += name == "submit_sql"
        return observation

    async def complete(system, prompt):
        nonlocal calls
        require(len(events) >= 2, "Unrecorded control completion")
        request, response = events.popleft(), events.popleft()
        pair_digest = message_digest(system, prompt)
        require(request["event"] == "provider_request" and response["event"] == "provider_response" and
                request["request_index"] == response["request_index"] and response["status"] == 200,
                "Control provider exchange differs")
        messages = request["payload"]["messages"]
        if digest(messages) != pair_digest:
            require(calls > 0 and messages[0] == {"role": "system", "content": system} and
                    messages[1]["role"] == "user" and only_existing_review_changed(messages[1]["content"], prompt),
                    f"Control prompt differs at model turn {calls + 1}")
            migrated_turns.append(calls + 1)
        envelope = deepcopy(response["response"])
        if calls == 0:
            override = {"complete_action_with_length": "length", "missing_finish_reason": None}
            if case.spec["control_input"] in override:
                envelope["choices"][0]["finish_reason"] = override[case.spec["control_input"]]
        reply = completion_text(envelope)
        history.append(("completion", pair_digest, reply.finish_reason, digest(str(reply))))
        calls += 1
        return reply

    await run_recovery_contract(state, case.record, replay, complete, p1_truncation_pilot=arm,
                                tool_costs={name: fee / 1000 for name, fee in tariffs.items()})
    require("p1_truncation_pilot" not in state, "A control activated the compact pilot")
    require(state["current_phase"] == 2 or not events, "P1 control did not reach the archived terminal boundary")
    return dict(control_behavior_id=digest(history), reason=p1_stop(state, tariffs),
                model_calls=calls, probes=probes, submissions=submissions,
                archived_review_instruction_migrations=migrated_turns,
                first_action=next((step[0] for step in history if step[0] in ("submit_sql", "ask_user", "execute_sql")), None),
                terminal_wallet_milli=max(0, milli_coins(state["budget_remaining"])))


def scoring_case(case, freeze, engine_sha, *, triggered, actions):
    spec = case.spec
    balance = spec["archive_checkpoint_wallet_milli" if triggered else "archive_initial_wallet_milli"]
    route = freeze["route"]
    pins = freeze["benchmark_pins"]
    tariffs = pins["tool_tariffs_milli"]
    return {
        "episode_id": spec["episode_id"],
        "checkpoint_id": digest([FREEZE_SHA256, spec["episode_id"], spec["first_actor_messages_sha256"],
                                 spec["first_p1_provider_envelope_sha256"], balance, actions]),
        "observations_id": spec["prefork_observations_sha256"] if triggered else spec["archive_actor_trace_sha256"],
        "triggered": triggered,
        "envelope": {
            "actor_id": route["actor"]["model"], "provider_route_id": route["actor"]["openrouter_route"],
            "simulator_id": route["simulator"]["model"] + "@" + route["simulator"]["openrouter_route"],
            "snapshot_id": pins["database_snapshot"]["sha256"], "shared_config_id": digest([FREEZE_SHA256, engine_sha]),
            "tool_tariffs_id": digest(tariffs), "checkpoint_bird_coins_milli": balance,
            "model_call_limit": freeze["limits"]["actor_model_calls_per_trigger_arm_after_checkpoint"] if triggered else 0,
            "retry_completion_token_cap": route["actor"]["pilot_completion_token_caps"][0] if triggered else 0,
            "probe_limit": balance // tariffs["execute_sql"], "submission_limit": balance // tariffs["submit_sql"],
            "action_permissions": actions,
        },
    }


def control_receipts(plan, evidence, spec):
    initial = plan["envelope"]["checkpoint_bird_coins_milli"]
    reason = {"complete_action_with_length": "length", "missing_finish_reason": None}.get(spec["control_input"], "stop")
    return [dict(
        episode_id=plan["episode_id"], checkpoint_id=plan["checkpoint_id"], observations_id=plan["observations_id"],
        envelope=plan["envelope"], arm=arm, trace_id=evidence["control_behavior_id"], trace_complete=True,
        trigger=dict(phase=1, finish_reason=reason, provider_confirmed=reason == "stop",
                     dispatchable_action=True, first_eligible=False),
        compact_retry_applied=False, retry_dispatch=None, p1_pass=evidence["reason"] == "p1_passed",
        stop_reason=evidence["reason"], terminal_bird_coins_milli=evidence["terminal_wallet_milli"],
        control_behavior_id=evidence["control_behavior_id"], invariants=dict.fromkeys(INVARIANTS, False),
        costs=dict(model_calls=0, prompt_tokens=0, completion_tokens=0, retry_completion_tokens=0,
                   probes=evidence["probes"], submissions=evidence["submissions"],
                   bird_coins_spent_milli=initial - evidence["terminal_wallet_milli"], provider_charges_nano_usd={}),
    ) for arm in ARMS]


def engine_digest():
    path = Path(__file__).resolve().parent
    core = path.parents[1] / "ontograph"
    files = [*path.glob("*.py"), *core.rglob("*.py")]
    return digest({str(file.relative_to(path.parents[1])): sha256(file.read_bytes()).hexdigest() for file in files})


async def certify(archive, query_path, catalog_path):
    freeze = load_freeze()
    engine_sha = engine_digest()
    pins = freeze["benchmark_pins"]
    checked_bytes(archive / "rerun-report.json", freeze["capture_basis"]["archive_receipt_sha256"])
    query = checked_bytes(query_path, pins["authorized_evaluator_input_sha256"])
    checked_bytes(catalog_path, pins["catalog_sha256"])
    catalog = load_catalog(catalog_path)
    tasks = {row["instance_id"]: (row["amb_user_query"], row["selected_database"])
             for row in map(json.loads, query.splitlines())}
    tariffs = pins["tool_tariffs_milli"]
    results, scoring, receipts, cases = [], [], [], {}
    for triggered, stratum in ((True, "triggers"), (False, "controls")):
        for spec in freeze[stratum]:
            entry = {"episode_id": spec["episode_id"], "triggered": triggered, "attested": False}
            results.append(entry)
            try:
                case = load_case(spec, archive, tasks, catalog, freeze)
                if triggered:
                    a, b = [await certify_trigger(case, arm, tariffs) for arm in ARMS.values()]
                    require(a["ordinary_messages_sha256"] == b["ordinary_messages_sha256"] and
                            a["messages_sha256"] != b["messages_sha256"],
                            "Pair differs outside the compact instruction or treatment is absent")
                    require(a["messages_sha256"] == spec["archive_retry_request_messages_sha256"],
                            "Generic retry prompt differs from the archived request")
                    for arm in ARMS.values():
                        await certify_trigger(case, arm, tariffs, tamper=True)
                    plan = scoring_case(case, freeze, engine_sha, triggered=True, actions=a["action_permissions"])
                    entry.update(arms={"A": a, "B": b}, changed_prefix_rejected=True)
                else:
                    a, b = [await certify_control(case, arm, tariffs) for arm in ARMS.values()]
                    require(a == b and a["first_action"] == "submit_sql",
                            "Non-trigger controls diverged or lost the original action")
                    plan = scoring_case(case, freeze, engine_sha, triggered=False, actions=["SUBMIT", "ASK", "PROBE"])
                    receipts.extend(control_receipts(plan, a, spec))
                    entry.update(control=a, input=spec["control_input"])
                cases[spec["episode_id"]] = case
                scoring.append(plan)
                entry["attested"] = True
            except (CheckpointMismatch, ValueError, KeyError) as error:
                entry["issue"] = str(error) if isinstance(error, CheckpointMismatch) else type(error).__name__
    report = dict(protocol=PROTOCOL, freeze_sha256=FREEZE_SHA256, engine_sha256=engine_sha,
                  disposition="CERTIFIED_OFFLINE" if len(scoring) == len(results) else "HOLD",
                  new_model_requests=0, new_bird_queries=0, cases=results,
                  scoring_manifest={"protocol": PROTOCOL, "episodes": scoring}, control_receipts=receipts)
    return report, cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--query", required=True, type=Path)
    parser.add_argument("--catalog", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report, _ = asyncio.run(certify(args.archive, args.query, args.catalog))
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")
    for row in report["cases"]:
        print(row["episode_id"], "OK" if row["attested"] else row["issue"])
    print(report["disposition"])
    return 0 if report["disposition"] == "CERTIFIED_OFFLINE" else 2


if __name__ == "__main__":
    raise SystemExit(main())
