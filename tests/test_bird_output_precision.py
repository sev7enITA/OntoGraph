# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
import unittest

from examples.sql_benchmark.bird_output_precision import decimal_output_sql, output_type_probe

try:
    import sqlglot
except ImportError:
    sqlglot = None


@unittest.skipUnless(sqlglot, "requires the benchmark SQL parser")
class OutputTypeRetryTests(unittest.TestCase):
    def test_only_float_projection_changes(self):
        statement, probe = output_type_probe(
            'SELECT name, AVG(price::real) AS "Mean" FROM sales GROUP BY name ORDER BY "Mean"'
        )
        self.assertIn("ON FALSE", probe)
        revised = decimal_output_sql(statement, ["text", "real"])
        parsed = sqlglot.parse_one(revised, read="postgres")
        self.assertEqual(parsed.selects[0], statement.selects[0])
        self.assertEqual(parsed.selects[1].alias, "Mean")
        self.assertEqual(parsed.selects[1].this.this, statement.selects[1].this)
        self.assertEqual(parsed.args["order"], statement.args["order"])
        self.assertIsNone(decimal_output_sql(statement, ["numeric", "text"]))
        self.assertIsNone(decimal_output_sql(statement, ["real"]))

    def test_column_names_and_uninspectable_projections(self):
        statement, _ = output_type_probe('SELECT "Reading" FROM invoices')
        converted = sqlglot.parse_one(decimal_output_sql(statement, ["double precision"]), read="postgres")
        self.assertEqual(converted.selects[0].alias, "Reading")
        self.assertIsNone(output_type_probe("SELECT * FROM invoices"))
        self.assertIsNone(output_type_probe("SELECT 1; SELECT 2"))
