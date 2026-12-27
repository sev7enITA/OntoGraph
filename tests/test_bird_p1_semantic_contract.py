# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
import json
import unittest

from examples.sql_benchmark.bird_contract_agent import P1_PRE_SUBMISSION_REVIEW, run_recovery_contract
from examples.sql_benchmark.bird_p1_semantic_contract import first_submission_contract, review_first_submission
from ontograph.model import digest


RISK_REQUEST = "Assess the liquidation risk for this order."
RISK_COLUMNS = {
    "sample|riskandmargin|margin_risk_profile": {"fields_meaning": {"liquidation_price": "USD"}},
    "sample|marketdata|orderbook_metrics": {"fields_meaning": {"mark_price": "USD", "mid_price": "USD"}},
}
RISK_RULES = [{"knowledge": "Liquidation Risk Level",
               "definition": "If liquidation price >= market price * 0.95 return 'High Risk', otherwise 'Safe'."}]
RISK_SQL = """SELECT o.id, ROUND(1.0, 2), CASE WHEN
    (r.margin_risk_profile->>'liquidation_price')::numeric >= (m.orderbook_metrics->>'mark_price')::numeric * 0.95
    THEN 'High Risk' ELSE 'Safe' END AS risk
FROM orders o JOIN riskandmargin r ON r.order_id = o.id JOIN marketdata m ON m.id = o.exchange_id
WHERE o.id = 42"""

ROBOT_REQUEST = "Find robots with controllers that are stressed more than their model's average."
ROBOT_COLUMNS = {
    "sample|system_controller|systemoverseeractuation": "Foreign key to actuation_data.",
    "sample|actuation_data|actreg": "PK.",
    "sample|actuation_data|actoperref": "Foreign key to operation.",
    "sample|operation|operreg": "PK.",
    "sample|robot_details|botdetreg": "Foreign key to robot_record.",
    "sample|robot_record|botcode": "PK.",
    "sample|operation|operrecref": "Foreign key to robot_record.",
    "sample|robot_details|modelseriesval": "Model series.",
    "sample|system_controller|overseerloadvalue": "Load.",
    "sample|system_controller|memuseval": "Memory.",
}
ROBOT_RULES = [
    {"knowledge": "Controller Stress Score", "definition": "(overseer_load_value + memory_usage_value) / 2"},
    {"knowledge": "Anomalous Controller Stress", "definition": "More than 20% higher than the average."},
]
ROBOT_SHORTCUT = "SELECT d.botdetreg AS robot FROM robot_details d JOIN operation o ON d.botdetreg = o.operrecref"
ROBOT_SQL = """WITH scores AS (
    SELECT d.botdetreg AS robot, LOWER(d.modelseriesval) AS model_key,
           (c.overseerloadvalue + c.memuseval) / 2.0 AS stress
    FROM robot_details d
    JOIN operation o ON o.operrecref = d.botdetreg
    JOIN actuation_data a ON a.actoperref = o.operreg
    JOIN system_controller c ON c.systemoverseeractuation = a.actreg
), baselines AS (
    SELECT s.model_key, AVG(s.stress) AS model_average FROM scores s GROUP BY s.model_key
)
SELECT s.robot FROM scores s JOIN baselines b ON s.model_key = b.model_key
WHERE s.stress > b.model_average"""

