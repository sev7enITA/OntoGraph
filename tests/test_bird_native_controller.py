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
MONTHLY = "For the December 2026 dispatch rollup, return total volume."
MONTHLY_SQL = (TOTAL + " WHERE created_date >= DATE '2026-12-01'"
               " AND created_date < DATE '2027-01-01'")
MONTH_TERMS = [
    {"id": field, "term": label, "definition": meaning, "columns": [f"yard_dispatches.{field}"]}
    for field, label, meaning in (("created_date", "entry date", "Date the entry was made"),
                                  ("delivered_date", "delivery date", "Date the cargo arrived"))
]
MONTH_GLOSSARY = {**GLOSSARY, "terms": [*GLOSSARY["terms"], *MONTH_TERMS]}


class NativeControllerTests(unittest.IsolatedAsyncioTestCase):
    async def episode(self, question, replies=(), *, wallet=8, answer="2", definitions=(), pin=False,
                      timeout=False, drift=False, phase_drift=False, glossary=GLOSSARY, schema=SCHEMA, meanings=MEANINGS):
        state = {"user_query": question, "current_phase": 1, "initial_budget": wallet,
                 "budget_remaining": wallet}
        record = {"glossary": glossary, "column_meanings_sha256": digest(meanings), "physical_columns": GRANTS}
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
            return {"get_schema": schema, "get_all_column_meanings": json.dumps(meanings),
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

    async def test_full_month_clarification_switches_only_the_calendar_population(self):
        for question, answer in (
            (MONTHLY, "Use the delivery date (yard_dispatches.delivered_date)."),
            ("Nel riepilogo di dicembre 2026, mostra il volume totale.", "delivery date"),
            ("Pour le bilan de décembre 2026, donnez le volume total.", "yard_dispatches.delivered_date"),
        ):
            with self.subTest(question=question):
                audit, calls = await self.episode(question, [proposal(MONTHLY_SQL)], answer=answer,
                                                  glossary=MONTH_GLOSSARY)
                self.assertEqual(["ask_user", "submit_sql"], [name for name, _ in calls])
                self.assertIn("entry date", calls[0][1]["question"])
                self.assertIn('"delivered_date"', calls[-1][1]["sql"])
                self.assertNotIn('"created_date"', calls[-1][1]["sql"])
                self.assertIn("'2027-01-01'", calls[-1][1]["sql"])
                ask, submit = audit["decisions"]
                self.assertEqual(3, ask["remaining_after"])
                self.assertEqual(ask["alternatives"]["2"]["sql_sha256"], submit["payload_sha256"])

        _, calls = await self.episode(MONTHLY, [proposal(MONTHLY_SQL)], answer="entry date",
                                      glossary=MONTH_GLOSSARY)
        self.assertIn('"created_date"', calls[-1][1]["sql"])

    async def test_month_clarifier_preserves_timestamp_type_and_rejects_unproven_choices(self):
        timestamp_schema = SCHEMA.replace("delivered_date date", "delivered_date timestamp")
        _, calls = await self.episode(MONTHLY, [proposal(MONTHLY_SQL)], answer="delivery date",
                                      glossary=MONTH_GLOSSARY, schema=timestamp_schema)
        self.assertIn("AS TIMESTAMP", calls[-1][1]["sql"])
        self.assertIn('"delivered_date"', calls[-1][1]["sql"])

        for bad_sql in (MONTHLY_SQL.replace("2027-01-01", "2026-12-31"),
                        MONTHLY_SQL.replace(" AND ", " OR "),
                        MONTHLY_SQL + " AND delivered_date >= DATE '2026-12-01'"):
            with self.subTest(sql=bad_sql):
                audit, calls = await self.episode(MONTHLY, [proposal(bad_sql)] * 2, glossary=MONTH_GLOSSARY)
                self.assertFalse(calls)
                self.assertEqual("unverified_calendar_population", audit["decisions"][-1]["reason"])

    async def test_month_clarifier_keeps_documented_outcomes_for_both_dates(self):
        question = "For the December 2026 rollup, return total volume for completed sailings."
        meanings = {**MEANINGS, "yard|yard_dispatches|memo": "Operational result, either sailed or cancelled"}
        schema = SCHEMA.replace("created_date date", "created_date timestamp")
        seed = (TOTAL + " WHERE created_date >= TIMESTAMP '2026-12-01 00:00:00'"
                " AND created_date < TIMESTAMP '2027-01-01 00:00:00'")
        audit, calls = await self.episode(question, [proposal(seed), proposal(seed + " AND memo = 'sailed'")],
                                          schema=schema, meanings=meanings, glossary=MONTH_GLOSSARY,
                                          answer="delivery date")
        self.assertEqual("documented_population_unbound", audit["repairs"][0]["reason"])
        self.assertEqual(["ask_user", "submit_sql"], [name for name, _ in calls])
        self.assertIn(""""memo" = 'sailed'""", calls[-1][1]["sql"])
        self.assertIn('"delivered_date"', calls[-1][1]["sql"])

    async def test_month_clarifier_accepts_an_equivalent_nonempty_count(self):
        question = "For the December 2026 rollup, show total volume only for memos with at least one entry."
        seed = (MONTHLY_SQL.replace("SELECT SUM", "SELECT memo, SUM")
                + " GROUP BY memo HAVING COUNT(DISTINCT volume) > 0")
        _, calls = await self.episode(question, [proposal(seed)], glossary=MONTH_GLOSSARY, answer="entry date")
        self.assertEqual(["ask_user", "submit_sql"], [name for name, _ in calls])
        self.assertIn("HAVING COUNT", calls[-1][1]["sql"])

    async def test_month_clarifier_rejects_negated_or_conflicting_replies(self):
        for answer in ("Use a different field, not yard_dispatches.delivered_date.",
                       "Use yard_dispatches.created_date or yard_dispatches.delivered_date.",
                       "I cannot answer. Refer to yard_dispatches.delivered_date."):
            with self.subTest(answer=answer):
                audit, calls = await self.episode(MONTHLY, [proposal(MONTHLY_SQL)], answer=answer,
                                                  glossary=MONTH_GLOSSARY)
                self.assertEqual(["ask_user"], [name for name, _ in calls])
                self.assertEqual("unresolved_clarification", audit["decisions"][-1]["reason"])

    async def test_month_clarifier_cannot_override_the_source_or_reserve_gate(self):
        cases = ((MONTHLY, 6, "submit_reserve_unavailable"),
                 (MONTHLY + " Use the rule from our signed service agreement.", 8, "missing_authority"))
        for question, wallet, reason in cases:
            with self.subTest(reason=reason):
                audit, calls = await self.episode(question, wallet=wallet, glossary=MONTH_GLOSSARY)
                self.assertEqual([], calls)
                self.assertEqual(reason, audit["decisions"][0]["reason"])

        explicit = "For the December 2026 dispatch rollup, use the entry date and return total volume."
        _, calls = await self.episode(explicit, [proposal(MONTHLY_SQL)], glossary=MONTH_GLOSSARY)
        self.assertEqual(["submit_sql"], [name for name, _ in calls])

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
