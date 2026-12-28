# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import json
import unittest

from tools.rc7_multilingual_pilot.pilot import DATA, METADATA, canonical_sha, compare, load, sha


class ZeroLossGateTests(unittest.TestCase):
    def setUp(self):
        self.protocol, self.fixtures, self.cases, _ = load()
        self.receipts = []
        for item in self.protocol["schedule"]:
            case = self.cases[item["id"]]
            fixture = self.fixtures[case["family"]]
            visible = {key: value for key, value in fixture.items() if key != "seed_data"}
            actor_hash = canonical_sha((case["requests"][item["language"]], visible))
            meta_hash = canonical_sha((fixture["schema"], json.dumps(fixture["column_meanings"], ensure_ascii=False),
                                       json.dumps(fixture["definitions"], ensure_ascii=False)))
            for arm in ("A", "B"):
                scored = case["stratum"] != "ambiguous"
                self.receipts.append({"id": item["id"], "language": item["language"], "arm": arm,
                                      "correct": False, "state": "submitted" if scored else "no_submit",
                                      "trajectory": [*METADATA, "submit_sql"] if scored else METADATA,
                                      "sql": "SELECT 1" if scored else None, "execution_error": None,
                                      "protocol_sha256": sha(DATA / "protocol.json"),
                                      "actor_input_sha256": actor_hash, "initial_metadata_sha256": meta_hash,
                                      "engine": self.protocol["engines"][arm]["version"],
                                      "sqlglot": self.protocol["engines"][arm]["sqlglot"],
                                      "generation": {"response_sha256": "a" * 64}})

    def score(self):
        return compare(self.protocol, self.cases, self.fixtures, self.receipts)

    def test_loss_fails_even_with_two_gains_and_timeout_leaves_pair_unscored(self):
        eligible = [row for row in self.receipts if row["state"] == "submitted"]
        a = next(row for row in eligible if row["arm"] == "A")
        b, c, d = [row for row in eligible if row["arm"] == "B"][:3]
        self.assertEqual("INCONCLUSIVE_NO_BASELINE_PASSES", self.score()["status"])
        a["correct"] = b["correct"] = True
        self.assertEqual("PASS", self.score()["status"])
        b["correct"] = False
        c["correct"] = d["correct"] = True
        out = self.score()
        self.assertEqual("FAIL_PASS_LOST", out["status"])
        self.assertEqual((2, 1), (len(out["gains"]), len(out["losses"])))
        self.receipts.remove(b)
        self.assertEqual("HOLD_INCOMPLETE", self.score()["status"])

    def test_identical_but_unfrozen_inputs_do_not_make_a_valid_pair(self):
        ident, lang = self.receipts[0]["id"], self.receipts[0]["language"]
        for row in self.receipts[:2]:
            row["actor_input_sha256"] = "b" * 64
        out = self.score()
        self.assertEqual([f"{ident}@{lang}"], out["missing_or_incomparable"])
        self.assertEqual(71, out["complete_pairs"])
