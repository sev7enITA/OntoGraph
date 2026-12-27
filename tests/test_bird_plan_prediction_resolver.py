# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

from dataclasses import dataclass
import unittest
from unittest.mock import patch

from examples.sql_benchmark.bird_plan_resolver import (
    RANKING_PREDICTION_SLOT,
    ranking_prediction_candidate,
    ranking_prediction_signature,
    resolve_plan,
)
from examples.sql_benchmark.bird_plan_sql import build_plan_catalog, compile_plan


SCHEMA = """
CREATE TABLE workcells (
    id int PRIMARY KEY,
    workcell text
);
CREATE TABLE work_logs (
    id int PRIMARY KEY,
    workcell_id int REFERENCES workcells(id),
    impact_resistance real,
    lifetime_factor real,
    status text
);
"""
PAID = {
    "sample|workcells|workcell": "Name of the workcell.",
    "sample|work_logs|impact_resistance": "Impact resistance.",
    "sample|work_logs|lifetime_factor": "Lifetime factor.",
    "sample|work_logs|status": "Status. Possible values: Active, Inactive.",
}
REQUEST = "Which workcell is the most durable?"
TITLE = "Durability Index"
FORMULA = "Durability Index = {impact resistance} * {lifetime factor}"
DEFINITIONS = [{"knowledge": TITLE, "definition": FORMULA}]
CANDIDATE = ranking_prediction_candidate("sum", TITLE, FORMULA)
RULE_ID = "engineering-release-7"


@dataclass(frozen=True)
class PredictionFixture:
    signature: str
    approval: tuple | None
    preferred: str = CANDIDATE

    def rank(self, slot, signature, candidates):
        if (slot, signature) != (RANKING_PREDICTION_SLOT, self.signature):
            return candidates
        return tuple(sorted(candidates, key=lambda key: key != self.preferred))

    def approved(self, slot, signature):
        return self.approval if (slot, signature) == (RANKING_PREDICTION_SLOT, self.signature) else None


