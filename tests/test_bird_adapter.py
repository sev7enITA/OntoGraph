# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Verify loss-driven SQLite adapter behavior on an independent fixture."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from examples.sql_benchmark.bird_adapter import compact_prompt, compile_error, repair_prompt
from examples.sql_benchmark.bird_relationships import physical_keys, relationship_prompt


class BirdAdapterTests(unittest.TestCase):
    def test_compact_projection_ranks_split_identifiers(self):
        entry = {
            "schema": "CREATE TABLE Usage (currentUserCount INTEGER, entity TEXT);",
            "glossary": {"terms": [
                {"term": "Usage.entity", "columns": ["Usage.entity"], "definition": "Business category"},
                {"term": "Usage.currentUserCount", "columns": ["Usage.currentUserCount"],
                 "definition": "Approved population\nfor the metric"},
            ]},
        }
        original = repr(entry)
        prompt = compact_prompt(entry, "What is the current user count?")[1]["content"]
        self.assertIn("Usage.currentUserCount: Approved population for the metric", prompt)
        self.assertLess(prompt.index("- Usage.currentUserCount"), prompt.index("- Usage.entity"))
        self.assertEqual(repr(entry), original)

    def test_repair_feedback_uses_schema_without_query_results(self):
        with tempfile.TemporaryDirectory() as folder:
            snapshot = Path(folder) / "fixture.sqlite"
            with closing(sqlite3.connect(snapshot)) as db, db:
                db.execute("CREATE TABLE entry (label TEXT)")
                db.execute("INSERT INTO entry VALUES ('unrelated row')")
            self.assertIsNone(compile_error(snapshot, "SELECT label FROM entry"))
            fault = compile_error(snapshot, "SELECT non_existent FROM entry")
            self.assertIn("no such column", fault)
            messages = repair_prompt([], '{"sql":"SELECT non_existent FROM entry"}', fault)
            self.assertNotIn("unrelated row", repr(messages))
            self.assertIsNone(compile_error(snapshot, "DELETE FROM entry"))
            with closing(sqlite3.connect(snapshot)) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM entry").fetchone()[0], 1)

    def test_relationship_projection_keeps_composite_keys_together(self):
        with tempfile.TemporaryDirectory() as folder:
            snapshot = Path(folder) / "fixture.sqlite"
            with closing(sqlite3.connect(snapshot)) as db, db:
                db.executescript("""
                    CREATE TABLE Tenant (org TEXT, code TEXT, PRIMARY KEY (org, code));
                    CREATE TABLE Entry (a TEXT, b TEXT, FOREIGN KEY (a, b) REFERENCES Tenant);
                """)
            keys = physical_keys(snapshot)
        self.assertEqual(keys["primary"], {"Tenant": ["org", "code"]})
        self.assertEqual(keys["foreign"], [[("Entry", "a", "Tenant", "org"), ("Entry", "b", "Tenant", "code")]])
        question = "How many tenants are represented?"
        messages = compact_prompt({"schema": "schema", "glossary": {"terms": []}}, question)
        revised = relationship_prompt(messages, keys, question)[1]["content"]
        self.assertIn("Entry.a = Tenant.org AND Entry.b = Tenant.code", revised)
        self.assertTrue(revised.endswith("Question:\n" + question))
