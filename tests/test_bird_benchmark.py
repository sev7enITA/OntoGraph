# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Regression tests for the benchmark's treatment and paired-score boundaries."""

import logging
import sqlite3
import tempfile
import unittest
from pathlib import Path

from examples.sql_benchmark.bird import new_release, question_prompt, read_columns
from examples.sql_benchmark.bird_nvidia import EpisodeObserver, is_transport_error
from examples.sql_benchmark.bird_score import paired, reader
from ontograph.sql_context import project_sql_context


class BirdBenchmarkTests(unittest.TestCase):
    def test_native_episode_transport_failure_is_distinct_from_no_submission(self):
        observer = EpisodeObserver()
        observer.begin()
        error = TimeoutError("local model did not respond")
        observer.handle(logging.LogRecord(
            "loop", logging.ERROR, "", 0, "ReAct turn failed: %s", (error,),
            (type(error), error, None),
        ))
        observer.handle(logging.LogRecord(
            "agent", logging.INFO, "", 0, "ReAct episode ended without an answer: %s",
            ("model_error",), None,
        ))
        timed_out = {"sql": None}
        observer.apply(timed_out)
        self.assertEqual(timed_out["react_outcome"], "model_error")
        self.assertTrue(is_transport_error(timed_out))

        observer.begin()
        observer.handle(logging.LogRecord(
            "agent", logging.INFO, "", 0, "ReAct episode ended without an answer: %s",
            ("no_submission",), None,
        ))
        unanswered = {"sql": None}
        observer.apply(unanswered)
        self.assertEqual(unanswered["react_outcome"], "no_submission")
        self.assertFalse(is_transport_error(unanswered))

    def test_metadata_only_treatments_supply_the_same_definition(self):
        physical = {"Invoices.Gross"}
        public = {"invoices": {"columns": [{"name": "gross", "description": "The invoiced amount in cents."},
                                          {"name": "unknown", "description": "Unmapped."}]}}
        descriptions = read_columns(public, physical)
        self.assertEqual(list(descriptions), ["Invoices.Gross"])
        with tempfile.TemporaryDirectory() as folder:
            package, release = new_release(Path(folder) / "registry.sqlite", "test", descriptions, "1" * 64)
        data = {"schema": "CREATE TABLE Invoices (Gross INTEGER)",
                "glossary": project_sql_context(package, release, physical)}
        prompts = {arm: question_prompt(data, "How much was invoiced?", arm)[1]["content"]
                   for arm in ("schema_only", "metadata_plain", "ontograph")}
        self.assertNotIn(descriptions["Invoices.Gross"], prompts["schema_only"])
        for arm in ("metadata_plain", "ontograph"):
            self.assertIn(descriptions["Invoices.Gross"], prompts[arm])
            self.assertNotIn("Unmapped", prompts[arm])
        self.assertNotIn(release, prompts["metadata_plain"])
        self.assertIn(release, prompts["ontograph"])

    def test_scoring_connection_forbids_writes_and_allows_ctes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "db.sqlite"
            db = sqlite3.connect(path)
            db.execute("CREATE TABLE fixture (id INTEGER)")
            db.execute("INSERT INTO fixture VALUES (4)")
            db.commit()
            db.close()
            connection = reader(path)
            try:
                self.assertEqual(connection.execute("WITH c AS (SELECT id FROM fixture) SELECT * FROM c").fetchall(), [(4,)])
                with self.assertRaises(sqlite3.DatabaseError):
                    connection.execute("DELETE FROM fixture")
                with self.assertRaises(sqlite3.DatabaseError):
                    connection.execute("ATTACH ':memory:' AS other")
            finally:
                connection.close()

    def test_paired_counts_include_regressions_and_shared_failures(self):
        rows = [dict(question_id=i, db_id="a" if i < 2 else "b", arm=arm, official=value)
                for i, pair in enumerate(((1, 0), (1, 0), (0, 1), (0, 0)))
                for arm, value in zip(("ontograph", "native"), pair)]
        result = paired(rows, "ontograph", "native")
        self.assertEqual((result["n"], result["improved"], result["regressed"], result["both_incorrect"]), (4, 2, 1, 1))
        self.assertEqual(result["delta_pp"], 25.0)
        self.assertLess(result["database_bootstrap_95ci_pp"][0], 0)
