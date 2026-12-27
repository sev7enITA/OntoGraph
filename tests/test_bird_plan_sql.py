# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import json
import unittest

from examples.sql_benchmark.bird_contract_agent import run_recovery_contract
from examples.sql_benchmark.bird_plan_sql import PlanError, build_plan_catalog, compile_plan, planner_evidence, planner_response_schema
from ontograph.model import digest


SCHEMA = """
CREATE TABLE routes (
    id int PRIMARY KEY,
    region text NOT NULL
);
CREATE TABLE deliveries (
    id int PRIMARY KEY,
    route_id int REFERENCES routes(id),
    status text,
    metrics JSONB,
    distance numeric
);
CREATE TABLE delivery_notes (
    id int PRIMARY KEY,
    delivery_id int REFERENCES deliveries(id)
);
"""
PAID = {
    "sample|deliveries|metrics": {
        "fields_meaning": {"FuelRate": "Fuel units per kilometer.", "TransitTime": "Minutes in transit."},
    },
}
REQUEST = "Which region has the highest total fuel use for status Completed?"
DEFINITIONS = [{"knowledge": "Fuel Use", "definition": "Fuel rate times distance."}]


def total_plan(field="deliveries.metrics/FuelRate"):
    use = ["sum", ["mul", ["number", field], "deliveries.distance"]]
    return {
        "from": "deliveries", "joins": ["routes"],
        "project": [{"name": "region", "expr": "routes.region"}],
        "group": ["routes.region"], "order": [{"expr": use, "desc": True}],
        "where": [["eq", "deliveries.status", "Completed"]],
        "sources": ["Fuel Use"], "limit": 1,
    }


class PlanCompilerTests(unittest.TestCase):
    def setUp(self):
        self.catalog = build_plan_catalog(SCHEMA, PAID)

    def test_response_grammar_is_projected_from_episode_evidence(self):
        evidence = planner_evidence(REQUEST, self.catalog, DEFINITIONS)
        response = planner_response_schema(evidence=evidence)
        ready = response["properties"]["value"]["anyOf"][0]
        self.assertIn("deliveries", ready["properties"]["from"]["enum"])
        self.assertEqual(ready["properties"]["sources"]["items"]["enum"], ["Fuel Use"])
        fields = response["$defs"]["expression_0"]["enum"]
        self.assertIn("deliveries.metrics/FuelRate", fields)
        self.assertNotIn("deliveries.metrics/fuelrate", fields)

    def test_computes_a_new_plan_over_the_declared_join(self):
        sql = compile_plan(total_plan(), self.catalog, REQUEST, DEFINITIONS)
        self.assertIn('FROM "deliveries" JOIN "routes" ON "deliveries"."route_id" = "routes"."id"', sql)
        self.assertIn("->> 'FuelRate'", sql)
        self.assertIn('GROUP BY "routes"."region" ORDER BY SUM(', sql)
        self.assertTrue(sql.endswith("LIMIT 1"))
        # A changed document and a new measure binding produce a different query.
        alternate = [{"knowledge": "Fuel Use", "definition": "Transit time times distance."}]
        revised = compile_plan(total_plan("deliveries.metrics/TransitTime"), self.catalog, REQUEST, alternate)
        self.assertNotEqual(sql, revised)
        self.assertIn("->> 'TransitTime'", revised)

    def test_rejects_casefolded_json_paths_and_ambiguous_populations(self):
        with self.assertRaisesRegex(PlanError, "Unknown or disconnected"):
            compile_plan(total_plan("deliveries.metrics/fuelrate"), self.catalog, REQUEST, DEFINITIONS)
        with self.assertRaisesRegex(PlanError, "has no request source"):
            compile_plan(total_plan(), self.catalog, "Which region has the highest total fuel use?", DEFINITIONS)
        corrected = compile_plan(total_plan(), self.catalog, "Which region has the highest total fuel use?",
                                 DEFINITIONS, clarifications=("Use status Completed.",))
        self.assertIn(" = 'Completed'", corrected)

    def test_rejects_join_fanout_and_ambiguous_join_paths(self):
        plan = total_plan()
        plan["joins"].append("delivery_notes")
        with self.assertRaisesRegex(PlanError, "No unique key-preserving join"):
            compile_plan(plan, self.catalog, REQUEST, DEFINITIONS)
        ambiguous_schema = SCHEMA.replace("status text,", "secondary_route int REFERENCES routes(id), status text,")
        catalog = build_plan_catalog(ambiguous_schema, PAID)
        with self.assertRaisesRegex(PlanError, "No unique key-preserving join for routes"):
            compile_plan(total_plan(), catalog, REQUEST, DEFINITIONS)

    def test_derives_contribution_grain_and_join_from_bound_measures(self):
        plan = total_plan()
        plan["from"] = "routes"
        plan["joins"] = ["deliveries"]
        sql = compile_plan(plan, self.catalog, REQUEST, DEFINITIONS)
        self.assertIn('FROM "deliveries" JOIN "routes"', sql)

    def test_metadata_only_uniqueness_adds_a_runtime_guard(self):
        schema = SCHEMA.replace("id int PRIMARY KEY,\n    region", "id int NOT NULL,\n    region", 1)
        catalog = build_plan_catalog(schema, PAID | {"sample|routes|id": "Unique route identifier."})
        sql = compile_plan(total_plan(), catalog, REQUEST, DEFINITIONS)
        self.assertIn('EXISTS(SELECT 1 FROM "routes"', sql)
        self.assertIn('GROUP BY "routes"."id" HAVING COUNT(*) > 1', sql)

    def test_rejects_opaque_sql_unknown_formulas_and_wrong_grain(self):
        for plan, definitions, reason in (
            ("SELECT * FROM deliveries", DEFINITIONS, "Expected a JSON plan"),
            (total_plan(), [], "definition is missing"),
            (total_plan(), DEFINITIONS + [{"knowledge": "Fuel Use", "definition": "A different formula"}], "conflicting"),
            (total_plan() | {"group": []}, DEFINITIONS, "escapes the grouping grain"),
            (total_plan() | {"limit": 100}, DEFINITIONS, "Limit has no request source"),
        ):
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(PlanError, reason):
                    compile_plan(plan, self.catalog, REQUEST, definitions)


