# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
import unittest

from examples.sql_benchmark.bird_first_sql import first_sql_guidance


class FirstSubmissionPolicyTests(unittest.TestCase):
    def test_scoped_plan_and_no_hidden_inputs(self):
        state = {"current_phase": 1, "user_query": "Rank each team by adjusted score, with ties."}
        guidance = first_sql_guidance(state)
        for concept in ("one output row", "missing component", "outer ORDER BY"):
            self.assertIn(concept, guidance)
        self.assertEqual(guidance, first_sql_guidance(dict(
            state, sol_sql=["secret query"], knowledge_ambiguity=[{"deleted_knowledge": 3}],
        )))

    def test_after_first_submit_or_phase_transition(self):
        state = {"current_phase": 1, "user_query": "Return the top 3 teams."}
        self.assertIn("ORDER BY", first_sql_guidance(dict(state, tool_trajectory=[{"tool": "ask_user"}])))
        self.assertEqual("", first_sql_guidance(dict(state, tool_trajectory=[{"tool": "submit_sql"}])))
        self.assertEqual("", first_sql_guidance(dict(state, current_phase=2)))

    def test_simple_count(self):
        self.assertEqual("", first_sql_guidance({"current_phase": 1, "user_query": "How many events occurred?"}))
