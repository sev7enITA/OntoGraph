# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import json
import sqlite3
import unittest
from contextlib import closing

from examples.sql_benchmark.bird_contract_agent import run_recovery_contract
from examples.sql_benchmark.bird_intent import decide_intent, scoped_catalog
from examples.sql_benchmark.bird_intent_pilot import evaluate
from examples.sql_benchmark.bird_interact import physical_columns
from examples.sql_benchmark.bird_plan_sql import build_plan_catalog, compile_plan
from examples.sql_benchmark.bird_zero_shot import paid_columns
from ontograph.model import digest


DDL = """CREATE TABLE consignments (
    id INT PRIMARY KEY,
    residence_region TEXT,
    shipping_region TEXT,
    volume INT,
    created_date DATE,
    delivered_date DATE
);"""
PAID = {f"demo|consignments|{key}": value for key, value in {
    "residence_region": "Region of the customer's residence",
    "shipping_region": "Region to which the consignment ships",
    "volume": "Number of units in the consignment",
    "created_date": "Date when the consignment was created",
    "delivered_date": "Date when the consignment was delivered",
}.items()}
ORIGIN = "consignments.residence_region"
DESTINATION = "consignments.shipping_region"
SCHEMA_TOOLS = ("get_schema", "get_all_column_meanings", "get_all_knowledge_definitions")
COSTS = dict.fromkeys(SCHEMA_TOOLS, 1) | {"submit_sql": 3, "execute_sql": 1, "ask_user": 2}


def grouped(field):
    return {"project": [{"name": "region", "expr": field},
                        {"name": "units", "expr": ["sum", "consignments.volume"]}], "group": [field]}


class ContrastiveIntentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.catalog = build_plan_catalog(DDL, PAID)
        self.columns = paid_columns(PAID, DDL)

    def decide(self, profile, plan, question, **options):
        return decide_intent(profile, plan, question, self.catalog, [], self.columns, **options)

    def test_explicit_correction_changes_snapshot_only_when_values_diverge(self):
        question = "Return total volume for each shipping region."
        plan = grouped(ORIGIN)
        b = self.decide("typed", plan, question)
        shadow = self.decide("guard-shadow", plan, question)
        c = self.decide("contrastive", plan, question)
        self.assertEqual("rival", shadow.audit["would_dispatch"])
        self.assertEqual(b.sql, shadow.sql)
        self.assertEqual("submit_rival", c.audit["decision"])
        start, end = c.audit["rival"]["request_span"]
        self.assertEqual("shipping region", question[start:end])
        self.assertEqual(DESTINATION, c.audit["rival"]["reference"])
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute(DDL)
            db.executemany("INSERT INTO consignments VALUES (?, ?, ?, ?, NULL, NULL)",
                           [(1, "east", "east", 5), (2, "east", "east", 5)])
            self.assertEqual(db.execute(b.sql).fetchall(), db.execute(c.sql).fetchall())
            db.executemany("INSERT INTO consignments VALUES (?, ?, ?, ?, NULL, NULL)",
                           [(3, "east", "west", 8), (4, None, "west", 9), (5, "east", None, 4)])
            self.assertEqual({("east", 10), ("west", 17), (None, 4)}, set(db.execute(c.sql)))
            self.assertNotEqual(set(db.execute(b.sql)), set(db.execute(c.sql)))
        self.assertEqual("explicit_rival", c.audit["contrast"])

    def test_ambiguity_shadow_has_no_effect_and_active_does_not_guess(self):
        question = "Return total volume for each region."
        plan = grouped(ORIGIN)
        b = self.decide("typed", plan, question)
        r = self.decide("rival-shadow", plan, question)
        g = self.decide("guard-shadow", plan, question)
        c = self.decide("contrastive", plan, question)
        self.assertEqual(b.sql, r.sql)
        self.assertEqual(b.sql, g.sql)
        self.assertEqual("candidate_only", r.audit["contrast"])
        self.assertEqual("abstain", g.audit["would_dispatch"])
        self.assertIsNone(c.sql)
        self.assertEqual("insufficient_evidence", c.audit["reason"])
        self.assertEqual("material_binding_ambiguous", c.audit["contrast"])

    def test_named_primary_stays_and_two_open_roles_are_not_equivalent(self):
        primary = grouped(DESTINATION)
        explicit = self.decide("contrastive", primary, "Return total volume for each shipping region.")
        self.assertEqual("explicit_primary", explicit.audit["contrast"])
        self.assertEqual(compile_plan(primary, self.catalog, "", []), explicit.sql)
        contrast = self.decide("contrastive", primary, "Return volume by region, not shipment region.")
        self.assertIsNone(contrast.sql)

    def test_time_role_keeps_literal_boundary_and_comparison(self):
        request = "Return total volume where delivered date is on or after 2026-03-01."
        plan = {"project": [{"name": "total_volume", "expr": ["sum", "consignments.volume"]}],
                "where": [["ge", "consignments.created_date", "2026-03-01"]]}
        b = self.decide("typed", plan, request)
        c = self.decide("contrastive", plan, request)
        self.assertIn('"delivered_date" >= \'2026-03-01\'', c.sql)
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute(DDL)
            db.executemany("INSERT INTO consignments VALUES (?, NULL, NULL, ?, ?, ?)", [
                (1, 5, "2026-02-28", "2026-03-01"), (2, 9, "2026-03-01", "2026-03-01"),
                (3, 10, "2026-03-01", None),
            ])
            self.assertEqual([(14,)], db.execute(c.sql).fetchall())
            self.assertEqual([(19,)], db.execute(b.sql).fetchall())

    def test_diagnostics_and_grants_separate_missing_evidence_and_unbound_syntax(self):
        request = "Return exactly 3 columns for each shipping region."
        denied = scoped_catalog(self.catalog, [DESTINATION])
        unsupported = decide_intent("contrastive", grouped(ORIGIN), request, denied, [], self.columns)
        mismatch = self.decide("typed", grouped(DESTINATION), request)
        missing = self.decide("typed", {"unresolved": "Which region applies?"}, request)
        self.assertEqual("unsupported_or_unbound_plan", unsupported.audit["reason"])
        self.assertEqual("request_mismatch", mismatch.audit["reason"])
        self.assertEqual("insufficient_evidence", missing.audit["reason"])
        self.assertTrue(all(result.sql is None for result in (mismatch, unsupported, missing)))

    def test_fixed_axis_control_accepts_only_a_catalog_alternative(self):
        request = "Return total volume for each region."
        result = self.decide("guard-shadow", grouped(ORIGIN), request, fixed_rival=(ORIGIN, DESTINATION))
        self.assertEqual(DESTINATION, result.audit["rival"]["reference"])
        with self.assertRaisesRegex(ValueError, "eligible contrast"):
            self.decide("guard-shadow", grouped(ORIGIN), request, fixed_rival=(ORIGIN, "invented"))

    async def episode(self, profile, request, completion, response_contract=None):
        state = {"user_query": request, "current_phase": 1, "initial_budget": 8, "budget_remaining": 8}
        record = {"column_meanings_sha256": digest(PAID), "physical_columns": tuple(physical_columns(DDL).values()),
                  "glossary": {"release": "a" * 64, "terms": []}}
        paid = dict(zip(SCHEMA_TOOLS, (DDL, json.dumps(PAID), "[]"), strict=True))
        calls, reads, submissions = [], [], []

        async def tool(action, args):
            reads.append(action)
            state["budget_remaining"] -= COSTS[action]
            if action == "submit_sql":
                submissions.append(args["sql"])
                state["task_done"] = True
                return "Phase 1 correct!"
            return paid[action]

        async def complete(system, prompt):
            calls.append((system, prompt))
            return completion

        await run_recovery_contract(state, record, tool, complete, tool_costs=COSTS, p1_plan_first=True,
                                    p1_deterministic_plan=True, p1_plan_fallback=True, p1_intent_profile=profile,
                                    p1_response_contract=response_contract)
        return state, calls, reads, submissions

    async def test_real_controller_same_generation_for_all_typed_arms(self):
        completion = json.dumps({"action": "SUBMIT", "value": grouped(ORIGIN)})
        question = "Return total volume for each shipping region."
        episodes = [await self.episode(profile, question, completion)
                    for profile in ("typed", "rival-shadow", "guard-shadow", "contrastive")]
        for state, calls, reads, sql in episodes:
            self.assertEqual(1, state["model_turns"])
            self.assertEqual(episodes[0][1], calls)
            self.assertEqual([*SCHEMA_TOOLS, "submit_sql"], reads)
            self.assertEqual(1, len(sql))
            self.assertEqual(digest(sql[0]), state["p1_zero_shot_contract"]["submitted_sha256"])
        self.assertIn('"residence_region"', episodes[0][-1][0])
        self.assertIn('"shipping_region"', episodes[-1][-1][0])

    async def test_real_controller_records_abstention_or_truncation_without_extra_calls(self):
        for raw, reason in (("{", "invalid_or_truncated_proposal"),
                            (json.dumps({"action": "SUBMIT", "value": grouped(ORIGIN)}), "insufficient_evidence")):
            with self.subTest(reason=reason):
                state, prompts, reads, sql = await self.episode("contrastive", "Return volume by region.", raw)
                self.assertEqual(list(SCHEMA_TOOLS), reads)
                self.assertEqual(1, len(prompts))
                self.assertFalse(sql)
                self.assertEqual(reason, state["p1_intent"]["reason"])
                self.assertEqual("no_first_submission", state["p1_zero_shot_contract"]["decision"])

    async def test_rc5_control_uses_its_legacy_sql_completion(self):
        sql = "SELECT id FROM consignments"
        state, prompts, reads, submissions = await self.episode(
            None, "Show IDs please.", json.dumps({"action": "SUBMIT", "value": sql}))
        self.assertEqual([sql], submissions)
        self.assertEqual([*SCHEMA_TOOLS, "submit_sql"], reads)
        self.assertEqual(1, len(prompts))
        self.assertNotIn("p1_intent", state)

    async def test_response_contract_candidate_repairs_projection_and_order_in_one_turn(self):
        question = "Return exactly 2 columns, id then volume. Order by id ascending."
        plan = {"from": "consignments", "project": [
            {"name": "id", "expr": "consignments.id"}, {"name": "volume", "expr": ["count", "consignments.volume"]}],
            "limit": 2, "order": [{"expr": "consignments.id", "desc": True}]}
        state, prompts, reads, submissions = await self.episode(
            "contrastive", question, json.dumps({"action": "SUBMIT", "value": plan}), "candidate")
        self.assertEqual(1, len(prompts))
        self.assertEqual([*SCHEMA_TOOLS, "submit_sql"], reads)
        self.assertIn("response_contract", json.loads(prompts[0][1].split("\n", 1)[1]))
        self.assertIn('ORDER BY "consignments"."id" ASC', submissions[0])
        self.assertNotIn("COUNT", submissions[0])
        self.assertNotIn("LIMIT", submissions[0])
        self.assertEqual([], state["p1_intent"]["response_contract"]["findings"])

    async def test_response_contract_shadow_keeps_direct_prompt_and_verbatim_sql(self):
        question = "Return exactly 2 columns, id then volume. Order by id ascending."
        sql = "SELECT id, volume FROM consignments ORDER BY id DESC LIMIT 2"
        completion = json.dumps({"action": "SUBMIT", "value": sql})
        _, plain_prompts, plain_reads, plain = await self.episode(None, question, completion)
        state, shadow_prompts, shadow_reads, submitted = await self.episode(None, question, completion, "shadow")
        self.assertEqual((plain_prompts, plain_reads, plain), (shadow_prompts, shadow_reads, submitted))
        audit = state["p1_response_contract"]
        self.assertEqual(digest(sql), audit["sql_sha256"])
        self.assertEqual({"requested_order", "column_count_used_as_row_limit"}, {item["code"] for item in audit["findings"]})


