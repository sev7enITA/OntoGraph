# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
import json
from itertools import groupby
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from examples.wbs_pilot.verification_replay import HERE, OBSERVED_TIP, verification_plan
from ontograph.__main__ import main
from ontograph.model import Rejected
from ontograph.verification_priority import compare_verification_priority, wbs_verification_priority

CHECK = {"id": "sample", "application": "finance", "criticality": 4,
         "change": "rule_change", "prior_mismatches": 0}


class VerificationPriorityTests(unittest.TestCase):
    def test_bundled_replay_matches_pinned_archive(self):
        plan = verification_plan(HERE / "observed-evidence.zip", OBSERVED_TIP)
        with patch("ontograph.__main__.display") as display, tempfile.TemporaryDirectory() as work:
            self.assertEqual(main(["verification-priority"]), 0)
            report = display.call_args.args[0]
            self.assertEqual(report, wbs_verification_priority())
            self.assertEqual(report, {"evidence": plan["evidence"],
                                      **compare_verification_priority(plan["checks"])})
            path = Path(work) / "pending.json"
            path.write_text(json.dumps([CHECK]), encoding="utf-8")
            self.assertEqual(main(["verification-priority", str(path), "--limit", "1"]), 0)
            self.assertEqual(display.call_args.args[0]["prioritized"]["without_outcome"], 1)
        self.assertEqual(report["eligible_checks"], 15)
        self.assertEqual(report["criticality_only"]["mismatches"], 0)
        self.assertEqual(report["criticality_only"]["first_mismatch_rank"], 6)
        self.assertEqual(report["prioritized"]["mismatches"], 2)
        self.assertEqual(report["prioritized"]["first_mismatch_rank"], 2)
        baseline_tie = [row for _, checkpoint in groupby(
            plan["checks"], key=lambda row: row["id"].rsplit("-", 1)[0]
        ) for row in reversed(list(checkpoint))]
        sensitivity = compare_verification_priority(baseline_tie)
        self.assertEqual(sensitivity["criticality_only"]["mismatches"], 1)
        self.assertEqual(sensitivity["prioritized"]["mismatches"], 2)
        order = compare_verification_priority(plan["checks"], limit=15)["prioritized"]["checks"]
        self.assertEqual(sum(row["outcome"] == "unproven" for row in order), 1)
        prior = 0
        for row in plan["checks"]:
            if row["application"] == "pmo":
                self.assertEqual(row["prior_mismatches"], prior)
                prior += row["outcome"] == "mismatch"

    def test_criticality_and_outcome_independence(self):
        plan = [
            {**CHECK, "criticality": None, "outcome": "unproven"},
            {**CHECK, "id": "high", "criticality": 5, "change": "initial"},
            {**CHECK, "id": "peer", "prior_mismatches": 1},
            {**CHECK, "id": "ordinary", "outcome": "mismatch"},
        ]
        for source in (plan, [{k: v for k, v in check.items() if k != "outcome"} for check in plan]):
            result = compare_verification_priority(source)
            self.assertEqual([x["id"] for x in result["prioritized"]["checks"]],
                             ["high", "peer", "ordinary", "sample"])
        self.assertIsNone(compare_verification_priority([])["prioritized"]["first_mismatch_rank"])

    def test_invalid_inputs(self):
        invalid = [{}, [False], [CHECK, CHECK], [{**CHECK, "criticality": True}],
                   [{k: v for k, v in CHECK.items() if k != "criticality"}],
                   [{**CHECK, "change": "repair"}], [{**CHECK, "prior_mismatches": -1}],
                   [{**CHECK, "outcome": "unknown"}]]
        for plan in invalid:
            with self.subTest(plan=plan), self.assertRaises((Rejected, ValueError)):
                compare_verification_priority(plan)
        with self.assertRaises(Rejected):
            compare_verification_priority([CHECK], limit=0)
