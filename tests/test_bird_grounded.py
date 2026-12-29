# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
import unittest
from unittest.mock import AsyncMock

from examples.sql_benchmark.bird_interact_grounded import compact_schema
from rc11_grounded_replay import run_candidate
from ontograph.model import digest

try:
    import sqlglot
except ImportError:
    sqlglot = None


class GroundedQueryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.record = {
            "column_meanings_sha256": digest({}),
            "glossary": {"release": "test-version", "terms": []},
        }
        self.state = {"user_query": "What is the total?", "current_phase": 1, "budget_remaining": 11}
        self.events = []

    async def dispatch(self, name, args):
        self.events.append((name, args))
        self.state["budget_remaining"] -= {
            "get_schema": 1, "get_all_column_meanings": 1, "get_all_knowledge_definitions": 1,
            "execute_sql": 1, "ask_user": 2, "submit_sql": 3,
        }[name]
        if name == "submit_sql":
            self.state["task_done"] = True
        return {"get_schema": "CREATE TABLE items (id INT);", "get_all_column_meanings": "{}",
                "get_all_knowledge_definitions": "[]", "execute_sql": "2", "ask_user": "Count rows.",
                "submit_sql": "Passed."}[name]

    @unittest.skipUnless(sqlglot, "requires the benchmark SQL parser")
    async def test_multiline_clarification_and_reserved_submission(self):
        infer = AsyncMock(side_effect=["ASK\n\nWhich total?", "SELECT count(*) FROM items"])
        await run_candidate(self.state, self.record, self.dispatch, infer)
        self.assertEqual([name for name, _ in self.events][-2:], ["ask_user", "submit_sql"])
        self.assertIn("Count rows.", infer.await_args.args[1])
        self.assertEqual(3, self.state["budget_remaining"])

    @unittest.skipUnless(sqlglot, "requires the benchmark SQL parser")
    async def test_diagnostic_probe_precedes_scored_sql(self):
        infer = AsyncMock(side_effect=["PROBE: SELECT 2", "SELECT 2"])
        await run_candidate(self.state, self.record, self.dispatch, infer)
        self.assertEqual([name for name, _ in self.events][-2:], ["execute_sql", "submit_sql"])
        self.assertEqual(self.state["budget_remaining"], 4)

    def test_stress_model_budget_reflects_charges(self):
        from examples.sql_benchmark.bird_grounded_server import stress_budget_prompt

        state = {"initial_budget": 14.5, "budget_remaining": 8.5}
        prices = {"ask_user": 2, "execute_sql": 1, "submit_sql": 3}
        prompt = stress_budget_prompt(state, prices, "Select a metric.")
        self.assertIn("8.5 of 14.5 bird-coins remaining", prompt)
        self.assertIn("submit_sql 3", prompt)
        self.assertTrue(prompt.endswith("Select a metric."))
        state["budget_remaining"] -= prices["ask_user"]
        self.assertIn("6.5 of 14.5", stress_budget_prompt(state, prices, ""))

    async def test_mismatched_metadata_fails_before_inference(self):
        self.record["column_meanings_sha256"] = "different"
        infer = AsyncMock()
        with self.assertRaises(ValueError):
            await run_candidate(self.state, self.record, self.dispatch, infer)
        infer.assert_not_awaited()

    def test_schema_keeps_all_tables_and_sample_keys(self):
        schema = '"CREATE" TABLE "Visits" (x JSONB);\nFirst 3 rows:\nx\n---\n{"count": 2}\n{"count": 3}\nCREATE TABLE zones (id INT);'
        projection = compact_schema(schema)
        for text in ['"Visits"', 'zones', '{"count": 2}']:
            self.assertIn(text, projection)
        self.assertNotIn('{"count": 3}', projection)

@unittest.skipUnless(sqlglot, "requires the benchmark SQL parser")
class PhysicalIdentifierTests(unittest.TestCase):
    def test_scope_and_sql_literals(self):
        from examples.sql_benchmark.bird_identifiers import physical_identifiers
        sql = "SELECT a.artkey, 'artkey' FROM artifactlog a"
        projected = physical_identifiers(sql, ["ArtifactLog.ARTkey"])
        self.assertIn('a."ARTkey"', projected)
        self.assertIn('"ArtifactLog" AS a', projected)
        self.assertIn("'artkey'", projected)

    def test_named_cte_is_not_a_physical_table(self):
        from examples.sql_benchmark.bird_identifiers import physical_identifiers
        sql = "WITH artifactlog AS (SELECT 4 AS artkey) SELECT x.artkey FROM artifactlog x"
        self.assertEqual(sql, physical_identifiers(sql, ["ArtifactLog.ARTkey"]))
