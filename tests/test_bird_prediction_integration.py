# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from examples.sql_benchmark.bird_contract_agent import run_recovery_contract
from examples.sql_benchmark.bird_interact import physical_columns
from examples.sql_benchmark.bird_interact_grounded import compact_schema
from examples.sql_benchmark.bird_plan_resolver import (
    RANKING_PREDICTION_SLOT,
    ranking_prediction_candidate,
    ranking_prediction_signature,
)
from examples.sql_benchmark.bird_plan_sql import plan_prediction_scope
from ontograph.model import digest
from ontograph.sql_prediction import PredictionStore


SCHEMA = """CREATE TABLE workcells (
    id int PRIMARY KEY,
    workcell text,
    impact_resistance real,
    lifetime_factor real,
    deployment_class text
);"""
PAID = {
    "demo|workcells|workcell": "Workcell name.",
    "demo|workcells|impact_resistance": "Impact resistance.",
    "demo|workcells|lifetime_factor": "Lifetime factor.",
    "demo|workcells|deployment_class": "Deployment class. Possible values: Remote, Local.",
}
DURABILITY = {
    "knowledge": "Durability Index",
    "definition": "Durability Index = {impact resistance} * {lifetime factor}",
}
DEFINITIONS = [DURABILITY]
QUESTION = "Which workcell is the most durable?"
EXPLICIT_QUESTION = "Which workcell has the highest total Durability Index?"
NAMESPACE = "demo.tenant"
RELEASE = "a" * 64
APPROVAL_ID = "b" * 64
METADATA_CALLS = ("get_schema", "get_all_column_meanings", "get_all_knowledge_definitions")
TOOL_COSTS = dict.fromkeys(METADATA_CALLS, 1) | {"submit_sql": 3, "execute_sql": 1, "ask_user": 2}


def record_for(paid=PAID, *, schema=SCHEMA, release=RELEASE, grants=None):
    if grants is None:
        grants = tuple(physical_columns(schema).values())
    return {
        "column_meanings_sha256": digest(paid),
        "physical_columns": grants,
        "glossary": {"release": release, "terms": []},
    }


class PredictiveBufferIntegrationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        data = tempfile.TemporaryDirectory()
        self.addCleanup(data.cleanup)
        self.store = PredictionStore(Path(data.name) / "predictions.sqlite")

    async def episode(self, question=QUESTION, *, schema=SCHEMA, paid=PAID,
                      definitions=DEFINITIONS, record=None, prediction=False,
                      namespace=NAMESPACE, deterministic=True, fallback=False):
        state = {"user_query": question, "current_phase": 1, "initial_budget": 8, "budget_remaining": 8}
        observations = dict(zip(METADATA_CALLS, (schema, json.dumps(paid), json.dumps(definitions)), strict=True))
        actions, sql, calls = [], [], []

        async def tool(action, args):
            actions.append(action)
            state["budget_remaining"] -= TOOL_COSTS[action]
            if action == "submit_sql":
                sql.append(args["sql"])
                state["task_done"] = True
                return "Phase 1 correct!"
            return observations[action]

        async def complete(_system, _prompt):
            calls.append("model_call")
            if deterministic and not fallback:
                self.fail("Deterministic P1 must never call a model")
            if fallback:
                prompt = json.loads(_prompt.split("\n", 1)[1])
                self.assertEqual(["SUBMIT"], prompt["allowed_actions"])
            return json.dumps({"action": "SUBMIT", "value": "SELECT workcell FROM workcells"})

        options = {
            "p1_plan_first": deterministic,
            "p1_deterministic_plan": deterministic,
            "p1_plan_fallback": fallback,
        }
        if prediction:
            options.update(p1_prediction_store=self.store, p1_prediction_namespace=namespace)
        await run_recovery_contract(state, record if record is not None else record_for(paid, schema=schema),
                                    tool, complete, tool_costs=TOOL_COSTS, **options)
        self.assertEqual(list(METADATA_CALLS) + (["submit_sql"] if sql else []), actions)
        self.assertEqual(len(calls), state.get("model_turns", 0))
        return state, sql

    def seed(self, *, aggregate="sum", candidate=None, approve=False, schema=SCHEMA,
             paid=PAID, definitions=DEFINITIONS, record=None, namespace=NAMESPACE, question=QUESTION,
             evidence_id=APPROVAL_ID):
        scope = plan_prediction_scope(namespace, record or record_for(paid, schema=schema), compact_schema(schema), paid, definitions)
        rule = candidate or ranking_prediction_candidate(aggregate, DURABILITY["knowledge"], DURABILITY["definition"])
        identity = {"slot": RANKING_PREDICTION_SLOT, "signature": ranking_prediction_signature(question),
                    "candidate": rule, "evidence_id": evidence_id}
        source = "authorized_clarification" if approve else "independent_semantic_check"
        self.assertTrue(self.store.observe(scope, **identity, accepted=True, source=source))
        if approve:
            self.assertTrue(self.store.approve(scope, **identity))
        return scope, identity

    def unresolved_candidates(self, state):
        result = state["p1_plan_resolution"]
        self.assertEqual("unresolved", result["decision"])
        return next(item["candidates"] for item in result["unresolved"]
                    if item["slot"] == RANKING_PREDICTION_SLOT)

    async def test_hybrid_preserves_first_submission_on_both_routes(self):
        default, default_sql = await self.episode(deterministic=False)
        unresolved, sql = await self.episode(prediction=True, fallback=True)
        self.assertEqual(default_sql, sql)
        self.assertEqual(default["model_turns"], unresolved["model_turns"])
        self.assertEqual("generated_sql", unresolved["p1_plan_resolution"]["first_route"])
        self.assertEqual("plan-first-hybrid", unresolved["p1_zero_shot_contract"]["profile"])
        explicit, explicit_sql = await self.episode(EXPLICIT_QUESTION)
        compiled, sql = await self.episode(EXPLICIT_QUESTION, prediction=True, fallback=True)
        self.assertEqual(explicit_sql, sql)
        self.assertTrue(sql)
        self.assertEqual("compiled_plan", compiled["p1_plan_resolution"]["first_route"])
        self.assertEqual(0, compiled["model_turns"])

    async def test_store_disabled_and_default_controller_are_dark(self):
        self.seed(approve=True)
        with patch.object(self.store, "view", side_effect=AssertionError("Disabled store was consulted")):
            unresolved, sql = await self.episode()
            self.assertFalse(sql)
            self.assertEqual("unresolved", unresolved["p1_plan_resolution"]["decision"])
            self.assertNotIn("prediction", unresolved["p1_plan_resolution"])
            legacy, sql = await self.episode("List workcell.", deterministic=False)
            self.assertEqual(1, len(sql))
            self.assertEqual(1, legacy["model_turns"])
            self.assertFalse(any("prediction" in key for key in legacy))

    async def test_ranking_only_reorders_current_candidates_and_cannot_dispatch(self):
        bare, sql = await self.episode(prediction=True)
        self.assertFalse(sql)
        baseline = self.unresolved_candidates(bare)
        self.assertGreater(len(baseline), 1)
        _, identity = self.seed(candidate=baseline[-1])
        ranked, sql = await self.episode(prediction=True)
        self.assertFalse(sql)
        candidates = self.unresolved_candidates(ranked)
        self.assertCountEqual(baseline, candidates)
        self.assertEqual(identity["candidate"], candidates[0])
        self.assertNotEqual(baseline, candidates)

    async def test_approved_external_choice_compiles_from_current_evidence(self):
        self.seed(approve=True)
        active, sql = await self.episode(prediction=True)
        self.assertEqual("resolved", active["p1_plan_resolution"]["decision"])
        self.assertEqual(1, len(sql))
        self.assertIn("SUM(", sql[0])
        self.assertIn('"workcells"', sql[0])
        self.assertIn("LIMIT 1", sql[0])
        self.assertIn(APPROVAL_ID, json.dumps(active["p1_plan_resolution"]["bindings"]))
        _, explicit_sql = await self.episode(EXPLICIT_QUESTION)
        self.assertEqual(explicit_sql, sql)
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript("""
                CREATE TABLE workcells (workcell TEXT, impact_resistance REAL, lifetime_factor REAL);
                INSERT INTO workcells VALUES ('A', 2, 3), ('A', 3, 2), ('B', 5, 2);
            """)
            self.assertEqual([("A",)], db.execute(sql[0]).fetchall())
            self.assertEqual([("B",)], db.execute("""
                SELECT workcell FROM workcells
                GROUP BY workcell ORDER BY AVG(impact_resistance * lifetime_factor) DESC LIMIT 1
            """).fetchall())

    async def test_stale_scope_cannot_authorize_current_schema_metadata_or_permissions(self):
        scope, _ = self.seed(approve=True)
        renamed_schema = SCHEMA.replace("workcells", "new_workcells")
        renamed_paid = {key.replace("|workcells|", "|new_workcells|"): value for key, value in PAID.items()}
        changed_paid = {**PAID, "demo|workcells|workcell": "Primary workcell label."}
        changed_definitions = [*DEFINITIONS, {"knowledge": "Other metric", "definition": "Other definition."}]
        cases = {
            "different namespace": {"namespace": "demo.other"},
            "different release": {"record": record_for(release="c" * 64)},
            "different schema": {"schema": renamed_schema, "paid": renamed_paid},
            "different paid metadata": {"paid": changed_paid},
            "different visible definitions": {"definitions": changed_definitions},
            "different allowed columns": {"record": record_for(grants=("workcells.workcell",))},
        }
        for label, kwargs in cases.items():
            with self.subTest(label=label):
                schema = kwargs.get("schema", SCHEMA)
                paid = kwargs.get("paid", PAID)
                novel = plan_prediction_scope(kwargs.get("namespace", NAMESPACE),
                                              kwargs.get("record") or record_for(paid, schema=schema),
                                              compact_schema(schema), paid, kwargs.get("definitions", DEFINITIONS))
                self.assertNotEqual(scope.digest, novel.digest)
                state, sql = await self.episode(prediction=True, **kwargs)
                self.assertFalse(sql)
                self.assertEqual("unresolved", state["p1_plan_resolution"]["decision"])

        self.seed(approve=True, schema=renamed_schema, paid=renamed_paid)
        _, sql = await self.episode(prediction=True, schema=renamed_schema, paid=renamed_paid)
        self.assertEqual(1, len(sql))
        self.assertIn('"new_workcells"', sql[0])
        self.assertNotIn('"workcells"', sql[0])

    async def test_approval_of_candidate_outside_current_permitted_set_cannot_dispatch(self):
        self.seed(approve=True, candidate="sum:" + "8" * 64)
        state, sql = await self.episode(prediction=True)
        self.assertFalse(sql)
        self.assertNotIn("sum:" + "8" * 64, self.unresolved_candidates(state))

    async def test_matching_scope_cannot_authorize_a_missing_schema_field(self):
        reduced_schema = SCHEMA.replace("    impact_resistance real,\n", "")
        reduced_paid = {key: value for key, value in PAID.items() if not key.endswith("|impact_resistance")}
        self.seed(approve=True, schema=reduced_schema, paid=reduced_paid)
        state, sql = await self.episode(prediction=True, schema=reduced_schema, paid=reduced_paid)
        self.assertFalse(sql)
        self.assertEqual([], self.unresolved_candidates(state))

    async def test_matching_scope_cannot_authorize_an_ungranted_current_schema_field(self):
        restricted = record_for(grants=("workcells.workcell", "workcells.lifetime_factor"))
        self.seed(approve=True, record=restricted)
        state, sql = await self.episode(prediction=True, record=restricted)
        self.assertFalse(sql)
        self.assertEqual([], self.unresolved_candidates(state))
        explicit, sql = await self.episode(EXPLICIT_QUESTION, prediction=True, record=restricted)
        self.assertFalse(sql)
        self.assertEqual("unresolved", explicit["p1_plan_resolution"]["decision"])

    async def test_approved_rule_does_not_replace_explicit_current_measure(self):
        self.seed(aggregate="avg", approve=True)
        _, expected = await self.episode(EXPLICIT_QUESTION)
        _, result = await self.episode(EXPLICIT_QUESTION, prediction=True)
        self.assertEqual(expected, result)
        self.assertIn("SUM(", result[0])

    async def test_approval_is_local_to_the_requested_population(self):
        self.seed(approve=True)
        narrowed = "Which workcell is the most durable where deployment class = 'Remote'?"
        self.assertNotEqual(ranking_prediction_signature(QUESTION), ranking_prediction_signature(narrowed))
        state, sql = await self.episode(narrowed, prediction=True)
        self.assertFalse(sql)
        self.assertEqual("unresolved", state["p1_plan_resolution"]["decision"])

        self.seed(approve=True, question=narrowed, evidence_id="d" * 64)
        _, sql = await self.episode(narrowed, prediction=True)
        self.assertEqual(1, len(sql))
        self.assertIn('"deployment_class"', sql[0])
        self.assertIn("'Remote'", sql[0])

    async def test_legacy_release_is_allowed_only_when_prediction_is_dark(self):
        record = record_for(release="test")
        state, sql = await self.episode(EXPLICIT_QUESTION, record=record)
        self.assertEqual(1, len(sql))
        self.assertNotIn("prediction", state["p1_plan_resolution"])
        with self.assertRaises(ValueError):
            await self.episode(EXPLICIT_QUESTION, prediction=True, record=record)

    async def test_p1_success_does_not_write_to_prediction_store(self):
        scope, identity = self.seed()
        before = self.store.path.read_bytes()
        original_view = self.store.view(scope)
        _, sql = await self.episode(EXPLICIT_QUESTION, prediction=True)
        self.assertEqual(1, len(sql))
        self.assertEqual(before, self.store.path.read_bytes())
        self.assertEqual(original_view, self.store.view(scope))
        self.assertIsNone(self.store.view(scope).approved(identity["slot"], identity["signature"]))

    async def test_current_paid_digest_is_checked_before_predictive_reads(self):
        self.seed(approve=True)
        wrong_record = deepcopy(record_for())
        wrong_record["column_meanings_sha256"] = "d" * 64
        with patch.object(self.store, "view", side_effect=AssertionError("Invalid metadata opened the store")):
            with self.assertRaisesRegex(ValueError, "Column meanings differ"):
                await self.episode(prediction=True, record=wrong_record)

    async def test_unavailable_store_reverts_to_current_evidence_only(self):
        self.seed(approve=True)
        with patch.object(self.store, "view", side_effect=sqlite3.OperationalError("local storage unavailable")):
            state, sql = await self.episode(prediction=True)
        self.assertFalse(sql)
        self.assertEqual("unresolved", state["p1_plan_resolution"]["decision"])
        self.assertEqual("unavailable", state["p1_plan_resolution"]["prediction"]["state"])


if __name__ == "__main__":
    unittest.main()
