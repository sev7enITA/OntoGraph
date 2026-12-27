# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import json
import unittest

from examples.sql_benchmark.bird_contract_agent import GENERIC_PHASE_ONE_REJECTION, run_recovery_contract
from examples.sql_benchmark.bird_zero_shot_metrics import compile_metric_contract, review_metric_submission
from ontograph.model import digest
from ontograph.semantic_contract import UNKNOWN, VERIFIED


TRANSPLANT_REQUEST = (
    "For completed transplants, group by transport method. Show the average ischemia time and average graft survival."
)
TRANSPLANT = {
    "sample|transplant_matching|match_rec_registry": "Primary key.",
    "sample|transplant_matching|match_status": "Possible values: Completed, Pending.",
    "sample|transplant_matching|donor_ref_reg": "Foreign key to Demographics.",
    "sample|function_and_recovery|recov_don_registry": "Primary key and foreign key to Demographics.",
    "sample|function_and_recovery|org_isch_time": "Cold ischemia in minutes from recovery to transplant.",
    "sample|compatibility_metrics|match_comp_registry": "Foreign key to transplant_matching.",
    "sample|compatibility_metrics|exp_isch_time": "Expected cold ischemia in minutes.",
    "sample|compatibility_metrics|exp_time": "Expected transport in minutes.",
    "sample|logistics|log_match_registry": "Foreign key to transplant_matching.",
    "sample|logistics|trans_method": "Transport method.",
    "sample|risk_evaluation|risk_eval_registry": "Foreign key to transplant_matching.",
    "sample|risk_evaluation|egs_val": "Expected graft survival score.",
}
BREAKDOWN = {
    "sample|transportation|transportdistref": "Foreign key to DisasterEvents.",
    "sample|transportation|delivery_metrics": {"fields_meaning": {"vehicle_metrics": {
        "break_rate": "Percentage of vehicle breakdowns.",
    }}},
    "sample|disasterevents|distregistry": "Primary key.",
    "sample|disasterevents|impact_summary": {"fields_meaning": {"communication_and_transport": {
        "transport_access": "Transport access. Possible values: Full, Limited, Minimal.",
    }}},
}
FACILITY = {
    "sample|encounters|fac_id": "Local facility of encounter.",
    "sample|clinicians|fac_connect": "Primary practice facility.",
    "sample|facilities|fac_key": "Primary key.",
    "sample|encounters|ab_ref": "Foreign key to AssessmentBasics.",
    "sample|assessmentbasics|ab_key": "Primary key.",
}


def checks(contract, sql):
    reviewed, results = review_metric_submission(contract, sql)
    if reviewed != sql:
        raise AssertionError("Evidence-only reviews must preserve SQL")
    return {result.name: result.status for result in results}


class TestEvidenceContracts(unittest.TestCase):
    def test_paired_coverage_requires_two_inputs_and_common_filters(self):
        contract = compile_metric_contract(TRANSPLANT_REQUEST, TRANSPLANT, [])
        self.assertIn("already cover transport", contract.prompt()["total_formula"])
        self.assertTrue(contract.clarification)
        source = (" FROM transplant_matching m JOIN logistics l ON l.log_match_registry = m.match_rec_registry"
                  " JOIN compatibility_metrics c ON c.match_comp_registry = m.match_rec_registry"
                  " JOIN risk_evaluation r ON r.risk_eval_registry = m.match_rec_registry"
                  " WHERE m.match_status = 'Completed' AND l.trans_method IS NOT NULL")
        group = " GROUP BY l.trans_method"
        raw = "SELECT l.trans_method, AVG(regexp_replace(c.exp_isch_time, '[^0-9.]', '', 'g')::numeric), AVG(r.egs_val)"
        both = " AND regexp_replace(c.exp_isch_time, '[^0-9.]', '', 'g')::numeric IS NOT NULL AND r.egs_val IS NOT NULL"
        cases = {
            "independent averages": (raw + source + group, UNKNOWN),
            "shared null mask": (raw + source + both + group, VERIFIED),
            "asymmetric filter": (
                raw.replace("AVG(r.egs_val)", "AVG(r.egs_val) FILTER (WHERE r.egs_val > 0)") + source + both + group,
                UNKNOWN),
            "disjunction": (
                raw + source + " AND (regexp_replace(c.exp_isch_time, '[^0-9.]', '', 'g')::numeric IS NOT NULL OR r.egs_val IS NOT NULL)" + group, UNKNOWN),
            "imputed time": (
                raw.replace("AVG(regexp_replace(c.exp_isch_time, '[^0-9.]', '', 'g')::numeric)", "AVG(COALESCE(regexp_replace(c.exp_isch_time, '[^0-9.]', '', 'g')::numeric, 0))")
                + source + both + group, UNKNOWN),
            "identical filter on both aggregates": (
                ("SELECT l.trans_method, AVG(regexp_replace(c.exp_isch_time, '[^0-9.]', '', 'g')::numeric) FILTER (WHERE r.egs_val IS NOT NULL "
                 "AND regexp_replace(c.exp_isch_time, '[^0-9.]', '', 'g')::numeric IS NOT NULL), AVG(r.egs_val) FILTER (WHERE r.egs_val IS NOT NULL "
                 "AND regexp_replace(c.exp_isch_time, '[^0-9.]', '', 'g')::numeric IS NOT NULL)") + source + group, VERIFIED),
        }
        for label, (sql, status) in cases.items():
            with self.subTest(label=label):
                self.assertEqual(checks(contract, sql)["transplant_paired_coverage"], status)
                self.assertEqual(checks(contract, sql)["transplant_time_formula"], UNKNOWN)

    def test_breakdown_preserves_explicit_categories(self):
        definition = [{"knowledge": "Average Vehicle Breakdown Rate", "definition": "Mean vehicle breakdown percentage."}]
        contract = compile_metric_contract("Average vehicle failure rate in tough conditions", BREAKDOWN, definition)
        self.assertTrue(contract.clarification)
        explicit = compile_metric_contract("Average vehicle failure rate for Limited access", BREAKDOWN, definition)
        self.assertIsNone(explicit.clarification)
        sql = ("SELECT AVG((t.delivery_metrics #>> '{vehicle_metrics,break_rate}')::real)"
               " FROM transportation t JOIN disasterevents d ON t.transportdistref = d.distregistry"
               " WHERE d.impact_summary #>> '{communication_and_transport,transport_access}' = 'Limited'")
        self.assertEqual(checks(explicit, sql), {
            "breakdown_measure_path": VERIFIED, "breakdown_event_link": VERIFIED, "breakdown_access_boundary": UNKNOWN,
        })

    def test_facility_does_not_infer_stress_rule_from_attrition(self):
        definitions = [{"knowledge": "Resource-Demand Differential (RDD)", "definition": "PFIS minus FRAI."},
                       {"knowledge": "Facility Attrition Risk Indicator", "definition": "Engagement and missed visits."}]
        contract = compile_metric_contract("Facilities with serious system strain, ID and gap score.", FACILITY, definitions)
        self.assertTrue(contract.clarification)
        sql = ("SELECT f.fac_key, COUNT(*) FROM facilities f"
               " JOIN clinicians c ON c.fac_connect = f.fac_key GROUP BY f.fac_key")
        self.assertEqual(checks(contract, sql), {
            "facility_encounter_attribution": UNKNOWN, "facility_strain_criteria": UNKNOWN,
        })


