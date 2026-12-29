# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import sqlite3
import unittest
from contextlib import closing

from examples.sql_benchmark.bird_intent import decide_intent
from examples.sql_benchmark.bird_intent_contract import request_obligations
from examples.sql_benchmark.bird_intent_language import ground_language
from examples.sql_benchmark.bird_plan_sql import build_plan_catalog
from examples.sql_benchmark.bird_response_contract import build_response_contract
from examples.sql_benchmark.bird_zero_shot import paid_columns


DDL = """CREATE TABLE desk_log (
    id INT PRIMARY KEY,
    station TEXT,
    intake_site TEXT,
    completion_site TEXT,
    status TEXT,
    refund_amount INT,
    actual_minutes INT,
    billable_minutes INT
);"""
PAID = {"test|desk_log|status": "Exact values CLEARED for cleared and QUEUED for queued.",
        "test|desk_log|refund_amount": "Recorded refund amount. NULL means no recorded amount."}
GLOSSARY = {"release": "test", "terms": [
    {"id": "completion_site", "term": "Completion site", "aliases": ["site de clôture"],
     "columns": ["desk_log.completion_site"]},
    {"id": "intake_site", "term": "Intake site", "aliases": ["site de réception"],
     "columns": ["desk_log.intake_site"]},
]}


