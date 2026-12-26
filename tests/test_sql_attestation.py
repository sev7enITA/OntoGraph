# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
import asyncio
from dataclasses import replace
import json
import sqlite3
import sys
import types
import unittest
from unittest.mock import patch

try:
    from examples.sql_benchmark.bird_contract_agent import run_recovery_contract
    from examples.sql_benchmark.dataagent_sql_contract import select_sql_answer
    from examples.sql_benchmark.sql_attestation import OutputGrain, Population, Scope, SqlAttestor
except ModuleNotFoundError as error:
    if error.name != "sqlglot":
        raise
    raise unittest.SkipTest("SQL attestation requires the optional sqlglot dependency") from error


class NativeAttestationTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
        CREATE TABLE orders (id INTEGER PRIMARY KEY, region TEXT, kind TEXT, amount INTEGER);
        INSERT INTO orders VALUES (1,'EU','claim',10),(2,'EU',NULL,10),(3,'EU','sale',NULL),(4,'US','claim',5);
        """)
        self.probes = []
        self.scope = Scope("catalog-r1", "fixture-r1", "orders", "orders",
                           ("id", "region", "kind", "amount"), (Population("EU", "region = 'EU'"),),
                           (OutputGrain("amount", 0, ()),), ("id",))
        self.attestor = SqlAttestor(self.scope, "sqlite", self.read)

    def read(self, sql):
        self.probes.append(sql)
        return self.db.execute(sql).fetchone()[0]

    def assess(self, sql, attestor=None):
        attestor = attestor or self.attestor
        return attestor.select("draft", {"draft": sql}).selection.assessments["draft"]

    def test_population_reads_counterexample_and_respects_sql_nulls(self):
        equivalent = self.assess("SELECT SUM(o.amount) FROM orders o WHERE o.region IN ('EU')")
        wrong = self.assess("SELECT SUM(amount) FROM orders WHERE region <> 'US' AND kind IS NOT NULL")
        self.assertTrue(equivalent.verified)
        self.assertEqual(wrong.population, "contradicted")
        self.assertEqual(wrong.grain, "verified")
        self.assertEqual(len(self.probes), 2)

    def test_filtered_output_population_uses_where_and_aggregate_filter(self):
        scope = replace(self.scope, population=(Population("claim", "region='EU' AND kind='claim'", 0),))
        attestor = SqlAttestor(scope, "sqlite", self.read)
        verified = self.assess("SELECT SUM(amount) FILTER (WHERE kind='claim') FROM orders WHERE region='EU'", attestor)
        rejected = self.assess("SELECT SUM(amount) FILTER (WHERE kind='sale') FROM orders WHERE region='EU'", attestor)
        self.assertTrue(verified.verified)
        self.assertEqual(rejected.population, "contradicted")
        compound = self.assess(
            "SELECT SUM(amount) FILTER (WHERE kind IS NOT NULL AND kind='claim') FROM orders WHERE region='EU'",
            attestor,
        )
        self.assertTrue(compound.verified)

    def test_group_keys_and_missing_projection(self):
        scope = replace(self.scope, grain=(OutputGrain("group", 0, ("kind",)),
                                           OutputGrain("amount", 1, ("kind",))))
        attestor = SqlAttestor(scope, "sqlite", self.read)
        checked = self.assess("SELECT kind AS k, SUM(amount) FROM orders WHERE region='EU' GROUP BY 1", attestor)
        missing = self.assess("SELECT kind FROM orders WHERE region='EU' GROUP BY kind", attestor)
        wrong = self.assess("SELECT region, SUM(amount) FROM orders WHERE region='EU' GROUP BY region", attestor)
        self.assertTrue(checked.verified)
        self.assertEqual(missing.grain, "unknown")
        self.assertEqual(wrong.grain, "contradicted")

    def test_coverage_limit_transport_offset_and_requested_top(self):
        scope = replace(self.scope, grain=(OutputGrain("entity", 0, ("id",)),))
        full = "SELECT id FROM orders WHERE region='EU' ORDER BY id"
        self.assertTrue(self.assess(full, SqlAttestor(scope, "sqlite", self.read)).verified)
        self.assertEqual(self.assess(full + " LIMIT 2", SqlAttestor(scope, "sqlite", self.read)).coverage, "contradicted")
        self.assertEqual(self.assess(full + " LIMIT 4", SqlAttestor(scope, "sqlite", self.read, row_cap=2)).coverage,
                         "contradicted")
        self.assertEqual(self.assess(full + " LIMIT 4 OFFSET 1", SqlAttestor(scope, "sqlite", self.read)).coverage,
                         "contradicted")
        top = SqlAttestor(replace(scope, top=2), "sqlite", self.read, row_cap=2)
        self.assertEqual(self.assess(full + " LIMIT 2", top).coverage, "verified")
        self.assertEqual(self.assess("SELECT id FROM orders WHERE region='EU' LIMIT 2", top).coverage, "unknown")

    def test_empty_snapshot_can_prove_equivalence_without_reading_answer(self):
        self.db.execute("DELETE FROM orders")
        result = self.assess("SELECT SUM(amount) FROM orders WHERE region='US'")
        self.assertTrue(result.verified)
        self.assertTrue(all("SUM(" not in probe for probe in self.probes))

    def test_unsupported_shapes_and_native_failure_are_unknown(self):
        for sql in ("SELECT SUM(o.amount) FROM orders o JOIN orders p ON o.id=p.id",
                    "WITH orders AS (SELECT 1) SELECT * FROM orders",
                    "SELECT generate_series(1,2) FROM orders",
                    "SELECT SUM(amount) OVER () FROM orders",
                    "SELECT SUM(amount) FROM orders; SELECT 1",
                    "SELECT SUM(amount) FROM hidden_table",
                    "SELECT SUM(unmapped_column) FROM orders",
                    "SELECT SUM(amount) FROM orders WHERE region=unknown_function()"):
            with self.subTest(sql=sql):
                checked = self.assess(sql)
                self.assertEqual(checked.population, "unknown")
        self.assertFalse(self.probes)

        def unavailable(_sql):
            raise RuntimeError("statement timeout")

        review = SqlAttestor(self.scope, "sqlite", unavailable).select(
            "draft", {"draft": "SELECT SUM(amount) FROM orders WHERE region='US'"})
        self.assertEqual(review.selection.selected, "draft")
        self.assertEqual(review.selection.assessments["draft"].population, "unknown")
        self.assertEqual(review.attestations["draft"].reads, 1)

    def test_postgres_unquoted_identifier_is_folded_without_using_a_probe(self):
        scope = replace(self.scope, relation='"Orders"', columns=("Amount", "Region", "ID"),
                        population=(Population("EU", '"Region" = \'EU\''),), row_keys=('"ID"',))
        attestor = SqlAttestor(scope, "postgres", self.read)
        self.assertEqual(self.assess('SELECT SUM("Amount") FROM "Orders" WHERE Region=\'EU\'', attestor).population,
                         "unknown")
        self.assertFalse(self.probes)

    def test_duckdb_or_sqlite_case_insensitivity_preserves_case_of_binding(self):
        self.assertTrue(self.assess('SELECT SUM(AMOUNT) FROM "ORDERS" WHERE REGION=\'EU\'').verified)

    def test_dataagent_executes_only_selected_plan_and_respects_cap(self):
        plans = {"wrong": "SELECT SUM(amount) FROM orders WHERE region='US'",
                 "right": "SELECT SUM(amount) FROM orders WHERE region='EU'"}
        attestor = SqlAttestor(self.scope, "sqlite", self.read, row_cap=5)
        rendered = []
        def render(sql, cap):
            rendered.append((sql, cap))
            return str(self.read(sql))
        result = select_sql_answer("wrong", plans, attestor, render)
        self.assertEqual(result.answer, "20")
        self.assertEqual(rendered, [(plans["right"], 5)])
        self.assertIsNone(select_sql_answer("wrong", {"wrong": plans["wrong"]}, attestor, render).answer)
        self.assertEqual(len(rendered), 1)

    def test_bird_runner_blocks_contradicted_sql_before_submit_and_keeps_followup(self):
        responses = iter(("SELECT SUM(amount) FROM orders WHERE region='US'",
                          "SELECT SUM(amount) FROM orders WHERE region='EU'",
                          "SELECT SUM(amount) FROM orders WHERE region='US'"))
        from examples.sql_benchmark import bird_contract_agent as agent
        submitted = []
        state = {"current_phase": 1, "user_query": "Sum of EU orders", "budget_remaining": 10, "initial_budget": 10}
        async def submit(action, args):
            if action == "get_schema":
                return "CREATE TABLE orders (id INT, region TEXT, amount INT);"
            if action in ("get_all_column_meanings", "get_all_knowledge_definitions"):
                return "[]"
            self.assertEqual(action, "submit_sql")
            submitted.append(args["sql"])
            if len(submitted) == 1:
                state["current_phase"] = 2
                return "Phase 1 correct!"
            state["task_done"] = True
            return "Phase 2 correct!"
        async def complete(_system, _prompt):
            return json.dumps({"action": "SUBMIT", "value": next(responses)})
        callbacks = types.ModuleType("system_agent.callbacks")
        callbacks.TOOL_COSTS = {"submit_sql": 1, "execute_sql": 1, "ask_user": 1}
        record = {"column_meanings_sha256": agent.digest([]), "glossary": None, "physical_columns": ()}
        with patch.dict(sys.modules, {"system_agent.callbacks": callbacks}), \
             patch.object(agent, "index_sql_columns", return_value={"release": "catalog-r1", "columns": {}}), \
             patch.object(agent, "_read_only_sql", side_effect=lambda sql, _: sql):
            asyncio.run(run_recovery_contract(state, record, submit, complete, p1_attestor=self.attestor))
        self.assertEqual(submitted, ["SELECT SUM(amount) FROM orders WHERE region='EU'",
                                     "SELECT SUM(amount) FROM orders WHERE region='US'"])
        self.assertEqual([x["selection"]["reason"] for x in state["p1_semantic_attestations"]],
                         ["no_verified_alternative", "primary_verified"])
