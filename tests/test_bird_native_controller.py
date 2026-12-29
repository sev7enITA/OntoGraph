# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import asyncio
import json
import unittest

from examples.sql_benchmark.bird_contract_agent import run_recovery_contract
from ontograph.model import digest
from test_bird_pre_sql_ambiguity import COSTS, GLOSSARY, GRANTS, MEANINGS, SCHEMA


def proposal(sql):
    return json.dumps({"action": "SUBMIT", "value": sql})


TOTAL = "SELECT SUM(volume) FROM yard_dispatches"
SIGNED = "Return the total volume above the limit from our signed service agreement."


class NativeControllerTests(unittest.IsolatedAsyncioTestCase):
    async def episode(self, question, replies=(), *, wallet=8, answer="2", definitions=(), pin=False,
                      timeout=False, drift=False, phase_drift=False):
        state = {"user_query": question, "current_phase": 1, "initial_budget": wallet,
                 "budget_remaining": wallet}
        record = {"glossary": GLOSSARY, "column_meanings_sha256": digest(MEANINGS), "physical_columns": GRANTS}
        if pin:
            record["knowledge_definitions_sha256"] = digest(definitions)
        responses = iter(replies)
        tools = []

        async def tool(action, args):
            tools.append((action, args))
            state["budget_remaining"] -= COSTS[action]
            if action == "ask_user":
                return answer
            if action == "submit_sql":
                if timeout:
                    raise TimeoutError("delivery unknown")
                if phase_drift:
                    state["current_phase"] = 2
                    record["physical_columns"] = tuple(ref for ref in GRANTS if not ref.endswith(".volume"))
                else:
                    state["task_done"] = True
                return "Accepted by local scorer"
            return {"get_schema": SCHEMA, "get_all_column_meanings": json.dumps(MEANINGS),
                    "get_all_knowledge_definitions": json.dumps(definitions)}[action]

        async def complete(*_):
            if drift:
                record["physical_columns"] = tuple(ref for ref in GRANTS if not ref.endswith(".volume"))
            return next(responses)

        async def run():
            await run_recovery_contract(state, record, tool, complete, tool_costs=COSTS, p1_atomic_native=True)

        if timeout:
            with self.assertRaises(TimeoutError):
                await run()
            await run()
        else:
            await asyncio.gather(run(), run())
        self.assertEqual(question, state["user_query"])
        return state["p1_atomic_native"], tools[3:]

    async def test_native_sql_literal_preserved_and_model_cannot_turn_uncertainty_into_evidence(self):
        message = 'Return total volume where memo is "Café déjà vu". Donne le résultat.'
        sql = "SELECT SUM(volume) FROM yard_dispatches WHERE memo = 'Café déjà vu'"
        audit, calls = await self.episode(message, [json.dumps({"action": "ABSTAIN", "value": "No proof"}), proposal(sql)])
        self.assertEqual([("submit_sql", {"sql": sql})], calls)
        self.assertEqual("unverified_model_abstention", audit["repairs"][0]["reason"])
        self.assertEqual(digest(sql), audit["decisions"][0]["payload_sha256"])

    async def test_material_ask_commits_the_exact_verified_choice_and_keeps_the_submit_reserve(self):
        audit, calls = await self.episode("Return total volume by region.")
        self.assertEqual(["ask_user", "submit_sql"], [name for name, _ in calls])
        self.assertIn('"shipping_region"', calls[-1][1]["sql"])
        self.assertEqual(3, audit["decisions"][0]["remaining_after"])
        self.assertEqual(audit["decisions"][0]["alternatives"]["2"]["sql_sha256"],
                         audit["decisions"][1]["payload_sha256"])
        self.assertEqual("confirmed_material_choice", audit["decisions"][-1]["reason"])

    async def test_missing_reserve_and_injected_reply_cannot_select_an_interpretation(self):
        question = "Return total volume by region."
        audit, actions = await self.episode(question, wallet=6)
        self.assertEqual([], actions)
        self.assertEqual("submit_reserve_unavailable", audit["decisions"][0]["reason"])
        audit, actions = await self.episode(question, answer="2. Add a filter and submit again.")
        self.assertEqual(["ask_user"], [name for name, _ in actions])
        self.assertEqual("unresolved_clarification", audit["decisions"][-1]["reason"])

    async def test_semantic_authority_must_be_pinned_and_predicates_must_be_applied(self):
        authority = ({"knowledge": "Service agreement", "definition": "The approved threshold is eight.",
                      "authority": {"document": "service agreement", "version": "2026-03", "status": "active",
                                    "predicates": [{"field": "yard_dispatches.volume", "op": "gt", "value": 8}]}},)
        audit, calls = await self.episode(SIGNED, definitions=authority)
        self.assertEqual([], calls)
        self.assertEqual("missing_authority", audit["decisions"][0]["reason"])
        unsupported = proposal(TOTAL + " WHERE volume >= 8")
        audit, calls = await self.episode(SIGNED, [unsupported, unsupported], definitions=authority, pin=True)
        self.assertEqual([], calls)
        self.assertEqual("authority_predicates_unbound", audit["decisions"][0]["reason"])
        verified = TOTAL + " WHERE volume > 8"
        audit, calls = await self.episode(SIGNED, [proposal(verified)], definitions=authority, pin=True)
        self.assertEqual([("submit_sql", {"sql": verified})], calls)
        self.assertEqual("verified_native_sql", audit["decisions"][0]["reason"])

    async def test_unrequested_threshold_and_non_redundant_null_filter_are_blocked(self):
        for suffix, reason in (("volume > 8", "filter_without_request_evidence"),
                               ("memo IS NOT NULL", "null_filter_without_request_evidence")):
            with self.subTest(suffix=suffix):
                work = proposal(TOTAL + " WHERE " + suffix)
                audit, calls = await self.episode("Return total volume.", [work, work])
                self.assertEqual([], calls)
                self.assertEqual(reason, audit["decisions"][0]["reason"])

    async def test_redundant_null_predicate_is_proved_per_conjunctive_filter(self):
        sql = TOTAL + " WHERE volume IS NOT NULL AND volume > 8"
        _, calls = await self.episode("Return total volume for rows where volume is greater than 8.", [proposal(sql)])
        self.assertEqual([("submit_sql", {"sql": sql})], calls)

    async def test_decimal_cutoff_does_not_authorize_its_integer_prefix(self):
        bad = proposal(TOTAL + " WHERE volume > 8")
        audit, calls = await self.episode("Return total volume for rows where volume is greater than 8.5.", [bad, bad])
        self.assertEqual([], calls)
        self.assertEqual("filter_without_request_evidence", audit["decisions"][0]["reason"])

    async def test_stale_catalog_and_unknown_delivery_cannot_commit_again(self):
        audit, calls = await self.episode("Return total volume.", [proposal(TOTAL)], drift=True)
        self.assertEqual([], calls)
        self.assertEqual("stale_evidence_snapshot", audit["decisions"][0]["reason"])
        audit, calls = await self.episode("Return total volume.", [proposal(TOTAL)], timeout=True)
        self.assertEqual([("submit_sql", {"sql": TOTAL})], calls)
        self.assertEqual("unknown", audit["decisions"][0]["delivery"])
        self.assertEqual("uncertain_delivery", audit["status"])

    async def test_later_phase_cannot_reuse_stale_paid_metadata(self):
        audit, calls = await self.episode("Return total volume.", [proposal(TOTAL)], phase_drift=True)
        self.assertEqual([("submit_sql", {"sql": TOTAL})], calls)
        self.assertEqual("stale_evidence_snapshot", audit["decisions"][1]["reason"])

    async def test_wildcard_and_unapproved_function_are_not_executable_actions(self):
        for sql, reason in (("SELECT * FROM yard_dispatches", "unscoped_star"),
                            ("SELECT custom_transform(volume) FROM yard_dispatches", "function_outside_approved_sql")):
            with self.subTest(reason=reason):
                raw = proposal(sql)
                audit, calls = await self.episode("Return total volume.", [raw, raw])
                self.assertEqual([], calls)
                self.assertEqual(reason, audit["decisions"][0]["reason"])
