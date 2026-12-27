# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import json
import unittest

from examples.sql_benchmark.bird_contract_agent import run_recovery_contract
from examples.sql_benchmark.bird_zero_shot_metrics import compile_metric_contract, review_metric_submission
from ontograph.model import digest
from ontograph.semantic_contract import CONTRADICTED, UNKNOWN, VERIFIED


ETF_REQUEST = "Which venue is the most liquid?"
ETF_PAID = {
    "sample|funds|listingvenue": "Foreign key to exchanges.marketcode.",
    "sample|exchanges|marketcode": "Unique code for each exchange.",
    "sample|exchanges|tradingvenue": "Official name of the venue.",
    "sample|funds|tradingdata": {"fields_meaning": {
        "volume_metrics": {"Vol_3M": "Average daily volume over three months."},
        "moving_averages": {"MA_200": "200-day moving average price."},
    }},
}
ETF_DEFINITIONS = [{
    "knowledge": "Average Daily Value Traded (3M)",
    "definition": r"\text{Average daily volume (3M)} \times \text{Average share price (e.g., 200-day MA)}",
}]
ETF_DRAFT = (
    "SELECT e.tradingvenue AS venue, SUM((f.tradingdata->'volume_metrics'->>'Vol_3M')::real) AS units "
    "FROM funds f JOIN exchanges e ON f.listingvenue = e.marketcode "
    "WHERE f.tradingdata->'volume_metrics'->>'Vol_3M' IS NOT NULL "
    "GROUP BY e.tradingvenue ORDER BY units DESC LIMIT 1"
)

PHRS_REQUEST = "Which operations face a health crisis? List the operations with a high risk score."
PHRS_PAID = {
    "sample|disasterevents|distregistry": "Event primary key.",
    "sample|humanresources|hrdistref": "Foreign key to DisasterEvents.",
    "sample|humanresources|hr_ops_ref": "Foreign key to Operations.",
    "sample|environmentandhealth|env_dist_ref": "Foreign key to DisasterEvents.",
    "sample|operations|opsregistry": "Operation primary key.",
    "sample|humanresources|staffing_details": {"fields_meaning": {"staff_counts": {"medical": "Number of medical staff."}}},
    "sample|disasterevents|impact_summary": {"fields_meaning": {"population_impact": {
        "casualties": "Number of casualties.", "injured": "Number of injuries.",
    }}},
    "sample|environmentandhealth|health_environment_profile": {"fields_meaning": {
        "health": {"disease_risk": "Disease risk class."},
        "environment": {"sanitation_coverage": "Observed sanitation.", "water_quality_index": "Observed water quality."},
    }},
}
PHRS_DEFINITIONS = [
    {"knowledge": "Public Health Risk Score (PHRS)", "definition": "Disease risk (High=3, Medium=2, else 1). "
        "((1 - MSR) * 40) + (disease_risk_score * 10)"
        " + (sanitation_risk * 0.15) + (water_quality_risk * 0.15)."},
    {"knowledge": "Medical Support Ratio (MSR)", "definition": "medical_personnel / (casualties + injured)."},
    {"knowledge": "Public Health Emergency", "definition": "An emergency exists when the score (PHRS) exceeds "
        "a critical threshold of 70."},
]
PHRS_PLAIN = "List the operations with a high public health risk score."
PHRS_SCORE = """(1 - (h.staffing_details #>> '{staff_counts,medical}')::numeric /
NULLIF((d.impact_summary #>> '{population_impact,casualties}')::numeric +
       (d.impact_summary #>> '{population_impact,injured}')::numeric, 0)) * 40 +
CASE e.health_environment_profile #>> '{health,disease_risk}' WHEN 'High' THEN 3 WHEN 'Medium' THEN 2 ELSE 1 END * 10 +
(100 - (e.health_environment_profile #>> '{environment,sanitation_coverage}')::numeric) * 0.15 +
(100 - REPLACE(e.health_environment_profile #>> '{environment,water_quality_index}', ' WQI', '')::numeric) * 0.15"""
PHRS_SUBMIT_DRAFT = (
    f"SELECT h.hr_ops_ref, {PHRS_SCORE} AS risk "
    "FROM humanresources h "
    "JOIN disasterevents d ON h.hrdistref = d.distregistry "
    "JOIN environmentandhealth e ON e.env_dist_ref = d.distregistry "
    f"WHERE ({PHRS_SCORE}) > 70 ORDER BY risk DESC"
)
SHOW_REQUEST = "Show each show's ID, name, rating value, and category based on its score."
SHOW_PAID = {
    "sample|core|content_key": "Primary key identifying a show.",
    "sample|core|content_title": "Title.",
    "sample|core|genreclass": {"fields_meaning": {"User_Score": "User rating stored as text."}},
}
SHOW_COVERAGE = [{"knowledge": "TieredUserScoreCoverage", "definition": "Counts shows by score ranges."}]
SHOW_DRAFT = (
    "WITH ratings AS (SELECT content_key, content_title, (genreclass ->> 'User_Score')::numeric AS rating "
    "FROM core) SELECT content_key, content_title, rating, "
    "CASE WHEN rating < 2 THEN 'Low' WHEN rating < 4 THEN 'Medium' ELSE 'High' END AS band "
    "FROM ratings ORDER BY content_key"
)


