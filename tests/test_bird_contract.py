# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
import asyncio
import importlib.util
import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from examples.sql_benchmark import bird_contract_agent as contract
from examples.sql_benchmark.bird_contract_agent import parse_action
from ontograph.model import digest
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

    def test_revision_metadata_is_advisory_for_all_allowed_actions(self):
        for action, value in (("SUBMIT", "SELECT 1"), ("ASK", "Which definition applies?"),
                              ("PROBE", "SELECT status FROM events")):
            for revision in (None, {}, {"source": "From the request", "clause": "SELECT",
                                        "before": "COUNT(*)", "after": "COUNT(DISTINCT id)"}):
                with self.subTest(action=action, revision=revision):
                    self.assertEqual(parse_action(json.dumps({"action": action, "value": value,
                                                             "revision": revision})), (action, value))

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


class FirstRejectionReviewTests(unittest.TestCase):
    def test_out_of_scope_ask_keeps_funds_for_clarifying_after_rejection(self):
        costs = dict(get_schema=1, get_all_column_meanings=1, get_all_knowledge_definitions=1,
                     submit_sql=3, execute_sql=1, ask_user=2)
        record = {"column_meanings_sha256": digest({}), "physical_columns": {},
                  "glossary": {"release": "test", "terms": []}}
        for start_budget, reply, expected_probes, expected_actions, remaining in (
            (14, contract.OUT_OF_SCOPE_REPLY, ["SELECT 1"], ["SUBMIT", "ASK"], 0),
            (13, contract.OUT_OF_SCOPE_REPLY, [], ["SUBMIT", "ASK"], 0),
            (12, contract.OUT_OF_SCOPE_REPLY, ["type probe"], ["SUBMIT"], 0),
            (17, contract.OUT_OF_SCOPE_REPLY, ["type probe", "SELECT 1"], ["SUBMIT", "ASK"], 2),
            (14, "Include the active accounts only.", ["type probe", "SELECT 1"], ["SUBMIT", "PROBE"], 1),
        ):
            with self.subTest(budget=start_budget, reply=reply):
                state = dict(initial_budget=start_budget, budget_remaining=start_budget, current_phase=1,
                             user_query="Count qualifying accounts", task_done=False)
                submitted, probes, asks, prompts = [], [], [], []

                async def tool(action, args):
                    state["budget_remaining"] -= costs[action]
                    self.assertGreaterEqual(state["budget_remaining"], 0)
                    if action == "ask_user":
                        asks.append(args["question"])
                        return reply if len(asks) == 1 else "Include the active accounts only."
                    if action == "execute_sql":
                        probes.append(args["sql"])
                        return "count\n-----\n1"
                    if action == "submit_sql":
                        submitted.append(args["sql"])
                        if len(submitted) == 1:
                            return contract.GENERIC_PHASE_ONE_REJECTION
                        state["task_done"] = True
                        return "Phase 1 correct!"
                    return {"get_schema": "", "get_all_column_meanings": "{}",
                            "get_all_knowledge_definitions": "[]"}[action]

                async def complete(_system, prompt):
                    prompts.append(json.loads(prompt.split("\n", 1)[1]))
                    if not asks:
                        return json.dumps({"action": "ASK", "value": "Which category counts?"})
                    if not submitted:
                        return json.dumps({"action": "SUBMIT", "value": "SELECT 1"})
                    if len(asks) == 1 and "ASK" in prompts[-1]["allowed_actions"]:
                        return json.dumps({"action": "ASK", "value": "What defines a qualifying account?"})
                    return json.dumps({"action": "SUBMIT", "value": "SELECT 2"})

                with (patch.dict(sys.modules, {"system_agent": SimpleNamespace(),
                                               "system_agent.callbacks": SimpleNamespace(TOOL_COSTS=costs)}),
                      patch.object(contract, "physical_identifiers", side_effect=lambda sql, _: sql),
                      patch.object(contract, "prepare_projection", return_value=(None, "type probe")),
                      patch.object(contract, "after_observation", side_effect=lambda sql, _: sql)):
                    asyncio.run(contract.run_recovery_contract(state, record, tool, complete, p1_zero_shot=False))

                protected = "ASK" in expected_actions
                self.assertEqual(prompts[2]["allowed_actions"], expected_actions)
                self.assertEqual(probes, expected_probes)
                self.assertEqual(submitted, ["SELECT 1", "SELECT 2"])
                self.assertEqual(len(asks), 2 if protected else 1)
                self.assertEqual(state["budget_remaining"], remaining)
                self.assertEqual(any(contract.UNANSWERED_CLARIFICATION_REVIEW in item.get("revision", "")
                                     for item in prompts[2]["history"]), protected)

    @unittest.skipUnless(importlib.util.find_spec("sqlglot"), "requires the benchmark SQL parser")
    def test_submit_only_one_retry_after_paired_selection(self):
        from examples.sql_benchmark.bird_join_cardinality import AggregateGrain, AggregateRepair, JoinAudit, Witness
        from examples.sql_benchmark.bird_retry_selection import RetrySelection

        costs = dict(get_schema=1, get_all_column_meanings=1, get_all_knowledge_definitions=1,
                     submit_sql=3, execute_sql=1, ask_user=2)
        record = {"column_meanings_sha256": digest({}), "physical_columns": {},
                  "glossary": {"release": "test", "terms": []}}
        rejected, standard, alternate = "SELECT 1", "SELECT 2", "SELECT 3"
        generic = contract.GENERIC_PHASE_ONE_REJECTION
        finding = JoinAudit("finding", "fanout_changes_aggregate", Witness(1, 2, True),
                            AggregateGrain(("orders",), ("id",)), AggregateRepair((), alternate))

        for outcome, expected in ((RetrySelection("per_aggregate", "only_per_aggregate_verified", 2), alternate),
                                  (RuntimeError("witness unavailable"), standard)):
            with self.subTest(outcome=outcome):
                state = dict(initial_budget=13, budget_remaining=13, current_phase=1,
                             user_query="Sum orders by identity", task_done=False)
                submitted, prompts = [], []
                select = Mock(side_effect=outcome if isinstance(outcome, Exception) else None, return_value=outcome)

                async def tool(action, args):
                    state["budget_remaining"] -= costs[action]
                    if action == "execute_sql":
                        return "count\n-----\n1"
                    if action == "submit_sql":
                        submitted.append(args["sql"])
                        if len(submitted) == 1:
                            return generic
                        state["task_done"] = True
                        return "Phase 1 correct!"
                    return {"get_schema": "", "get_all_column_meanings": "{}",
                            "get_all_knowledge_definitions": "[]"}[action]

                async def complete(_system, prompt):
                    prompts.append(prompt)
                    return json.dumps({"action": "SUBMIT", "value": (rejected, standard, alternate)[len(prompts)-1]})

                def observe(_question, sql):
                    return finding if sql == rejected else JoinAudit("clear", "no_duplicate_contribution")

                with patch.dict(sys.modules, {"system_agent": SimpleNamespace(),
                                              "system_agent.callbacks": SimpleNamespace(TOOL_COSTS=costs)}):
                    asyncio.run(contract.run_recovery_contract(state, record, tool, complete, join_observer=observe,
                                                               join_feedback=True, retry_selector=select,
                                                               p1_zero_shot=False))
                select.assert_called_once_with(state["user_query"], standard, alternate)
                self.assertEqual((submitted, state["budget_remaining"], state["model_turns"]),
                                 ([rejected, expected], 2, 3))
                self.assertNotIn("aggregate_grain_plan", prompts[1])
                self.assertIn("aggregate_grain_plan", prompts[2])

    @unittest.skipUnless(importlib.util.find_spec("sqlglot"), "requires the benchmark SQL parser")
    def test_join_observation_leaves_both_submissions_and_budget_intact(self):
        from examples.sql_benchmark.bird_join_cardinality import JoinAudit, Witness

        costs = dict(get_schema=1, get_all_column_meanings=1, get_all_knowledge_definitions=1,
                     submit_sql=3, execute_sql=1, ask_user=2)
        record = {"column_meanings_sha256": digest({}), "physical_columns": {},
                  "glossary": {"release": "test", "terms": []}}
        candidate = "SELECT SUM(o.amount) FROM orders o JOIN tags t USING (id)"
        follow_up = "SELECT COUNT(*) FROM orders"

        for result in (JoinAudit("finding", "fanout_changes_aggregate", Witness(1, 2, True)),
                       RuntimeError("unavailable")):
            with self.subTest(result=result):
                state = dict(initial_budget=12, budget_remaining=12, current_phase=1,
                             user_query="Sum the orders", task_done=False)
                submitted = []
                observe = Mock(side_effect=result if isinstance(result, Exception) else None, return_value=result)

                async def tool(action, args):
                    state["budget_remaining"] -= costs[action]
                    if action == "submit_sql":
                        submitted.append(args["sql"])
                        if state["current_phase"] == 1:
                            state["current_phase"] = 2
                            return "Phase 1 correct! Moving to Phase 2."
                        state["task_done"] = True
                        return "Phase 2 correct!"
                    return {"get_schema": "", "get_all_column_meanings": "{}",
                            "get_all_knowledge_definitions": "[]"}[action]

                async def complete(_system, _prompt):
                    return json.dumps({"action": "SUBMIT", "value": candidate if not submitted else follow_up})

                with patch.dict(sys.modules, {"system_agent": SimpleNamespace(),
                                              "system_agent.callbacks": SimpleNamespace(TOOL_COSTS=costs)}):
                    asyncio.run(contract.run_recovery_contract(state, record, tool, complete, join_observer=observe,
                                                               p1_zero_shot=False))
                observe.assert_called_once_with("Sum the orders", candidate)
                self.assertEqual((submitted, state["budget_remaining"]), ([candidate, follow_up], 3))
                if isinstance(result, Exception):
                    self.assertNotIn("p1_join_cardinality_findings", state)
                    self.assertEqual(state["p1_join_cardinality_errors"], 1)
                else:
                    self.assertEqual(state["p1_join_cardinality_findings"][0]["sql_digest"], digest(candidate))

    def test_only_first_unresolved_generic_rejection_changes_the_next_prompt(self):
        generic = contract.GENERIC_PHASE_ONE_REJECTION + "\nBudget remaining: 15 bird-coins"
        technical = "SQL failed Phase 1. Error executing submitted SQL: invalid input"
        passed = "Phase 1 correct! Moving to Phase 2."
        numeric = "SELECT CAST(1 AS numeric)"
        sample = {"rejected_query_output_sample": "total\n1", "revision": "Old reminder"}
        rows = {**sample, "rejected_query_output_sample": "total\n-----\n1"}
        flat_rows = {**sample, "rejected_query_output_sample": "total | label ------------- 1 | ready..."}
        empty_result = {**sample, "rejected_query_output_sample": "Query executed, empty result set."}
        broken_sample = {**sample, "rejected_query_output_sample": "SQL Error: invalid input"}
        cases = (
            ("sample", generic, (None, sample), None, True, 18),
            ("sample with empty generation", generic, (None, sample), None, True, 18),
            ("sample table", generic, (None, rows), None, True, 18),
            ("sample table flattened", generic, (None, flat_rows), None, True, 18),
            ("sample table with fanout", generic, (None, rows), None, True, 18),
            ("sample table with aggregate plan", generic, (None, rows), None, True, 18),
            ("sample table with metadata", generic, (None, rows), None, True, 18),
            ("sample table with empty generation", generic, (None, rows), None, True, 18),
            ("empty result", generic, (None, empty_result), None, True, 18),
            ("failed sample", generic, (None, broken_sample), None, True, 18),
            ("only one submission remains", generic, (None, {}), None, True, 9),
            ("numeric repair rejected", generic, (numeric, {}), generic, True, 18),
            ("numeric repair replaces diagnosed SQL", generic, (numeric, {}), generic, True, 18),
            ("numeric repair passed", generic, (numeric, {}), passed, False, 18),
            ("numeric repair execution error", generic, (numeric, {}), technical, False, 18),
            ("execution error", technical, (None, rows), None, False, 18),
            ("first submission passed", passed, (None, {}), None, False, 18),
        )
        costs = dict(get_schema=1, get_all_column_meanings=1, get_all_knowledge_definitions=1,
                     submit_sql=3, execute_sql=1, ask_user=2)
        record = {"column_meanings_sha256": digest({}), "physical_columns": {},
                  "glossary": {"release": "test", "terms": []}}
        for name, first, inspection, auto, expected, budget in cases:
            with self.subTest(name=name):
                state = dict(initial_budget=budget, budget_remaining=budget, current_phase=1,
                             user_query="Return the total", task_done=False)
                verdicts = iter([first, *([auto] if auto else []), generic.replace("Phase 1", "Phase 2")
                                 if passed in (first, auto) else generic, generic])
                prompts = []

                async def tool(action, args):
                    state["budget_remaining"] -= costs[action]
                    if action == "submit_sql":
                        observation = next(verdicts, generic)
                        if observation == passed:
                            state["current_phase"] = 2
                        return observation
                    return {"get_schema": "", "get_all_column_meanings": "{}",
                            "get_all_knowledge_definitions": "[]"}[action]

                async def complete(system, prompt):
                    prompts.append(json.loads(prompt.split("\n", 1)[1]))
                    if name.endswith("with empty generation") and len(prompts) == 2:
                        return ""
                    response = {"action": "SUBMIT", "value": f"SELECT {len(prompts)}"}
                    if name.endswith("with metadata") and len(prompts) == 2:
                        response["measure"] = 'Evidence: "total" | Old: 1 | Change: 2'
                    return json.dumps(response)

                with (patch.dict(sys.modules, {"system_agent": SimpleNamespace(),
                                               "system_agent.callbacks": SimpleNamespace(TOOL_COSTS=costs)}),
                      patch.object(contract, "physical_identifiers", side_effect=lambda sql, _: sql),
                      patch.object(contract, "inspect_rejection", new=AsyncMock(return_value=inspection))
                      as inspect):
                    options = {}
                    if name in {"sample table with fanout", "numeric repair replaces diagnosed SQL",
                                "sample table with aggregate plan"}:
                        from examples.sql_benchmark.bird_join_cardinality import (
                            AggregateGrain, AggregateOutput, AggregateRepair, JoinAudit, Witness,
                        )

                        plan = AggregateRepair((AggregateOutput(1, ("orders",), ("id",), "SUM(amount)"),),
                                               "SELECT SUM(amount) FROM orders")
                        finding = JoinAudit("finding", "fanout_changes_aggregate", Witness(2, 3, True),
                                            AggregateGrain(("orders",), ("id",)),
                                            plan if name.endswith("with aggregate plan") else None)
                        options = {"join_feedback": True,
                                   "join_observer": lambda _, sql: finding if sql == "SELECT 1"
                                   else JoinAudit("clear", "no_duplicate_contribution")}
                    asyncio.run(contract.run_recovery_contract(state, record, tool, complete,
                                                               p1_zero_shot=False, **options))
                self.assertEqual(inspect.await_count, int(first != passed))
                if name.endswith("with metadata"):
                    self.assertEqual(state.get("first_p1_revision"),
                                     {"source": "total", "clause": "SELECT", "before": "1", "after": "2"})
                else:
                    self.assertNotIn("first_p1_revision", state)
                reviews = {contract.FIRST_REJECTION_REVIEW, contract.TARGETED_REJECTION_REVIEW}
                grain_suffix = " " + contract.AGGREGATE_GRAIN_REVIEW
                review_suffix = " " + contract.FANOUT_REVIEW
                reviewed = [(i, item["revision"].removesuffix(grain_suffix).removesuffix(review_suffix))
                            for i, prompt in enumerate(prompts) for item in prompt["history"]
                            if item.get("revision", "").removesuffix(grain_suffix).removesuffix(review_suffix)
                            in reviews]
                payloads = [(i, item["confirmed_join_fanout"]) for i, prompt in enumerate(prompts)
                            for item in prompt["history"] if "confirmed_join_fanout" in item]
                if name == "sample table with fanout":
                    self.assertEqual(payloads, [(1, {"output_position": 1, "grain_relation": ["orders"],
                                                     "grain_key": ["id"], "duplicated_keys": 2,
                                                     "max_multiplicity": 3})])
                elif name == "sample table with aggregate plan":
                    self.assertEqual(len(payloads), 1)
                    self.assertEqual(payloads[0][0], 1)
                    self.assertEqual(payloads[0][1]["aggregate_grain_plan"]["candidate_sql"],
                                     "SELECT SUM(amount) FROM orders")
                else:
                    self.assertEqual(payloads, [])
                expected_revision = (contract.TARGETED_REJECTION_REVIEW if name.startswith("sample table")
                                     or name == "empty result" else contract.FIRST_REJECTION_REVIEW)
                expected_reviews = [(1, expected_revision)] if expected else []
                if name.endswith("with empty generation"):
                    expected_reviews.append((2, expected_revision))
                    self.assertIn("format", prompts[2]["history"][-1])
                    self.assertIn(inspection[1], prompts[3]["history"])
                self.assertEqual(reviewed, expected_reviews)
                self.assertEqual(prompts[0]["history"], [])
                if budget == 9:
                    self.assertEqual(prompts[1]["allowed_actions"], ["SUBMIT"])
                if name == "sample":
                    self.assertEqual(prompts[1]["history"][-1]["rejected_query_output_sample"], "total\n1")
                    self.assertIn(sample, prompts[2]["history"])
                if name == "sample table":
                    self.assertEqual(prompts[1]["history"][-1]["rejected_query_output_sample"], rows[
                        "rejected_query_output_sample"])
                    self.assertIn(rows, prompts[2]["history"])