MERCH_REQUEST = "Compare the merch spending of our biggest fans and our biggest critics."
MERCH_COLUMNS = {
    "sample|supportandfeedback|feedback_data": {"fields_meaning": {"NPS_Val": "NPS score"}},
    "sample|supportandfeedback|support_interact_pivot": "Reference. FK to Interactions.",
    "sample|interactions|activity_reg": "PK.",
    "sample|interactions|interact_fan_pivot": "Reference. FK to Fans.",
    "sample|membershipandspending|member_fan_pivot": "Reference. FK to Fans.",
    "sample|membershipandspending|member_reg": "PK.",
    "sample|commerceandcollection|commerce_member_pivot": "Reference. FK to MembershipAndSpending.",
    "sample|commerceandcollection|merch_spend_usd": "Merch total.",
    "sample|membershipandspending|spend_usd": "Overall total.",
}
MERCH_RULES = [
    {"knowledge": "Merchandise Affinity Score (MAS)", "definition": "Total Merchandise Spend in USD / Total Spending in USD"},
    {"knowledge": "NPS Score Tiers", "definition": "Promoters (score 9-10), Passives (score 7-8), Detractors (score 0-6)."},
]
MERCH_CLARIFICATION = "Compare how much merchandise spending these groups allocate relative to their overall spending."
MERCH_SQL = """WITH measures AS (
    SELECT CASE WHEN (s.feedback_data->>'NPS_Val')::int >= 9 THEN 'Promoter'
                WHEN (s.feedback_data->>'NPS_Val')::int <= 6 THEN 'Detractor' END AS cohort,
           m.member_reg, c.merch_spend_usd / NULLIF(m.spend_usd, 0) AS affinity
    FROM supportandfeedback s JOIN interactions i ON s.support_interact_pivot = i.activity_reg
    JOIN membershipandspending m ON i.interact_fan_pivot = m.member_fan_pivot
    JOIN commerceandcollection c ON c.commerce_member_pivot = m.member_reg
), by_member AS (
    SELECT a.member_reg, a.cohort, AVG(a.affinity) AS member_affinity
    FROM measures a WHERE a.cohort IS NOT NULL GROUP BY a.member_reg, a.cohort
)
SELECT b.cohort, AVG(b.member_affinity) FROM by_member b GROUP BY b.cohort"""


