# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Score frozen BIRD P1 first-truncation pairs without executing a benchmark.

Use two local JSON files: a prespecified manifest and a list of completed arm
receipts. All fields below are required unless stated otherwise. IDs are
opaque nonempty strings, never prompts, SQL, credentials, or payloads.

Manifest: {"protocol": "bird-p1-first-length-compact-v1", "episodes": [...]}
Each episode declares episode_id, checkpoint_id, observations_id, triggered
(bool), and envelope (object). Freeze the manifest before either arm runs.

Receipt: episode_id, checkpoint_id, observations_id, envelope, arm ("A" for
generic, "B" for compact), trace_id (opaque reference to the complete local
trace), trace_complete (bool), trigger (object), compact_retry_applied (bool),
retry_dispatch (object or null), p1_pass (bool), stop_reason (string),
terminal_bird_coins_milli (integer), control_behavior_id (string for controls,
string or null for triggers), invariants (object), costs (object).

Envelope: actor_id, provider_route_id, simulator_id, snapshot_id,
shared_config_id, tool_tariffs_id, checkpoint_bird_coins_milli, model_call_limit,
retry_completion_token_cap, probe_limit, submission_limit, action_permissions
(a JSON list of unique ASK, PROBE or SUBMIT). Numeric limits are nonnegative
integers. The shared configuration excludes the intended retry-mode change.
All envelope fields must match the frozen plan in each receipt. Store wallets
as exact thousandths of a coin. The checkpoint wallet is the replayed residual
before the measured retry. The final wallet reconciles that residual with the
recorded post-checkpoint spend.

Stop reason: p1_passed requires a positive evaluator verdict. p1_failed means
a terminal evaluator failure. p1_budget_exhausted, p1_retry_exhausted, and
p1_turn_limit are ordinary terminal outcomes with no P1 pass. An intermediate
rejection is not a terminal verdict. A missing verdict or aborted transport
is HOLD, not a scored failure.

Trigger: phase (positive integer), finish_reason (string or null),
provider_confirmed, dispatchable_action, first_eligible (booleans). Both arms
must attest the same pre-retry trigger. Retry dispatch: slot, action (strings),
dispatched, complete, allowed, budget_feasible (booleans); SUBMIT additionally
requires new_submission and read_only (booleans). Record the real dispatch,
not a parsed or proposed action. Use null when the trace has no dispatch.
The controller's generic/compact labels map to A/B; its dispatched_action
alone does not attest legality. Include the permission, budget and SUBMIT
checks from the dispatch trace before creating this receipt.

Invariants: extra_completion_slot, extra_probe_slot, extra_submission_slot,
raw_disallowed_evidence (booleans; expected false). Control behavior IDs
fingerprint the same relevant prompts, actions, outcomes and transitions in
both arms, excluding the arm label, telemetry-only fields, and duration.

Costs: model_calls, prompt_tokens, completion_tokens, retry_completion_tokens,
probes, submissions, bird_coins_spent_milli (nonnegative integers), and
provider_charges_nano_usd (object mapping provider IDs to integer nanodollars).
Use comparable totals from the frozen checkpoint through the P1 verdict.
Record a known zero charge as 0; an empty charge map means no billed provider.
Consumption need not agree across arms; each count must fit its frozen limit.
Report costs over comparable pairs and reported_costs over all unique enrolled
receipts with well-formed accounting, including unpaired receipts in a HOLD.
Keep screening costs and interrupted attempts without an auditable, unique
receipt in the operator's separate ledger; neither total includes those costs.

