# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
import json
import unittest

from examples.sql_benchmark.bird_contract_agent import run_recovery_contract
from examples.sql_benchmark.bird_join_cardinality import AggregateGrain, TableFacts, UniqueKey
from examples.sql_benchmark.bird_tabular_postgres import (
    NativeResult,
    OutputColumn,
    OutputOrder,
    PostgresTabularAttestor,
    TabularScope,
)
from ontograph.model import digest


COLUMNS = (OutputColumn("job", 23), OutputColumn("month", 1082), OutputColumn("total", 1700))
KEY = UniqueKey(frozenset({"id"}))
TABLES = {
    ("costs",): TableFacts((KEY,), KEY.columns,
                          {"id": "integer", "job": "integer", "month": "date", "amount": "numeric"}),
    ("tags",): TableFacts((), frozenset(), {"cost_id": "integer", "label": "text"}),
}
SCOPE = TabularScope("test", "fixture", "costs_by_month", COLUMNS, (0, 1),
                     AggregateGrain(("costs",), ("id",), 2), order=(OutputOrder(0), OutputOrder(1)))
SQL = """SELECT c.job, c.month, SUM(c.amount) AS total
FROM costs c JOIN tags t ON c.id = t.cost_id
WHERE c.job <> 9 AND t.label = 'approved'
GROUP BY c.job, c.month ORDER BY 1, 2"""


class PostgresTabularTests(unittest.IsolatedAsyncioTestCase):
    def attestor(self, replies):
        remaining = iter(replies)
        statements = []

        def read(query):
            statements.append(query)
            response = next(remaining)
            if isinstance(response, Exception):
                raise response
            return response

        return PostgresTabularAttestor(SCOPE, TABLES, read), statements

    def test_repairs_a_witnessed_difference_and_keeps_scope(self):
        for changed in (True, False):
            with self.subTest(changed=changed):
                attestor, statements = self.attestor((NativeResult(COLUMNS), NativeResult(()),
                                                       NativeResult((), ((changed,),))))
                review = attestor.review(SQL)
                self.assertEqual(len(statements), 3)
                self.assertEqual(review.audit["reads"], 3)
                self.assertIn("GROUP BY og_0, og_1 HAVING COUNT(*) > 1", statements[1])
                self.assertEqual(2, statements[2].count("EXCEPT ALL"))
                if changed:
                    self.assertEqual(review.audit["decision"], "semijoin_repair")
                    self.assertIn("EXISTS(SELECT 1 FROM tags AS t", review.submitted_sql)
                    self.assertIn("c.id = t.cost_id", review.submitted_sql)
                    self.assertIn("c.job <> 9 AND t.label = 'approved'", review.submitted_sql)
                    self.assertIn("GROUP BY c.job, c.month ORDER BY 1, 2", review.submitted_sql)
                else:
                    self.assertEqual(review.submitted_sql, SQL)

    def test_keeps_the_original_on_shape_conflicts_and_reader_failures(self):
        wrong_types = (*COLUMNS[:2], OutputColumn("total", 701))
        for draft, replies, status in (
            (SQL, (NativeResult(wrong_types),), "contradicted"),
            (SQL.replace("ORDER BY 1, 2", "ORDER BY 1 DESC, 2"), (NativeResult(COLUMNS),), "contradicted"),
            (SQL, (NativeResult(COLUMNS), NativeResult((), ((1,),))), "contradicted"),
            (SQL, (TimeoutError("do not record this raw error"),), "unknown"),
            (SQL, (NativeResult(COLUMNS), NativeResult(()), NativeResult((), ((1,),))), "unknown"),
            (SQL.replace("SUM(c.amount)", "SUM(DISTINCT c.amount)"), (), "unknown"),
            (SQL.replace("SUM(c.amount)", "pg_sleep(1)"), (), "unknown"),
            (SQL.replace("FROM costs c", "FROM costs_copy c"), (), "unknown"),
        ):
            with self.subTest(draft=draft, replies=replies):
                attestor, statements = self.attestor(replies)
                review = attestor.review(draft)
                self.assertEqual(review.submitted_sql, draft)
                self.assertEqual(review.checks[-1].status, status)
                self.assertEqual(len(statements), len(replies))
                self.assertNotIn("do not record", str(review))

    async def test_native_gate_dispatches_once_and_is_scoped_to_the_episode(self):
        observations = {"get_schema": "", "get_all_column_meanings": "{}", "get_all_knowledge_definitions": "[]"}
        costs = dict(get_schema=1, get_all_column_meanings=1, get_all_knowledge_definitions=1,
                     submit_sql=3, execute_sql=1, ask_user=2)
        record = {"column_meanings_sha256": digest({}), "physical_columns": {},
                  "glossary": {"release": "test", "terms": []}}
        for task in (SCOPE.task, "another_task"):
            state = {"task_id": task, "user_query": "For each job and month, total the approved costs.",
                     "current_phase": 1, "initial_budget": 10, "budget_remaining": 10, "task_done": False}
            submitted = []
            attestor, probes = self.attestor((NativeResult(COLUMNS), NativeResult(()), NativeResult((), ((True,),))))

            async def tool(name, args):
                state["budget_remaining"] -= costs[name]
                if name in observations:
                    return observations[name]
                self.assertEqual(name, "submit_sql")
                self.assertEqual(len(probes), 3 if task == SCOPE.task else 0)
                submitted.append(args["sql"])
                state["task_done"] = True
                return "Phase 1 correct!"

            async def complete(_system, _prompt):
                return json.dumps({"action": "SUBMIT", "value": SQL})

            await run_recovery_contract(state, record, tool, complete, tool_costs=costs,
                                        p1_tabular_attestor=attestor, p1_zero_shot=False)
            self.assertEqual(len(submitted), 1)
            self.assertEqual(state["model_turns"], 1)
            self.assertEqual(state["budget_remaining"], 4)
            if task == SCOPE.task:
                self.assertIn("EXISTS", submitted[0])
                self.assertEqual(state["p1_tabular_attestation"]["decision"], "semijoin_repair")
            else:
                self.assertEqual(submitted[0], SQL)
                self.assertEqual(state["p1_tabular_attestation"], {"error": "binding_mismatch"})