class ZeroShotMetricTests(unittest.TestCase):
    def test_rating_coverage_does_not_authorize_per_show_thresholds(self):
        contract = compile_metric_contract(SHOW_REQUEST, SHOW_PAID, SHOW_COVERAGE)
        self.assertFalse(contract.has_band_source)
        self.assertIn("Unresolved", contract.prompt()["band_source"])
        self.assertIn("User_Score", contract.prompt()["rating_source"])
        sql, checks = review_metric_submission(contract, SHOW_DRAFT)
        self.assertIn("rating, CAST(NULL AS TEXT) AS band", sql)
        self.assertIn("ORDER BY content_key", sql)
        self.assertNotIn("rating < 2", sql)
        self.assertEqual((checks[-1].name, checks[-1].status), ("show_rating_unresolved_band", VERIFIED))
        self.assertEqual(review_metric_submission(contract, sql)[0], sql)
        guarded = SHOW_DRAFT.replace("CASE WHEN", "CASE WHEN rating IS NULL THEN 'Unknown' WHEN")
        self.assertEqual(review_metric_submission(contract, guarded)[0], sql)

    def test_rating_rewrites_respect_scope_and_independent_band_authority(self):
        provided = compile_metric_contract(SHOW_REQUEST, SHOW_PAID, SHOW_COVERAGE + [
            {"knowledge": "Episode Rating Band", "definition": "The caller's explicit episode band rubric."},
        ])
        self.assertTrue(provided.has_band_source)
        self.assertEqual(review_metric_submission(provided, SHOW_DRAFT)[0], SHOW_DRAFT)
        explicit = compile_metric_contract(SHOW_REQUEST + " Use a low band below 2.5.", SHOW_PAID, SHOW_COVERAGE)
        self.assertTrue(explicit.has_band_source)
        self.assertEqual(review_metric_submission(explicit, SHOW_DRAFT)[0], SHOW_DRAFT)
        ranges = compile_metric_contract(SHOW_REQUEST + " The first band covers 0–2.5.", SHOW_PAID, SHOW_COVERAGE)
        self.assertTrue(ranges.has_band_source)
        self.assertIsNone(compile_metric_contract("How many shows are in each rating band?", SHOW_PAID, SHOW_COVERAGE))
        unresolved = compile_metric_contract(SHOW_REQUEST, SHOW_PAID, SHOW_COVERAGE)
        unsupported = SHOW_DRAFT.replace("'User_Score'", "'user_score'")
        sql, checks = review_metric_submission(unresolved, unsupported)
        self.assertEqual(sql, unsupported)
        self.assertIn(("show_rating_json_path", CONTRADICTED), {(item.name, item.status) for item in checks})
        for draft in (SHOW_DRAFT.replace("ORDER BY content_key", "ORDER BY band"),
                      SHOW_DRAFT.replace("ORDER BY content_key", "ORDER BY 4"),
                      SHOW_DRAFT.replace("ORDER BY content_key", "ORDER BY content_key LIMIT 10")):
            with self.subTest(draft=draft):
                self.assertEqual(review_metric_submission(unresolved, draft)[0], draft)

    def test_advt_binds_formula_and_returns_only_venue(self):
        # The paid catalog can contain either escaped LaTeX or a decoded tab.
        decoded = [{"knowledge": ETF_DEFINITIONS[0]["knowledge"], "definition":
                    ETF_DEFINITIONS[0]["definition"].replace(r"\times", "\t" + "imes")}]
        for definitions in (ETF_DEFINITIONS, decoded):
            with self.subTest(definitions=definitions):
                contract = compile_metric_contract(ETF_REQUEST, ETF_PAID, definitions)
                self.assertEqual(contract.kind, "venue_advt")
                sql, checks = review_metric_submission(contract, ETF_DRAFT)
                self.assertIn("SELECT e.tradingvenue AS venue FROM", sql)
                self.assertIn("MA_200", sql)
                self.assertIn("ORDER BY SUM(", sql)
                self.assertEqual([(check.name, check.status) for check in checks if check.status == CONTRADICTED],
                                 [("advt_projection", CONTRADICTED), ("advt_measure", CONTRADICTED)])
                self.assertEqual((checks[-1].name, checks[-1].status), ("advt_revision", VERIFIED))
                self.assertEqual(review_metric_submission(contract, sql)[0], sql)

    def test_advt_requires_paid_sources_and_preserves_filters_and_scope(self):
        self.assertIsNone(compile_metric_contract(ETF_REQUEST, ETF_PAID, []))
        self.assertIsNone(compile_metric_contract(ETF_REQUEST, ETF_PAID, ETF_DEFINITIONS + [
            {"knowledge": ETF_DEFINITIONS[0]["knowledge"], "definition": "Liquidity means portfolio turnover."},
        ]))
        self.assertIsNone(compile_metric_contract("Which US venue is the most liquid?", ETF_PAID, ETF_DEFINITIONS))
        broken_link = ETF_PAID | {"sample|funds|listingvenue": "Venue label."}
        self.assertIsNone(compile_metric_contract(ETF_REQUEST, broken_link, ETF_DEFINITIONS))
        contract = compile_metric_contract(ETF_REQUEST, ETF_PAID, ETF_DEFINITIONS)
        for sql in (
            ETF_DRAFT.replace("GROUP BY", "AND e.tradingvenue <> 'Special' GROUP BY"),
            ETF_DRAFT.replace("LIMIT 1", "LIMIT 1 OFFSET 2"),
            ETF_DRAFT.replace("JOIN exchanges", "LEFT JOIN exchanges"),
            ETF_DRAFT.replace("Vol_3M", "vol_3m"),
        ):
            with self.subTest(sql=sql):
                rewritten, checks = review_metric_submission(contract, sql)
                self.assertEqual(rewritten, sql)
                self.assertNotIn("advt_revision", {check.name for check in checks})

    def test_phrs_records_missing_defaults_and_unproven_preaggregation(self):
        contract = compile_metric_contract(PHRS_REQUEST, PHRS_PAID, PHRS_DEFINITIONS)
        self.assertEqual(contract.kind, "public_health_risk")
        self.assertEqual(contract.threshold, "70")
        self.assertIn("no imputation", contract.prompt()["null_policy"])
        draft = (
            "WITH med AS (SELECT hr_ops_ref, hrdistref, "
            "SUM(COALESCE((staffing_details->'staff_counts'->>'medical')::numeric, 0)) AS staff "
            "FROM humanresources GROUP BY hr_ops_ref, hrdistref) "
            "SELECT m.hr_ops_ref, 100 - COALESCE((h.health_environment_profile #>> "
            "'{environment,sanitation_coverage}')::real, 0) AS risk "
            "FROM med m JOIN disasterevents d ON m.hrdistref=d.distregistry "
            "JOIN environmentandhealth h ON h.env_dist_ref=d.distregistry"
        )
        sql, checks = review_metric_submission(contract, draft)
        self.assertEqual(sql, draft)
        by_name = {check.name: check for check in checks}
        self.assertEqual(by_name["phrs_event_links"].status, VERIFIED)
        self.assertEqual(by_name["phrs_grain"].status, UNKNOWN)
        self.assertIn("summed before scoring", by_name["phrs_grain"].detail)
        self.assertEqual(by_name["phrs_null_policy"].status, UNKNOWN)
        self.assertIn("sanitation_coverage", by_name["phrs_null_policy"].detail)
        self.assertNotIn("100", by_name["phrs_null_policy"].detail)

    def test_phrs_rewrite_guards_contribution_grain_and_labels_missing_counts_as_bounds(self):
        contract = compile_metric_contract(PHRS_PLAIN, PHRS_PAID, PHRS_DEFINITIONS)
        self.assertTrue(contract.phrs_lower_bound)
        sql, checks = review_metric_submission(contract, PHRS_SUBMIT_DRAFT)
        self.assertEqual((checks[-1].name, checks[-1].status), ("phrs_lower_bound_revision", VERIFIED))
        self.assertIn("COUNT(*) OVER (PARTITION BY hr.hr_ops_ref)", sql)
        self.assertIn("contribution_count = 1", sql)
        self.assertIn("WHEN injured_text IS NULL THEN 0", sql)
        self.assertNotIn("COALESCE", sql)
        self.assertIn("public_health_risk_score_lower_bound", sql)
        self.assertTrue(sql.endswith("ORDER BY public_health_risk_score_lower_bound DESC"))

    def test_phrs_preserves_drafts_with_other_constraints_or_unproved_count_domains(self):
        contract = compile_metric_contract(PHRS_PLAIN, PHRS_PAID, PHRS_DEFINITIONS)
        restricted = PHRS_SUBMIT_DRAFT.replace(" > 70 ORDER", " > 70 AND d.distregistry = 'd1' ORDER")
        for draft in (restricted, PHRS_SUBMIT_DRAFT.replace(" > 70 ORDER", " > 75 ORDER")):
            with self.subTest(draft=draft):
                self.assertEqual(review_metric_submission(contract, draft)[0], draft)
        explicit = compile_metric_contract(PHRS_PLAIN + " Include the staffing details.", PHRS_PAID, PHRS_DEFINITIONS)
        self.assertFalse(explicit.phrs_lower_bound)
        self.assertEqual(review_metric_submission(explicit, PHRS_SUBMIT_DRAFT)[0], PHRS_SUBMIT_DRAFT)
        changed_impact = {"fields_meaning": {
            "population_impact": {"casualties": "Number of casualties.", "injured": "Net adjustment to injuries."}
        }}
        incomplete = compile_metric_contract(
            PHRS_PLAIN, PHRS_PAID | {"sample|disasterevents|impact_summary": changed_impact}, PHRS_DEFINITIONS,
        )
        self.assertFalse(incomplete.phrs_lower_bound)