class PlanControllerTests(unittest.IsolatedAsyncioTestCase):
    async def dispatch(self, answer):
        state = {"user_query": REQUEST, "current_phase": 1, "initial_budget": 8, "budget_remaining": 8}
        record = {"column_meanings_sha256": digest(PAID), "physical_columns": (),
                  "glossary": {"release": "test", "terms": []}}
        observations = {"get_schema": SCHEMA, "get_all_column_meanings": json.dumps(PAID),
                        "get_all_knowledge_definitions": json.dumps(DEFINITIONS)}
        costs = dict.fromkeys(observations, 1) | {"submit_sql": 3, "execute_sql": 1, "ask_user": 2}
        submitted = []

        async def tool(action, args):
            self.assertIn(action, [*observations, "submit_sql"])
            state["budget_remaining"] -= costs[action]
            if action == "submit_sql":
                submitted.append(args["sql"])
                state["task_done"] = True
                return "Phase 1 correct!"
            return observations[action]

        async def complete(system, prompt):
            self.assertIn("new relational plan", system)
            self.assertEqual(json.loads(prompt.split("\n", 1)[1])["allowed_actions"], ["SUBMIT"])
            return json.dumps({"action": "SUBMIT", "value": answer})

        await run_recovery_contract(state, record, tool, complete, p1_plan_first=True, tool_costs=costs)
        self.assertEqual(state["p1_zero_shot_contract"]["profile"], "plan-first")
        return submitted, state

    async def test_first_sql_is_compiled_each_time(self):
        submitted, state = await self.dispatch(total_plan())
        self.assertEqual(len(submitted), 1)
        self.assertEqual(state["model_turns"], 1)
        self.assertEqual(state["p1_plan_audit"][0]["compiled_sql_sha256"], digest(submitted[0]))

    async def test_unresolved_intent_and_raw_sql_do_not_dispatch(self):
        for answer, decision in (({"unresolved": "Which status qualifies?"}, "unresolved"),
                                 ("SELECT * FROM deliveries", "invalid_plan_action")):
            with self.subTest(answer=answer):
                submitted, state = await self.dispatch(answer)
                self.assertEqual(submitted, [])
                self.assertEqual(state["p1_zero_shot_contract"]["decision"], "no_first_submission")
                self.assertEqual(state["p1_plan_audit"][0]["decision"], decision)
