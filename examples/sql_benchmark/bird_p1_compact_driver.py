# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Manifest-bound P1 execution driver. This module has no network client or launcher."""

import asyncio
from collections import Counter, deque
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, ROUND_CEILING
import json
import os
from pathlib import Path
from time import monotonic
from types import FunctionType

from ontograph.model import digest

from .bird_contract_agent import P1TruncationPilotAbort
from .bird_interact import readonly_query
from .bird_p1_compact_pilot import INVARIANTS, evaluate_pilot
from .bird_p1_compact_preflight import (
    ARMS, FREEZE_SHA256, certify, load_freeze, milli_coins, p1_stop, replay_tool,
)
from .bird_p1_compact_transport import SLOT, completion_text, message_digest, run_paired_p1_arm


class PilotHold(P1TruncationPilotAbort):
    """Stop the pilot before another potentially billable operation."""


class P1TurnLimit(P1TruncationPilotAbort):
    """The ordinary post-checkpoint model-turn allowance is exhausted."""


def need(condition, message):
    if not condition:
        raise PilotHold(message)


def nonnegative_integer(value):
    return type(value) is int and value >= 0


@dataclass(frozen=True)
class RateCard:
    model: str
    route: str
    evidence_id: str
    expires_at: datetime
    input_nano_usd_per_million: int
    output_nano_usd_per_million: int
    other_nano_usd_per_request: int

    def ceiling(self, input_tokens, output_tokens):
        values = (self.input_nano_usd_per_million, self.output_nano_usd_per_million,
                  self.other_nano_usd_per_request)
        need(all(nonnegative_integer(value) for value in values), "Verified provider tariff missing or invalid")
        token_charge = input_tokens * values[0] + output_tokens * values[1]
        return (token_charge + 999_999) // 1_000_000 + values[2]


@dataclass(frozen=True)
class Authorization:
    freeze_sha256: str
    study_cap_nano_usd: int
    approval_id: str
    journal: Path
    expires_at: datetime
    certification_sha256: str


@dataclass(frozen=True)
class ServedCompletion:
    envelope: dict
    verified_route: str


@dataclass(frozen=True)
class ToolOutcome:
    observation: str
    wallet_milli: int
    p1_passed: bool = False


def route_payload(role, route, messages, output_limit, response_format):
    payload = {
        "model": route["model"], "messages": messages, "max_tokens": output_limit,
        "temperature": route["temperature"],
        "provider": {"only": [route["openrouter_route"]], "allow_fallbacks": False,
                     "data_collection": route["data_collection"]},
    }
    if role == "actor":
        need(digest(response_format) == route["response_format_sha256"], "Actor response schema changed")
        payload.update(reasoning={"effort": route["reasoning_effort"]}, response_format=response_format)
    return payload


def billed_usage(response, max_prompt, max_output):
    usage = response.get("usage")
    need(isinstance(usage, dict), "Provider receipt has no billing details")
    prompt, output = (usage.get(field) for field in ("prompt_tokens", "completion_tokens"))
    need(nonnegative_integer(prompt) and nonnegative_integer(output) and
         prompt <= max_prompt and output <= max_output, "Provider token usage outside the reserved envelope")
    details = usage.get("completion_tokens_details")
    reasoning = (details or {}).get("reasoning_tokens") if details is None or isinstance(details, dict) else -1
    need(reasoning is None or nonnegative_integer(reasoning) and reasoning <= output,
         "Reasoning tokens outside the completion allowance")
    cost = usage.get("cost")
    need(type(cost) in (str, float, int, Decimal), "Provider receipt has no verified charge")
    try:
        actual = Decimal(str(cost)) * 1_000_000_000
    except ArithmeticError as error:
        raise PilotHold("Invalid provider charge") from error
    need(actual.is_finite() and actual >= 0, "Invalid provider charge")
    return prompt, output, int(actual.to_integral_value(rounding=ROUND_CEILING))