class TestEvidenceRecovery(unittest.IsolatedAsyncioTestCase):
    async def test_unresolved_metric_reserves_clarification_after_first_rejection(self):
        for budget in (11, 14):
            with self.subTest(budget=budget):
                await self._check_clarification_budget(budget)

    async def _check_clarification_budget(self, budget):
        request = "Average vehicle breakdown rate in very difficult situations?"
        state = {"user_query": request, "current_phase": 1, "initial_budget": budget, "budget_remaining": budget}
        definitions = [{"knowledge": "Average Vehicle Breakdown Rate", "definition": "Mean vehicle breakdown percentage."}]
        record = {"column_meanings_sha256": digest(BREAKDOWN), "physical_columns": (),
                  "glossary": {"release": "catalog", "terms": []}}
        observations = {"get_schema": "CREATE TABLE transportation (delivery_metrics JSONB);",
                        "get_all_column_meanings": json.dumps(BREAKDOWN),
                        "get_all_knowledge_definitions": json.dumps(definitions)}
        costs = dict.fromkeys(observations, 1) | {"submit_sql": 3, "execute_sql": 1, "ask_user": 2}
        actions = []
        first = "SELECT AVG((delivery_metrics #>> '{vehicle_metrics,break_rate}')::real) FROM transportation"

        async def tool(action, args):
            actions.append(action)
            state["budget_remaining"] -= costs[action]
            if action == "submit_sql":
                if args["sql"] == first:
                    return GENERIC_PHASE_ONE_REJECTION
                state["task_done"] = True
                return "Phase 1 correct!"
            if action == "ask_user":
                return "Only include Limited access."
            return observations[action]

        async def complete(_system, prompt):
            body = json.loads(prompt.split("\n", 1)[1])
            if actions[-1] == "get_all_knowledge_definitions":
                self.assertEqual(body["allowed_actions"], ["SUBMIT"])
                return json.dumps({"action": "SUBMIT", "value": first})
            if actions[-1] == "submit_sql":
                self.assertIn("ASK", body["allowed_actions"])
                questions = [item["unresolved_metric_clarification"] for item in body["history"]
                             if "unresolved_metric_clarification" in item]
                self.assertEqual(questions, ["Which transport-access categories qualify for the population?"])
                return json.dumps({"action": "ASK", "value": questions[0]})
            self.assertIn("SUBMIT", body["allowed_actions"])
            return json.dumps({"action": "SUBMIT", "value": first + " WHERE 1=1"})

        await run_recovery_contract(state, record, tool, complete, tool_costs=costs, p1_case_metrics=True)
        self.assertEqual(actions, [*observations, "submit_sql", "ask_user", "submit_sql"])
        self.assertEqual(state["budget_remaining"], budget - 11)
