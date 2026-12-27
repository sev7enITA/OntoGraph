# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import json
import unittest
from unittest.mock import patch

from examples.sql_benchmark.bird_blind_retry import OUT_OF_SCOPE_REPLY
from examples.sql_benchmark.bird_contract_agent import GENERIC_PHASE_ONE_REJECTION, run_recovery_contract
from examples.sql_benchmark.bird_obligation_recovery import ClarificationObservation, simulator_clarification_status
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
    async def episode(self, actions, *, budget, reply=OUT_OF_SCOPE_REPLY, reason="population_predicate_not_selected",
                      request="What is the average sale price in the relevant warehouse area?",
                      observation="region\n------\nNorth\nSouth"):
        submissions, trace, prompts = [], [], []
        model = iter(actions)
        replies = iter(reply) if isinstance(reply, tuple) else None
        state = {"user_query": request,
                 "initial_budget": budget, "budget_remaining": budget, "current_phase": 1}

        async def tool(name, args):
            before = state["budget_remaining"]
            state["budget_remaining"] -= COSTS[name]
            trace.append((name, args, before, state["budget_remaining"]))
            if name in METADATA:
                return METADATA[name]
            if name == "ask_user":
                return next(replies) if replies is not None else reply
            if name == "execute_sql":
                return observation
            submissions.append(args["sql"])
            if len(submissions) == 1:
                return GENERIC_PHASE_ONE_REJECTION
            state["task_done"] = True
            return "Phase 1 correct!"

        async def complete(system, prompt):
            doc = json.loads(prompt.split("\n", 1)[1])
            doc["system"] = system
            prompts.append(doc)
            choice = next(model)
            if choice is None:
                return ""
            name, value = choice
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

    async def test_truncated_ask_cannot_authorize_an_invented_formula_or_filter(self):
        state, prompts, trace, submitted = await self.episode(
            [("SUBMIT", FIRST), ("ASK", "What counts as the warehouse area?"),
             ("SUBMIT", RETRY)],
            budget=13, reply=(ClarificationObservation("Just use South.", "parser_truncated"),
                              "Use only warehouses in North."),
        )
        self.assertNotIn("Just use South", json.dumps(prompts))
        self.assertEqual(["unanswered", "received"], [
            item["status"] for item in state["p1_obligation_recovery"]["clarifications"]])
        self.assertEqual("verified_revision", state["p1_obligation_recovery"]["candidate_checks"][-1]["decision"])
        self.assertEqual([FIRST, RETRY], submitted)

    async def test_partial_limit_and_two_empty_actions_leave_room_for_semantic_ask(self):
        state, prompts, trace, submitted = await self.episode(
            [("SUBMIT", FIRST), ("ASK", "How many results?"), None, None, ("SUBMIT", RETRY)],
            budget=13, reply=("Show at most 100 results.", "Use only warehouses in North."),
        )
        self.assertEqual([*METADATA, "submit_sql", "ask_user", "ask_user", "submit_sql"], [x[0] for x in trace])
        self.assertIn("Recover one complete action", prompts[3]["system"])
        self.assertTrue(state["p1_obligation_recovery"]["clarification_after_truncation"])
        self.assertEqual([FIRST, RETRY], submitted)

    async def test_text_filter_probe_precedes_second_ask_and_normalizes_only_witnessed_filter(self):
        first = "SELECT AVG(price) FROM stocks AS s WHERE s.region = 'North'"
        changed = "SELECT AVG(s.price) FROM stocks AS s WHERE s.region = 'North' AND s.item = 'bolt'"
        state, _, trace, submitted = await self.episode(
            [("SUBMIT", first), ("ASK", "Which items are eligible?"), ("SUBMIT", changed)],
            budget=12, request="What is the average sale price of eligible items in North?",
            reply="Only items named bolt are eligible.",
            observation="literal_comparison\n-------------------\ncase_or_space_variant",
        )
        self.assertEqual([*METADATA, "submit_sql", "ask_user", "execute_sql", "submit_sql"], [x[0] for x in trace])
        self.assertIn('FROM "stocks"', trace[-2][1]["sql"])
        self.assertIn("LOWER(TRIM(s.region))", submitted[-1])
        self.assertIn("s.item = 'bolt'", submitted[-1])
        self.assertTrue(state["p1_obligation_recovery"]["literal_probe"]["applied"])

    def test_simulator_requires_valid_parser_action_and_complete_response(self):
        self.assertEqual("parser_truncated", simulator_clarification_status(
            [("length", "<think>\nWhich formula?"), ("stop", "<s>Use both inputs.</s>")]))
        self.assertEqual("parser_invalid", simulator_clarification_status(
            [("stop", "<s>unknown()</s>"), ("stop", "<s>Use both inputs.</s>")]))
        self.assertEqual("reply_truncated", simulator_clarification_status(
            [("stop", '<think>x</think><s>labeled("term")</s>'), ("length", "<s>Use both")]))
        self.assertEqual("complete", simulator_clarification_status(
            [("stop", '<think>x</think><s>labeled("term")</s>'), ("stop", "<s>Use both.</s>")]))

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
