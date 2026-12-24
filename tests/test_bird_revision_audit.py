# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
import importlib.util
import json
import unittest


@unittest.skipUnless(importlib.util.find_spec("sqlglot"), "requires the benchmark SQL parser")
class RevisionAuditTests(unittest.TestCase):
    def audit(self, rejected, proposed, measure, sources=("Use net booked revenue.",)):
        from examples.sql_benchmark.bird_revision_audit import audit_revision

        return audit_revision(rejected, json.dumps({"action": "SUBMIT", "value": proposed, "measure": measure}),
                              sources)

    def test_expression_replacement_preserves_other_clauses(self):
        old = "SELECT SUM(gross) AS net FROM sales WHERE state = 'booked'"
        measure = 'Evidence: "net booked revenue" | Old: SUM(gross) | Change: SUM(gross - refunds)'
        aligned = self.audit(old, "select sum((GROSS - REFUNDS)) as net from sales where state='booked'", measure)
        self.assertEqual((aligned.status, aligned.quote_found, aligned.location, aligned.other_sql_changed),
                         ("aligned", True, "expressions[0].this", False))
        other_change = self.audit(old, "SELECT SUM(gross - refunds) AS net FROM sales", measure, ())
        self.assertEqual((other_change.status, other_change.quote_found, other_change.other_sql_changed),
                         ("aligned", False, True))

    def test_where_and_join_with_nulls_are_separate_sites(self):
        old = "SELECT COUNT(*) FROM a LEFT JOIN b ON a.id=b.id WHERE b.flag = 1"
        measure = "Evidence: include missing rows | Old: b.flag = 1 | Change: b.flag IS NULL"
        wrong_scope = self.audit(old, old.replace("a.id=b.id", "a.id=b.id AND b.flag IS NULL"), measure)
        self.assertEqual((wrong_scope.status, wrong_scope.reason, wrong_scope.location),
                         ("conflict", "replacement_at_different_site", "where.this"))
        same = self.audit(old, old.replace("FROM", "from"), measure)
        self.assertEqual((same.status, same.reason), ("conflict", "old_fragment_retained"))
        rewrite = self.audit(old, "SELECT COUNT(*) FROM a LEFT JOIN b ON a.id=b.id AND b.flag IS NULL", measure)
        self.assertEqual(rewrite.status, "abstain")

    def test_unique_nested_scope_and_duplicate_claim(self):
        old = "WITH sub AS (SELECT SUM(gross) AS n FROM sales) SELECT n FROM sub"
        measure = "Evidence: costs | Old: SUM(gross) | Change: SUM(gross - cost)"
        changed = self.audit(old, old.replace("SUM(gross)", "SUM(gross - cost)"), measure)
        self.assertEqual(changed.status, "aligned")
        self.assertTrue(changed.location.startswith("with_.expressions[0]"))
        duplicate = "SELECT SUM(gross), (SELECT SUM(gross) FROM other) FROM sales"
        ambiguous = self.audit(duplicate, duplicate.replace("SUM(gross)", "SUM(gross - cost)", 1), measure)
        self.assertEqual((ambiguous.status, ambiguous.reason), ("abstain", "ambiguous_old_fragment"))

    def test_order_and_limit_claim_and_apple_style_query_in_measure(self):
        old = "SELECT store_id AS store_id FROM stores ORDER BY revenue DESC, store_id DESC LIMIT 2"
        planned = "SELECT store_id FROM stores ORDER BY revenue DESC, store_id ASC LIMIT 2"
        measure = ("Evidence: smaller store ID | Old: ORDER BY revenue DESC, store_id DESC LIMIT 2 | "
                   "Change: ORDER BY revenue DESC, store_id ASC LIMIT 2")
        aligned = self.audit(old, old.replace("store_id DESC", "store_id ASC"), measure)
        self.assertEqual((aligned.status, aligned.location, aligned.other_sql_changed),
                         ("aligned", "limit+order", False))
        self.assertEqual(self.audit(old, old, measure).reason, "old_fragment_retained")
        divergent = self.audit(old, old, planned)
        self.assertEqual((divergent.status, divergent.reason),
                         ("conflict", "planned_order_differs_from_repeated_sql"))
        self.assertEqual(self.audit(old, old, planned.replace("stores", "other")).status, "abstain")

    def test_postgres_quoted_case_and_literal_case(self):
        old = """SELECT "Code" FROM devices WHERE status = 'r'"""
        measure = """Evidence: retired | Old: status = 'r' | Change: status = 'R'"""
        self.assertEqual(self.audit(old, old.replace("'r'", "'R'"), measure).status, "aligned")
        self.assertEqual(self.audit(old, old, measure).status, "conflict")
        quoted = """Evidence: code | Old: "code" | Change: "NewCode" """
        self.assertEqual(self.audit(old, old.replace("Code", "NewCode"), quoted).reason, "old_fragment_not_found")

    def test_abstains_on_prose_or_multiple_statements(self):
        old = "SELECT COUNT(*) FROM devices"
        prose = "Evidence: include retired | Old: COUNT(*) | Change: move condition to the join"
        self.assertEqual(self.audit(old, old, prose).status, "abstain")
        structured = "Evidence: include retired | Old: COUNT(*) | Change: COUNT(id)"
        self.assertEqual(self.audit(old, "SELECT COUNT(id) FROM devices; SELECT 1", structured).reason,
                         "unsupported_query")
