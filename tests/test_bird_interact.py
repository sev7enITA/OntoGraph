# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Tests for the optional PostgreSQL adapter profiles."""

import json
import unittest
from contextvars import ContextVar

from examples.sql_benchmark.bird_interact import (
    RECOVERY_MESSAGE, SEMANTIC_REPAIR_HINT, clarification_glossary_feedback, projected_observation, recovery_eligible,
    semantic_repair_feedback, wrap_completion_recovery,
)
from ontograph.model import digest


class BirdInteractTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.state = {"current_phase": 1, "budget_remaining": 3.0, "model_turns": 59}

    def test_completion_recovery_respects_original_limits(self):
        self.assertTrue(recovery_eligible(self.state, 3.0, 60))
        for override in (
            {"current_phase": 2},
            {"task_done": True},
            {"phase1_completed": True},
            {"budget_remaining": 2.5},
            {"model_turns": 60},
            {"tool_trajectory": [{"tool": "submit_sql"}]},
        ):
            with self.subTest(override=override):
                self.assertFalse(recovery_eligible(self.state | override, 3.0, 60))

    async def test_completion_recovery_continues_same_session_once_and_records_attempt(self):
        active = ContextVar("active", default=None)
        calls = []

        async def run_turn(task_id, mode, message):
            calls.append((task_id, mode, message))
            if active.get() is not None:
                active.get().submission_attempted = True
            return {"response": "A model reply", "state": self.state | {"adk_events": []}}

        wrapped = wrap_completion_recovery(run_turn, active, 3.0, 60)
        result = await wrapped("fixture", "a-interact", "Original question")
        self.assertEqual(calls, [
            ("fixture", "a-interact", "Original question"),
            ("fixture", "a-interact", RECOVERY_MESSAGE),
        ])
        self.assertIsNone(active.get())
        self.assertEqual(result["state"]["adk_events"], [{
            "type": "ontograph_completion_recovery", "turns_before": 59,
            "submission_attempted": True, "blocked_tools": 0,
        }])

    async def test_completion_recovery_leaves_an_attempted_submission_alone(self):
        active = ContextVar("active", default=None)
        calls = []
        original = {"response": "A model reply",
                    "state": self.state | {"tool_trajectory": [{"tool": "submit_sql"}]}}

        async def run_turn(task_id, mode, message):
            calls.append(message)
            return original

        wrapped = wrap_completion_recovery(run_turn, active, 3.0, 60)
        self.assertIs(await wrapped("fixture", "a-interact", "Original"), original)
        self.assertEqual(calls, ["Original"])

    def test_flat_and_release_formats_use_the_same_verified_selected_definitions(self):
        live = {"fixture|invoices|gross": "Gross amount in cents."}
        record = {"column_meanings_sha256": digest(live),
                  "glossary": {"release": "fixed", "terms": [
                      {"term": "Invoices.Gross", "definition": live["fixture|invoices|gross"]},
                  ]}}
        observation = json.dumps(live)
        release = json.loads(projected_observation(record, observation, "Gross by invoice"))
        flat = json.loads(projected_observation(record, observation, "Gross by invoice", "flat"))
        self.assertEqual(release["release"], "fixed")
        self.assertEqual(flat, {term["term"]: term["definition"] for term in release["terms"]})
        with self.assertRaises(ValueError):
            projected_observation(record, "{}", "Gross by invoice", "flat")

    def test_semantic_feedback_is_added_only_once_in_each_phase(self):
        state = self.state.copy()
        for phase in (1, 2):
            status = f"SQL failed Phase {phase}. Your SQL is not correct."
            state.update(current_phase=phase, _last_submit_raw=status)
            reply = status + "\nBudget remaining: 3 bird-coins"
            updated = semantic_repair_feedback(reply, state, submit_cost=3, max_turns=60)
            self.assertEqual(updated, reply + "\n\n" + SEMANTIC_REPAIR_HINT)
            self.assertEqual(semantic_repair_feedback(reply, state, submit_cost=3, max_turns=60), reply)
            self.assertEqual(state["budget_remaining"], 3.0)
            self.assertEqual(state["_last_submit_raw"], status)

    def test_semantic_feedback_preserves_other_failures_and_exhausted_sessions(self):
        status = "SQL failed Phase 1. Your SQL is not correct."
        for response, override in (
            ("SQL failed Phase 1. Error executing submitted SQL: missing column", {}),
            ("Error: request timed out", {}),
            ({"error": "Only one submit_sql call is available"}, {}),
            ("Phase 1 correct! (Reward: 0.7).", {}),
            (status, {"budget_remaining": 2.5}),
            (status, {"model_turns": 60}),
            (status, {"task_done": True}),
            (status, {"current_phase": 2}),
            (status, {"_last_submit_raw": "Error: no evaluator response"}),
        ):
            with self.subTest(response=response, override=override):
                state = (self.state | {"_last_submit_raw": status}) | override
                original = state.copy()
                self.assertEqual(semantic_repair_feedback(response, state, submit_cost=3, max_turns=60), response)
                self.assertEqual(state, original)

    def test_clarification_glossary_changes_selection_under_the_same_limit(self):
        answer = "Rebates and chargebacks"
        state = self.state | {
            "db_name": "fixture",
            "user_query": "Invoice totals",
            "dialogue_history": [
                {"role": "agent", "content": "Which adjustments?"},
                {"role": "user", "content": answer},
            ],
        }
        terms = [
            {"term": f"Invoice.Amount{index:02}", "definition": "Invoice value in cents."}
            for index in range(10)
        ]
        terms.append({"term": "Invoice.Adjustment",
                      "definition": "Rebates and chargebacks.\n" + "Long description. " * 12})
        catalog = {"fixture": {"glossary": {"release": "fixed", "terms": terms}}}
        original = clarification_glossary_feedback(answer, state, catalog, "original")
        clarified = clarification_glossary_feedback(answer, state, catalog, "clarified")
        original_lines = original.splitlines()
        clarified_lines = clarified.splitlines()
        self.assertEqual(original_lines[:3], [answer, "", "OnToGraPh glossary (fixed)"])
        self.assertEqual(clarified_lines[:3], original_lines[:3])
        self.assertEqual(len(original_lines[3:]), 10)
        self.assertEqual(len(clarified_lines[3:]), 10)
        self.assertNotIn("Invoice.Adjustment", original)
        self.assertTrue(clarified_lines[3].startswith("Invoice.Adjustment: Rebates and chargebacks."))
        self.assertLessEqual(max(map(len, clarified_lines[3:])), 140)
        self.assertEqual(state["dialogue_history"][-1]["content"], answer)
        self.assertEqual(state["budget_remaining"], 3.0)

    def test_clarification_glossary_skips_inactive_and_unsuccessful_calls(self):
        catalog = {"fixture": {"glossary": {"release": "fixed", "terms": [
            {"term": "Invoice.Amount", "definition": "Invoice value in cents."},
        ]}}}
        for reply, mode, override in (
            ("A valid response", "off", {}),
            ("A valid response", "clarified", {"current_phase": 2}),
            ("A valid response", "original", {"dialogue_history": []}),
            ("A valid response", "clarified", {"db_name": "other"}),
            ("No response from user.", "clarified", {}),
            ("Error: request timed out", "original", {}),
            (" ", "original", {}),
            (None, "clarified", {}),
        ):
            with self.subTest(reply=reply, mode=mode, override=override):
                state = self.state | {
                    "db_name": "fixture",
                    "dialogue_history": [{"role": "user", "content": reply}],
                } | override
                self.assertEqual(clarification_glossary_feedback(reply, state, catalog, mode), reply)
