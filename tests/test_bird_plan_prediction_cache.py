# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import unittest

from examples.sql_benchmark.bird_plan_sql import cached_plan_catalog, plan_prediction_scope


SCHEMA = 'CREATE TABLE sales (id INTEGER PRIMARY KEY, amount NUMERIC);'
PAID = {
    "demo|sales|id": "Primary key.",
    "demo|sales|amount": "Monetary amount.",
}
DEFINITIONS = [{"knowledge": "Amount", "definition": "Monetary amount."}]
RECORD = {"glossary": {"release": "a" * 64, "terms": []}, "physical_columns": ("sales.id", "sales.amount")}
NAMESPACE = "fixture.sales"


class CatalogPredictionCacheTests(unittest.TestCase):
    def test_exact_metadata_reuses_read_only_index_despite_new_preview_rows(self):
        initial = SCHEMA + "\nFirst 3 rows:\n  id | amount\n 1 | 10"
        updated = SCHEMA + "\nFirst 3 rows:\n  id | amount\n 2 | 100"
        first_scope = plan_prediction_scope(NAMESPACE, RECORD, initial, PAID, DEFINITIONS)
        second_scope = plan_prediction_scope(NAMESPACE, RECORD, updated, PAID, DEFINITIONS)
        self.assertEqual(first_scope, second_scope)
        index = cached_plan_catalog(first_scope, initial, PAID, RECORD["physical_columns"])
        self.assertIs(index, cached_plan_catalog(second_scope, updated, PAID, RECORD["physical_columns"]))
        with self.assertRaises(TypeError):
            index.fields["sales.amount"] = index.fields["sales.id"]

    def test_catalog_cache_does_not_share_across_release_authority_or_metadata(self):
        scope = plan_prediction_scope(NAMESPACE, RECORD, SCHEMA, PAID, DEFINITIONS)
        original = cached_plan_catalog(scope, SCHEMA, PAID, RECORD["physical_columns"])
        for namespace, record, schema, paid, definitions in (
            ("other.sales", RECORD, SCHEMA, PAID, DEFINITIONS),
            (NAMESPACE, {**RECORD, "physical_columns": ("sales.id",)}, SCHEMA, PAID, DEFINITIONS),
            (NAMESPACE, {**RECORD, "glossary": {**RECORD["glossary"], "release": "b" * 64}},
             SCHEMA, PAID, DEFINITIONS),
            (NAMESPACE, RECORD, SCHEMA.replace("NUMERIC", "TEXT"), PAID, DEFINITIONS),
            (NAMESPACE, RECORD, SCHEMA, {**PAID, "demo|sales|amount": "Amount in another currency."}, DEFINITIONS),
            (NAMESPACE, RECORD, SCHEMA, PAID, [{"knowledge": "Amount", "definition": "Refundable amount."}]),
        ):
            with self.subTest(namespace=namespace, authority=record):
                changed = plan_prediction_scope(namespace, record, schema, paid, definitions)
                self.assertNotEqual(scope, changed)
                self.assertIsNot(original, cached_plan_catalog(changed, schema, paid, record["physical_columns"]))


    def test_column_grants_remove_fields_even_when_their_meanings_are_available(self):
        record = {**RECORD, "physical_columns": ("sales.id",)}
        scope = plan_prediction_scope(NAMESPACE, record, SCHEMA, PAID, DEFINITIONS)
        index = cached_plan_catalog(scope, SCHEMA, PAID, record["physical_columns"])
        self.assertEqual(set(index.fields), {"sales.id"})
