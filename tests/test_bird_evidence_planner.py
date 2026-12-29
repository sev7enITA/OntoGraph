# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

from contextlib import closing
import json
import sqlite3
import unittest

from examples.sql_benchmark.bird_contract_agent import run_recovery_contract
from examples.sql_benchmark.bird_interact import physical_columns
from ontograph.model import digest


SCHEMA = """CREATE TABLE cargo (
  origin_area text, target_area text, mass integer, note text, checked_date date
);"""
MEANINGS = {f"freight|cargo|{ref}": meaning for ref, meaning in {
    "origin_area": "Area of dispatch", "target_area": "Area of receipt", "mass": "Recorded load mass",
    "note": "Recorded label", "checked_date": "Date of the freight check",
}.items()}
GRANTS = tuple(physical_columns(SCHEMA).values())
GLOSSARY = {"release": "b" * 64, "terms": [
    {"id": field, "term": field.replace("_", " "), "aliases": ["dock zone"],
     "definition": MEANINGS[f"freight|cargo|{field}"], "columns": [f"cargo.{field}"]}
    for field in ("origin_area", "target_area")
]}
COSTS = {"get_schema": 1, "get_all_column_meanings": 1, "get_all_knowledge_definitions": 1,
         "submit_sql": 3, "execute_sql": 1, "ask_user": 2}


class FirstEvidencePlannerTests(unittest.IsolatedAsyncioTestCase):
    async def dispatch(self, question, *, answer="2", grants=GRANTS, wallet=8, rejection=False):
        actions = []
        record = {"glossary": GLOSSARY, "column_meanings_sha256": digest(MEANINGS), "physical_columns": grants}
        state = {"user_query": question, "current_phase": 1, "initial_budget": wallet,
                 "budget_remaining": wallet}
        metadata = {"get_schema": SCHEMA, "get_all_column_meanings": json.dumps(MEANINGS),
                    "get_all_knowledge_definitions": "[]"}

        async def tool(action, args):
            actions.append((action, args))
            state["budget_remaining"] -= COSTS[action]
            if action == "ask_user":
                return answer
            if action == "submit_sql":
                if rejection:
                    return "SQL failed Phase 1. Your SQL is not correct."
                state["task_done"] = True
                return "Accepted"
            return metadata[action]

        async def complete(*_):
            self.fail("A bounded verified plan must not depend on a model response")

        await run_recovery_contract(state, record, tool, complete, tool_costs=COSTS, p1_zero_shot=True,
                                    p1_plan_first=True, p1_deterministic_plan=True, p1_plan_fallback=True,
                                    p1_intent_profile="contrastive", p1_response_contract="candidate",
                                    p1_pre_sql_ambiguity="verified")
        self.assertEqual(question, state["user_query"])
        return state, actions[3:]

    async def test_numbered_choice_switches_group_and_keeps_only_the_requested_filter(self):
        question = 'Return total mass by dock zone where note equals "open".'
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(SCHEMA)
            db.executemany("INSERT INTO cargo VALUES (?,?,?,?,?)", (
                ("north", None, 5, "open", None),
                ("north", "west", 5, "open", None),
                ("north", "west", None, "open", None),
                ("south", "west", 80, "closed", None),
            ))
            for answer, selected, expected in (
                ("1", "cargo.origin_area", [("north", 10)]),
                ("2", "cargo.target_area", [(None, 5), ("west", 5)]),
            ):
                with self.subTest(answer=answer):
                    state, actions = await self.dispatch(question, answer=answer)
                    self.assertEqual(["ask_user", "submit_sql"], [name for name, _ in actions])
                    self.assertEqual(0, state["budget_remaining"])
                    self.assertEqual(0, state["model_turns"])
                    self.assertEqual(selected, state["p1_pre_sql_ambiguity"]["clarification"]["selection"])
                    statement = actions[-1][1]["sql"]
                    self.assertNotIn("IS NOT NULL", statement)
                    self.assertCountEqual(expected, db.execute(statement).fetchall())

    async def test_only_one_authorized_alias_skips_the_question(self):
        grants = tuple(ref for ref in GRANTS if not ref.endswith(".origin_area"))
        state, actions = await self.dispatch("Return total mass by dock zone.", grants=grants)
        self.assertEqual(["submit_sql"], [name for name, _ in actions])
        self.assertIn('"target_area"', actions[0][1]["sql"])
        self.assertNotIn("WHERE", actions[0][1]["sql"])
        self.assertEqual(2, state["budget_remaining"])

    async def test_uncompiled_alternatives_and_submit_reserve_cancel_the_question(self):
        state, actions = await self.dispatch(
            "Return total mass by dock zone where pickup date is after 2027-03-05.")
        self.assertEqual([], actions)
        self.assertEqual({}, state["p1_pre_sql_ambiguity"]["compiled_alternatives"])
        self.assertEqual("unproved_interpretation", state["p1_intent"]["reason"])
        state, actions = await self.dispatch("Return total mass by dock zone.", wallet=6)
        self.assertEqual([], actions)
        self.assertEqual(3, state["budget_remaining"])

    async def test_unrecognized_reply_never_submits_a_speculative_alternative(self):
        state, actions = await self.dispatch("Return total mass by dock zone.", answer="probably either one")
        self.assertEqual(["ask_user"], [name for name, _ in actions])
        self.assertEqual("unresolved", state["p1_pre_sql_ambiguity"]["clarification"]["status"])
        self.assertEqual(3, state["budget_remaining"])

    async def test_numbered_date_choice_changes_only_the_cutoff(self):
        question = "Return total mass where checked date is after 03/04/2027."
        for answer, cutoff in (("1", "2027-03-04"), ("2", "2027-04-03")):
            with self.subTest(answer=answer):
                state, actions = await self.dispatch(question, answer=answer)
                self.assertEqual(["ask_user", "submit_sql"], [name for name, _ in actions])
                self.assertEqual(cutoff, state["p1_pre_sql_ambiguity"]["clarification"]["selection"])
                self.assertTrue(actions[-1][1]["sql"].endswith(f"""WHERE "cargo"."checked_date" > '{cutoff}'"""))

    async def test_rejection_does_not_remove_a_confirmed_fact_or_add_a_population_filter(self):
        state, actions = await self.dispatch("Return total mass by dock zone.", wallet=15, rejection=True)
        self.assertEqual(["ask_user", "submit_sql"], [name for name, _ in actions])
        self.assertIn('"target_area"', actions[-1][1]["sql"])
        self.assertNotIn("WHERE", actions[-1][1]["sql"])
        self.assertGreater(state["budget_remaining"], 3)
