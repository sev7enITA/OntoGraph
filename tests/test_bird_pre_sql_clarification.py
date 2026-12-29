# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

from pathlib import Path
import unittest

from ontograph import __version__
from tools.pre_sql_regression.run import episode, simulator_answer
from tools.pre_sql_regression.tests_fixture_loader import load_fixture


class PreventiveClarificationTests(unittest.IsolatedAsyncioTestCase):
    async def test_declared_date_and_role_are_enforced_after_a_numbered_reply(self):
        fixture = load_fixture(Path(__file__).resolve().parents[1])
        for case in fixture["cases"]:
            if case["id"] not in ("03", "04"):
                continue
            with self.subTest(case=case["id"]):
                plan = fixture["scripted"][case["id"]]["plan"]
                inputs = {key: fixture[key] for key in ("schema", "meanings", "glossary", "costs")}
                inputs.update(case=case, arm="rc10_clarify", expected_version=__version__, scripted=plan)
                correct = await episode(inputs)
                self.assertEqual("submit_sql", correct["trajectory"][-1]["action"])
                self.assertEqual(0, correct["trajectory"][-1]["remaining"])
                inputs["scripted"] = {"strict": plan["strict"], "assisted": plan["strict"]}
                conflicting = await episode(inputs)
                self.assertEqual("resolved", conflicting["audit"]["clarification"]["status"])
                final = conflicting["trajectory"][-1]
                if case["id"] == "03":
                    self.assertEqual(correct["trajectory"][-1]["sql"], final["sql"])
                else:
                    self.assertEqual("ask_user", final["action"])
                    self.assertEqual(3, final["remaining"])

    def test_simulator_binds_the_same_fact_to_numbered_and_legacy_questions(self):
        self.assertEqual("1", simulator_answer("01", "Which region? 1) residence region; 2) shipping region"))
        self.assertIn("residence_region", simulator_answer("01", "Use shipping_region or residence_region?"))
        self.assertTrue(simulator_answer("01", "What is the volume unit?").startswith("Sorry"))
        self.assertTrue(simulator_answer("02", "Which region?").startswith("Sorry"))
