# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import unittest

from examples.sql_benchmark.bird_zero_shot_score import INITIAL_METADATA, compare, episode_score


class ZeroShotScoreTests(unittest.TestCase):
    def episode(self, *actions):
        metadata = [{"tool": name, "result": "metadata"} for name in sorted(INITIAL_METADATA)]
        return episode_score({"tool_trajectory": metadata + [
            {"tool": tool, "result": result} for tool, result in actions
        ]})

    def test_only_first_unassisted_submission_is_eligible(self):
        self.assertTrue(self.episode(("submit_sql", "Phase 1 correct!"))["zero_shot_correct"])
        for action in ("ask_user", "execute_sql"):
            assisted = self.episode((action, "help"), ("submit_sql", "Phase 1 correct!"))
            self.assertTrue(assisted["first_sql_correct"])
            self.assertFalse(assisted["zero_shot_correct"])
        retried = self.episode(("submit_sql", "SQL failed Phase 1."), ("submit_sql", "Phase 1 correct!"))
        self.assertFalse(retried["first_sql_correct"])
        self.assertFalse(self.episode()["submitted"])

    def test_gate_requires_full_matched_cohort_at_target_and_no_losses(self):
        ids = [str(index) for index in range(410)]
        candidate = {ident: {"first_sql_correct": i < 350, "zero_shot": True, "zero_shot_correct": i < 350}
                     for i, ident in enumerate(ids)}
        baseline = {ident: {"zero_shot_correct": i == 0} for i, ident in enumerate(ids)}
        self.assertTrue(compare(ids, candidate, baseline)["promotion_gate"])
        self.assertFalse(compare(ids, candidate)["promotion_gate"])
        self.assertFalse(compare(ids[:8], {ident: candidate[ident] for ident in ids[:8]}, baseline)["promotion_gate"])
        baseline["400"]["zero_shot_correct"] = True
        score = compare(ids, candidate, baseline)
        self.assertEqual(score["losses"], ["400"])
        self.assertFalse(score["promotion_gate"])
