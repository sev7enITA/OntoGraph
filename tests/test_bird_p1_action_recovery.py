# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
import importlib.util
import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from examples.sql_benchmark import bird_contract_agent as contract
from ontograph.model import digest


COSTS = dict(get_schema=1, get_all_column_meanings=1, get_all_knowledge_definitions=1,
             ask_user=2, execute_sql=1, submit_sql=3)
INITIAL_SQL = "SELECT region, COUNT(*) FROM accounts GROUP BY region"
CORRECTED_SQL = "SELECT region, COUNT(*) FROM accounts WHERE active GROUP BY region"
SAMPLE = "region | count\n--------------\nNorth | 3"
REQUEST = "Count qualifying accounts by region."


def action(name, value):
    return json.dumps(dict(action=name, grain="", outputs="", measure="", value=value))


@unittest.skipUnless(importlib.util.find_spec("sqlglot"), "requires the benchmark SQL parser")
class P1ActionRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def episode(self, replies, *, budget=10, verdicts=None, phase=1, **options):
        state = dict(initial_budget=budget, budget_remaining=budget, current_phase=phase,
                     user_query=REQUEST, task_done=False)
        record = {"column_meanings_sha256": digest({}),
                  "physical_columns": ("accounts.region", "accounts.active"),
                  "glossary": {"release": "test", "terms": [
                      {"id": "qualifying", "term": "Qualifying account", "columns": ["accounts.active"],
                       "definition": "Accounts with active = true qualify."},
                  ]}}
        observations = {"get_schema": "CREATE TABLE accounts (region text, active boolean);",
                        "get_all_column_meanings": "{}",
                        "get_all_knowledge_definitions": json.dumps([
                            {"knowledge": "Qualifying accounts", "definition": "Filter active = true."},
                        ])}
        responses = iter(replies)
        verdicts = iter(verdicts or [contract.GENERIC_PHASE_ONE_REJECTION, "Phase 1 correct!"])
        calls, prompts = [], []

        async def tool(name, args):
            calls.append((name, args))
            state["budget_remaining"] -= COSTS[name]
            self.assertGreaterEqual(state["budget_remaining"], 0)
            if name == "submit_sql":
                verdict = next(verdicts)
                if verdict == "Phase 1 correct! Moving to Phase 2.":
                    state["current_phase"] = 2
                elif verdict.startswith("Phase 1 correct!"):
                    state["task_done"] = True
                return verdict
            if name == "execute_sql":
                return SAMPLE
            if name == "ask_user":
                return (contract.OUT_OF_SCOPE_REPLY if sum(call == "ask_user" for call, _ in calls) == 1
                        else "Count only active accounts.")
            return observations[name]

        async def complete(system, prompt):
            prompts.append((system, prompt))
            response = next(responses)
            if isinstance(response, Exception):
                raise response
            return response

        with (patch.dict(sys.modules, {"system_agent": SimpleNamespace(),
                                       "system_agent.callbacks": SimpleNamespace(TOOL_COSTS=COSTS)}),
              patch.object(contract, "prepare_projection", return_value=None)):
            await contract.run_recovery_contract(state, record, tool, complete, p1_zero_shot=False, **options)
        return state, calls, prompts

    async def test_recovers_a_synthetic_correct_submission_after_two_empty_replies(self):
        replies = [action("SUBMIT", INITIAL_SQL), "", "", action("SUBMIT", CORRECTED_SQL)]
        old, old_calls, old_prompts = await self.episode(replies, action_recovery=False)
        recovered, calls, prompts = await self.episode(replies)
        self.assertEqual(prompts[:-1], old_prompts)
        self.assertEqual(calls[:-1], old_calls)
        self.assertEqual(calls[-1], ("submit_sql", {"sql": CORRECTED_SQL}))
        self.assertEqual((old["model_turns"], old["budget_remaining"], old["task_done"]), (3, 3, False))
        self.assertEqual((recovered["model_turns"], recovered["budget_remaining"], recovered["task_done"]),
                         (4, 0, True))
        self.assertTrue(recovered["p1_action_recovery_attempted"])

        system, text = prompts[-1]
        wallet, payload = text.split("\n", 1)
        prompt = json.loads(payload)
        self.assertEqual(system, contract.P1_ACTION_RECOVERY_SYSTEM)
        self.assertIn("3 of 10 bird-coins", wallet)
        self.assertEqual(prompt["phase"], 1)
        self.assertEqual(prompt["allowed_actions"], ["SUBMIT"])
        self.assertEqual(prompt["request"], REQUEST)
        self.assertIn("active boolean", prompt["schema"])
        self.assertEqual(prompt["mapped_fields"][0]["columns"], ["accounts.active"])
        self.assertEqual(prompt["priority_definitions"][0]["formula"], "Filter active = true.")
        self.assertEqual(prompt["latest_rejection"]["submitted"], INITIAL_SQL)
        self.assertEqual(prompt["rejection_evidence"]["rejected_query_output_sample"], SAMPLE)
        self.assertLess(sum(map(len, prompts[-1])), sum(map(len, old_prompts[-1])))

    async def test_normal_actions_and_format_recovery_are_byte_identical(self):
        for normal_retry in ([], [""]):
            with self.subTest(normal_retry=normal_retry):
                replies = [action("SUBMIT", INITIAL_SQL), *normal_retry, action("SUBMIT", CORRECTED_SQL)]
                old = await self.episode(replies, action_recovery=False)
                new = await self.episode(replies)
                self.assertEqual(new, old)
                self.assertTrue(new[0]["task_done"])

    async def test_invalid_fallback_gets_no_tool_and_no_second_recovery(self):
        for reply in ("", action("SUBMIT", INITIAL_SQL), action("SUBMIT", "DELETE FROM accounts"),
                      action("ASK", "What qualifies?"), action("PROBE", "SELECT 1")):
            with self.subTest(reply=reply):
                state, calls, prompts = await self.episode([action("SUBMIT", INITIAL_SQL), "", "", reply])
                self.assertEqual(len(prompts), 4)
                self.assertTrue(state["p1_action_recovery_attempted"])
                self.assertFalse(state["task_done"])
                self.assertEqual(state["budget_remaining"], 3)
                self.assertEqual([name for name, _ in calls].count("submit_sql"), 1)
                self.assertNotIn("ask_user", [name for name, _ in calls])
                self.assertEqual([name for name, _ in calls].count("execute_sql"), 1)

    async def test_protected_ask_and_its_budget_still_apply_to_the_compact_reply(self):
        replies = [action("ASK", "Who qualifies?"), action("SUBMIT", INITIAL_SQL), "", "",
                   action("ASK", "What condition defines a qualifying account?"), action("SUBMIT", CORRECTED_SQL)]
        state, calls, prompts = await self.episode(replies, budget=14)
        wallet, payload = prompts[4][1].split("\n", 1)
        prompt = json.loads(payload)
        self.assertIn("5 of 14 bird-coins", wallet)
        self.assertEqual(prompt["allowed_actions"], ["SUBMIT", "ASK"])
        self.assertEqual(prompt["clarifications"], [{"asked": "Who qualifies?", "user": contract.OUT_OF_SCOPE_REPLY}])
        self.assertEqual(calls[-2][0], "ask_user")
        self.assertEqual(calls[-1], ("submit_sql", {"sql": CORRECTED_SQL}))
        self.assertTrue(state["task_done"])
        self.assertEqual(state["budget_remaining"], 0)

    async def test_no_recovery_before_rejection_after_other_errors_or_in_phase_two(self):
        cases = [
            (["", ""], {}),
            ([action("SUBMIT", INITIAL_SQL), "", ""],
             {"verdicts": ["SQL failed Phase 1. Error executing submitted SQL: invalid input"]}),
            ([action("SUBMIT", INITIAL_SQL), "", ""],
             {"verdicts": ["Phase 1 correct! Moving to Phase 2."]}),
            ([action("SUBMIT", INITIAL_SQL), "", "not JSON"], {}),
            ([action("SUBMIT", INITIAL_SQL), "not JSON", ""], {}),
        ]
        for replies, options in cases:
            with self.subTest(replies=replies, options=options):
                self.assertEqual(await self.episode(replies, budget=14, **options),
                                 await self.episode(replies, budget=14, action_recovery=False, **options))

    async def test_transport_error_is_not_an_empty_reply(self):
        with self.assertRaisesRegex(RuntimeError, "provider unavailable"):
            await self.episode([action("SUBMIT", INITIAL_SQL), "", RuntimeError("provider unavailable")])