class FirstSQLContractTests(unittest.TestCase):
    def setUp(self):
        self.catalog = build_plan_catalog(DDL, PAID)
        self.columns = paid_columns(PAID, DDL)

    def decision(self, question, plan):
        return decide_intent("contrastive", plan, question, self.catalog, [], self.columns,
                             language=ground_language(question, self.catalog, GLOSSARY),
                             obligations=request_obligations(question, self.catalog, GLOSSARY))

    def test_scoped_literal_and_scalar_limit_preserve_a_true_countable_set(self):
        question = "Return the average billable minutes of CLEARED jobs. Keep recorded zero values and ignore NULL."
        plan = {"project": [{"name": "average", "expr": ["avg", "desk_log.billable_minutes"]}],
                "where": [["eq", "desk_log.status", "'CLEARED'"]], "limit": 1}
        outcome = self.decision(question, plan)
        self.assertIn('AVG("desk_log"."billable_minutes")', outcome.sql)
        self.assertIn(" = 'CLEARED'", outcome.sql)
        self.assertNotIn("LIMIT", outcome.sql)
        self.assertEqual({"literal_delimiters", "scalar_limit_redundant"},
                         {item["code"] for item in outcome.audit["plan_revisions"]})
        self.assertEqual("'CLEARED'", plan["where"][0][2])

    def test_repair_a_clear_count_and_non_null_filter(self):
        question = "Return the number of CLEARED jobs with a non-NULL refund amount."
        plan = {"project": [{"name": "status", "expr": "desk_log.status"},
                            {"name": "number", "expr": ["sum", "desk_log.refund_amount"]}],
                "where": [["eq", "desk_log.refund_amount", 0]], "group": ["desk_log.status"], "limit": 1}
        outcome = self.decision(question, plan)
        self.assertIn('COUNT("desk_log"."refund_amount")', outcome.sql)
        self.assertIn('NOT "desk_log"."refund_amount" IS NULL', outcome.sql)
        self.assertIn(" = 'CLEARED'", outcome.sql)
        self.assertNotIn("GROUP BY", outcome.sql)
        self.assertNotIn(" = 0", outcome.sql)

    def test_evidenced_group_and_category_keep_explicit_ranked_cap(self):
        question = "For each station, return station and total actual minutes of CLEARED jobs. Order by total minutes descending and keep the top 1."
        plan = {"project": [{"name": "station", "expr": "desk_log.station"},
                            {"name": "minutes", "expr": ["sum", "desk_log.actual_minutes"]}],
                "order": [{"expr": ["sum", "desk_log.actual_minutes"], "desc": True}], "limit": 1}
        outcome = self.decision(question, plan)
        self.assertIn('GROUP BY "desk_log"."station"', outcome.sql)
        self.assertIn(" = 'CLEARED'", outcome.sql)
        self.assertIn("LIMIT 1", outcome.sql)

    def test_two_different_binding_axes_do_not_veto_explicit_roles(self):
        question = "Pour les interventions CLEARED, donnez le site de clôture et le total des minutes effectives par site de clôture."
        plan = {"project": [{"name": "site", "expr": "desk_log.completion_site"},
                            {"name": "minutes", "expr": ["sum", "desk_log.actual_minutes"]}],
                "group": ["desk_log.completion_site"], "order": [{"expr": "desk_log.intake_site", "desc": True}]}
        outcome = self.decision(question, plan)
        self.assertIn('SUM("desk_log"."actual_minutes")', outcome.sql)
        self.assertIn('GROUP BY "desk_log"."completion_site"', outcome.sql)
        self.assertIn(" = 'CLEARED'", outcome.sql)
        self.assertNotIn("ORDER BY", outcome.sql)
        self.assertEqual({"desk_log.actual_minutes", "desk_log.completion_site"}, set(outcome.audit["confirmed_bindings"]))

    def test_generic_minutes_still_has_material_ambiguity(self):
        outcome = self.decision("Return the total minutes of CLEARED jobs.", {
            "project": [{"name": "minutes", "expr": ["sum", "desk_log.actual_minutes"]}]})
        self.assertIsNone(outcome.sql)
        self.assertEqual("material_binding_ambiguous", outcome.audit["contrast"])
        self.assertEqual("disambiguation", outcome.audit["stage"])

    def test_negated_category_is_not_inferred_and_rejection_has_path(self):
        request = "Return station and average actual minutes for jobs that are not CLEARED."
        self.assertFalse(request_obligations(request, self.catalog, GLOSSARY).categories)
        outcome = self.decision(request, {"project": [{"name": "station", "expr": "desk_log.station"},
                                                      {"name": "minutes", "expr": ["avg", "desk_log.actual_minutes"]}]})
        self.assertIsNone(outcome.sql)
        self.assertEqual("compile", outcome.audit["stage"])
        self.assertEqual("grain_mismatch", outcome.audit["error_code"])
        self.assertEqual("/project/0/expr", outcome.audit["error_path"])

    def test_count_repair_uses_the_declared_entity_key_and_preserves_a_requested_cap(self):
        schema = """CREATE TABLE pending_tickets (
            ticket_id INT, desk TEXT, weight INT, PRIMARY KEY(ticket_id)
        );"""
        catalog = build_plan_catalog(schema, {})
        question = "Return desk and number of tickets per desk. Keep the top 1."
        language = ground_language(question, catalog)
        contract = build_response_contract(question, catalog, None, language)
        self.assertEqual("pending_tickets.ticket_id", contract.count["key"])
        plan = {"project": [{"name": "desk", "expr": "pending_tickets.desk"},
                            {"name": "n", "expr": ["sum", "pending_tickets.ticket_id"]}],
                "group": ["pending_tickets.desk"], "limit": 1}
        revised, _ = contract.reconcile(plan)
        self.assertEqual(["count", "pending_tickets.ticket_id"], revised["project"][1]["expr"])
        self.assertEqual(1, revised["limit"])
        plan["project"][1]["expr"] = ["sum", "pending_tickets.weight"]
        revised, _ = contract.reconcile(plan)
        self.assertEqual(["sum", "pending_tickets.weight"], revised["project"][1]["expr"])

    def test_shadow_handles_order_alias_and_unsupported_sql(self):
        question = "Return exactly 2 columns, id then station. Order by id ascending."
        contract = build_response_contract(question, self.catalog, GLOSSARY, ground_language(question, self.catalog))
        self.assertEqual([], contract.review("SELECT id AS key, station FROM desk_log ORDER BY key")["findings"])
        self.assertEqual([], contract.review("SELECT id, station FROM desk_log ORDER BY 1")["findings"])
        self.assertEqual({"coverage": [], "findings": []}, contract.review("SELECT ("))

    def test_projection_and_row_limit_are_independent_when_both_are_explicit(self):
        question = "Return exactly 2 columns, id then station. Return exactly 2 rows. Order by id ascending."
        contract = build_response_contract(question, self.catalog, GLOSSARY, ground_language(question, self.catalog))
        sql = "SELECT id, station FROM desk_log ORDER BY id LIMIT 2"
        self.assertEqual([], contract.review(sql)["findings"])
        plan = {"project": [{"name": "id", "expr": "desk_log.id"},
                            {"name": "station", "expr": "desk_log.station"}], "limit": 2}
        self.assertEqual(2, contract.reconcile(plan)[0]["limit"])

    def test_recorded_count_keeps_zeroes_duplicate_values_and_unlinked_rows(self):
        ddl = """CREATE TABLE devices (
            device_id INT PRIMARY KEY
        );
        CREATE TABLE log_samples (
            sample_id INT PRIMARY KEY,
            device_id INT REFERENCES devices(device_id),
            mass INT,
            batch TEXT
        );"""
        metadata = {"demo|log_samples|mass": "Weight in kg. NULL means unrecorded.",
                    "demo|log_samples|batch": "Exact batch code amber or violet."}
        catalog = build_plan_catalog(ddl, metadata)
        question = "How many amber samples have a recorded weight? Include samples without a device."
        language = ground_language(question, catalog)
        contract = build_response_contract(question, catalog, None, language)
        plan = {"project": [{"name": "batch", "expr": "log_samples.batch"},
                            {"name": "n", "expr": ["add", "log_samples.sample_id", "log_samples.mass"]}],
                "group": ["log_samples.batch"], "complete": ["log_samples.batch"]}
        result = decide_intent("contrastive", plan, question, catalog, [], paid_columns(metadata, ddl),
                               language=language, response_contract=contract)
        self.assertIn('COUNT("log_samples"."mass")', result.sql)
        self.assertNotIn("JOIN", result.sql)
        self.assertNotIn("GROUP BY", result.sql)
        with closing(sqlite3.connect(":memory:")) as database:
            database.executescript(ddl + """
                INSERT INTO log_samples VALUES
                    (1,1,7,'amber'),(2,1,7,'amber'),(3,NULL,0,'amber'),
                    (4,NULL,NULL,'amber'),(5,NULL,11,'violet');
            """)
            self.assertEqual((3,), database.execute(result.sql).fetchone())
        for variant in (question.replace("amber", "purple"), question.replace("amber", "amber or violet"),
                        question.replace("samples have", "devices have"),
                        question.replace("Include samples without a device.", "Include samples only for device 1.")):
            with self.subTest(variant=variant):
                candidate = build_response_contract(variant, catalog, None, ground_language(variant, catalog))
                self.assertNotIn("field", candidate.count)
                self.assertEqual(plan, candidate.reconcile(plan)[0])

    def test_closed_cohort_repairs_only_an_unattested_category(self):
        ddl = """CREATE TABLE lab_samples (
            id INT PRIMARY KEY,
            station TEXT,
            gross_yield INT,
            net_yield INT,
            mode TEXT
        );"""
        metadata = {"demo|lab_samples|mode": "Exact values DRY for dry and WET for wet."}
        catalog = build_plan_catalog(ddl, metadata)
        question = ("For each station, return station, average gross yield and average net yield, in that order. "
                    "Use only samples where both yields are recorded.")
        plan = {"project": [{"name": "station", "expr": "lab_samples.station"},
                            {"name": "gross", "expr": ["avg", "lab_samples.gross_yield"]},
                            {"name": "net", "expr": ["avg", "lab_samples.net_yield"]}],
                "where": [["eq", "lab_samples.mode", "DRY"]]}
        for variant, keep in ((question, False), (question.replace("only samples", "only DRY samples"), True),
                              (question + " Restrict to schedules in the western region.", True)):
            with self.subTest(variant=variant):
                language = ground_language(variant, catalog)
                response = build_response_contract(variant, catalog, None, language)
                result = decide_intent("contrastive", plan, variant, catalog, [], paid_columns(metadata, ddl),
                                       language=language, response_contract=response)
                removed = "remove_unattested_category_from_closed_cohort" in {
                    item["code"] for item in result.audit["plan_revisions"]}
                self.assertEqual(not keep, removed)
                if not keep:
                    self.assertIn('NOT "lab_samples"."net_yield" IS NULL', result.sql)

    def test_recorded_count_accepts_french_space_before_question_mark(self):
        ddl = """CREATE TABLE gathered_weighings (
            weighing_id INT PRIMARY KEY, weight INT
        );"""
        catalog = build_plan_catalog(ddl, {})
        question = "Combien de pesées ont un poids enregistré ?"
        contract = build_response_contract(question, catalog, None, ground_language(question, catalog))
        self.assertEqual(contract.count["field"], "gathered_weighings.weight")
        self.assertEqual(question[slice(*contract.count["measure_span"])], "poids")
