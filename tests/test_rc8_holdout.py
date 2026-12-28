# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import json
import unittest

from tools.score_rc8_holdout import RULES, score


class RC8AcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.rules = json.loads(RULES.read_bytes())
        self.packet = {
            "provenance": {"author": "author", "custodian": "custodian", "developers": ["developer"],
                           "independence_and_novelty_reviewed": True, "sealed_before_candidate_access": True,
                           "candidate_frozen_before_unseal": True, "sealed_bundle_sha256": "a" * 64,
                           "rc8_commit": "b" * 40},
            "schema_sha256": {str(family): str(family) * 64 for family in range(6)},
            "cases": [],
        }
        for family in range(6):
            for case in range(4):
                clear = case < 3
                for language in self.rules["languages"]:
                    result = "correct_first_sql" if clear else "justified_abstention"
                    self.packet["cases"].append({"intent": f"{family}-{case}", "family": str(family),
                                                "language": language, "kind": "clear" if clear else "ambiguous",
                                                "outcomes": dict.fromkeys(self.rules["arms"], result)})

    def test_always_abstain_fails_despite_perfect_ambiguity_score(self):
        self.assertEqual("PASS", score(self.packet, self.rules)["status"])
        for row in self.packet["cases"]:
            if row["kind"] == "clear":
                row["outcomes"]["RC8"] = "no_first_sql"
        result = score(self.packet, self.rules)
        self.assertEqual("FAIL", result["status"])
        self.assertTrue(result["checks"]["justified_abstentions"])
        self.assertFalse(result["checks"]["clear_no_sql"])

    def test_gain_cannot_offset_a_lost_baseline_pass(self):
        loss, gain = self.packet["cases"][:2]
        loss["outcomes"]["RC8"] = "wrong_first_sql"
        gain["outcomes"]["0.3.0"] = "wrong_first_sql"
        result = score(self.packet, self.rules)
        self.assertEqual("FAIL", result["status"])
        self.assertEqual(1, len(result["paired_gains_vs_0.3.0"]))
        self.assertEqual(1, len(result["paired_losses_vs_0.3.0"]))

    def test_unjustified_silence_gets_no_ambiguity_credit(self):
        for row in self.packet["cases"]:
            if row["kind"] == "ambiguous":
                row["outcomes"]["RC8"] = "other_no_first_sql"
        result = score(self.packet, self.rules)
        self.assertEqual("FAIL", result["status"])
        self.assertTrue(result["checks"]["clear_correctness"])
        self.assertFalse(result["checks"]["justified_abstentions"])

    def test_exposure_or_incomplete_execution_holds(self):
        self.packet["provenance"]["sealed_before_candidate_access"] = False
        self.assertEqual("HOLD", score(self.packet, self.rules)["status"])
        self.packet["provenance"]["sealed_before_candidate_access"] = True
        self.packet["cases"][0]["outcomes"]["RC7"] = "infra_missing"
        self.assertEqual("HOLD", score(self.packet, self.rules)["status"])
