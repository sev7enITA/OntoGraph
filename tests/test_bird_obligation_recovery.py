# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import json
import unittest
from unittest.mock import patch

from examples.sql_benchmark.bird_blind_retry import OUT_OF_SCOPE_REPLY
from examples.sql_benchmark.bird_contract_agent import GENERIC_PHASE_ONE_REJECTION, run_recovery_contract
from examples.sql_benchmark.bird_plan_resolver import Decision
from ontograph.model import digest


SCHEMA = """CREATE TABLE stocks (
    item text,
    region text,
    price numeric
);
CREATE TABLE options (
    description text
);
"""
PAID = {
    "demo|stocks|region": "Warehouse region.",
    "demo|stocks|price": "Unit sale price.",
    "demo|options|description": "Unrelated free-text note.",
}
RECORD = {"glossary": {"release": "demo", "terms": []}, "column_meanings_sha256": digest(PAID),
          "physical_columns": ("stocks.item", "stocks.region", "stocks.price", "options.description")}
METADATA = {"get_schema": SCHEMA, "get_all_column_meanings": json.dumps(PAID),
            "get_all_knowledge_definitions": "[]"}
COSTS = dict.fromkeys(METADATA, 1) | {"submit_sql": 3, "execute_sql": 1, "ask_user": 2}
FIRST = "SELECT AVG(price) FROM stocks"
RETRY = "SELECT AVG(price) FROM stocks WHERE region = 'North'"


class P1ObligationRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def episode(self, actions, *, budget, reply=OUT_OF_SCOPE_REPLY, reason="population_predicate_not_selected"):
        submissions, trace, prompts = [], [], []
        model = iter(actions)
        state = {"user_query": "What is the average sale price in the relevant warehouse area?",
                 "initial_budget": budget, "budget_remaining": budget, "current_phase": 1}

        async def tool(name, args):
            before = state["budget_remaining"]
            state["budget_remaining"] -= COSTS[name]
            trace.append((name, args, before, state["budget_remaining"]))
            if name in METADATA:
                return METADATA[name]
            if name == "ask_user":
                return reply
            if name == "execute_sql":
                return "region\n------\nNorth\nSouth"
            submissions.append(args["sql"])
            if len(submissions) == 1:
                return GENERIC_PHASE_ONE_REJECTION
            state["task_done"] = True
            return "Phase 1 correct!"

        async def complete(_system, prompt):
            doc = json.loads(prompt.split("\n", 1)[1])
            prompts.append(doc)
            name, value = next(model)
            self.assertIn(name, doc["allowed_actions"])
            return json.dumps({"action": name, "value": value})

        plan = Decision(None, (), ({"slot": "population", "phrase": "warehouse area",
                                    "reason": reason, "candidates": ["stocks.region"]},))
        with patch("examples.sql_benchmark.bird_plan_resolver.resolve_plan", return_value=plan):
            await run_recovery_contract(
                state, RECORD, tool, complete, tool_costs=COSTS, p1_plan_first=True, p1_deterministic_plan=True,
                p1_plan_fallback=True, p1_obligation_recovery=True,
            )
        self.assertIsNone(next(model, None))
        self.assertEqual(["SUBMIT"], prompts[0]["allowed_actions"])
        self.assertNotIn("p1_recovery", prompts[0])
        return state, prompts, trace, submissions

    async def test_preserves_last_affordable_submit_when_exploration_cannot_fit(self):
        state, prompts, trace, submitted = await self.episode([("SUBMIT", FIRST), ("SUBMIT", RETRY)], budget=9)
        self.assertEqual([*METADATA, "submit_sql", "submit_sql"], [r[0] for r in trace])
        self.assertEqual(["SUBMIT"], prompts[1]["allowed_actions"])
        self.assertNotIn("p1_obligation_recovery", state)
        self.assertEqual([FIRST, RETRY], submitted)
        self.assertEqual(0, state["budget_remaining"])

    async def test_preserves_held_sql_when_prioritized_clarification_brings_no_evidence(self):
        state, prompts, trace, submitted = await self.episode(
            [("SUBMIT", FIRST), ("SUBMIT", RETRY), ("ASK", "Which warehouse region should be included?")], budget=11)
        self.assertEqual(["ASK", "SUBMIT"], prompts[1]["allowed_actions"])
        self.assertEqual(["ASK"], prompts[2]["allowed_actions"])
        self.assertEqual(3, prompts[1]["p1_recovery"]["reserved_submit_coins"])
        self.assertEqual([*METADATA, "submit_sql", "ask_user", "submit_sql"], [r[0] for r in trace])
        self.assertEqual([FIRST, RETRY], submitted)
        self.assertEqual("ask_unanswered", state["blind_retry_guard"][-1]["outcome"])
        self.assertEqual(0, state["budget_remaining"])

    async def test_prefers_related_data_probe_and_keeps_coins_for_submission(self):
        state, prompts, trace, submitted = await self.episode(
            [("SUBMIT", FIRST), ("PROBE", "SELECT description FROM options"),
             ("PROBE", "SELECT DISTINCT region FROM stocks"), ("SUBMIT", RETRY)],
            budget=10, reason="field_not_bound",
        )
        self.assertEqual(["PROBE", "SUBMIT"], prompts[1]["allowed_actions"])
        self.assertEqual(["PROBE", "SUBMIT"], prompts[2]["allowed_actions"])
        self.assertEqual([*METADATA, "submit_sql", "execute_sql", "submit_sql"], [r[0] for r in trace])
        self.assertEqual("SELECT DISTINCT region FROM stocks", trace[-2][1]["sql"])
        self.assertEqual(3, trace[-2][3])
        self.assertEqual([FIRST, RETRY], submitted)
        self.assertEqual(0, state["budget_remaining"])
