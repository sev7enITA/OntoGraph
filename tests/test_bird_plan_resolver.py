# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import json
import unittest

from examples.sql_benchmark.bird_contract_agent import run_recovery_contract
from examples.sql_benchmark.bird_plan_resolver import resolve_plan
from examples.sql_benchmark.bird_plan_sql import build_plan_catalog, compile_plan
from ontograph.model import digest


SCHEMA = """
CREATE TABLE ports (
    id int PRIMARY KEY,
    port_label text
);
CREATE TABLE shipments (
    id int PRIMARY KEY,
    port_id int REFERENCES ports(id),
    service_level text,
    quality_level text,
    readings jsonb
);
"""
PAID = {
    "sample|ports|port_label": "Display port label.",
    "sample|shipments|service_level": "Service level. Possible values: Full, Limited.",
    "sample|shipments|quality_level": "Quality level. Possible values: Full, Limited.",
    "sample|shipments|readings": {"fields_meaning": {
        "DefectRate": "REAL. Defect rate.",
        "HandlingCost": "REAL. Handling cost.",
        "Duration": "Transit duration in minutes.",
    }},
}
REQUEST = "Show average defect rate by port label where service level = 'Limited'."
DEFINITIONS = [{
    "knowledge": "Weighted Defect Cost",
    "definition": r"Cost = \text{defect rate} \times \text{handling cost}",
}]


class ResolverTests(unittest.TestCase):
    def setUp(self):
        self.catalog = build_plan_catalog(SCHEMA, PAID)

    def test_population_grain_and_measure_are_all_bound(self):
        choice = resolve_plan(REQUEST, self.catalog, DEFINITIONS)
        self.assertIsNotNone(choice.plan)
        self.assertEqual(choice.plan["where"], [["eq", "shipments.service_level", "Limited"]])
        self.assertEqual(choice.plan["group"], ["ports.port_label"])
        self.assertEqual(choice.plan["project"][1]["expr"], ["avg", ["number", "shipments.readings/DefectRate"]])
        self.assertEqual({binding["slot"] for binding in choice.bindings}, {"grain", "population", "measure"})
        reversed_catalog = build_plan_catalog(SCHEMA, dict(reversed(list(PAID.items()))))
        self.assertEqual(choice, resolve_plan(REQUEST, reversed_catalog, list(reversed(DEFINITIONS))))

    def test_meanings_survive_physical_relation_renames(self):
        changed_schema = SCHEMA.replace("ports", "dimensions").replace("shipments", "facts")
        changed_paid = {key.replace("|ports|", "|dimensions|").replace("|shipments|", "|facts|"): value
                        for key, value in PAID.items()}
        selected = resolve_plan(REQUEST, build_plan_catalog(changed_schema, changed_paid), DEFINITIONS)
        self.assertIsNotNone(selected.plan)
        self.assertEqual(selected.plan["group"], ["dimensions.port_label"])
        self.assertEqual(selected.plan["where"][0][1], "facts.service_level")

    def test_only_a_request_without_a_population_clause_can_omit_it(self):
        clear = resolve_plan("Show average defect rate by port label.", self.catalog, DEFINITIONS)
        self.assertEqual(clear.plan["where"], [])
        vague = resolve_plan("Show average defect rate in really difficult situations.", self.catalog, DEFINITIONS)
        found = resolve_plan("Show average defect rate where Limited.", self.catalog, DEFINITIONS)
        self.assertIsNone(vague.plan)
        self.assertIsNone(found.plan)
        self.assertIn("population", {item["slot"] for item in vague.unresolved})
        self.assertIsNone(resolve_plan(REQUEST.replace("'Limited'", "'Critical'"), self.catalog, DEFINITIONS).plan)

    def test_derived_formula_must_cover_the_complete_expression(self):
        request = "Which port label has the highest total Weighted Defect Cost?"
        chosen = resolve_plan(request, self.catalog, DEFINITIONS)
        self.assertIsNotNone(chosen.plan)
        self.assertEqual(chosen.plan["order"][0]["expr"][1][0], "mul")
        longer = [dict(DEFINITIONS[0], definition=DEFINITIONS[0]["definition"] + " + 50")]
        withheld = resolve_plan(request, self.catalog, longer)
        self.assertIsNone(withheld.plan)
        self.assertIn("formula_outside_supported_algebra", {item["reason"] for item in withheld.unresolved})

    def test_shared_duration_cohort_and_classification_require_evidence(self):
        paired = "Show average transit duration and average defect rate by port label"
        self.assertIsNone(resolve_plan(paired, self.catalog, []).plan)
        result = resolve_plan(paired + " on the same records.", self.catalog, [])
        self.assertIn(["minutes", "shipments.readings/Duration"], result.plan["complete"])
        q = ("Show columns: shipments.id, numeric shipments.readings/DefectRate. "
             "Classify numeric shipments.readings/DefectRate into Low below 2.5, Mid below 5, High otherwise.")
        chosen = resolve_plan(q, self.catalog, [])
        sql = compile_plan(chosen.plan, self.catalog, q, [])
        self.assertIn("THEN 'Low'", sql)
        self.assertIn("ELSE 'High' END", sql)
        self.assertIsNone(resolve_plan(q.replace("below 2.5", ""), self.catalog, []).plan)


class DeterministicControllerTests(unittest.IsolatedAsyncioTestCase):
    async def test_resolved_and_unresolved_paths_use_no_model(self):
        for question, resolved in ((REQUEST, True), ("Show average defect rate in difficult situations.", False)):
            with self.subTest(question=question):
                outputs = {"get_schema": SCHEMA, "get_all_column_meanings": json.dumps(PAID),
                           "get_all_knowledge_definitions": json.dumps(DEFINITIONS)}
                costs = dict.fromkeys(outputs, 1) | {"submit_sql": 3, "execute_sql": 1, "ask_user": 2}
                state = {"user_query": question, "current_phase": 1, "initial_budget": 8, "budget_remaining": 8}
                record = {"column_meanings_sha256": digest(PAID), "physical_columns": (),
                          "glossary": {"release": "test", "terms": []}}
                actions = []

                async def tool(action, args):
                    actions.append(action)
                    state["budget_remaining"] -= costs[action]
                    if action == "submit_sql":
                        state["task_done"] = True
                        self.assertIn("'Limited'", args["sql"])
                        return "Phase 1 correct!"
                    return outputs[action]

                async def complete(*_):
                    self.fail("Deterministic P1 must not invoke a model")

                await run_recovery_contract(state, record, tool, complete, p1_plan_first=True,
                                            p1_deterministic_plan=True, tool_costs=costs)
                self.assertEqual(actions, [*outputs, *(["submit_sql"] if resolved else [])])
                self.assertEqual(state.get("model_turns", 0), 0)
                self.assertEqual(state["p1_plan_resolution"]["decision"], "resolved" if resolved else "unresolved")