class IntentPilotGateTests(unittest.TestCase):
    def test_gate_requires_paired_gains_certification_and_protected_passes(self):
        cases, captured = [], []
        for family in range(8):
            for index in range(9):
                ident = f"{family}-{index}"
                cases.append({"id": ident, "family": str(family), "stratum": "tabular" if index < 6 else "scalar"})
                arms = {}
                for arm in ("A", "B", "R", "G", "C"):
                    passed = index == 0 or index == 1 and (arm != "A" and family < 6 or arm == "C")
                    sql_hash = digest((ident, "control" if arm in ("B", "R", "G") else arm))
                    arms[arm] = {"initial_metadata_sha256": digest(ident), "envelope_sha256": "a" * 64,
                                 "first_prompt_sha256": "c" * 64, "first_response_sha256": "d" * 64,
                                 "initial_model_turns": 1, "first_sql_sha256": sql_hash,
                                 "tool_trajectory": [{"tool": tool} for tool in SCHEMA_TOOLS] + [
                                     {"tool": "submit_sql", "result": "Phase 1 correct!" if passed else "Wrong"}]}
                captured.append({"id": ident, "arms": arms})
        cohort = {"scope": "database_holdout", "envelope_sha256": "a" * 64, "cases": cases,
                  "family_certificates": {str(family): digest(family) for family in range(8)},
                  "protected_ids": ["anchor"], "adversarial_ids": ["counterexample"]}
        receipts = {"cases": captured, "protected": [{"id": "anchor", "B": True, "C": True}],
                    "equivalence_checks": [{"id": "counterexample", "expected_equivalent": False,
                                            "reported_equivalent": False}]}
        result = evaluate(cohort, receipts)
        self.assertTrue(result["B_pilot_gate"])
        self.assertTrue(result["C_pilot_gate"])
        self.assertEqual(2, result["comparisons"]["C-B"]["net"])
        self.assertFalse(evaluate({**cohort, "scope": "synthetic"}, receipts)["C_pilot_gate"])
        receipts["protected"][0]["C"] = False
        self.assertFalse(evaluate(cohort, receipts)["C_pilot_gate"])
        receipts["protected"][0]["C"] = True
        receipts["equivalence_checks"][0]["reported_equivalent"] = True
        self.assertFalse(evaluate(cohort, receipts)["B_pilot_gate"])
        captured[0]["arms"]["C"]["first_response_sha256"] = "e" * 64
        self.assertEqual(71, evaluate(cohort, receipts)["paired"])