class ReservationLedger:
    """A serial, single-use journal. A failed request retains its reservation."""

    def __init__(self, freeze, grant, journal):
        self.freeze = freeze
        self.limits = freeze["limits"]
        self.grant = grant
        self.journal = journal
        self.deadline = monotonic() + 60 * self.limits["operational_deadline_minutes"]
        self.counts = Counter()
        self.by_arm = Counter()
        self.committed = 0
        self.in_flight = False
        self.failed = False
        self.provider_ids = set()

    def write(self, entry):
        self.journal.write(json.dumps(entry, separators=(",", ":"), allow_nan=False) + "\n")
        self.journal.flush()
        os.fsync(self.journal.fileno())

    async def request(self, role, episode, arm, messages, *, rate, response_format, send, input_bound):
        route = self.freeze["route"][role]
        remaining_time = self.deadline - monotonic()
        now = datetime.now(timezone.utc)
        need(not self.failed and not self.in_flight and remaining_time > 0 and
             now < self.grant.expires_at and now < rate.expires_at, "Pilot or tariff authorization expired or stopped")
        need(rate.model == route["model"] and rate.route == route["openrouter_route"] and rate.evidence_id,
             "Tariff does not bind the exact model and serving route")
        key = (episode, arm, role)
        arm_limit = ("actor_model_calls_per_trigger_arm_after_checkpoint" if role == "actor"
                     else "simulator_calls_per_trigger_arm_after_checkpoint")
        count = self.by_arm[key]
        need(count < self.limits[arm_limit] and self.counts[role] < self.limits[f"{role}_calls_total"],
             "Frozen provider call budget exhausted")
        caps = route["pilot_completion_token_caps"] if role == "actor" else route["pilot_stage_completion_token_caps"]
        output_limit = caps[count % len(caps)]
        payload = route_payload(role, route, messages, output_limit, response_format)
        prompt_caps = route.get("pilot_stage_prompt_token_caps")
        prompt_limit = (route["max_billable_prompt_tokens"] if prompt_caps is None else prompt_caps[count % len(caps)])
        prompt_bound = input_bound(role, payload)
        need(nonnegative_integer(prompt_bound) and prompt_bound <= prompt_limit, "Unverified or oversized billable input")
        # Reserve on the frozen prompt cap even when the expected input is smaller.
        reservation = rate.ceiling(prompt_limit, output_limit)
        need(reservation <= self.limits[f"{role}_max_reserved_per_request_nano_usd"] and
             self.committed + reservation <= self.limits["study_cap_nano_usd"],
             "Request would exceed the frozen spending cap")
        number = sum(self.counts.values()) + 1
        self.in_flight = True
        self.failed = True
        self.committed += reservation
        self.counts[role] += 1
        self.by_arm[key] += 1
        self.write({"event": "reserve", "request": number, "episode_id": episode, "arm": arm, "role": role,
                    "tariff_evidence": rate.evidence_id, "payload_sha256": digest(payload),
                    "reserved_nano_usd": reservation, "charged_plus_reserved_nano_usd": self.committed})
        # The injected transport must issue one request with SDK/HTTP retries disabled.
        timeout = min(remaining_time, (self.grant.expires_at - now).total_seconds(),
                      (rate.expires_at - now).total_seconds())
        try:
            reply = await asyncio.wait_for(send(role, payload), timeout)
        except TimeoutError as error:
            raise PilotHold("The live request ended without a receipt at its deadline") from error
        need(isinstance(reply, ServedCompletion) and isinstance(reply.envelope, dict) and
             reply.verified_route == route["openrouter_route"] and
             reply.envelope.get("provider") == route["expected_serving_provider"] and
             reply.envelope.get("model") == route["model"], "Serving route or model did not match the freeze")
        provider_id = reply.envelope.get("id")
        need(isinstance(provider_id, str) and bool(provider_id) and provider_id not in self.provider_ids,
             "Provider receipt identity missing or repeated")
        prompt, output, actual = billed_usage(reply.envelope, prompt_limit, output_limit)
        need(actual <= reservation, "Billed charge exceeds the proven reservation")
        completion_text(reply.envelope)
        self.write({"event": "settle", "request": number, "provider_id": provider_id,
                    "provider": route["expected_serving_provider"], "served_route": reply.verified_route,
                    "charged_nano_usd": actual, "prompt_tokens": prompt, "completion_tokens": output,
                    "provider_envelope_sha256": digest(reply.envelope)})
        self.provider_ids.add(provider_id)
        self.committed += actual - reservation
        self.in_flight = False
        self.failed = False
        return reply.envelope, prompt, output, actual


