# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import json
import unittest
from unittest.mock import patch

from examples.sql_benchmark.bird_blind_retry import OUT_OF_SCOPE_REPLY
from examples.sql_benchmark.bird_contract_agent import GENERIC_PHASE_ONE_REJECTION, run_recovery_contract
from examples.sql_benchmark.bird_obligation_recovery import (
    ClarificationObservation, RecoveryEvidence, simulator_clarification_status,
)
from examples.sql_benchmark.bird_plan_resolver import Decision
from examples.sql_benchmark.bird_plan_sql import PlanError, build_plan_catalog
from examples.sql_benchmark.bird_recovery_plan import compile_recovery_plan
from ontograph.model import digest


SCHEMA = """CREATE TABLE stocks (
    item text,
    region text,
    price numeric
);
CREATE TABLE options (
    description text
);
CREATE TABLE shipment (
    shipment_id integer PRIMARY KEY,
    price numeric,
    warehouse_id integer REFERENCES warehouse(id)
);
CREATE TABLE warehouse (
    id integer PRIMARY KEY,
    region text
);
"""
PAID = {
    "demo|stocks|region": "Warehouse region.",
    "demo|stocks|price": "Unit sale price.",
    "demo|options|description": "Unrelated free-text note.",
}
RECORD = {"glossary": {"release": "demo", "terms": []}, "column_meanings_sha256": digest(PAID),
          "physical_columns": ("stocks.item", "stocks.region", "stocks.price", "options.description",
                               "shipment.shipment_id", "shipment.price", "shipment.warehouse_id",
                               "warehouse.id", "warehouse.region")}
METADATA = {"get_schema": SCHEMA, "get_all_column_meanings": json.dumps(PAID),
            "get_all_knowledge_definitions": "[]"}
COSTS = dict.fromkeys(METADATA, 1) | {"submit_sql": 3, "execute_sql": 1, "ask_user": 2}
FIRST = "SELECT AVG(price) FROM stocks"
RETRY = "SELECT AVG(price) FROM stocks WHERE region = 'North'"
RETRY_PLAN = {
    "project": [{"name": "avg_price", "expr": ["avg", "stocks.price"]}],
    "where": [["eq", "stocks.region", "North"]],
}


