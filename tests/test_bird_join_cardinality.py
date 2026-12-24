# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
import importlib.util
import unittest


@unittest.skipUnless(importlib.util.find_spec("sqlglot"), "requires the benchmark SQL parser")
class JoinCardinalityTests(unittest.TestCase):
    def setUp(self):
        from examples.sql_benchmark.bird_join_cardinality import AggregateGrain, TableFacts, UniqueKey

        self.key = UniqueKey
        self.facts = TableFacts
        self.grain = AggregateGrain(("orders",), ("id",))
        pk = UniqueKey(frozenset({"id"}))
        self.tables = {("orders",): TableFacts((pk,), pk.columns,
                                             {"id": "integer", "amount": "numeric", "tenant_id": "integer"})}

    def audit(self, sql, observe=None):
        from examples.sql_benchmark.bird_join_cardinality import audit_join_cardinality

        return audit_join_cardinality(sql, self.grain, self.tables, observe)

    def test_requires_data_to_find_a_changed_sum(self):
        from examples.sql_benchmark.bird_join_cardinality import Witness

        sql = "SELECT SUM(o.amount) FROM orders o LEFT JOIN tags t ON o.id=t.order_id WHERE t.label='promo'"
        self.assertEqual(self.audit(sql).reason, "local_witness_required")
        statements = []

        def observe(query):
            statements.append(query)
            return Witness(1, 2, True)

        result = self.audit(sql, observe)
        self.assertEqual((result.status, result.reason), ("finding", "fanout_changes_aggregate"))
        self.assertEqual(len(statements), 1)
        self.assertIn("LEFT JOIN", statements[0])
        self.assertIn("t.label = 'promo'", statements[0])
        self.assertIn("o.amount IS NULL", statements[0])
        self.assertEqual(self.audit(sql, lambda _: Witness(1, 2, False)).status, "clear")
        self.assertEqual(self.audit(sql, lambda _: Witness(1, 1, True)).reason, "invalid_local_witness")

    def test_nullable_unique_key_proves_equality_but_not_null_safe_equality(self):
        right_key = self.key(frozenset({"order_id"}))
        self.tables[("tags",)] = self.facts((right_key,), frozenset(), {"order_id": "integer"})
        query = "SELECT COUNT(*) FROM orders o LEFT JOIN tags t ON o.id {} t.order_id"
        self.assertEqual(self.audit(query.format("=")).reason, "right_join_key_is_unique")
        self.assertEqual(self.audit(query.format("IS NOT DISTINCT FROM")).reason, "local_witness_required")
        self.tables[("tags",)] = self.facts((self.key(right_key.columns, nulls_not_distinct=True),), frozenset(),
                                          {"order_id": "integer"})
        self.assertEqual(self.audit(query.format("IS NOT DISTINCT FROM")).reason, "right_join_key_is_unique")

    def test_composite_key_requires_all_columns_and_conjunction(self):
        self.tables[("tags",)] = self.facts((self.key(frozenset({"tenant_id", "order_id"})),), frozenset(),
                                          {"tenant_id": "integer", "order_id": "integer"})
        prefix = "SELECT COUNT(*) FROM orders o JOIN tags t ON "
        self.assertEqual(self.audit(prefix + "o.id=t.order_id AND o.tenant_id=t.tenant_id").reason,
                         "right_join_key_is_unique")
        self.assertEqual(self.audit(prefix + "o.id=t.order_id").reason, "local_witness_required")
        self.assertEqual(self.audit(prefix + "o.id=t.order_id OR o.tenant_id=t.tenant_id").reason,
                         "unsupported_join_predicate")

    def test_incompatible_comparison_types_do_not_prove_uniqueness(self):
        right_key = self.key(frozenset({"order_id"}))
        self.tables[("tags",)] = self.facts((right_key,), frozenset(), {"order_id": "double precision"})
        sql = "SELECT COUNT(*) FROM orders o JOIN tags t ON o.id=t.order_id"
        self.assertEqual(self.audit(sql).reason, "local_witness_required")

    def test_confirmed_fanout_drafts_one_branch_per_declared_output_grain(self):
        from examples.sql_benchmark.bird_join_cardinality import AggregateGrain, Witness, audit_join_cardinality

        tag_key = self.key(frozenset({"tag_id"}))
        self.tables[("tags",)] = self.facts((tag_key,), tag_key.columns,
                                          {"tag_id": "integer", "order_id": "integer"})
        child = AggregateGrain(("tags",), ("tag_id",), 1)
        query = ('SELECT SUM(o.amount) AS "Order amount", COUNT(t.tag_id) AS tags '
                 'FROM orders o LEFT JOIN tags t ON o.id=t.order_id WHERE o.tenant_id=1')

        def verify(sql=query, grains=(child, self.grain), witness=Witness(1, 2, True)):
            return audit_join_cardinality(sql, self.grain, self.tables, lambda _: witness, aggregate_grains=grains)

        result = verify()
        self.assertEqual(result.status, "finding")
        draft = result.aggregate_repair
        self.assertEqual([(o.output_position, o.grain_key) for o in draft.outputs], [(1, ("id",)), (2, ("tag_id",))])
        self.assertIn("SELECT DISTINCT key_0_0, value_0", draft.candidate_sql)
        self.assertIn("SELECT DISTINCT key_1_0, value_1", draft.candidate_sql)
        self.assertIn('AS "Order amount"', draft.candidate_sql)
        self.assertIn("LEFT JOIN", draft.candidate_sql)
        self.assertIn("WHERE o.tenant_id = 1", draft.candidate_sql)
        self.assertIsNone(verify(grains=(self.grain,)).aggregate_repair)
        self.assertIsNone(verify(sql=query.replace("COUNT(t.tag_id)", "COUNT(*)")).aggregate_repair)
        self.assertIsNone(verify(witness=Witness(1, 2, False)).aggregate_repair)
        wrong_key = AggregateGrain(("tags",), ("order_id",), 1)
        self.assertIsNone(verify(grains=(self.grain, wrong_key)).aggregate_repair)

    def test_duplicate_insensitive_and_out_of_scope_queries_do_not_warn(self):
        def unexpected(_):
            self.fail("A witness must not run for this query")

        prefix = " FROM orders o JOIN tags t ON o.id=t.order_id"
        for expression, message in (("COUNT(DISTINCT o.id)", "duplicate_insensitive_aggregate"),
                                    ("MIN(o.amount)", "duplicate_insensitive_aggregate"),
                                    ("AVG(o.amount)", "unsupported_aggregate"),
                                    ("COUNT(t.order_id)", "unverified_aggregate_input")):
            with self.subTest(expression=expression):
                result = self.audit("SELECT " + expression + prefix, unexpected)
                self.assertNotEqual(result.status, "finding")
                self.assertEqual(result.reason, message)
        self.assertEqual(self.audit("SELECT COUNT(*)" + prefix + " GROUP BY o.id", unexpected).status, "abstain")
        self.assertEqual(self.audit("SELECT COUNT(*)" + prefix + " WHERE random() > 0", unexpected).status,
                         "abstain")