async def official_simulator_answer(module, state, question, complete):
    """Use the pinned ADK's two stages with a per-ASK, metered completion callback."""
    loop = asyncio.get_running_loop()

    def metered(prompt, max_tokens):
        return asyncio.run_coroutine_threadsafe(complete(prompt, max_tokens), loop).result()

    names = dict(vars(module), _call_llm=metered)
    for name in ("_parse_action", "_generate_response", "_ask_sync"):
        original = getattr(module, name)
        names[name] = FunctionType(original.__code__, names, name, original.__defaults__)
    return await asyncio.to_thread(names["_ask_sync"], state, question)


async def run_trigger_arm(case, certified, plan, arm, *, freeze, request, evaluator):
    state = case.state()
    tariffs = freeze["benchmark_pins"]["tool_tariffs_milli"]
    acquisition = deque(case.events[:3])
    tools, requests = [], []
    charges = Counter()
    ask_count = 0
    after_fork = False
    expected = certified["arms"][arm]

    async def dispatch(name, arguments, answer=None):
        fee = tariffs[name]
        wallet = milli_coins(state["budget_remaining"])
        need(wallet >= fee, "Evaluator action exceeds the current wallet")
        result = await evaluator.apply_tool(name, arguments, answer=answer)
        need(isinstance(result, ToolOutcome) and isinstance(result.observation, str)
             and not result.observation.startswith(("Error:", "Error calling DB environment:",
                                                    "No response from user.", "Budget remaining:",
                                                    "SQL Error: Server returned status")),
             "Evaluator tool call did not return valid evidence")
        passed = name == "submit_sql" and result.observation.startswith("Phase 1 correct!")
        need(type(result.p1_passed) is bool and result.p1_passed == passed,
             "Evaluator P1 verdict differs from the tool response")
        raw_balance = wallet - fee
        expected_balance = -1000 if name == "submit_sql" and raw_balance == 0 else raw_balance
        need(result.wallet_milli == expected_balance, "Evaluator wallet differs from the frozen tariff")
        if after_fork:
            state["budget_remaining"] = expected_balance / 1000
            if passed:
                state.update(current_phase=2, task_done=True)
        return result.observation

    async def replay(name, arguments):
        result = await dispatch(name, arguments)
        expected_observation = replay_tool(state, acquisition.popleft(), name, arguments, tariffs)
        need(result == expected_observation, "Evaluator observation differs from the archived prefix")
        return result

    def checkpoint(current):
        nonlocal after_fork
        need(not acquisition and milli_coins(current["budget_remaining"]) == expected["wallet_milli"],
             "Certified checkpoint wallet differed at execution")
        after_fork = True

    async def bill(role, messages):
        envelope, prompt, output, actual = await request(role, messages)
        charges[freeze["route"][role]["expected_serving_provider"]] += actual
        return envelope, prompt, output

    async def fetch(system, prompt):
        if len(requests) >= plan["envelope"]["model_call_limit"]:
            raise P1TurnLimit()
        pair_digest = message_digest(system, prompt)
        if not requests:
            need(pair_digest == expected["messages_sha256"], "Measured retry prompt differs from certification")
        messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
        response, used_in, used_out = await bill("actor", messages)
        requests.append((pair_digest, used_in, used_out))
        return response

    async def tool(name, arguments):
        nonlocal ask_count
        need(name in ("ask_user", "execute_sql", "submit_sql") and state["current_phase"] == 1,
             "Action outside the post-fork P1 tool envelope")
        wallet = milli_coins(state["budget_remaining"])
        need(wallet >= tariffs[name], "Action exceeds the current BIRD wallet")
        if name != "ask_user":
            need(readonly_query(arguments["sql"]), "SQL tool action is not read-only")
        answer = None
        if name == "ask_user":
            need(ask_count < freeze["limits"]["simulator_asks_per_trigger_arm_after_checkpoint"],
                 "Simulator call limit exceeded")
            stages = iter(freeze["route"]["simulator"]["pilot_stage_completion_token_caps"])
            completed_stages = 0

            async def simulator_completion(prompt, max_tokens):
                nonlocal completed_stages
                need(next(stages, None) == max_tokens, "The ADK simulator stage or token cap differed")
                envelope, _, _ = await bill("simulator", [{"role": "user", "content": prompt}])
                reply = completion_text(envelope)
                need(reply.finish_reason in ("stop", "length"), "Simulator completion has no valid finish reason")
                completed_stages += 1
                return str(reply)

            answer = await official_simulator_answer(evaluator.simulator_module, evaluator.simulator_state,
                                                      arguments["question"], simulator_completion)
            need(completed_stages == freeze["route"]["simulator"]["requests_per_ask"] and bool(answer.strip()),
                 "The official simulator did not complete both stages")
            ask_count += 1
        observation = await dispatch(name, arguments, answer)
        tools.append((state["model_turns"], name, digest(arguments), digest(observation)))
        return observation

    try:
        await run_paired_p1_arm(state, case.record, arm=ARMS[arm], prefix=case.prefix(), replay_tool=replay,
                               live_tool=tool, fetch_completion=fetch, on_checkpoint=checkpoint,
                               tool_costs={name: fee / 1000 for name, fee in tariffs.items()})
    except P1TurnLimit:
        reason = "p1_turn_limit"
    else:
        reason = p1_stop(state, tariffs)
    audit = state["p1_truncation_pilot"]
    action = audit["dispatched_action"]
    dispatch_evidence = None
    if action is not None:
        tool_name = {"ASK": "ask_user", "PROBE": "execute_sql", "SUBMIT": "submit_sql"}[action]
        need(action in plan["envelope"]["action_permissions"] and any(
            turn == audit["retry_turn"] and name == tool_name for turn, name, *_ in tools),
            "Retry audit does not match the dispatched tool")
        dispatch_evidence = dict(slot=SLOT, action=action, dispatched=True, complete=True, allowed=True,
                                 budget_feasible=True)
        if action == "SUBMIT":
            dispatch_evidence.update(new_submission=True, read_only=True)
    remaining = max(0, milli_coins(state["budget_remaining"]))
    return dict(
        episode_id=plan["episode_id"], arm=arm, checkpoint_id=plan["checkpoint_id"],
        observations_id=plan["observations_id"], envelope=plan["envelope"],
        trace_id=digest([plan["checkpoint_id"], arm, requests, tools, reason]), trace_complete=True,
        trigger=dict(phase=1, finish_reason="length", provider_confirmed=True, dispatchable_action=False,
                     first_eligible=True),
        compact_retry_applied=arm == "B", retry_dispatch=dispatch_evidence,
        p1_pass=reason == "p1_passed", stop_reason=reason, terminal_bird_coins_milli=remaining,
        control_behavior_id=None, invariants=dict.fromkeys(INVARIANTS, False),
        costs=dict(model_calls=len(requests), prompt_tokens=sum(row[1] for row in requests),
                   completion_tokens=sum(row[2] for row in requests), retry_completion_tokens=requests[0][2],
                   probes=sum(row[1] == "execute_sql" for row in tools),
                   submissions=sum(row[1] == "submit_sql" for row in tools),
                   bird_coins_spent_milli=expected["wallet_milli"] - remaining,
                   provider_charges_nano_usd=dict(charges)),
    )


