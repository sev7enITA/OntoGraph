# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from examples.sql_benchmark import bird_contract_agent as contract
from ontograph.model import digest


class Completion(str):
    def __new__(cls, content, finish_reason):
        response = super().__new__(cls, content)
        response.finish_reason = finish_reason
        return response


def action(name, value, finish_reason="stop"):
    return Completion(json.dumps({"action": name, "value": value}), finish_reason)


class FirstTruncationPilotTests(unittest.IsolatedAsyncioTestCase):
    async def episode(self, responses, *, arm=None, phase=1, initial_budget=12,
                      reject_count=0, stop_on=None, use_recovery=True,
                      ask_reply=contract.OUT_OF_SCOPE_REPLY):
        costs = dict(get_schema=1, get_all_column_meanings=1, get_all_knowledge_definitions=1,
                     ask_user=2, execute_sql=1, submit_sql=3)
        observations = {"get_schema": "", "get_all_column_meanings": "{}",
                        "get_all_knowledge_definitions": "[]"}
        state = dict(initial_budget=initial_budget, budget_remaining=initial_budget,
                     current_phase=phase, user_query="List the qualifying numbers", task_done=False)
        record = {"column_meanings_sha256": digest({}), "physical_columns": {},
                  "glossary": {"release": "test", "terms": []}}
        prompts, calls = [], []
        recorded = iter(responses)
        submissions = 0

        async def tool(name, args):
            nonlocal submissions
            calls.append((name, args))
            self.assertGreaterEqual(state["budget_remaining"], costs[name])
            state["budget_remaining"] -= costs[name]
            if name in observations:
                return observations[name]
            if name == "submit_sql":
                submissions += 1
                if submissions <= reject_count:
                    return contract.GENERIC_PHASE_ONE_REJECTION
                state["task_done"] = True
                return "Phase 1 correct!"
            if stop_on == (name, args.get("question", args.get("sql"))):
                state["task_done"] = True
            if name == "ask_user":
                return ask_reply
            return "Query executed, empty result set."

        async def complete(system, prompt):
            prompts.append((system, prompt))
            reply = next(recorded)
            if isinstance(reply, Exception):
                raise reply
            return reply

        entry = contract.run_recovery_contract if use_recovery else contract.run_contract
        with (patch.dict(sys.modules, {"system_agent": SimpleNamespace(),
                                       "system_agent.callbacks": SimpleNamespace(TOOL_COSTS=costs)}),
              patch.object(contract, "physical_identifiers", side_effect=lambda sql, _: sql),
              patch.object(contract, "readonly_query", side_effect=lambda sql: sql.startswith("SELECT ")),
              patch.object(contract, "prepare_projection", return_value=None)):
            if arm is None:
                await entry(state, record, tool, complete, p1_zero_shot=False)
            else:
                await entry(state, record, tool, complete, p1_truncation_pilot=arm)
        return state, prompts, calls

    async def test_first_p1_retry_changes_only_the_compact_system_instruction(self):
        responses = (Completion('{"action":', "length"), action("SUBMIT", "SELECT 1"))
        generic, generic_prompts, generic_calls = await self.episode(responses, arm="generic")
        compact, compact_prompts, compact_calls = await self.episode(responses, arm="compact")
        _, legacy_prompts, legacy_calls = await self.episode(responses)
        self.assertEqual(generic_prompts, legacy_prompts)
        self.assertEqual(generic_calls, legacy_calls)
        self.assertEqual(generic_calls, compact_calls)
        self.assertEqual(generic_prompts[0], compact_prompts[0])
        self.assertEqual(generic_prompts[1][1], compact_prompts[1][1])
        self.assertTrue(compact_prompts[1][0].startswith(contract.P1_TRUNCATION_COMPACT_SYSTEM))
        for arm, state in (("generic", generic), ("compact", compact)):
            with self.subTest(arm=arm):
                self.assertEqual(state["model_turns"], 2)
                self.assertEqual(state["p1_truncation_pilot"], {
                    "arm": arm, "trigger": "length", "slot": "existing_format_retry",
                    "trigger_turn": 1, "retry_turn": 2, "dispatched_action": "SUBMIT",
                })

    async def test_legal_actions_dispatch_even_with_length_metadata(self):
        for name, value, expected_tool in (
            ("ASK", "Which status?", "ask_user"),
            ("PROBE", "SELECT 1", "execute_sql"),
            ("SUBMIT", "SELECT 1", "submit_sql"),
        ):
            with self.subTest(action=name):
                state, prompts, calls = await self.episode(
                    (action(name, value, "length"),), arm="compact", stop_on=(expected_tool, value))
                self.assertEqual(calls[-1][0], expected_tool)
                self.assertEqual(len(prompts), 1)
                self.assertNotIn("p1_truncation_pilot", state)

    async def test_retry_can_dispatch_a_permitted_exploration_action(self):
        for name, value, expected_tool in (
            ("ASK", "Which status?", "ask_user"),
            ("PROBE", "SELECT 1", "execute_sql"),
        ):
            with self.subTest(action=name):
                state, _, calls = await self.episode(
                    (Completion("", "length"), action(name, value)), arm="generic",
                    stop_on=(expected_tool, value))
                self.assertEqual(calls[-1][0], expected_tool)
                self.assertEqual(state["p1_truncation_pilot"]["dispatched_action"], name)

    async def test_unavailable_or_unsafe_actions_can_trigger_a_retry(self):
        responses = (action("ASK", "Which status?", "length"), action("SUBMIT", "SELECT 1"))
        state, prompts, calls = await self.episode(responses, arm="compact", initial_budget=6)
        self.assertEqual(json.loads(prompts[1][1].split("\n", 1)[1])["allowed_actions"], ["SUBMIT"])
        self.assertEqual(state["budget_remaining"], 0)
        self.assertEqual(calls[-1], ("submit_sql", {"sql": "SELECT 1"}))
        self.assertEqual(state["p1_truncation_pilot"]["dispatched_action"], "SUBMIT")

        responses = (action("SUBMIT", "DELETE FROM example", "length"), action("SUBMIT", "SELECT 1"))
        state, _, calls = await self.episode(responses, arm="generic", use_recovery=False)
        self.assertEqual(calls[-1], ("submit_sql", {"sql": "SELECT 1"}))
        self.assertEqual(state["p1_truncation_pilot"]["trigger_turn"], 1)

    async def test_nonstring_action_name_is_incomplete_for_a_length_retry(self):
        for invalid_name in ([], {}):
            with self.subTest(action=invalid_name):
                responses = (action(invalid_name, "SELECT 1", "length"), action("SUBMIT", "SELECT 2"))
                state, prompts, calls = await self.episode(responses, arm="compact")
                self.assertEqual(len(prompts), 2)
                self.assertEqual(calls[-1], ("submit_sql", {"sql": "SELECT 2"}))
                self.assertEqual(state["p1_truncation_pilot"]["dispatched_action"], "SUBMIT")

    async def test_metadata_and_phase_are_required(self):
        for raw, phase in (
            ("", 1), (Completion("", "stop"), 1), (Completion("", "timeout"), 1),
            (Completion("", "429"), 1), (Completion("", "length"), 2),
        ):
            with self.subTest(finish_reason=getattr(raw, "finish_reason", None), phase=phase):
                replies = (raw, action("SUBMIT", "SELECT 1"))
                state, prompts, calls = await self.episode(replies, arm="compact", phase=phase)
                _, legacy_prompts, legacy_calls = await self.episode(replies, phase=phase)
                self.assertNotIn("p1_truncation_pilot", state)
                self.assertEqual(prompts, legacy_prompts)
                self.assertEqual(calls, legacy_calls)

    async def test_transport_timeout_is_not_a_length_retry(self):
        with self.assertRaises(TimeoutError):
            await self.episode((TimeoutError(),), arm="compact")

    async def test_first_retry_preserves_rejection_context_and_rejects_repeated_sql(self):
        responses = (action("SUBMIT", "SELECT 1"), action("SUBMIT", "SELECT 1", "length"),
                     action("SUBMIT", "SELECT 2"))
        state, prompts, calls = await self.episode(responses, arm="compact", reject_count=1)
        history = json.loads(prompts[2][1].split("\n", 1)[1])["history"]
        self.assertTrue(any(entry.get("revision") == contract.TARGETED_REJECTION_REVIEW for entry in history))
        self.assertIn("Evidence | Old | Change check in measure", prompts[2][0])
        self.assertEqual([args["sql"] for name, args in calls if name == "submit_sql"], ["SELECT 1", "SELECT 2"])
        self.assertEqual(state["p1_truncation_pilot"]["trigger_turn"], 2)
        self.assertEqual(state["p1_truncation_pilot"]["retry_turn"], 3)

    async def test_legacy_recovery_does_not_add_a_completion_inside_the_pilot_retry(self):
        replies = (action("SUBMIT", "SELECT 1"), Completion("", "length"), Completion("", "length"))
        for arm in ("generic", "compact"):
            with self.subTest(arm=arm):
                state, prompts, calls = await self.episode(replies, arm=arm, reject_count=1)
                self.assertEqual(len(prompts), 3)
                self.assertEqual(state["model_turns"], 3)
                self.assertEqual(sum(name == "submit_sql" for name, _ in calls), 1)
                self.assertIsNone(state["p1_truncation_pilot"]["dispatched_action"])
                self.assertNotIn("p1_action_recovery_attempted", state)
        state, prompts, _ = await self.episode((*replies, action("SUBMIT", "SELECT 2")), reject_count=1)
        self.assertEqual(len(prompts), 4)
        self.assertTrue(state["p1_action_recovery_attempted"])

    async def test_only_the_first_eligible_truncation_changes_the_retry_prompt(self):
        replies = (Completion("", "length"), action("ASK", "Which status?"),
                   Completion("", "length"), action("SUBMIT", "SELECT 1"))
        state, prompts, _ = await self.episode(replies, arm="compact")
        compact_turns = [index for index, (system, _) in enumerate(prompts, 1)
                         if system.startswith(contract.P1_TRUNCATION_COMPACT_SYSTEM)]
        self.assertEqual(compact_turns, [2])
        self.assertEqual(state["p1_truncation_pilot"]["dispatched_action"], "ASK")

    async def test_clarification_revision_cannot_add_a_completion_inside_the_pilot_retry(self):
        replies = (action("SUBMIT", "SELECT 1"), action("ASK", "Which status?"),
                   Completion("", "length"), action("SUBMIT", "SELECT 2"))
        with patch("examples.sql_benchmark.bird_clarification_grounding.review_clarification_predicates",
                   return_value=[{"finding": "example"}]) as review:
            state, prompts, calls = await self.episode(
                replies, arm="compact", reject_count=1, initial_budget=15, ask_reply="Only active accounts.")
        review.assert_not_called()
        self.assertEqual(len(prompts), 4)
        self.assertEqual(calls[-1], ("submit_sql", {"sql": "SELECT 2"}))
        self.assertEqual(state["p1_truncation_pilot"]["dispatched_action"], "SUBMIT")

    async def test_abort_from_optional_clarification_completion_reaches_the_runner(self):
        replies = (action("SUBMIT", "SELECT 1"), action("ASK", "Which status?"),
                   action("SUBMIT", "SELECT 2"), contract.P1TruncationPilotAbort("Completion cap reached"))
        with (patch("examples.sql_benchmark.bird_clarification_grounding.review_clarification_predicates",
                    return_value=[{"finding": "example"}]),
              self.assertRaisesRegex(contract.P1TruncationPilotAbort, "Completion cap reached")):
            await self.episode(
                replies, arm="compact", reject_count=1, initial_budget=15, ask_reply="Only active accounts.")

    async def test_no_retry_is_armed_when_no_format_or_controller_turn_remains(self):
        replies = (Completion("", "stop"), Completion("", "length"))
        state, prompts, _ = await self.episode(replies, arm="compact")
        self.assertEqual(len(prompts), 2)
        self.assertNotIn("p1_truncation_pilot", state)

        replies = (*(action("SUBMIT", f"SELECT {number}") for number in range(14)),
                   Completion("", "length"))
        state, prompts, _ = await self.episode(
            replies, arm="compact", initial_budget=60, reject_count=14, use_recovery=False)
        self.assertEqual(len(prompts), 15)
        self.assertNotIn("p1_truncation_pilot", state)

    async def test_unknown_pilot_arm_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "p1_truncation_pilot"):
            await self.episode((), arm="unknown")
