# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
import json
import unittest

from examples.sql_benchmark.bird_missing_formula import grounded_lookup_miss


class GroundedMissTests(unittest.TestCase):
    def test_only_visible_evidence_supports_a_question(self):
        state = {"current_phase": 1, "user_query": "Compare the sites.", "knowledge_ambiguity": [{"term": "EER"}]}
        self.assertFalse(grounded_lookup_miss("Energy Efficiency Ratio (EER)", state))
        state["tool_trajectory"] = [{"tool": "get_knowledge_definition", "result": json.dumps({"definition": "Divide capacity by EER."})}]
        self.assertTrue(grounded_lookup_miss("Energy Efficiency Ratio (EER)", state))
        self.assertFalse(grounded_lookup_miss("ER", state))

    def test_prevents_repeated_and_late_clarifications(self):
        state = {"current_phase": 1, "user_query": "Find the drift index.", "tool_trajectory": []}
        self.assertTrue(grounded_lookup_miss("Drift Index", state))
        state["tool_trajectory"].append({"tool": "ask_user", "args": {"question": "How do you calculate drift index?"}})
        self.assertFalse(grounded_lookup_miss("Drift Index", state))
        self.assertFalse(grounded_lookup_miss("Drift Index", dict(state, tool_trajectory=[{"tool": "submit_sql"}])))
        self.assertFalse(grounded_lookup_miss("Drift Index", dict(state, current_phase=2, tool_trajectory=[])))
        self.assertFalse(grounded_lookup_miss("Drift Index", dict(state, ontograph_formula_asked=True, tool_trajectory=[])))