class MetricControllerTests(unittest.IsolatedAsyncioTestCase):
    async def test_experimental_first_submission_carries_metric_and_dispatches_verified_repair(self):
        state = {"user_query": ETF_REQUEST, "current_phase": 1, "initial_budget": 9, "budget_remaining": 9}
        record = {"column_meanings_sha256": digest(ETF_PAID), "physical_columns": (),
                  "glossary": {"release": "catalog", "terms": []}}
        observations = {"get_schema": "CREATE TABLE funds (listingvenue TEXT, tradingdata JSONB);"
                                      "\nCREATE TABLE exchanges (marketcode TEXT, tradingvenue TEXT);",
                        "get_all_column_meanings": json.dumps(ETF_PAID),
                        "get_all_knowledge_definitions": json.dumps(ETF_DEFINITIONS)}
        costs = dict.fromkeys(observations, 1) | {"submit_sql": 3, "execute_sql": 1, "ask_user": 2}
        submitted, actions = [], []

        async def tool(action, args):
            actions.append(action)
            state["budget_remaining"] -= costs[action]
            if action == "submit_sql":
                submitted.append(args["sql"])
                state["task_done"] = True
                return "Phase 1 correct!"
            return observations[action]

        async def complete(_system, prompt):
            body = json.loads(prompt.split("\n", 1)[1])
            self.assertEqual(body["allowed_actions"], ["SUBMIT"])
            self.assertEqual(body["zero_shot_contract"]["metric_contract"]["metric"], "venue_advt")
            return json.dumps({"action": "SUBMIT", "value": ETF_DRAFT})

        await run_recovery_contract(state, record, tool, complete, tool_costs=costs, p1_case_metrics=True)
        self.assertEqual(actions, [*observations, "submit_sql"])
        self.assertEqual(state["model_turns"], 1)
        self.assertIn("MA_200", submitted[0])
        audit = state["p1_zero_shot_contract"]
        self.assertEqual(audit["decision"], "verified_metric_revision")
        self.assertEqual(audit["submitted_sha256"], digest(submitted[0]))