class PredictionResolverTests(unittest.TestCase):
    def setUp(self):
        self.catalog = build_plan_catalog(SCHEMA, PAID)

    def view(self, request=REQUEST, *, candidate=CANDIDATE, evidence_id=RULE_ID, approve=True):
        return PredictionFixture(ranking_prediction_signature(request),
                                 (candidate, evidence_id) if approve else None, candidate)

    def test_ranked_hint_is_not_authority(self):
        legacy = resolve_plan(REQUEST, self.catalog, DEFINITIONS)
        self.assertIsNone(legacy.plan)
        self.assertEqual(legacy, resolve_plan(REQUEST, self.catalog, DEFINITIONS, prediction=None))
        choice = resolve_plan(REQUEST, self.catalog, DEFINITIONS, prediction=self.view(approve=False))
        self.assertIsNone(choice.plan)
        item, = choice.unresolved
        self.assertEqual(item["slot"], RANKING_PREDICTION_SLOT)
        self.assertEqual(item["phrase"], "most durable")
        self.assertEqual(item["signature"], ranking_prediction_signature(REQUEST))
        self.assertEqual(item["candidates"][0], CANDIDATE)
        self.assertEqual(item["candidate_labels"][CANDIDATE],
                         {"aggregate": "sum", "definition": TITLE, "grain": "workcells.workcell"})

    def test_approval_rebuilds_a_compilable_plan_from_current_evidence(self):
        with patch("examples.sql_benchmark.bird_plan_resolver.compile_plan", wraps=compile_plan) as validate:
            choice = resolve_plan(REQUEST, self.catalog, DEFINITIONS, prediction=self.view())
        validate.assert_called_once()
        self.assertEqual(choice.unresolved, ())
        self.assertEqual(choice.plan["group"], ["workcells.workcell"])
        self.assertEqual(choice.plan["sources"], [TITLE])
        self.assertEqual(choice.plan["order"], [{"expr": ["sum", [
            "mul", "work_logs.impact_resistance", "work_logs.lifetime_factor"]], "desc": True}])
        self.assertEqual(choice.plan["limit"], 1)
        sql = compile_plan(choice.plan, self.catalog, REQUEST, DEFINITIONS)
        self.assertIn('JOIN "workcells"', sql)
        self.assertIn("SUM(", sql)
        self.assertIn("LIMIT 1", sql)
        use, = [binding for binding in choice.bindings if binding["slot"] == RANKING_PREDICTION_SLOT]
        self.assertEqual((use["candidate"], use["evidence_id"]), (CANDIDATE, RULE_ID))
        self.assertEqual(use["signature"], ranking_prediction_signature(REQUEST))

    def test_qualifier_polarity_and_filters_do_not_reuse_the_base_approval(self):
        original = ranking_prediction_signature(REQUEST)
        for request in (
            REQUEST.replace("most", "least"),
            REQUEST.replace("durable", "efficient"),
            REQUEST.replace("workcell", "regional workcell"),
            REQUEST.replace("?", " where status = 'Active'?"),
            REQUEST.replace("?", " during weekends?"),
        ):
            with self.subTest(request=request):
                self.assertNotEqual(ranking_prediction_signature(request), original)
                chosen = resolve_plan(request, self.catalog, DEFINITIONS, prediction=self.view())
                self.assertIsNone(chosen.plan)
                self.assertNotIn(RULE_ID, str(chosen.bindings))
        self.assertEqual(ranking_prediction_signature("  " + REQUEST + "  "), original)
        self.assertRegex(original, r"^[0-9a-f]{64}$")
        filtered = REQUEST.replace("?", " where status = 'Active'?")
        self.assertNotEqual(ranking_prediction_signature(filtered),
                            ranking_prediction_signature(filtered.replace("Active", "active")))

    def test_independent_filter_must_bind_even_with_its_own_rule(self):
        known = REQUEST.replace("?", " where status = 'Active'?")
        choice = resolve_plan(known, self.catalog, DEFINITIONS, prediction=self.view(known))
        self.assertEqual(choice.plan["where"], [["eq", "work_logs.status", "Active"]])
        unknown = known.replace("'Active'", "'Pending'")
        withheld = resolve_plan(unknown, self.catalog, DEFINITIONS, prediction=self.view(unknown))
        self.assertIsNone(withheld.plan)
        self.assertIn("value_not_in_documented_domain", {item["reason"] for item in withheld.unresolved})
        self.assertNotIn(RULE_ID, str(withheld.bindings))

    def test_changed_or_conflicting_definition_cannot_reuse_an_exact_rule(self):
        for definitions in (
            [],
            [{"knowledge": TITLE.lower(), "definition": FORMULA}],
            [{"knowledge": TITLE, "definition": FORMULA.replace("lifetime factor", "impact resistance")}],
            [*DEFINITIONS, {"knowledge": TITLE, "definition": FORMULA + " + 50"}],
        ):
            with self.subTest(definitions=definitions):
                choice = resolve_plan(REQUEST, self.catalog, definitions, prediction=self.view())
                self.assertIsNone(choice.plan)
                self.assertNotIn(CANDIDATE, [key for item in choice.unresolved for key in item["candidates"]])

    def test_approval_fails_closed_for_invalid_candidate_and_evidence(self):
        for candidate, evidence_id in (("SELECT 1", RULE_ID), (CANDIDATE, ""), (CANDIDATE, 42)):
            with self.subTest(candidate=candidate, evidence_id=evidence_id):
                choice = resolve_plan(REQUEST, self.catalog, DEFINITIONS,
                                      prediction=self.view(candidate=candidate, evidence_id=evidence_id))
                self.assertIsNone(choice.plan)
                self.assertIn(CANDIDATE, choice.unresolved[0]["candidates"])

    def test_missing_field_or_join_invalidates_approval(self):
        for ddl in (SCHEMA.replace("    lifetime_factor real,\n", ""),
                    SCHEMA.replace(" REFERENCES workcells(id)", "")):
            with self.subTest(ddl=ddl):
                revised = build_plan_catalog(ddl, PAID)
                choice = resolve_plan(REQUEST, revised, DEFINITIONS, prediction=self.view())
                self.assertIsNone(choice.plan)

    def test_only_complete_approval_can_select_an_ambiguous_grain(self):
        declarations = (SCHEMA.replace("workcell text", "cell_label text, provider_label text")
                        .replace("workcell_id int", "cell_fk int"))
        meanings = {key: value for key, value in PAID.items() if not key.endswith("|workcell")}
        meanings.update({
            "sample|workcells|cell_label": "Registered workcell label.",
            "sample|workcells|provider_label": "Provider workcell label.",
        })
        catalog = build_plan_catalog(declarations, meanings)
        grain = "workcells.cell_label"
        exact = ranking_prediction_candidate("sum", TITLE, FORMULA, grain=grain)
        old = resolve_plan(REQUEST, catalog, DEFINITIONS, prediction=self.view())
        ranked = resolve_plan(REQUEST, catalog, DEFINITIONS, prediction=self.view(candidate=exact, approve=False))
        for result in (old, ranked):
            self.assertIsNone(result.plan)
            self.assertIn("field_not_unique", {item["reason"] for item in result.unresolved})
        candidates, = (item for item in ranked.unresolved if item["slot"] == RANKING_PREDICTION_SLOT)
        self.assertEqual(candidates["candidates"][0], exact)
        self.assertEqual(candidates["candidate_labels"][exact]["grain"], grain)
        self.assertNotIn(CANDIDATE, candidates["candidates"])
        available = resolve_plan(REQUEST, catalog, DEFINITIONS, prediction=self.view(candidate=exact))
        self.assertEqual(available.unresolved, ())
        self.assertEqual(available.plan["group"], [grain])

    def test_prediction_has_no_effect_on_existing_explicit_rank(self):
        request = "Which workcell has the highest total Durability Index?"
        expected = resolve_plan(request, self.catalog, DEFINITIONS)
        self.assertIsNotNone(expected.plan)
        self.assertEqual(expected, resolve_plan(request, self.catalog, DEFINITIONS, prediction=self.view()))