async def run_frozen_pilot(archive, query, catalog, *, grant, rates, services, response_format):
    """Use a future authorized adapter. The driver owns every billable dispatch.

    services.open_evaluator(episode_id, database, arm) returns a fresh, isolated
    P1 evaluator with the pinned snapshot, ADK simulator module and official
    TaskSimState. apply_tool accepts an already budgeted simulator answer and
    must never call a paid service. The adapter
    exposes independently verified runtime provenance, an upper bound on billed
    input, and one async send(role, payload) request without retries.
    """
    freeze = load_freeze()
    cap = freeze["limits"]["study_cap_nano_usd"]
    now = datetime.now(timezone.utc)
    need(isinstance(grant, Authorization) and grant.freeze_sha256 == FREEZE_SHA256 and
         grant.study_cap_nano_usd == cap and bool(grant.approval_id) and
         grant.expires_at.tzinfo is not None and now < grant.expires_at,
         "Missing explicit, current authorization for this frozen pilot")
    pins = freeze["benchmark_pins"]
    need(services.evaluator_provenance == {key: pins[key] for key in
         ("adk_commit", "adk_manifest_sha256", "database_snapshot", "catalog_sha256",
          "authorized_evaluator_input_sha256", "ordered_task_protocol_sha256", "python_lock_sha256",
          "tool_tariffs_milli")}, "Independent evaluator provenance does not match the freeze")
    need(digest(response_format) == freeze["route"]["actor"]["response_format_sha256"],
         "Actor response schema changed")
    total_reserved = 0
    for role in ("actor", "simulator"):
        rate = rates.get(role)
        route = freeze["route"][role]
        limit = max(route["pilot_completion_token_caps" if role == "actor" else "pilot_stage_completion_token_caps"])
        need(isinstance(rate, RateCard) and rate.model == route["model"] and
             rate.route == route["openrouter_route"] and rate.evidence_id and
             rate.expires_at.tzinfo is not None and grant.expires_at <= rate.expires_at and
             rate.ceiling(route["max_billable_prompt_tokens"], limit)
             <= freeze["limits"][f"{role}_max_reserved_per_request_nano_usd"],
             f"No current capped tariff for {role}")
        caps = route["pilot_completion_token_caps" if role == "actor" else "pilot_stage_completion_token_caps"]
        prompts = route.get("pilot_stage_prompt_token_caps", [route["max_billable_prompt_tokens"]] * len(caps))
        total_reserved += sum(rate.ceiling(prompts[i % len(caps)], caps[i % len(caps)])
                              for i in range(freeze["limits"][f"{role}_calls_total"]))
    need(total_reserved <= cap, "The full schedule at the current tariffs would exceed the study cap")
    certification, cases = await certify(archive, query, catalog)
    need(certification["disposition"] == "CERTIFIED_OFFLINE", "The frozen cohort is not fully certified")
    need(digest(certification) == grant.certification_sha256,
         "The current build and replay results do not match the authorized certification")
    source = certification["scoring_manifest"]
    receipts = certification["control_receipts"]
    cases_by_id = {row["episode_id"]: row for row in certification["cases"]}
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(grant.journal, flags, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as journal:
        ledger = ReservationLedger(freeze, grant, journal)
        ledger.write({"event": "start", "freeze_sha256": FREEZE_SHA256, "approval_id": grant.approval_id,
                      "scoring_manifest": source, "control_receipts": receipts,
                      "engine_sha256": certification["engine_sha256"],
                      "certification_sha256": grant.certification_sha256,
                      "scheduled_ceiling_nano_usd": total_reserved})
        try:
            trigger_plans = [row for row in source["episodes"] if row["triggered"]]
            for index, plan in enumerate(trigger_plans):
                episode = plan["episode_id"]
                case = cases[episode]
                for arm in (("A", "B") if index % 2 == 0 else ("B", "A")):
                    async def request(role, messages):
                        return await ledger.request(role, episode, arm, messages, rate=rates[role],
                                                    response_format=response_format, send=services.send,
                                                    input_bound=services.billable_input_upper_bound)
                    async with services.open_evaluator(episode, case.spec["database"], arm) as evaluator:
                        receipt = await run_trigger_arm(case, cases_by_id[episode], plan, arm, freeze=freeze,
                                                        request=request, evaluator=evaluator)
                    receipts.append(receipt)
                    ledger.write({"event": "receipt", "receipt": receipt})
        except Exception as error:
            ledger.write({"event": "hold", "error_type": type(error).__name__,
                          "charged_plus_reserved_nano_usd": ledger.committed})
            raise
        report = evaluate_pilot(source, receipts)
        ledger.write({"event": "scored", "report": report, "charged_plus_reserved_nano_usd": ledger.committed})
        return report
