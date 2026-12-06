# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Regression checks for the release projection and deterministic SQL evaluator."""

import sqlite3
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.sql_benchmark.cases import CASES
from examples.sql_benchmark.evaluate import execute, table_schema
from examples.sql_benchmark.pilot import SNAPSHOTS, create_warehouse, release_pair
from examples.sql_benchmark.replay import candidate
from examples.sql_benchmark.run import prepare, prompt, sql_from_message
from ontograph.model import Rejected
from ontograph.sql_context import project_sql_context


class SQLBenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.folder = Path(temporary.name)
        cls.db = cls.folder / "warehouse.sqlite"
        create_warehouse(cls.db, SNAPSHOTS[0])
        cls.schema, cls.tables, cls.columns = table_schema(cls.db)
        cls.releases = release_pair(cls.folder / "registry.sqlite")

    def test_projection_is_bound_to_release_and_allowed_mappings(self):
        old, new = (self.releases[arm] for arm in ("historical", "current"))
        historical = project_sql_context(old, old["release"], self.columns)
        current = project_sql_context(new, new["release"], self.columns)
        self.assertNotEqual(historical["release"], current["release"])
        old_terms = {term["id"]: term for term in historical["terms"]}
        new_terms = {term["id"]: term for term in current["terms"]}
        self.assertEqual(old_terms["invoice-backlog"], new_terms["invoice-backlog"])
        self.assertIn("payments.amount_cents", old_terms["booked-revenue"]["columns"])
        self.assertIn("invoices.gross_cents", new_terms["booked-revenue"]["columns"])
        reduced = project_sql_context(new, new["release"], self.columns - {"invoices.gross_cents"})
        self.assertNotIn("booked-revenue", {term["id"] for term in reduced["terms"]})
        with self.assertRaisesRegex(Rejected, "Unexpected release ID"):
            project_sql_context(old, new["release"], self.columns)
        tampered = deepcopy(new)
        tampered["payload"]["nodes"][0]["definition"] += " Tampered."
        with self.assertRaisesRegex(Rejected, "Payload digest or scope mismatch"):
            project_sql_context(tampered, new["release"], self.columns)

    def test_execution_preserves_multiplicity_and_denies_non_query_actions(self):
        base = "SELECT active FROM customers"
        self.assertNotEqual(execute(self.db, self.tables, base),
                            execute(self.db, self.tables, base + " GROUP BY active"))
        self.assertEqual(execute(self.db, self.tables, base),
                         execute(self.db, self.tables, base + " ORDER BY active DESC"))
        for statement in ("PRAGMA user_version", "UPDATE customers SET active=0", "SELECT 1; SELECT 2",
                          "SELECT name FROM sqlite_schema", "SELECT group_concat(randomblob(100))"):
            with self.subTest(statement=statement), self.assertRaises(sqlite3.Error):
                execute(self.db, self.tables, statement)
        self.assertEqual(execute(self.db, self.tables, "SELECT COUNT(*) FROM customers")[1],
                         execute(self.db, self.tables, "SELECT COUNT(id) FROM customers")[1])

    def test_questions_have_discriminating_fixtures_and_model_never_receives_gold(self):
        folder = self.folder / "preflight"
        folder.mkdir()
        paths, schema, tables, glossaries, gold = prepare(folder)
        for case in CASES:
            with self.subTest(case=case.id):
                messages = prompt(schema, case.question, glossaries["current"])
                text = " ".join(message["content"] for message in messages)
                self.assertIn(case.question, text)
                self.assertNotIn(case.gold, text)
                if case.historical_gold:
                    self.assertGreaterEqual(sum(execute(path, tables, case.historical_gold) != expected
                                                for path, expected in zip(paths, gold[case.id])), 2)

        mutations = {
            "control-1": "SELECT 10",
            "control-6": "SELECT COUNT(*),channel FROM orders WHERE state='open' GROUP BY channel",
            "revenue-2": "SELECT SUM(i.gross_cents-i.tax_cents) FROM invoices i WHERE i.status='posted'",
            "value-1": "SELECT SUM(subtotal_cents) FROM orders",
        }
        for case_id, sql in mutations.items():
            with self.subTest(mutation=case_id):
                self.assertNotEqual([execute(path, tables, sql) for path in paths], gold[case_id])

    def test_sql_response_contract(self):
        self.assertEqual(candidate("  SELECT 1  "), ("SELECT 1", False))
        self.assertEqual(candidate("Explanation: SELECT 1"), (None, False))
        self.assertEqual(sql_from_message('```json\n{"sql": "SELECT 1"}\n```'), "SELECT 1")
        for message in (None, 'SELECT 1', '{"sql":"SELECT 1","sql":"SELECT 2"}', '{"sql":null}',
                        '{"sql":"SELECT 1","extra":true}'):
            with self.subTest(message=message), self.assertRaises(ValueError):
                sql_from_message(message)