class FirstSubmissionContractTests(unittest.IsolatedAsyncioTestCase):
    def test_risk_trims_only_unrequested_scalars_and_retains_the_price_and_scope(self):
        contract = first_submission_contract(RISK_REQUEST, RISK_COLUMNS, RISK_RULES, [])
        reviewed = review_first_submission(contract, RISK_SQL, RISK_COLUMNS)
        self.assertIn("SELECT CASE", reviewed.sql)
        self.assertIn("WHERE o.id = 42", reviewed.sql)
        self.assertIn("mark_price", reviewed.sql)
        self.assertEqual(["verified", "unknown", "verified"], [item.status for item in reviewed.checks])
        distinct = RISK_SQL.replace("SELECT", "SELECT DISTINCT", 1)
        self.assertEqual(distinct, review_first_submission(contract, distinct, RISK_COLUMNS).sql)
        self.assertIsNone(first_submission_contract(RISK_REQUEST + " Show the distance.", RISK_COLUMNS, RISK_RULES, []))

    def test_robot_accepts_paid_chain_and_own_model_mean_with_confirmed_cutoff(self):
        contract = first_submission_contract(ROBOT_REQUEST, ROBOT_COLUMNS, ROBOT_RULES, [])
        self.assertTrue(review_first_submission(contract, ROBOT_SQL, ROBOT_COLUMNS).verified)
        self.assertTrue(review_first_submission(contract, ROBOT_SHORTCUT, ROBOT_COLUMNS).needs_revision)
        cross_join = ROBOT_SQL.replace("JOIN baselines b ON s.model_key = b.model_key", "CROSS JOIN baselines b")
        self.assertFalse(review_first_submission(contract, cross_join, ROBOT_COLUMNS).verified)
        confirmed = first_submission_contract(
            ROBOT_REQUEST, ROBOT_COLUMNS, ROBOT_RULES, ["It should be more than 20% above the model's average."]
        )
        self.assertFalse(review_first_submission(confirmed, ROBOT_SQL, ROBOT_COLUMNS).verified)
        self.assertTrue(review_first_submission(confirmed, ROBOT_SQL + " * 1.2", ROBOT_COLUMNS).verified)
        vague = first_submission_contract(
            "Find robots with controller stress well above average for their model.", ROBOT_COLUMNS, ROBOT_RULES, []
        )
        self.assertFalse(review_first_submission(vague, ROBOT_SHORTCUT, ROBOT_COLUMNS).needs_revision)

    def test_affinity_requires_visible_intent_join_path_and_guarded_band_average(self):
        unresolved = first_submission_contract(MERCH_REQUEST, MERCH_COLUMNS, MERCH_RULES, [])
        review = review_first_submission(unresolved, MERCH_SQL, MERCH_COLUMNS)
        self.assertFalse(review.verified)
        self.assertFalse(review.needs_revision)
        contract = first_submission_contract(MERCH_REQUEST, MERCH_COLUMNS, MERCH_RULES, [MERCH_CLARIFICATION])
        self.assertTrue(review_first_submission(contract, MERCH_SQL, MERCH_COLUMNS).verified)
        for incomplete in (MERCH_SQL.replace("NULLIF(m.spend_usd, 0)", "m.spend_usd"),
                           MERCH_SQL.replace("WHERE a.cohort IS NOT NULL", ""),
                           MERCH_SQL.replace("GROUP BY a.member_reg, a.cohort", "GROUP BY a.cohort"),
                           MERCH_SQL.replace("THEN 'Promoter'", "THEN 'Detractor'")):
            self.assertTrue(review_first_submission(contract, incomplete, MERCH_COLUMNS).needs_revision)

    async def episode(self, candidate, *, active=True, initial=ROBOT_SHORTCUT, phase=1):
        costs = dict(get_schema=1, get_all_column_meanings=1, get_all_knowledge_definitions=1,
                     submit_sql=3, execute_sql=1, ask_user=2)
        record = {"column_meanings_sha256": digest(ROBOT_COLUMNS), "physical_columns": {},
                  "glossary": {"release": "test", "terms": []}}
        state = dict(user_query=ROBOT_REQUEST, current_phase=phase, initial_budget=10,
                     budget_remaining=10, task_done=False)
        calls = []
        observations = {"get_schema": "", "get_all_column_meanings": json.dumps(ROBOT_COLUMNS),
                        "get_all_knowledge_definitions": json.dumps(ROBOT_RULES)}

        async def tool(name, args):
            calls.append(name)
            state["budget_remaining"] -= costs[name]
            if name in observations:
                return observations[name]
            self.assertEqual("submit_sql", name)
            state.update(task_done=True, submitted=args["sql"])
            return "Archived verdict unavailable."

        async def complete(system, _):
            pre_submit = system == P1_PRE_SUBMISSION_REVIEW
            calls.append("review" if pre_submit else "draft")
            return json.dumps({"action": "SUBMIT", "value": candidate if pre_submit else initial})

        await run_recovery_contract(state, record, tool, complete, tool_costs=costs, p1_pre_submit_contract=active,
                                    p1_zero_shot=False)
        return state, calls

    async def test_controller_submits_only_a_verified_revision_before_the_first_paid_sql(self):
        state, calls = await self.episode(ROBOT_SQL)
        self.assertEqual(["draft", "review", "submit_sql"], calls[-3:])
        self.assertEqual(ROBOT_SQL, state["submitted"])
        self.assertEqual(2, state["model_turns"])
        self.assertEqual(4, state["budget_remaining"])
        self.assertEqual("verified_revision", state["p1_pre_submit_contract"]["decision"])

    async def test_controller_preserves_original_with_a_partial_revision_or_unrelated_filter(self):
        for candidate in (
            ROBOT_SQL.replace("AVG(s.stress)", "MAX(s.stress)"),
            ROBOT_SQL + " AND s.robot <> 'x'",
            ROBOT_SQL.replace("ON o.operrecref = d.botdetreg", "ON o.operrecref = d.botdetreg AND d.botdetreg <> 'x'"),
        ):
            state, calls = await self.episode(candidate)
            self.assertEqual(["draft", "review", "submit_sql"], calls[-3:])
            self.assertEqual(ROBOT_SHORTCUT, state["submitted"])
            self.assertEqual("keep_after_review", state["p1_pre_submit_contract"]["decision"])

    async def test_controller_preserves_an_already_verified_draft_and_scope(self):
        for arguments in ({"active": False}, {"initial": ROBOT_SQL}, {"phase": 2}):
            state, calls = await self.episode(ROBOT_SQL, **arguments)
            self.assertEqual(["draft", "submit_sql"], calls[-2:])
            self.assertEqual(arguments.get("initial", ROBOT_SHORTCUT), state["submitted"])
            self.assertEqual(1, state["model_turns"])
