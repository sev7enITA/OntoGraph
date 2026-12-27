# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import json
import unittest
from unittest.mock import Mock

from examples.sql_benchmark.bird_contract_agent import run_recovery_contract
from examples.sql_benchmark.bird_zero_shot import (
    anchored_bindings, compile_contract, declared_columns, episode_grounding, paid_columns, review_submission, unbound_fields,
    verifies_field_revision,
)
from ontograph.model import digest
from ontograph.semantic_contract import CONTRADICTED, UNKNOWN, VERIFIED


PAID = {"store|orders|id": "identifier", "store|orders|amount": "amount"}


class ZeroShotContractTests(unittest.TestCase):
    def test_paired_average_guard_is_domain_independent_and_keeps_sql(self):
        request = "For each supplier, show average transit time and average defect rate."
        contract = compile_contract(request)
        self.assertIn("aggregate_coverage", contract.prompt())
        source = ("SELECT supplier, AVG(transit), AVG(defects) FROM shipments "
                  "WHERE transit IS NOT NULL AND defects IS NOT NULL GROUP BY supplier")
        for draft, expected in ((source, VERIFIED), (source.replace(" AND ", " OR "), UNKNOWN)):
            with self.subTest(draft=draft):
                sql, checks = review_submission(contract, draft, {})
                self.assertEqual(sql, draft)
                self.assertEqual(checks[0].name, "aggregate_common_nonnull_mask")
                self.assertEqual(checks[0].status, expected)

    def test_a_natural_language_list_does_not_authorize_trimming_fields(self):
        contract = compile_contract("For each region, show ID, volume, and net revenue, sorted by revenue.")
        self.assertTrue(contract.table_intent)
        self.assertEqual(contract.grain, ("For each region",))
        self.assertIsNone(contract.expected_width)
        self.assertNotIn("tabular_intent", compile_contract("Who was fastest?").prompt())
        sql = "SELECT id, amount, 1, 2 FROM orders"
        self.assertEqual(review_submission(contract, sql, paid_columns(PAID))[0], sql)

    def test_star_expansion_requires_exact_fields_and_independent_physical_metadata(self):
        contract = compile_contract("Return columns: amount, id.")
        draft = "SELECT * FROM orders WHERE amount IS NOT NULL"
        selected, checks = review_submission(contract, draft, paid_columns(PAID))
        self.assertEqual(selected, 'SELECT "amount", "id" FROM orders WHERE amount IS NOT NULL')
        self.assertIn(("explicit_star_expansion", VERIFIED), {(i.name, i.status) for i in checks})
        for sql in ('SELECT DISTINCT * FROM orders', 'SELECT * FROM orders ORDER BY 1',
                    'SELECT * FROM orders o(id, amount)', 'SELECT o.* FROM orders o',
                    'SELECT * FROM orders UNION ALL SELECT * FROM orders'):
            with self.subTest(sql=sql):
                self.assertEqual(review_submission(contract, sql, paid_columns(PAID))[0], sql)
        self.assertEqual(review_submission(contract, draft, paid_columns({}))[0], draft)

    def test_unknown_projection_and_proven_mismatches_are_distinct(self):
        contract = compile_contract("Return exactly 2 columns.")
        for sql, name, status in (
            ("SELECT * FROM orders", "projection", UNKNOWN),
            ("SELECT id FROM orders", "explicit_width", CONTRADICTED),
            ("SELECT id, amount FROM orders UNION ALL SELECT id FROM orders", "set_operation", CONTRADICTED),
            ("SELECT f.id FROM orders o JOIN orders p ON o.id = p.id", "qualifier_scope", CONTRADICTED),
            ("SELECT id, amount FROM orders", "explicit_width", VERIFIED),
        ):
            with self.subTest(sql=sql):
                result, checks = review_submission(contract, sql, paid_columns(PAID))
                self.assertEqual(result, sql)
                self.assertIn((name, status), {(i.name, i.status) for i in checks})
        sql = "SELECT o.id, (SELECT o.amount) FROM orders o"
        _, checks = review_submission(contract, sql, paid_columns(PAID))
        self.assertNotIn("qualifier_scope", {i.name for i in checks})

    def test_repair_escaped_inner_alias_when_the_outer_source_projects_its_fields_directly(self):
        sql = ("WITH totals AS (SELECT o.id, o.amount FROM orders o) "
               "SELECT o.amount, o.id FROM totals t /* unchanged */")
        result, checks = review_submission(compile_contract("Show the score."), sql, paid_columns(PAID))
        self.assertEqual(result, ("WITH totals AS (SELECT o.id, o.amount FROM orders o) "
                                  'SELECT "t".amount, "t".id FROM totals t /* unchanged */'))
        self.assertIn(("unique_qualifier_repair", VERIFIED), {(i.name, i.status) for i in checks})
        related = "SELECT id, (SELECT o.amount) FROM orders o"
        self.assertEqual(review_submission(compile_contract("Show the score."), related, paid_columns(PAID))[0], related)

    def test_homonyms_and_transformed_columns_do_not_prove_qualifier_lineage(self):
        schema = paid_columns(PAID | {"store|customers|status": "status", "store|other_orders|amount": "amount"})
        for sql in (
            "SELECT o.status FROM customers c",
            "WITH totals AS (SELECT p.amount FROM orders p) SELECT o.amount FROM totals t",
            "WITH totals AS (SELECT o.amount + 1 AS amount FROM orders o) SELECT o.amount FROM totals t",
            "WITH totals AS (SELECT p.amount FROM orders o CROSS JOIN other_orders p) SELECT o.amount FROM totals t",
            "SELECT o.amount FROM (SELECT o.id FROM orders o) AS t(amount)",
        ):
            with self.subTest(sql=sql):
                result, checks = review_submission(compile_contract("Show the amount."), sql, schema)
                self.assertEqual(result, sql)
                self.assertIn(("qualifier_scope", CONTRADICTED), {(i.name, i.status) for i in checks})
                self.assertNotIn("unique_qualifier_repair", {i.name for i in checks})

    def test_an_unjoined_named_cte_or_physical_table_is_not_an_alias_typo(self):
        schema = paid_columns(PAID | {"store|other_orders|id": "identifier"})
        for sql in ("WITH unjoined AS (SELECT id FROM orders) SELECT unjoined.id FROM orders",
                    "SELECT other_orders.id FROM orders"):
            with self.subTest(sql=sql):
                result, checks = review_submission(compile_contract("Show the ID."), sql, schema)
                self.assertEqual(result, sql)
                self.assertIn(("qualifier_scope", CONTRADICTED), {(i.name, i.status) for i in checks})

    def test_paid_schema_preserves_postgresql_identifier_case(self):
        metadata = {"store|powerbattery|pwr_id": "identifier"}
        schema = '"CREATE" TABLE "PowerBattery" (\n"PWR_ID" INT NOT NULL);\nPWR_ID\n1'
        self.assertEqual(paid_columns(metadata, schema), {"PowerBattery": {"PWR_ID"}})

    def test_episode_grounding_keeps_json_paths_without_substituting_a_related_formula(self):
        schema = 'CREATE TABLE "Device" (\n"Telemetry" jsonb\n);'
        fields = {"test|device|telemetry": {"fields_meaning": {
            "status": {"EfficiencyPct": "REAL. Power efficiency in percent."}}}}
        definitions = [{"knowledge": "Energy Efficiency Class", "definition": "Buckets a numeric score."}]
        result = episode_grounding("Show power efficiency", fields, definitions, declared_columns(schema))
        self.assertEqual(result["field_candidates"][0]["json_path"], ("status", "EfficiencyPct"))
        self.assertEqual(result["field_candidates"][0]["column"], "Telemetry")
        self.assertNotIn("definitions", result)
        self.assertEqual(anchored_bindings(result), {})
        named = episode_grounding("Show Energy Efficiency Class", fields, definitions, declared_columns(schema))
        self.assertEqual(anchored_bindings(named)["definitions"][0]["title"], "Energy Efficiency Class")

    def test_field_revision_preserves_every_other_expression(self):
        declared = {"orders.id": "orders.id", "orders.amount": "orders.amount"}
        draft = "SELECT o.net_amount FROM orders o WHERE o.id > 0"
        missing = unbound_fields(draft, declared)
        self.assertEqual([x.field for x in missing], ["net_amount"])
        candidates = {("orders", "amount")}
        self.assertTrue(verifies_field_revision(draft, draft.replace("net_amount", "amount"), missing,
                                                declared, candidates))
        self.assertFalse(verifies_field_revision(draft, "SELECT o.amount FROM orders o", missing,
                                                 declared, candidates))
        self.assertFalse(verifies_field_revision(draft, draft.replace("net_amount", "id"), missing,
                                                 declared, candidates))
        self.assertFalse(unbound_fields("SELECT o.ctid, o.amount FROM orders o", declared))
        self.assertFalse(unbound_fields("WITH c AS (SELECT o.id FROM orders o) SELECT c.id FROM c", declared))


class ZeroShotControllerTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_physical_field_gets_one_local_revision_before_any_submit(self):
        state = {"user_query": "Return the order amount for each order.", "current_phase": 1,
                 "initial_budget": 6, "budget_remaining": 6}
        record = {"column_meanings_sha256": digest(PAID), "physical_columns": (),
                  "glossary": {"release": "catalog", "terms": []}}
        observations = {"get_schema": "CREATE TABLE orders (\nid INT, amount NUMERIC\n);",
                        "get_all_column_meanings": json.dumps(PAID), "get_all_knowledge_definitions": json.dumps([
                            {"knowledge": "Order Amount", "definition": "The recorded amount for an order."}
                        ])}
        costs = dict.fromkeys(observations, 1) | {"submit_sql": 3, "execute_sql": 1, "ask_user": 2}
        prompts, tools = [], []

        async def tool(action, args):
            tools.append((action, args))
            state["budget_remaining"] -= costs[action]
            if action == "submit_sql":
                state["task_done"] = True
                return "Phase 1 correct!"
            return observations[action]

        async def complete(_system, prompt):
            body = json.loads(prompt.split("\n", 1)[1])
            prompts.append(body)
            self.assertIsNotNone(body.get("semantic_bindings"))
            sql = "SELECT o.net_amount FROM orders o WHERE o.id > 0"
            if len(prompts) == 2:
                self.assertEqual(body["field_findings"][0]["unlisted_field"], "net_amount")
                sql = sql.replace("net_amount", "amount")
            return json.dumps({"action": "SUBMIT", "value": sql})

        await run_recovery_contract(state, record, tool, complete, tool_costs=costs, p1_zero_shot=True,
                                    p1_zero_shot_grounding=True)
        self.assertEqual([name for name, _ in tools], [*observations, "submit_sql"])
        self.assertEqual(tools[-1][1]["sql"], "SELECT o.amount FROM orders o WHERE o.id > 0")
        self.assertEqual(state["p1_zero_shot_contract"]["field_revision"], "verified")
        self.assertEqual(state["model_turns"], 2)

    async def test_only_paid_metadata_before_first_submit_and_normal_p2_afterwards(self):
        state = {"user_query": "Return columns: amount, id.", "current_phase": 1,
                 "initial_budget": 14, "budget_remaining": 14}
        record = {"column_meanings_sha256": digest(PAID), "physical_columns": (),
                  "glossary": {"release": "catalog", "terms": [
                      {"id": "hidden", "term": "Legacy", "definition": "release-only text", "columns": ["orders.id"]}
                  ]}}
        observations = {"get_schema": "CREATE TABLE orders (id INT, amount NUMERIC);",
                        "get_all_column_meanings": json.dumps(PAID), "get_all_knowledge_definitions": "[]"}
        costs = dict.fromkeys(observations, 1) | {"submit_sql": 3, "execute_sql": 1, "ask_user": 2}
        tools, prompts = [], []
        observer, attestor = Mock(), Mock()
        attestor.scope.release, attestor.scope.task = "catalog", None

        async def tool(action, args):
            tools.append((action, args))
            state["budget_remaining"] -= costs[action]
            if action == "submit_sql" and state["current_phase"] == 1:
                state.update(current_phase=2, user_query="Count the orders.")
                return "Phase 1 correct!"
            if action == "submit_sql":
                state["task_done"] = True
                return "Phase 2 correct!"
            return observations[action]

        async def complete(system, prompt):
            body = json.loads(prompt.split("\n", 1)[1])
            prompts.append((system, body))
            if body["phase"] == 2:
                return json.dumps({"action": "SUBMIT", "value": "SELECT COUNT(*) FROM orders"})
            if len(prompts) == 1:
                return json.dumps({"action": "PROBE", "value": "SELECT * FROM orders"})
            return json.dumps({"action": "SUBMIT", "value": "SELECT * FROM orders"})

        await run_recovery_contract(state, record, tool, complete, tool_costs=costs,
                                    join_observer=observer, p1_tabular_attestor=attestor)
        self.assertEqual([name for name, _ in tools], [*observations, "submit_sql", "submit_sql"])
        self.assertEqual(tools[-2][1]["sql"], 'SELECT "amount", "id" FROM orders')
        self.assertEqual(state["p1_zero_shot_contract"]["decision"], "explicit_star_expansion")
        for system, body in prompts[:2]:
            self.assertNotIn("release-only text", system)
            self.assertEqual(body["allowed_actions"], ["SUBMIT"])
            self.assertEqual(body["zero_shot_contract"]["explicit_columns"], ["amount", "id"])
        self.assertNotIn("zero_shot_contract", prompts[-1][1])
        self.assertIn("ASK", prompts[-1][1]["allowed_actions"])
        observer.assert_not_called()
        attestor.review.assert_not_called()
