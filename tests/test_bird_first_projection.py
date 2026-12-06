# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
import importlib.util
import unittest

from examples.sql_benchmark.bird_first_projection import after_observation, prepare_projection


@unittest.skipUnless(importlib.util.find_spec("sqlglot"), "SQLGlot required for the BIRD research adapter")
class FirstProjectionTests(unittest.TestCase):
    def test_requires_named_output_and_reserves_submission(self):
        self.assertIsNone(prepare_projection("SELECT * FROM readings", "Show the readings.", 5))
        self.assertIsNone(prepare_projection("SELECT 1", "Show one.", 3.5))
        self.assertIsNone(prepare_projection("SELECT 1", "Return the result as double precision.", 5))
        self.assertIsNone(prepare_projection("DELETE FROM readings", "Show the readings.", 5))
        self.assertIsNotNone(prepare_projection("SELECT 1 AS reading", "Show one.", 4))

    def test_wraps_output_after_arithmetic_and_preserves_order(self):
        original = "SELECT device, avg(value) AS rate FROM devices GROUP BY device ORDER BY rate DESC"
        self.assertEqual(after_observation(original, "SQL Error"), original)
        self.assertEqual(after_observation(original, "output_types\n------------\ntext|numeric"), original)
        revised = after_observation(original, "output_types\n------------\ntext|double precision")
        self.assertIn("CAST(AVG(value) AS DECIMAL) AS rate", revised)
        self.assertIn("ORDER BY rate DESC", revised)
