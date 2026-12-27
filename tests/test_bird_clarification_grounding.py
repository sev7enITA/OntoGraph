# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import asyncio
import importlib.util
import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch


@unittest.skipUnless(importlib.util.find_spec("sqlglot"), "requires the benchmark SQL parser")
class ClarificationGroundingTests(unittest.TestCase):
    meanings = {
        "operations|allocations|attributes": {
            "column_meaning": "JSONB. Allocation details.",
            "fields_meaning": {
                "routing": {
                    "queue": "TEXT. Possible values: Primary, Deferred, Overflow.",
                    "channel": "TEXT. Possible values: Email, Batch, Manual.",
                },
            },
        },
        "operations|allocations|state": "TEXT. Possible values: Open, Pending, Closed.",
    }

    def review(self, sql, reply, *, prior_sql="", meanings=None):
        from examples.sql_benchmark.bird_clarification_grounding import review_clarification_predicates

        return review_clarification_predicates(
            sql, self.meanings if meanings is None else meanings, reply, prior_sql=prior_sql,
        )

    def test_scopes_an_unmapped_output_question_to_a_plain_column_proxy(self):
        from examples.sql_benchmark.bird_clarification_grounding import clarification_for_unmapped_output

        request = "List allocations and their custom queue category."
        proxy = "SELECT id, state AS custom_queue_category FROM allocations"
        glossary = {"terms": []}
        self.assertEqual(clarification_for_unmapped_output(request, proxy, glossary),
                         "What definition or calculation should I use for the custom queue category in this request?")
        for question, sql, terms in (
            (request + " Use the stored state as that category.", proxy, []),
            (request, proxy.replace("state AS", "custom_queue_category AS"), []),
            (request, proxy.replace("state AS", "CASE WHEN state = 'Open' THEN 'Primary' END AS"), []),
            (request, proxy, [{"term": "Queue category", "definition": "Convert the stored state."}]),
            (request + " Include the custom risk score.", proxy, []),
        ):
            with self.subTest(question=question, sql=sql, terms=terms):
                self.assertIsNone(clarification_for_unmapped_output(question, sql, {"terms": terms}))

    def test_detects_new_widening_and_catalog_cross_field_binding(self):
        findings = self.review(
            """
            SELECT COUNT(*) FROM allocations AS a
            WHERE a.attributes -> 'routing' ->> 'queue' IN ('Deferred', 'Overflow')
              AND a.attributes -> 'routing' ->> 'channel' = 'Deferred'
            """,
            "Restrict the queue to deferred allocations.",
            prior_sql="SELECT COUNT(*) FROM allocations WHERE state = 'Pending'",
        )
        self.assertEqual(
            [(finding["reason"], finding["field"], finding["values"]) for finding in findings], [
                ("enum_alternative_not_confirmed", ["allocations", "attributes", "routing", "queue"], ["Overflow"]),
                ("enum_outside_declared_domain", ["allocations", "attributes", "routing", "channel"], ["Deferred"]),
            ],
        )
        self.assertEqual(findings[1]["declared_values"], ["Email", "Batch", "Manual"])

    def test_preserves_equivalent_sql_and_two_explicitly_authorized_fields(self):
        for expression in (
            "LOWER(a.attributes -> 'routing' ->> 'queue') = 'deferred'",
            "'Deferred' = a.attributes #>> '{routing,queue}'",
            "jsonb_extract_path_text(a.attributes, 'routing', 'queue') IN ('Deferred')",
            "(a.attributes -> 'routing' ->> 'queue')::text IN ('Deferred')",
        ):
            with self.subTest(expression=expression):
                sql = f"""
                WITH selected AS (
                    SELECT a.state FROM allocations a
                    WHERE {expression}
                      AND a.attributes -> 'routing' ->> 'channel' = 'Batch'
                )
                SELECT COUNT(*) FROM selected
                """
                self.assertEqual(self.review(sql, "Use both the Deferred queue and Batch channel."), ())

    def test_accepts_two_explicit_alternatives_and_flags_new_unconfirmed_or(self):
        sql = "SELECT 1 FROM allocations WHERE (state = 'Pending' OR state = 'Open')"
        self.assertEqual(self.review(sql, "Use pending or open allocations."), ())
        findings = self.review(sql, "Use pending allocations.")
        self.assertEqual(findings[0]["reason"], "enum_alternative_not_confirmed")
        self.assertEqual(findings[0]["values"], ["Open"])

    def test_exact_field_value_outranks_incidental_names_in_a_policy_title(self):
        sql = "SELECT 1 FROM allocations WHERE state IN ('Pending', 'Closed')"
        findings = self.review(sql, "The closed-work policy covers rows whose state is exactly 'Pending'.")
        self.assertEqual(findings[0]["values"], ["Closed"])
        self.assertEqual(findings[0]["clarification_values"], ["Pending"])
        self.assertEqual(self.review(sql, "The state is exactly 'Pending' or 'Closed'."), ())

    def test_scopes_findings_to_sources_used_by_the_submission(self):
        body = "WITH sample AS (SELECT * FROM allocations WHERE state = 'Unknown')"
        used = self.review(f"{body} SELECT COUNT(*) FROM sample", "Choose pending allocations.")
        self.assertEqual(used[0]["reason"], "enum_outside_declared_domain")
        for sql in (
            f"{body} SELECT COUNT(*) FROM allocations WHERE state = 'Pending'",
            """SELECT COUNT(*) FROM allocations a
               WHERE NOT EXISTS (SELECT 1 FROM allocations WHERE id = a.id AND state = 'Unknown')""",
        ):
            with self.subTest(sql=sql):
                self.assertEqual(self.review(sql, "Choose pending allocations."), ())

    def test_declared_domain_does_not_decide_when_both_fields_allow_a_label(self):
        meanings = {
            "ops|tasks|state": "TEXT. Possible values: Awaiting, Done.",
            "ops|tasks|queue": "TEXT. Possible values: Awaiting, Urgent.",
        }
        sql = "SELECT * FROM tasks WHERE state = 'Awaiting' AND queue = 'Awaiting'"
        self.assertEqual(self.review(sql, "Include awaiting work.", meanings=meanings), ())

    def test_no_catalog_evidence_or_uncertain_predicate_is_fail_open(self):
        sql = "SELECT 1 FROM allocations WHERE state IN ('Pending', 'Unknown')"
        cases = (
            (sql, "Only pending work.", {}),
            (sql, "Only pending work.", {"ops|allocations|state": "Examples may include Pending, Open."}),
            (sql, "Only pending work.", {"ops|allocations|state": "Possible values: e.g. Pending, Open."}),
            (sql, "Use work allocated to Phoenix.", self.meanings),
            ("SELECT 1 FROM allocations WHERE state NOT IN ('Pending', 'Unknown')",
             "Only pending work.", self.meanings),
            ("SELECT 1 FROM allocations a JOIN orders o ON a.id = o.id WHERE state IN ('Pending', 'Unknown')",
             "Only pending work.", self.meanings),
            ("WITH allocations AS (SELECT state FROM orders) SELECT * FROM allocations WHERE state = 'Unknown'",
             "Only pending work.", self.meanings),
            ("SELECT * FROM allocations WHERE upper(coalesce(state, 'Pending')) = 'Unknown'",
             "Only pending work.", self.meanings),
        )
        for statement, reply, meanings in cases:
            with self.subTest(sql=statement, reply=reply, meanings=meanings):
                self.assertEqual(self.review(statement, reply, meanings=meanings), ())

    def test_unchanged_filters_and_values_mentioned_only_in_substrings_are_preserved(self):
        candidate = "SELECT COUNT(*) FROM allocations a WHERE a.state IN ('Pending', 'Unopened')"
        old = "SELECT 1 FROM allocations WHERE state IN ('Pending', 'Unopened')"
        self.assertEqual(self.review(candidate, "Use pending allocations.", prior_sql=old), ())
        findings = self.review(candidate, "Use unopened and pending allocations.")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["clarification_values"], ["Pending"])

    def test_selects_only_the_evidenced_filter_change(self):
        from examples.sql_benchmark.bird_clarification_grounding import verified_clarification_revision

        prior = "SELECT COUNT(*) FROM allocations WHERE id > 0"
        original = prior + " AND state IN ('Pending', 'Closed')"
        answer = "State is exactly 'Pending'."
        findings = self.review(original, answer, prior_sql=prior)
        accepted = prior + " AND state = 'Pending'"
        self.assertTrue(verified_clarification_revision(
            original, accepted, self.meanings, answer, findings, prior_sql=prior))
        for revised in (prior, accepted.replace("id > 0", "id > 1"),
                        accepted.replace("COUNT(*)", "MAX(id)"), accepted + " ORDER BY 1",
                        prior + " AND (state = 'Pending' OR state = 'Open')"):
            with self.subTest(revised=revised):
                self.assertFalse(verified_clarification_revision(
                    original, revised, self.meanings, answer, findings, prior_sql=prior))
        paraphrase = "Include pending work and other cases with inactive processing."
        soft_findings = self.review(original, paraphrase, prior_sql=prior)
        self.assertFalse(verified_clarification_revision(
            original, accepted, self.meanings, paraphrase, soft_findings, prior_sql=prior))

    def test_removes_only_a_new_predicate_with_no_declared_literal(self):
        from examples.sql_benchmark.bird_clarification_grounding import verified_clarification_revision

        prior = "SELECT COUNT(*) FROM allocations WHERE id > 0"
        queue = "attributes -> 'routing' ->> 'queue'"
        channel = "attributes -> 'routing' ->> 'channel'"
        reply = "Queue is exactly 'Deferred'."
        accepted = f"{prior} AND {queue} = 'Deferred'"
        for channel_values, authorized in (("('Deferred')", True), ("('Deferred', 'Batch')", False)):
            with self.subTest(channel_values=channel_values):
                draft = f"{prior} AND {queue} IN ('Deferred', 'Overflow') AND {channel} IN {channel_values}"
                findings = self.review(draft, reply, prior_sql=prior)
                self.assertEqual(len(findings), 2)
                self.assertEqual(verified_clarification_revision(
                    draft, accepted, self.meanings, reply, findings, prior_sql=prior), authorized)

    def test_controller_selects_once_after_a_fresh_clarification(self):
        from examples.sql_benchmark import bird_contract_agent as contract
        from ontograph.model import digest

        prefix = "SELECT COUNT(*) FROM allocations WHERE id > 0"
        draft = prefix + " AND state IN ('Pending', 'Closed')"
        correct = prefix + " AND state = 'Pending'"
        tools = dict(get_schema=1, get_all_column_meanings=1, get_all_knowledge_definitions=1,
                     ask_user=2, execute_sql=1, submit_sql=3)
        record = {"column_meanings_sha256": digest(self.meanings), "physical_columns": {},
                  "glossary": {"release": "test", "terms": []}}

        for enabled, response, expected, review_count in (
            (False, correct, draft, 0), (True, correct, correct, 1),
            (True, correct.replace("id > 0", "id > 1"), draft, 1),
        ):
            with self.subTest(enabled=enabled, response=response):
                state = dict(initial_budget=14, budget_remaining=14, current_phase=1,
                             user_query="Count in-scope allocations.", task_done=False)
                asks, submissions, reviews = [], [], []

                async def tool(name, args):
                    state["budget_remaining"] -= tools[name]
                    if name == "ask_user":
                        asks.append(args["question"])
                        return "State is exactly 'Pending'." if len(asks) == 2 else contract.OUT_OF_SCOPE_REPLY
                    if name == "submit_sql":
                        submissions.append(args["sql"])
                        if len(submissions) == 1:
                            return contract.GENERIC_PHASE_ONE_REJECTION
                        state["task_done"] = True
                        return "Phase 1 correct!" if args["sql"] == correct else contract.GENERIC_PHASE_ONE_REJECTION
                    return {"get_schema": "", "get_all_column_meanings": json.dumps(self.meanings),
                            "get_all_knowledge_definitions": "[]", "execute_sql": "count\n-----\n1"}[name]

                async def complete(system, prompt):
                    if system == contract.P1_CLARIFICATION_REVIEW:
                        reviews.append(json.loads(prompt.split("\n", 1)[1]))
                        return json.dumps({"action": "SUBMIT", "value": response})
                    if len(asks) <= len(submissions):
                        return json.dumps({"action": "ASK", "value": "Which state is in scope?"})
                    return json.dumps({"action": "SUBMIT", "value": draft if submissions else prefix})

                with patch.dict(sys.modules, {"system_agent": SimpleNamespace(),
                                              "system_agent.callbacks": SimpleNamespace(TOOL_COSTS=tools)}):
                    asyncio.run(contract.run_recovery_contract(
                        state, record, tool, complete, clarification_grounding=enabled, p1_zero_shot=False))
                self.assertEqual(submissions, [prefix, expected])
                self.assertEqual(len(reviews), review_count)
                self.assertEqual(state["budget_remaining"], 0)
                if reviews:
                    self.assertEqual(reviews[0]["findings"][0]["values"], ["Closed"])
                    self.assertEqual(state["p1_clarification_review"]["selected"], expected == correct)
