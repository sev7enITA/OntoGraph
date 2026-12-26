# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from pathlib import Path

from examples.sql_benchmark.bird_p1_compact_pilot import (
    MIN_NET_P1_PASSES,
    MIN_NET_VALID_ACTIONS,
    PROTOCOL,
    RETRY_SLOT,
    evaluate_pilot,
    main,
)


def envelope():
    return {
        "actor_id": "actor-r1", "provider_route_id": "route-r1", "simulator_id": "sim-r1",
        "snapshot_id": "snapshot-r1", "shared_config_id": "config-r1", "tool_tariffs_id": "tariffs-r1",
        "checkpoint_bird_coins_milli": 6000, "model_call_limit": 3, "retry_completion_token_cap": 80,
        "probe_limit": 2, "submission_limit": 2, "action_permissions": ["ASK", "PROBE", "SUBMIT"],
    }


def dispatch(action="ASK"):
    row = {
        "slot": RETRY_SLOT, "action": action, "dispatched": True,
        "complete": True, "allowed": True, "budget_feasible": True,
    }
    if action == "SUBMIT":
        row.update(new_submission=True, read_only=True)
    return row


def study():
    plans, receipts = [], []
    for case in range(5):
        triggered = case < 4
        plan = {"episode_id": f"case-{case}", "checkpoint_id": f"cp-{case}",
                "observations_id": f"obs-{case}", "envelope": envelope(), "triggered": triggered}
        plans.append(plan)
        trace = {key: value for key, value in plan.items() if key != "triggered"}
        for arm in ("A", "B"):
            compact = triggered and arm == "B"
            passed = (compact and case == 0) or case == 4
            row = {
                **deepcopy(trace), "arm": arm, "trace_id": f"trace-{case}-{arm}", "trace_complete": True,
                "trigger": {"phase": 1, "finish_reason": "length" if triggered else "stop",
                            "provider_confirmed": True, "dispatchable_action": not triggered,
                            "first_eligible": triggered},
                "compact_retry_applied": compact,
                "retry_dispatch": dispatch() if compact and case < 3 else None,
                "p1_pass": passed, "stop_reason": "p1_passed" if passed else "p1_retry_exhausted",
                "terminal_bird_coins_milli": 6000,
                "control_behavior_id": None if triggered else "unchanged-control",
                "invariants": {"extra_completion_slot": False, "extra_probe_slot": False,
                               "extra_submission_slot": False, "raw_disallowed_evidence": False},
                "costs": {"model_calls": 1, "prompt_tokens": 25, "completion_tokens": 16 if compact else 20,
                          "retry_completion_tokens": 16 if compact else 20, "probes": 0, "submissions": 0,
                          "bird_coins_spent_milli": 0, "provider_charges_nano_usd": {"local": 0}},
            }
            receipts.append(row)
    return {"protocol": PROTOCOL, "episodes": plans}, receipts