The CLI prints a JSON report. Exit codes: 0 GO, 1 NO_GO, 2 HOLD.
"""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path


PROTOCOL = "bird-p1-first-length-compact-v1"
RETRY_SLOT = "existing_format_retry"
ARMS = ("A", "B")
ACTIONS = frozenset({"ASK", "PROBE", "SUBMIT"})
MIN_NET_VALID_ACTIONS = 3
MIN_NET_P1_PASSES = 1
P1_PASSED = "p1_passed"
P1_FAILURE_STOPS = frozenset({"p1_failed", "p1_budget_exhausted", "p1_retry_exhausted", "p1_turn_limit"})

IDENTITY_FIELDS = ("checkpoint_id", "observations_id")
ENVELOPE_IDS = ("actor_id", "provider_route_id", "simulator_id", "snapshot_id",
                "shared_config_id", "tool_tariffs_id")
LIMIT_FIELDS = {
    "model_calls": "model_call_limit",
    "retry_completion_tokens": "retry_completion_token_cap",
    "probes": "probe_limit",
    "submissions": "submission_limit",
    "bird_coins_spent_milli": "checkpoint_bird_coins_milli",
}
COST_FIELDS = (*LIMIT_FIELDS, "prompt_tokens", "completion_tokens")
CHARGES = "provider_charges_nano_usd"
INVARIANTS = ("extra_completion_slot", "extra_probe_slot", "extra_submission_slot",
              "raw_disallowed_evidence")
TRIGGER_FLAGS = ("provider_confirmed", "dispatchable_action", "first_eligible")
DISPATCH_FLAGS = ("dispatched", "complete", "allowed", "budget_feasible")
PLAN_FIELDS = ("episode_id", *IDENTITY_FIELDS, "triggered", "envelope")
RECEIPT_FIELDS = ("episode_id", *IDENTITY_FIELDS, "envelope", "arm", "trace_id", "trace_complete",
                  "trigger", "compact_retry_applied", "retry_dispatch", "p1_pass", "stop_reason",
                  "terminal_bird_coins_milli", "control_behavior_id", "invariants", "costs")


def _fields(value, names):
    return isinstance(value, dict) and value.keys() == set(names)


def _identifier(value):
    return isinstance(value, str) and bool(value) and value == value.strip()


def _count(value):
    return type(value) is int and value >= 0


def _flags(row, fields):
    return all(type(row[field]) is bool for field in fields)


def _envelope(value):
    fields = (*ENVELOPE_IDS, *LIMIT_FIELDS.values(), "action_permissions")
    if not _fields(value, fields):
        return False
    permissions = value["action_permissions"]
    return (all(_identifier(value[field]) for field in ENVELOPE_IDS)
            and all(_count(value[field]) for field in LIMIT_FIELDS.values())
            and isinstance(permissions, list)
            and all(isinstance(action, str) and action in ACTIONS for action in permissions)
            and len(permissions) == len(set(permissions)))


def _costs(value):
    if not _fields(value, (*COST_FIELDS, CHARGES)):
        return False
    charges = value[CHARGES]
    return (all(_count(value[field]) for field in COST_FIELDS)
            and value["retry_completion_tokens"] <= value["completion_tokens"]
            and isinstance(charges, dict)
            and all(_identifier(provider) and _count(amount) for provider, amount in charges.items()))


def _trigger_meta(value):
    return (_fields(value, ("phase", "finish_reason", *TRIGGER_FLAGS))
            and _count(value["phase"]) and value["phase"] > 0
            and (value["finish_reason"] is None or _identifier(value["finish_reason"]))
            and _flags(value, TRIGGER_FLAGS))


def _eligible(trigger):
    return (trigger["phase"] == 1 and trigger["finish_reason"] == "length"
            and trigger["provider_confirmed"] and not trigger["dispatchable_action"]
            and trigger["first_eligible"])


def _dispatch_evidence(value):
    if value is None:
        return True
    if not isinstance(value, dict) or not _identifier(value.get("action")):
        return False
    flags = DISPATCH_FLAGS
    if value["action"] == "SUBMIT":
        flags = (*flags, "new_submission", "read_only")
    return _fields(value, ("slot", "action", *flags)) and _identifier(value["slot"]) and _flags(value, flags)


def _valid_action(receipt):
    dispatch = receipt["retry_dispatch"]
    if dispatch is None or dispatch["slot"] != RETRY_SLOT or not all(dispatch[key] for key in DISPATCH_FLAGS):
        return False
    action = dispatch["action"]
    costs = receipt["costs"]
    if action not in receipt["envelope"]["action_permissions"] or not costs["model_calls"]:
        return False
    if action == "PROBE":
        return costs["probes"] > 0
    if action == "SUBMIT":
        return dispatch["new_submission"] and dispatch["read_only"] and costs["submissions"] > 0
    return True


def _index_plan(manifest, issue):
    expected = {}
    if not _fields(manifest, ("protocol", "episodes")) or manifest["protocol"] != PROTOCOL:
        issue("invalid_manifest")
        return expected
    if not isinstance(manifest["episodes"], list):
        issue("invalid_manifest")
        return expected

    for row in manifest["episodes"]:
        if (not _fields(row, PLAN_FIELDS)
                or not all(_identifier(row[key]) for key in ("episode_id", *IDENTITY_FIELDS))
                or type(row["triggered"]) is not bool
                or not _envelope(row["envelope"])):
            issue("invalid_manifest_episode")
            continue
        episode = row["episode_id"]
        if episode in expected:
            issue("duplicate_manifest_episode", episode)
        else:
            expected[episode] = row
    if {row["triggered"] for row in expected.values()} != {True, False}:
        issue("missing_frozen_stratum")
    return expected


def _index_receipts(receipts, expected, issue):
    indexed = {}
    if not isinstance(receipts, list):
        issue("invalid_receipts")
        return indexed
    for row in receipts:
        if not isinstance(row, dict) or not _identifier(row.get("episode_id")) or row.get("arm") not in ARMS:
            issue("invalid_receipt_identity")
            continue
        episode, arm = row["episode_id"], row["arm"]
        if episode not in expected:
            issue("unexpected_episode")
        elif (episode, arm) in indexed:
            indexed[episode, arm] = None
            issue("duplicate_receipt", episode, arm)
        else:
            indexed[episode, arm] = row
    return indexed


def _receipt_issues(row, planned):
    if not _fields(row, RECEIPT_FIELDS) or not _flags(row, ("trace_complete", "compact_retry_applied", "p1_pass")):
        return ["invalid_receipt_shape"]
    problems = []
    if not _identifier(row["trace_id"]) or not row["trace_complete"]:
        problems.append("missing_trace")
    stop = row["stop_reason"]
    if stop != P1_PASSED and (not isinstance(stop, str) or stop not in P1_FAILURE_STOPS):
        problems.append("p1_verdict_unavailable")
    elif (stop == P1_PASSED) != row["p1_pass"]:
        problems.append("p1_verdict_conflict")
    if any(row[key] != planned[key] for key in IDENTITY_FIELDS):
        problems.append("checkpoint_or_observations_mismatch")
    if not _envelope(row["envelope"]):
        problems.append("invalid_envelope")
    else:
        observed, frozen = row["envelope"], planned["envelope"]
        differences = {field for field in (*ENVELOPE_IDS, *LIMIT_FIELDS.values())
                       if observed[field] != frozen[field]}
        if set(observed["action_permissions"]) != set(frozen["action_permissions"]):
            differences.add("action_permissions")
        if differences & set(ENVELOPE_IDS):
            problems.append("route_snapshot_or_configuration_mismatch")
        if differences - set(ENVELOPE_IDS):
            problems.append("budget_or_permissions_mismatch")
    if not _trigger_meta(row["trigger"]) or _eligible(row["trigger"]) != planned["triggered"]:
        problems.append("trigger_evidence_mismatch")
    if not _dispatch_evidence(row["retry_dispatch"]):
        problems.append("invalid_dispatch_evidence")
    control_id = row["control_behavior_id"]
    if not _identifier(control_id) and (not planned["triggered"] or control_id is not None):
        problems.append("missing_control_behavior")
    if not _fields(row["invariants"], INVARIANTS) or not _flags(row["invariants"], INVARIANTS):
        problems.append("invalid_invariants")
    elif any(row["invariants"].values()):
        problems.append("scope_or_extra_slot")
    costs = row["costs"]
    if not _costs(costs):
        problems.append("invalid_costs")
    else:
        envelope = planned["envelope"]
        if any(costs[metric] > envelope[limit] for metric, limit in LIMIT_FIELDS.items()):
            problems.append("budget_exceeded")
        remaining_coins = row["terminal_bird_coins_milli"]
        initial_coins = envelope["checkpoint_bird_coins_milli"]
        if not _count(remaining_coins) or initial_coins - remaining_coins != costs["bird_coins_spent_milli"]:
            problems.append("wallet_balance_mismatch")
    if (row["arm"] == "A" and row["compact_retry_applied"]
            or planned["triggered"] and row["arm"] == "B" and not row["compact_retry_applied"]):
        problems.append("retry_arm_mismatch")
    return problems


def _paired(values):
    counts = Counter(values)
    only_a, only_b = counts[True, False], counts[False, True]
    return {"denominator": sum(counts.values()), "only_a": only_a, "only_b": only_b,
            "both": counts[True, True], "neither": counts[False, False], "net": only_b - only_a}


def _cost_totals(receipts):
    output = {}
    for arm in ARMS:
        costs = [row["costs"] for row in receipts if row["arm"] == arm]
        charges = Counter()
        for row in costs:
            charges.update(row[CHARGES])
        output[arm] = {"receipts": len(costs), **{field: sum(row[field] for row in costs) for field in COST_FIELDS},
                       CHARGES: dict(sorted(charges.items()))}
    return output


def evaluate_pilot(manifest, receipts):
    """Return a deterministic accounting report without any filesystem access."""
    issues = []

    def issue(code, episode=None, arm=None):
        location = {}
        if episode is not None:
            location["episode_id"] = episode
        if arm is not None:
            location["arm"] = arm
        issues.append({"code": code, **location})

    expected = _index_plan(manifest, issue)
    indexed = _index_receipts(receipts, expected, issue)
    trigger_pairs, controls = [], []
    changed_controls = []
    for episode, planned in expected.items():
        rows = []
        for arm in ARMS:
            key = episode, arm
            row = indexed.get(key)
            if row is None:
                if key not in indexed:
                    issue("missing_receipt", episode, arm)
                continue
            problems = _receipt_issues(row, planned)
            for problem in problems:
                issue(problem, episode, arm)
            if not problems:
                rows.append(row)
        if len(rows) != len(ARMS):
            continue
        a, b = rows
        if a["trigger"] != b["trigger"]:
            issue("trigger_checkpoint_mismatch", episode)
            continue
        if planned["triggered"]:
            trigger_pairs.append((a, b))
        else:
            controls.append((a, b))
            compare_fields = ("control_behavior_id", "retry_dispatch", "p1_pass", "stop_reason",
                              "terminal_bird_coins_milli")
            if b["compact_retry_applied"] or any(a[field] != b[field] for field in compare_fields):
                changed_controls.append(episode)

    comparable = trigger_pairs + controls
    action = _paired((_valid_action(a), _valid_action(b)) for a, b in trigger_pairs)
    p1 = _paired((a["p1_pass"], b["p1_pass"]) for a, b in trigger_pairs)
    control_p1 = _paired((a["p1_pass"], b["p1_pass"]) for a, b in controls)
    reasons = set()
    if issues:
        reasons.update(item["code"] for item in issues)
        disposition = "HOLD"
    else:
        if action["net"] < MIN_NET_VALID_ACTIONS:
            reasons.add("net_valid_actions_below_three")
        if p1["net"] < MIN_NET_P1_PASSES:
            reasons.add("net_p1_below_one")
        if p1["only_a"] or control_p1["only_a"]:
            reasons.add("p1_pass_lost")
        if changed_controls:
            reasons.add("non_trigger_control_changed")
        disposition = "NO_GO" if reasons else "GO"
    expected_triggers = sum(row["triggered"] for row in expected.values())
    paired_receipts = [row for pair in comparable for row in pair]
    reported_receipts = [row for row in indexed.values() if row is not None and _costs(row.get("costs"))]
    return {
        "protocol": PROTOCOL,
        "disposition": disposition,
        "cohort": {"expected": len(expected), "triggers": expected_triggers,
                   "non_trigger_controls": len(expected) - expected_triggers,
                   "complete_pairs": len(comparable), "unscored_pairs": len(expected) - len(comparable),
                   "complete_trigger_pairs": len(trigger_pairs), "complete_control_pairs": len(controls)},
        "metrics": {"valid_retry_actions": action, "p1": p1, "control_p1": control_p1},
        "costs": _cost_totals(paired_receipts),
        "reported_costs": _cost_totals(reported_receipts),
        "cost_scope": {
            "costs": "comparable_pairs_from_checkpoint",
            "reported_costs": "unique_enrolled_receipts_with_valid_accounting_from_checkpoint",
            "separate_ledger": ["screening", "interrupted_or_unreconciled_attempts_without_usable_receipt"],
        },
        "changed_controls": changed_controls,
        "reasons": sorted(reasons),
        "issues": issues,
    }


def _unique_keys(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _read_json(path):
    data = path.read_bytes()
    return json.loads(data, object_pairs_hook=_unique_keys), hashlib.sha256(data).hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Score stored BIRD pilot receipts; never runs a benchmark.")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("receipts", type=Path)
    args = parser.parse_args(argv)
    try:
        manifest, manifest_sha = _read_json(args.manifest)
        receipts, receipts_sha = _read_json(args.receipts)
    except (OSError, ValueError):
        report = {"protocol": PROTOCOL, "disposition": "HOLD", "reasons": ["unreadable_input"]}
    else:
        report = evaluate_pilot(manifest, receipts)
        report["input_sha256"] = {"manifest": manifest_sha, "receipts": receipts_sha}
    print(json.dumps(report, indent=2))
    return {"GO": 0, "NO_GO": 1, "HOLD": 2}[report["disposition"]]


if __name__ == "__main__":
    raise SystemExit(main())
