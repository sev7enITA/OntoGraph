# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
import importlib.util
import json
import unittest

from examples.sql_benchmark.bird_contract_agent import parse_action
from ontograph.sql_context import index_sql_columns


class ContractActionTests(unittest.TestCase):
    def test_action_requires_a_nonempty_string(self):
        for raw in ('{}', 'null', '[]', 'not json',
                    '{"action":"DROP","value":"x"}',
                    '{"action":"ASK","value":"  "}',
                    '{"action":"PROBE","value":2}'):
            with self.subTest(raw=raw):
                self.assertIsNone(parse_action(raw))
        self.assertEqual(parse_action(json.dumps({'action': 'SUBMIT', 'value': ' SELECT 1 '})),
                         ('SUBMIT', 'SELECT 1'))

    def test_recovery_reserves_the_next_submission(self):
        import asyncio
        from unittest.mock import AsyncMock
        from examples.sql_benchmark.bird_contract_agent import inspect_rejection

        tool = AsyncMock()
        costs = {"submit_sql": 3, "execute_sql": 1}
        result = asyncio.run(inspect_rejection({"budget_remaining": 3}, "Total?", "SELECT 1", tool, costs))
        self.assertEqual(result, (None, {}))
        tool.assert_not_awaited()

    @unittest.skipUnless(importlib.util.find_spec("sqlglot"), "requires the benchmark SQL parser")
    def test_float_request_preserves_the_requested_output_type(self):
        import asyncio
        from unittest.mock import AsyncMock
        from examples.sql_benchmark.bird_contract_agent import inspect_rejection

        tool = AsyncMock(return_value="rate\n----\n0.5")
        sql = "SELECT 0.5::float8 AS rate"
        costs = {"submit_sql": 3, "execute_sql": 1}
        revised, evidence = asyncio.run(inspect_rejection(
            {"budget_remaining": 4}, "Return a double precision rate", sql, tool, costs))
        self.assertIsNone(revised)
        self.assertIn("0.5", evidence["rejected_query_output_sample"])
        tool.assert_awaited_once_with("execute_sql", {"sql": sql})

    def test_multiple_terms_share_a_physical_column_in_the_same_release(self):
        terms = [
            dict(id='net_value', term='Net revenue', definition='Gross less returns', columns=['sales.net']),
            dict(id='tax_base', term='Tax base', definition='Net taxable sales', columns=['sales.net', 'tax.base'])
        ]
        result = index_sql_columns({'release': 'v2', 'terms': terms})
        self.assertEqual(result['release'], 'v2')
        self.assertEqual(list(result['columns']), ['sales.net', 'tax.base'])
        self.assertEqual([x['concept'] for x in result['columns']['sales.net']], ['net_value', 'tax_base'])
        self.assertEqual(result['columns']['tax.base'][0]['definition'], 'Net taxable sales')
        self.assertEqual(index_sql_columns({'release': 'v1', 'terms': []}), {'release': 'v1', 'columns': {}})