class P1ObligationRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def episode(self, actions, *, budget, reply=OUT_OF_SCOPE_REPLY, reason="population_predicate_not_selected",
                      request="What is the average sale price in the relevant warehouse area?",
                      observation="region\n------\nNorth\nSouth", compact=True, join_repair=True,
                      metadata=METADATA, record=RECORD, ledger=True):
        submissions, trace, prompts = [], [], []
        model = iter(actions)
        replies = iter(reply) if isinstance(reply, tuple) else None
        state = {"user_query": request,
                 "initial_budget": budget, "budget_remaining": budget, "current_phase": 1}

        async def tool(name, args):
            before = state["budget_remaining"]
            state["budget_remaining"] -= COSTS[name]
            trace.append((name, args, before, state["budget_remaining"]))
            if name in metadata:
                return metadata[name]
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
                state, record, tool, complete, tool_costs=COSTS, p1_plan_first=True, p1_deterministic_plan=True,
                p1_plan_fallback=True, p1_obligation_recovery=True, p1_compact_recovery_plan=compact,
                p1_join_repair=join_repair,
                p1_obligation_ledger=ledger,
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
             ("SUBMIT", json.dumps(RETRY_PLAN))],
            budget=13, reply=(ClarificationObservation("Just use South.", "parser_truncated"),
                              "Use only warehouses in North."),
        )
        self.assertNotIn("Just use South", json.dumps(prompts))
        self.assertEqual(["unanswered", "received"], [
            item["status"] for item in state["p1_obligation_recovery"]["clarifications"]])
        self.assertEqual("compiled_evidence_bound_plan",
                         state["p1_obligation_recovery"]["candidate_checks"][-1]["decision"])
        self.assertIn('"stocks"."region" = \'North\'', submitted[-1])

    async def test_partial_limit_and_two_empty_actions_leave_room_for_semantic_ask(self):
        state, prompts, trace, submitted = await self.episode(
            [("SUBMIT", FIRST), ("ASK", "How many results?"), None, None, ("SUBMIT", RETRY_PLAN)],
            budget=13, reply=("Show at most 100 results.", "Use only warehouses in North."),
        )
        self.assertEqual([*METADATA, "submit_sql", "ask_user", "ask_user", "submit_sql"], [x[0] for x in trace])
        self.assertIn("compact JSON plan", prompts[3]["system"])
        self.assertTrue(state["p1_obligation_recovery"]["clarification_after_truncation"])
        self.assertIn('"stocks"."region" = \'North\'', submitted[-1])

    async def test_text_filter_probe_precedes_second_ask_and_normalizes_only_witnessed_filter(self):
        first = "SELECT AVG(price) FROM stocks AS s WHERE s.region = 'North'"
        changed = RETRY_PLAN | {"where": [*RETRY_PLAN["where"], ["eq", "stocks.item", "bolt"]]}
        state, _, trace, submitted = await self.episode(
            [("SUBMIT", first), ("ASK", "Which items are eligible?"), ("SUBMIT", changed)],
            budget=12, request="What is the average sale price of eligible items in North?",
            reply="Only items named bolt are eligible.",
            observation="literal_comparison\n-------------------\ncase_or_space_variant",
        )
        self.assertEqual([*METADATA, "submit_sql", "ask_user", "execute_sql", "submit_sql"], [x[0] for x in trace])
        self.assertIn('FROM "stocks"', trace[-2][1]["sql"])
        self.assertIn('LOWER(TRIM("stocks"."region"))', submitted[-1])
        self.assertIn('"stocks"."item" = \'bolt\'', submitted[-1])
        self.assertTrue(state["p1_obligation_recovery"]["literal_probe"]["applied"])

    async def test_unanswered_ask_cannot_take_reserved_value_probe_slot(self):
        state, prompts, trace, _ = await self.episode(
            [("SUBMIT", RETRY), ("ASK", "Which items are eligible?"), ("SUBMIT", RETRY_PLAN)],
            budget=12, request="What is the average sale price of eligible items in North?",
            reply=ClarificationObservation("Use only South.", "parser_truncated"),
            observation="literal_comparison\n-------------------\ncase_or_space_variant",
        )
        self.assertEqual([*METADATA, "submit_sql", "ask_user", "execute_sql", "submit_sql"], [x[0] for x in trace])
        self.assertEqual(["SUBMIT"], prompts[-1]["allowed_actions"])
        self.assertNotIn("Use only South", json.dumps(prompts))
        self.assertTrue(state["p1_obligation_recovery"]["literal_probe"]["applied"])
        self.assertIn("literal_comparison", prompts[-1]["p1_recovery"]["verified_observations"])
        self.assertIn("p1", prompts[-1]["p1_recovery"]["remaining_obligations"])

    async def test_second_ask_uses_residual_and_compact_prompt_drops_closed_gap(self):
        meanings = PAID | {"demo|stocks|region": "Warehouse region. Possible values: North, South."}
        metadata = METADATA | {"get_all_column_meanings": json.dumps(meanings)}
        record = RECORD | {"column_meanings_sha256": digest(meanings)}
        state, prompts, trace, _ = await self.episode(
            [("SUBMIT", FIRST), ("ASK", "What counts as the warehouse area?"), ("SUBMIT", RETRY_PLAN)],
            budget=13, reply=("For stocks.region, consider North or South.", "stocks.region = 'North'."),
            metadata=metadata, record=record,
        )
        self.assertEqual([*METADATA, "submit_sql", "ask_user", "ask_user", "submit_sql"], [x[0] for x in trace])
        self.assertIn("North or South", trace[-2][1]["question"])
        recovery = prompts[-1]["p1_recovery"]
        self.assertNotIn("open_from_first_plan", recovery)
        self.assertEqual({}, recovery["remaining_obligations"])
        self.assertEqual(("North",), state["p1_obligation_recovery"]["obligations"]["p1"]["binding"]["values"])

    async def test_unresolved_category_cannot_submit_after_clarification_slots_close(self):
        meanings = PAID | {"demo|stocks|region": "Warehouse region. Possible values: North, South."}
        metadata = METADATA | {"get_all_column_meanings": json.dumps(meanings)}
        record = RECORD | {"column_meanings_sha256": digest(meanings)}
        state, _, _, submitted = await self.episode(
            [("SUBMIT", FIRST), ("ASK", "What counts as the warehouse area?"),
             ("SUBMIT", RETRY_PLAN), ("SUBMIT", RETRY_PLAN)],
            budget=12, reply="For stocks.region, consider North or South.", metadata=metadata, record=record,
        )
        self.assertEqual([FIRST], submitted)
        self.assertEqual("partial", state["p1_obligation_recovery"]["obligations"]["p1"]["status"])
        self.assertIn("Which exact stored values", state["p1_obligation_recovery"]["plan_feedback"])

    async def test_ledger_control_keeps_compact_plan_without_residual_enforcement(self):
        meanings = PAID | {"demo|stocks|region": "Warehouse region. Possible values: North, South."}
        metadata = METADATA | {"get_all_column_meanings": json.dumps(meanings)}
        record = RECORD | {"column_meanings_sha256": digest(meanings)}
        state, prompts, trace, _ = await self.episode(
            [("SUBMIT", FIRST), ("ASK", "What counts as the warehouse area?"), ("SUBMIT", RETRY_PLAN)],
            budget=13, reply="For stocks.region, consider North or South.",
            metadata=metadata, record=record, ledger=False,
        )
        self.assertEqual([*METADATA, "submit_sql", "ask_user", "submit_sql"], [x[0] for x in trace])
        self.assertIn("plan_evidence", prompts[-1])
        self.assertIn("open_from_first_plan", prompts[-1]["p1_recovery"])
        self.assertNotIn("evidence_transitions", state["p1_obligation_recovery"])

    def test_conflicting_explicit_choices_remain_open_and_cannot_authorize_sql(self):
        meanings = PAID | {"demo|stocks|region": "Warehouse region. Possible values: North, South."}
        catalog = build_plan_catalog(SCHEMA, meanings)
        evidence = RecoveryEvidence([{"slot": "population", "phrase": "warehouse area",
                                      "candidates": ["stocks.region"]}], catalog)
        for value in ("North", "South"):
            self.assertTrue(evidence.clarified("Which warehouse region?", f"stocks.region = '{value}'."))
        self.assertEqual("partial", evidence.obligations["p1"]["status"])
        self.assertEqual([], evidence.authority_replies())
        self.assertIn("North or South", evidence.follow_up(targeted_only=True))

    def test_explicit_category_list_requires_all_literal_values_in_catalogue(self):
        meanings = PAID | {"demo|stocks|region": "Warehouse region. Possible values: North, South."}
        catalog = build_plan_catalog(SCHEMA, meanings)
        gap = {"slot": "population", "phrase": "warehouse area", "candidates": ["stocks.region"]}
        for requested, verdict in (("'North', 'South'", "resolved"), ("'North', 'East'", "partial")):
            with self.subTest(requested=requested):
                evidence = RecoveryEvidence([gap], catalog)
                self.assertTrue(evidence.clarified("Which warehouse areas?", f"stocks.region IN ({requested})."))
                self.assertEqual(verdict, evidence.obligations["p1"]["status"])

    async def test_compact_plan_must_preserve_the_witnessed_filter(self):
        state, _, trace, submitted = await self.episode(
            [("SUBMIT", RETRY), ("ASK", "Which items are eligible?"),
             ("SUBMIT", {"project": RETRY_PLAN["project"]}), ("SUBMIT", RETRY_PLAN)],
            budget=12, request="What is the average sale price of eligible items in North?",
            reply="All items are eligible.",
            observation="literal_comparison\n-------------------\ncase_or_space_variant",
        )
        self.assertEqual([*METADATA, "submit_sql", "ask_user", "execute_sql", "submit_sql"], [x[0] for x in trace])
        rejected, compiled = state["p1_obligation_recovery"]["compiled_plans"]
        self.assertEqual("Keep the witnessed equality on stocks.region", rejected["reason"])
        self.assertEqual("compiled", compiled["decision"])
        self.assertIn('LOWER(TRIM("stocks"."region"))', submitted[-1])

    async def test_reserves_probe_when_only_probe_and_submit_fit(self):
        state, prompts, trace, _ = await self.episode(
            [("SUBMIT", RETRY), ("SUBMIT", RETRY_PLAN)],
            budget=10, request="What is the average sale price of eligible items in North?",
            observation="literal_comparison\n-------------------\ncase_or_space_variant",
        )
        self.assertEqual([*METADATA, "submit_sql", "execute_sql", "submit_sql"], [x[0] for x in trace])
        self.assertEqual(["SUBMIT"], prompts[-1]["allowed_actions"])
        self.assertTrue(state["p1_obligation_recovery"]["literal_probe"]["applied"])

    async def test_compact_recovery_rejects_answer_sql_and_accepts_a_plan(self):
        state, _, _, submitted = await self.episode(
            [("SUBMIT", FIRST), ("ASK", "What region should be used?"),
             ("SUBMIT", RETRY), ("SUBMIT", RETRY_PLAN)],
            budget=12, reply="Use only North.",
        )
        rejected, compiled = state["p1_obligation_recovery"]["compiled_plans"]
        self.assertEqual("rejected", rejected["decision"])
        self.assertEqual("compiled", compiled["decision"])
        self.assertEqual(2, len(submitted))
        self.assertNotEqual(RETRY, submitted[-1])

    async def test_control_preserves_guided_recovery_and_probe_slot(self):
        state, prompts, trace, submitted = await self.episode(
            [("SUBMIT", RETRY), ("ASK", "Which items are eligible?"),
             ("SUBMIT", "SELECT AVG(price) AS mean_price FROM stocks WHERE region = 'North' AND item = 'bolt'")],
            budget=12, request="What is the average sale price of eligible items in North?",
            reply="Only items named bolt are eligible.",
            observation="literal_comparison\n-------------------\ncase_or_space_variant", compact=False,
        )
        self.assertEqual([*METADATA, "submit_sql", "ask_user", "execute_sql", "submit_sql"], [x[0] for x in trace])
        self.assertEqual(["SUBMIT"], prompts[-1]["allowed_actions"])
        self.assertNotIn("plan_evidence", prompts[-1])
        self.assertNotIn("compiled_plans", state["p1_obligation_recovery"])
        self.assertTrue(state["p1_obligation_recovery"]["literal_probe"]["applied"])
        self.assertIn("LOWER(TRIM(region))", submitted[-1])

    async def test_truncation_leaves_one_join_repair_turn(self):
        broken = {"from": "shipment", "joins": ["warehouse", "warehouse"],
                  "project": [{"name": "price", "expr": ["avg", "shipment.price"]}],
                  "where": [["eq", "warehouse.region", "North"]]}
        state, prompts, trace, submitted = await self.episode(
            [("SUBMIT", "SELECT AVG(price) FROM shipment"), ("ASK", "Which warehouse region?"),
             None, ("SUBMIT", broken), ("SUBMIT", {"joins": ["warehouse"]})],
            budget=12, reply="Use only North.",
        )
        audit = state["p1_obligation_recovery"]
        self.assertEqual(1, audit["compact_retries"])
        self.assertEqual("compiled", audit["join_repair"]["status"])
        self.assertEqual(broken, audit["compiled_plans"][0]["plan"])
        self.assertEqual(["joins", 1], prompts[-1]["path"])
        self.assertEqual([*METADATA, "submit_sql", "ask_user", "submit_sql"], [x[0] for x in trace])
        self.assertIn('JOIN "warehouse" ON "shipment"."warehouse_id" = "warehouse"."id"', submitted[-1])
        self.assertIn('"warehouse"."region" = \'North\'', submitted[-1])

    async def test_repair_cannot_change_population_or_consume_another_turn(self):
        broken = {"from": "shipment", "joins": [["warehouse"]],
                  "project": [{"name": "price", "expr": ["avg", "shipment.price"]}],
                  "where": [["eq", "warehouse.region", "North"]]}
        state, _, _, submitted = await self.episode(
            [("SUBMIT", "SELECT AVG(price) FROM shipment"), ("ASK", "Which warehouse region?"),
             None, ("SUBMIT", broken), ("SUBMIT", {"joins": ["warehouse"], "where": []})],
            budget=12, reply="Use only North.",
        )
        self.assertEqual(1, len(submitted))
        self.assertEqual("rejected", state["p1_obligation_recovery"]["join_repair"]["status"])

    async def test_join_repair_control_keeps_compact_plan_and_rejection_audit(self):
        broken = {"from": "shipment", "joins": [["warehouse"]],
                  "project": [{"name": "price", "expr": ["avg", "shipment.price"]}],
                  "where": [["eq", "warehouse.region", "North"]]}
        state, prompts, _, submitted = await self.episode(
            [("SUBMIT", "SELECT AVG(price) FROM shipment"), ("ASK", "Which warehouse region?"),
             None, ("SUBMIT", broken)], budget=12, reply="Use only North.", join_repair=False,
        )
        self.assertIn("plan_evidence", prompts[-1])
        self.assertEqual(1, len(submitted))
        audit = state["p1_obligation_recovery"]
        self.assertNotIn("join_repair", audit)
        self.assertEqual(broken, audit["compiled_plans"][0]["plan"])

    def test_grouped_compilation_requires_both_scale_and_common_key_evidence(self):
        catalog = build_plan_catalog(
            "CREATE TABLE demand (site text, severity text);\n"
            "CREATE TABLE capacity (location text, seats integer);",
            {},
        )
        plan = {"branches": [
            {"name": "d", "key": "demand.site", "project": [
                {"name": "score", "expr": ["avg", ["scale", "demand.severity", [["High", 3], ["Low", 1]]]]}]},
            {"name": "c", "key": "capacity.location", "project": [
                {"name": "seats", "expr": ["sum", "capacity.seats"]}]},
        ], "query": {"from": "d", "project": [
            {"name": "site", "expr": "d.key"}, {"name": "gap", "expr": ["sub", "d.score", "c.seats"]}]}}
        request = "For each site show the difference between average severity and total capacity."
        scale = "For severity use High=3 and Low=1."
        key = "The fields demand.site and capacity.location identify the same site key."
        with self.assertRaisesRegex(PlanError, "explicit label-to-value source"):
            compile_recovery_plan(plan, catalog, request, (), clarifications=[key])
        with self.assertRaisesRegex(PlanError, "lack an evidenced equivalence"):
            compile_recovery_plan(plan, catalog, request, (), clarifications=[scale])
        result = compile_recovery_plan(plan, catalog, request, (), clarifications=[scale, key])
        self.assertIn('GROUP BY "demand"."site"', result)
        self.assertIn('GROUP BY "capacity"."location"', result)
        self.assertIn('ON "d"."key" = "c"."key"', result)

    async def test_unverified_delivery_does_not_enter_recovery_prompt_in_either_arm(self):
        for ledger in (False, True):
            with self.subTest(ledger=ledger):
                state, prompts, _, _ = await self.episode(
                    [("SUBMIT", FIRST), ("ASK", "Which warehouse region should be included?"), None, None],
                    budget=13, reply=ClarificationObservation("UNVERIFIED_BOUNDARY_MARKER", "delivery_unverified"),
                    ledger=ledger,
                )
                self.assertNotIn("UNVERIFIED_BOUNDARY_MARKER", json.dumps(prompts))
                self.assertEqual(state["p1_obligation_recovery"]["clarifications"][0]["delivery"],
                                 "delivery_unverified")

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