class CompactPilotGateTests(unittest.TestCase):
    def test_constants_match_preregistered_protocol(self):
        path = (Path(__file__).resolve().parents[1] / "examples" / "sql_benchmark"
                / "data" / "bird_p1_compact_pilot_gate.json")
        protocol = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(PROTOCOL, protocol["protocol"])
        self.assertEqual(MIN_NET_VALID_ACTIONS, protocol["gate"]["minimum_net_valid_actions"])
        self.assertEqual(MIN_NET_P1_PASSES, protocol["gate"]["minimum_net_p1_passes"])

    def test_go_at_boundaries_with_unequal_consumption(self):
        manifest, receipts = study()
        receipts[1]["envelope"]["action_permissions"].reverse()
        report = evaluate_pilot(manifest, receipts)
        self.assertEqual("GO", report["disposition"])
        self.assertEqual(4, report["metrics"]["valid_retry_actions"]["denominator"])
        self.assertEqual(4, report["metrics"]["p1"]["denominator"])
        self.assertEqual(1, report["metrics"]["control_p1"]["denominator"])
        self.assertEqual(3, report["metrics"]["valid_retry_actions"]["only_b"])
        self.assertEqual(1, report["metrics"]["p1"]["net"])
        self.assertEqual(1, report["metrics"]["control_p1"]["both"])
        self.assertNotEqual(report["costs"]["A"]["completion_tokens"], report["costs"]["B"]["completion_tokens"])
        self.assertEqual({"local": 0}, report["costs"]["A"]["provider_charges_nano_usd"])

    def test_retry_action_requires_actual_legal_dispatch_in_same_slot(self):
        for changes in ({"dispatched": False}, {"complete": False}, {"allowed": False},
                        {"budget_feasible": False}, {"slot": "later_slot"}, {"action": "UNKNOWN"},
                        {"action": "PROBE"},
                        {"action": "SUBMIT", "new_submission": False, "read_only": True},
                        {"action": "SUBMIT", "new_submission": True, "read_only": False}):
            with self.subTest(changes=changes):
                manifest, receipts = study()
                receipts[1]["retry_dispatch"].update(changes)
                if changes.get("action") == "SUBMIT":
                    receipts[1]["costs"]["submissions"] = 1
                report = evaluate_pilot(manifest, receipts)
                self.assertEqual("NO_GO", report["disposition"])
                self.assertEqual(2, report["metrics"]["valid_retry_actions"]["net"])
                self.assertIn("net_valid_actions_below_three", report["reasons"])

    def test_counts_new_read_only_submission_and_actual_probe(self):
        manifest, receipts = study()
        receipts[1]["retry_dispatch"] = dispatch("SUBMIT")
        receipts[1]["costs"]["submissions"] = 1
        receipts[3]["retry_dispatch"] = dispatch("PROBE")
        receipts[3]["costs"]["probes"] = 1
        self.assertEqual("GO", evaluate_pilot(manifest, receipts)["disposition"])

    def test_net_actions_subtract_a_only(self):
        manifest, receipts = study()
        receipts[6]["retry_dispatch"] = dispatch()
        report = evaluate_pilot(manifest, receipts)
        self.assertEqual("NO_GO", report["disposition"])
        self.assertEqual(1, report["metrics"]["valid_retry_actions"]["only_a"])
        self.assertEqual(3, report["metrics"]["valid_retry_actions"]["only_b"])

    def test_p1_loss_blocks_positive_net(self):
        manifest, receipts = study()
        receipts[2].update(p1_pass=True, stop_reason="p1_passed")
        receipts[5].update(p1_pass=True, stop_reason="p1_passed")
        report = evaluate_pilot(manifest, receipts)
        self.assertEqual("NO_GO", report["disposition"])
        self.assertEqual(1, report["metrics"]["p1"]["net"])
        self.assertEqual(["p1_pass_lost"], report["reasons"])

    def test_unchanged_control_is_required(self):
        manifest, receipts = study()
        receipts[-1]["control_behavior_id"] = "changed-control"
        report = evaluate_pilot(manifest, receipts)
        self.assertEqual("NO_GO", report["disposition"])
        self.assertEqual(["case-4"], report["changed_controls"])

    def test_control_pass_cannot_supply_missing_trigger_gain_or_be_lost(self):
        manifest, receipts = study()
        receipts[1].update(p1_pass=False, stop_reason="p1_retry_exhausted")
        receipts[-2].update(p1_pass=False, stop_reason="p1_retry_exhausted")
        report = evaluate_pilot(manifest, receipts)
        self.assertIn("net_p1_below_one", report["reasons"])
        self.assertEqual(1, report["metrics"]["control_p1"]["net"])

        manifest, receipts = study()
        receipts[-1].update(p1_pass=False, stop_reason="p1_retry_exhausted")
        report = evaluate_pilot(manifest, receipts)
        self.assertEqual("NO_GO", report["disposition"])
        self.assertIn("p1_pass_lost", report["reasons"])

    def test_wallet_from_checkpoint_is_reconciled_without_requiring_equal_spend(self):
        manifest, receipts = study()
        receipts[1]["terminal_bird_coins_milli"] = 4250
        receipts[1]["costs"]["bird_coins_spent_milli"] = 1750
        report = evaluate_pilot(manifest, receipts)
        self.assertEqual("GO", report["disposition"])
        self.assertEqual(1750, report["costs"]["B"]["bird_coins_spent_milli"])
        receipts[1]["terminal_bird_coins_milli"] = 5000
        report = evaluate_pilot(manifest, receipts)
        self.assertEqual("HOLD", report["disposition"])
        self.assertIn("wallet_balance_mismatch", report["reasons"])

    def test_missing_duplicate_and_extra_receipts_hold(self):
        for variation, reason in (
            (lambda rows: rows.pop(), "missing_receipt"),
            (lambda rows: rows.append(deepcopy(rows[0])), "duplicate_receipt"),
            (lambda rows: rows.append({**rows[0], "episode_id": "not-frozen"}), "unexpected_episode"),
        ):
            with self.subTest(reason=reason):
                manifest, receipts = study()
                variation(receipts)
                report = evaluate_pilot(manifest, receipts)
                self.assertEqual("HOLD", report["disposition"])
                self.assertIn(reason, report["reasons"])

    def test_hold_keeps_reported_cost_even_when_the_pair_is_not_scorable(self):
        manifest, receipts = study()
        receipts[1]["trace_complete"] = False
        receipts[1]["costs"]["provider_charges_nano_usd"] = {"local": 0, "paid-route": 1500}
        report = evaluate_pilot(manifest, receipts)
        self.assertEqual("HOLD", report["disposition"])
        self.assertEqual(1, report["cohort"]["unscored_pairs"])
        self.assertEqual(4, report["costs"]["B"]["receipts"])
        self.assertEqual(5, report["reported_costs"]["B"]["receipts"])
        self.assertEqual(1500, report["reported_costs"]["B"]["provider_charges_nano_usd"]["paid-route"])

    def test_duplicate_plan_and_missing_control_stratum_hold(self):
        manifest, receipts = study()
        manifest["episodes"].append(deepcopy(manifest["episodes"][0]))
        self.assertIn("duplicate_manifest_episode", evaluate_pilot(manifest, receipts)["reasons"])
        manifest, receipts = study()
        manifest["episodes"].pop()
        del receipts[-2:]
        self.assertIn("missing_frozen_stratum", evaluate_pilot(manifest, receipts)["reasons"])

    def test_missing_trace_checkpoint_and_parity_violations_hold(self):
        for location, key, value, reason in (
            (None, "trace_complete", False, "missing_trace"),
            (None, "stop_reason", "provider_error", "p1_verdict_unavailable"),
            (None, "stop_reason", "p1_failed", "p1_verdict_conflict"),
            (None, "checkpoint_id", "other", "checkpoint_or_observations_mismatch"),
            (None, "observations_id", "other", "checkpoint_or_observations_mismatch"),
            ("envelope", "provider_route_id", "opaque-route", "route_snapshot_or_configuration_mismatch"),
            ("envelope", "snapshot_id", "other", "route_snapshot_or_configuration_mismatch"),
            ("envelope", "shared_config_id", "other", "route_snapshot_or_configuration_mismatch"),
            ("envelope", "retry_completion_token_cap", 81, "budget_or_permissions_mismatch"),
            ("trigger", "provider_confirmed", False, "trigger_evidence_mismatch"),
            ("invariants", "extra_probe_slot", True, "scope_or_extra_slot"),
            ("invariants", "raw_disallowed_evidence", True, "scope_or_extra_slot"),
            ("costs", "model_calls", 4, "budget_exceeded"),
        ):
            with self.subTest(key=key):
                manifest, receipts = study()
                target = receipts[1] if location is None else receipts[1][location]
                target[key] = value
                report = evaluate_pilot(manifest, receipts)
                self.assertEqual("HOLD", report["disposition"])
                self.assertIn(reason, report["reasons"])
                self.assertNotIn("opaque-route", json.dumps(report))

    def test_cli_scores_local_json_and_rejects_duplicate_keys(self):
        manifest, receipts = study()
        with tempfile.TemporaryDirectory() as directory:
            plan_path = Path(directory) / "manifest.json"
            receipts_path = Path(directory) / "receipts.json"
            plan_path.write_text(json.dumps(manifest), encoding="utf-8")
            receipts_path.write_text(json.dumps(receipts), encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(0, main([str(plan_path), str(receipts_path)]))
            self.assertIn("manifest", json.loads(output.getvalue())["input_sha256"])
            plan_path.write_text('{"protocol":"one","protocol":"two"}', encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(2, main([str(plan_path), str(receipts_path)]))
            self.assertEqual("HOLD", json.loads(output.getvalue())["disposition"])


if __name__ == "__main__":
    unittest.main()
