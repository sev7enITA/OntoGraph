# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
import asyncio
import copy
from dataclasses import replace
import json
import sqlite3
import sys
import types
import unittest
from unittest.mock import patch

try:
    from examples.sql_benchmark import bird_contract_agent as agent
    from examples.sql_benchmark.bird_contract_agent import review_p1_sql, run_recovery_contract
    from examples.sql_benchmark.dataagent_sql_contract import select_sql_answer
    from examples.sql_benchmark.sql_attestation import OutputGrain, Population, Scope, SqlAttestor, candidate_id
except ModuleNotFoundError as error:
    if error.name != "sqlglot":
        raise
    raise unittest.SkipTest("SQL attestation requires the optional sqlglot dependency") from error


class SnapshotCase(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
        CREATE TABLE orders (id INTEGER PRIMARY KEY, region TEXT, kind TEXT, amount INTEGER);
        INSERT INTO orders VALUES (1,'EU','claim',10),(2,'EU',NULL,10),(3,'EU','sale',NULL),(4,'US','claim',5);
        """)
        self.probes = []
        self.scope = Scope("catalog-r1", "fixture-r1", "orders", "orders",
                           ("id", "region", "kind", "amount"), (Population("EU", "region = 'EU'"),),
                           (OutputGrain("amount", 0, ()),), ("id",))
        self.attestor = SqlAttestor(self.scope, "sqlite", self.read)

    def read(self, sql):
        self.probes.append(sql)
        return self.db.execute(sql).fetchone()[0]

    def assess(self, sql, attestor=None):
        attestor = attestor or self.attestor
        return attestor.select("draft", {"draft": sql}).selection.assessments["draft"]


class NativeAttestationTests(SnapshotCase):
    def test_population_reads_counterexample_and_respects_sql_nulls(self):
        equivalent = self.assess("SELECT SUM(o.amount) FROM orders o WHERE o.region IN ('EU')")
        wrong = self.assess("SELECT SUM(amount) FROM orders WHERE region <> 'US' AND kind IS NOT NULL")
        self.assertTrue(equivalent.verified)
        self.assertEqual(wrong.population, "contradicted")
        self.assertEqual(wrong.grain, "verified")
        self.assertEqual(len(self.probes), 2)

    def test_filtered_output_population_uses_where_and_aggregate_filter(self):
        scope = replace(self.scope, population=(Population("claim", "region='EU' AND kind='claim'", 0),))
        attestor = SqlAttestor(scope, "sqlite", self.read)
        verified = self.assess("SELECT SUM(amount) FILTER (WHERE kind='claim') FROM orders WHERE region='EU'", attestor)
        rejected = self.assess("SELECT SUM(amount) FILTER (WHERE kind='sale') FROM orders WHERE region='EU'", attestor)
        self.assertTrue(verified.verified)
        self.assertEqual(rejected.population, "contradicted")
        compound = self.assess(
            "SELECT SUM(amount) FILTER (WHERE kind IS NOT NULL AND kind='claim') FROM orders WHERE region='EU'",
            attestor,
        )
        self.assertTrue(compound.verified)

    def test_group_keys_and_missing_projection(self):
        scope = replace(self.scope, grain=(OutputGrain("group", 0, ("kind",)),
                                           OutputGrain("amount", 1, ("kind",))))
        attestor = SqlAttestor(scope, "sqlite", self.read)
        checked = self.assess("SELECT kind AS k, SUM(amount) FROM orders WHERE region='EU' GROUP BY 1", attestor)
        missing = self.assess("SELECT kind FROM orders WHERE region='EU' GROUP BY kind", attestor)
        wrong = self.assess("SELECT region, SUM(amount) FROM orders WHERE region='EU' GROUP BY region", attestor)
        self.assertTrue(checked.verified)
        self.assertEqual(missing.grain, "unknown")
        self.assertEqual(wrong.grain, "contradicted")

    def test_coverage_limit_transport_offset_and_requested_top(self):
        scope = replace(self.scope, grain=(OutputGrain("entity", 0, ("id",)),))
        full = "SELECT id FROM orders WHERE region='EU' ORDER BY id"
        self.assertTrue(self.assess(full, SqlAttestor(scope, "sqlite", self.read)).verified)
        self.assertEqual(self.assess(full + " LIMIT 2", SqlAttestor(scope, "sqlite", self.read)).coverage, "contradicted")
        self.assertEqual(self.assess(full + " LIMIT 4", SqlAttestor(scope, "sqlite", self.read, row_cap=2)).coverage,
                         "contradicted")
        self.assertEqual(self.assess(full + " LIMIT 4 OFFSET 1", SqlAttestor(scope, "sqlite", self.read)).coverage,
                         "contradicted")
        top = SqlAttestor(replace(scope, top=2), "sqlite", self.read, row_cap=2)
        self.assertEqual(self.assess(full + " LIMIT 2", top).coverage, "verified")
        self.assertEqual(self.assess("SELECT id FROM orders WHERE region='EU' LIMIT 2", top).coverage, "unknown")

    def test_empty_snapshot_can_prove_equivalence_without_reading_answer(self):
        self.db.execute("DELETE FROM orders")
        result = self.assess("SELECT SUM(amount) FROM orders WHERE region='US'")
        self.assertTrue(result.verified)
        self.assertTrue(all("SUM(" not in probe for probe in self.probes))

    def test_unsupported_shapes_and_native_failure_are_unknown(self):
        for sql in ("SELECT SUM(o.amount) FROM orders o JOIN orders p ON o.id=p.id",
                    "WITH orders AS (SELECT 1) SELECT * FROM orders",
                    "SELECT generate_series(1,2) FROM orders",
                    "SELECT SUM(amount) OVER () FROM orders",
                    "SELECT SUM(amount) FROM orders; SELECT 1",
                    "SELECT SUM(amount) FROM hidden_table",
                    "SELECT SUM(unmapped_column) FROM orders",
                    "SELECT SUM(amount) FROM orders WHERE region=unknown_function()"):
            with self.subTest(sql=sql):
                checked = self.assess(sql)
                self.assertEqual(checked.population, "unknown")
        self.assertFalse(self.probes)

        def unavailable(_sql):
            raise RuntimeError("statement timeout")

        review = SqlAttestor(self.scope, "sqlite", unavailable).select(
            "draft", {"draft": "SELECT SUM(amount) FROM orders WHERE region='US'"})
        self.assertEqual(review.selection.selected, "draft")
        self.assertEqual(review.selection.assessments["draft"].population, "unknown")
        self.assertEqual(review.attestations["draft"].reads, 1)

    def test_postgres_unquoted_identifier_is_folded_without_using_a_probe(self):
        scope = replace(self.scope, relation='"Orders"', columns=("Amount", "Region", "ID"),
                        population=(Population("EU", '"Region" = \'EU\''),), row_keys=('"ID"',))
        attestor = SqlAttestor(scope, "postgres", self.read)
        self.assertEqual(self.assess('SELECT SUM("Amount") FROM "Orders" WHERE Region=\'EU\'', attestor).population,
                         "unknown")
        self.assertFalse(self.probes)

    def test_duckdb_or_sqlite_case_insensitivity_preserves_case_of_binding(self):
        self.assertTrue(self.assess('SELECT SUM(AMOUNT) FROM "ORDERS" WHERE REGION=\'EU\'').verified)

    def test_unfiltered_obligations_are_one_conjunction(self):
        scope = replace(self.scope, population=(Population("EU", "region = 'EU'"),
                                                Population("claim", "kind = 'claim'")))
        attestor = SqlAttestor(scope, "sqlite", self.read)
        both = self.assess("SELECT SUM(amount) FROM orders WHERE kind = 'claim' AND region = 'EU'", attestor)
        partial = self.assess("SELECT SUM(amount) FROM orders WHERE region = 'EU'", attestor)
        self.assertTrue(both.verified)
        self.assertEqual(partial.population, "contradicted")
        self.assertEqual(len(self.probes), 2)

    def test_filtered_obligations_are_conjoined_per_output_position(self):
        scope = replace(self.scope, grain=(OutputGrain("claims", 0, ()), OutputGrain("sales", 1, ())),
                        population=(Population("EU", "region = 'EU'"), Population("claim", "kind = 'claim'", 0),
                                    Population("counted", "amount IS NOT NULL", 0),
                                    Population("sale", "kind = 'sale'", 1)))
        attestor = SqlAttestor(scope, "sqlite", self.read)
        outputs = ("SELECT COUNT(*) FILTER (WHERE kind = 'claim' AND amount IS NOT NULL), "
                   "COUNT(*) FILTER (WHERE kind = 'sale') FROM orders WHERE region = 'EU'")
        self.assertTrue(self.assess(outputs, attestor).verified)
        self.assertEqual(self.assess(outputs.replace("'sale'", "'claim'"), attestor).population, "contradicted")
        self.assertEqual(self.assess(outputs.replace(" AND amount IS NOT NULL", ""), attestor).population,
                         "verified")  # Every claim row of this snapshot has an amount.
        self.assertEqual(self.assess(outputs.replace("region = 'EU'", "region = 'US'"), attestor).population,
                         "contradicted")
        # One output that states the whole conjunction in its WHERE satisfies the same obligations.
        single = SqlAttestor(replace(scope, grain=scope.grain[:1], population=scope.population[:2]),
                             "sqlite", self.read)
        self.assertTrue(self.assess("SELECT COUNT(*) FROM orders WHERE region = 'EU' AND kind = 'claim'",
                                    single).verified)
        # A governed output with its own filter reads fewer rows than the unfiltered obligation states.
        unfiltered = SqlAttestor(self.scope, "sqlite", self.read)
        narrowed = self.assess("SELECT SUM(amount) FILTER (WHERE kind = 'claim') FROM orders WHERE region = 'EU'",
                               unfiltered)
        self.assertEqual(narrowed.population, "unknown")

    def test_wrong_where_stays_contradicted_under_a_conditional_output(self):
        # The global WHERE is compared first; only a compatible WHERE defers to the output's own condition.
        query = "SELECT {} FROM orders WHERE region = '{}'"
        for projection in ("SUM(CASE WHEN kind = 'claim' THEN amount END)",
                           "SUM(CASE WHEN kind = 'claim' THEN amount ELSE 1 END)",
                           "SUM(amount) FILTER (WHERE kind = 'claim')", "SUM(IIF(kind = 'claim', amount, 0))"):
            with self.subTest(projection):
                self.probes.clear()
                wrong = self.attestor.attest(query.format(projection, "US"))
                self.assertEqual(wrong.witness.population, ())
                self.assertNotIn("unresolved_population", wrong.limitations)
                self.assertEqual(self.assess(query.format(projection, "US")).population, "contradicted")
                self.assertEqual(self.assess(query.format(projection, "EU")).population, "unknown")
                self.assertEqual(len(self.probes), 2)  # One counterexample search per wrong WHERE, none after.

    def test_conditional_aggregate_is_resolved_only_in_safe_forms(self):
        scope = replace(self.scope, population=(Population("claim", "region='EU' AND kind='claim'", 0),))
        attestor = SqlAttestor(scope, "sqlite", self.read)
        query = "SELECT {} FROM orders WHERE region='EU'"
        safe = ("SUM(CASE WHEN kind='claim' THEN amount END)",
                "SUM(CASE WHEN kind='claim' THEN amount ELSE 0 END)",
                "SUM((CASE WHEN kind='claim' THEN amount ELSE NULL END))",
                "ROUND(AVG(CASE WHEN kind='claim' THEN amount END), 2)",
                "COUNT(CASE WHEN kind='claim' THEN 1 END)")
        for projection in safe:
            with self.subTest(projection):
                self.assertTrue(self.assess(query.format(projection), attestor).verified)
        unresolved = ("SUM(CASE WHEN kind='claim' THEN amount ELSE 1 END)",
                      "COUNT(CASE WHEN kind='claim' THEN 1 ELSE 0 END)",
                      "SUM(CASE kind WHEN 'claim' THEN amount END)",
                      "SUM(CASE WHEN kind='claim' THEN amount WHEN kind='sale' THEN 0 END)",
                      "SUM(IIF(kind='claim', amount, 0))",
                      "COUNT(NULLIF(kind, 'sale'))",
                      "SUM(CASE WHEN kind='claim' THEN amount END) FILTER (WHERE amount > 0)",
                      "SUM(CASE WHEN kind='claim' THEN amount END) + COUNT(*)",
                      "SUM(amount * CASE WHEN kind='claim' THEN 1 ELSE 0 END)")
        for projection in unresolved:
            with self.subTest(projection):
                checked = self.assess(query.format(projection), attestor)
                self.assertEqual(checked.population, "unknown")
                self.assertFalse(checked.contradicted)
        proved = self.assess(query.format("SUM(CASE WHEN kind='sale' THEN amount END)"), attestor)
        self.assertEqual(proved.population, "contradicted")

    def test_dependent_group_keys_need_a_native_partition_proof(self):
        scope = replace(self.scope, population=(), grain=(OutputGrain("amount", 1, ("id",)),))
        attestor = SqlAttestor(scope, "sqlite", self.read)
        dependent = self.assess("SELECT id, SUM(amount), region FROM orders GROUP BY id, region", attestor)
        self.assertTrue(dependent.verified)
        self.assertEqual(len(self.probes), 2)  # Candidate keys, which are also the union, then declared keys.
        coarser = self.assess("SELECT region, SUM(amount) FROM orders GROUP BY region", attestor)
        self.assertEqual(coarser.grain, "contradicted")
        # Two groups on each side, yet the union has three: equal counts alone would have verified it.
        by_missing_amount = replace(scope, grain=(OutputGrain("amount", 1, ("amount IS NULL",)),))
        start = len(self.probes)
        crossing = self.assess("SELECT region, SUM(amount) FROM orders GROUP BY region",
                               SqlAttestor(by_missing_amount, "sqlite", self.read))
        self.assertEqual(crossing.grain, "contradicted")
        self.assertEqual([self.db.execute(probe).fetchone()[0] for probe in self.probes[start:]], [2, 3])
        declared_groups = "SELECT COUNT(*) FROM (SELECT 1 FROM orders GROUP BY amount IS NULL)"
        self.assertEqual(self.db.execute(declared_groups).fetchone()[0], 2)

    def test_scalar_and_keyed_grains_stay_distinct_with_a_single_group(self):
        keyed = "SELECT region, SUM(amount) FROM orders WHERE region = 'US' GROUP BY region"
        scalar = "SELECT 'US', SUM(amount) FROM orders WHERE region = 'US'"
        self.assertEqual(self.db.execute(keyed).fetchall(), self.db.execute(scalar).fetchall())
        for declared, sql in (((), keyed), (("region",), scalar)):
            scope = replace(self.scope, population=(), grain=(OutputGrain("amount", 1, declared),))
            with self.subTest(declared=declared):
                self.probes.clear()
                self.assertEqual(self.assess(sql, SqlAttestor(scope, "sqlite", self.read)).grain, "contradicted")
                # Only the coverage count of a grouped draft is read: the shapes are never compared natively.
                self.assertEqual(len(self.probes), 0 if declared else 1)

    def test_group_keys_without_a_proof_stay_unknown(self):
        scope = replace(self.scope, population=(), grain=(OutputGrain("amount", 1, ("id",)),))
        failures = []

        def unavailable(sql):
            failures.append(sql)
            raise sqlite3.OperationalError("no such table: secret_orders")

        review = SqlAttestor(scope, "sqlite", unavailable).select(
            "draft", {"draft": "SELECT id, SUM(amount) FROM orders GROUP BY id, region"})
        self.assertEqual(review.selection.assessments["draft"].grain, "unknown")
        self.assertEqual(review.selection.selected, "draft")
        unparsed = self.assess("SELECT id, SUM(amount) FROM orders WHERE region = lower('EU') GROUP BY id, region",
                               SqlAttestor(scope, "sqlite", self.read))
        self.assertEqual(unparsed.grain, "unknown")
        self.assertFalse(self.probes)

    def test_driver_errors_from_the_read_callback_leave_evidence_unknown(self):
        class QueryCanceled(Exception):
            """Stands in for a third-party driver error, which is not a RuntimeError."""

        for error in (sqlite3.OperationalError("near secret_orders: syntax error"),
                      sqlite3.ProgrammingError("secret_orders"), QueryCanceled("secret_orders"),
                      TimeoutError("secret_orders")):
            def unavailable(_sql, error=error):
                raise error

            rows = replace(self.scope, grain=(OutputGrain("entity", 0, ("id",)),))
            with self.subTest(type(error).__name__):
                review = SqlAttestor(rows, "sqlite", unavailable).select(
                    "draft", {"draft": "SELECT id FROM orders WHERE region = 'US'"})
                attestation = review.attestations["draft"]
                self.assertEqual(review.selection.reason, "primary_unverified")
                self.assertEqual(review.selection.assessments["draft"].population, "unknown")
                self.assertEqual(review.selection.assessments["draft"].coverage, "unknown")
                self.assertEqual(attestation.errors, (f"{type(error).__module__}.{type(error).__qualname__}",))
                self.assertIn("native_read_error", attestation.limitations)
                self.assertNotIn("secret_orders", repr(review))

        with patch.object(SqlAttestor, "_grain", side_effect=TypeError("internal defect")), \
                self.assertRaises(TypeError):
            self.attestor.attest("SELECT SUM(amount) FROM orders WHERE region = 'EU'")

    def test_dataagent_renders_the_primary_and_records_the_hypothetical_choice(self):
        plans = {"wrong": "SELECT SUM(amount) FROM orders WHERE region='US'",
                 "right": "SELECT SUM(amount) FROM orders WHERE region='EU'"}
        attestor = SqlAttestor(self.scope, "sqlite", self.read, row_cap=5)
        rendered = []

        def render(sql, cap):
            rendered.append((sql, cap))
            return str(self.db.execute(sql).fetchone()[0])

        result = select_sql_answer("wrong", plans, attestor, render)
        self.assertEqual(result.answer, "5")
        self.assertTrue(self.probes)
        self.assertEqual((result.review.selection.selected, result.review.selection.reason),
                         ("right", "alternative_verified"))
        alone = select_sql_answer("wrong", {"wrong": plans["wrong"]}, attestor, render)
        self.assertEqual(alone.answer, "5")
        self.assertEqual((alone.review.selection.selected, alone.review.selection.reason),
                         (None, "no_verified_alternative"))
        self.assertEqual(rendered, [(plans["wrong"], 5)] * 2)
        self.assertIsNone(result.error)
        self.assertEqual(attestor.select("wrong", plans).selection, result.review.selection)

        with patch.object(SqlAttestor, "select", side_effect=KeyError("secret_orders")):
            failed = select_sql_answer("wrong", plans, attestor, render)
        self.assertEqual((failed.answer, failed.error), ("5", "KeyError"))
        self.assertEqual((failed.review.selection.selected, failed.review.selection.reason),
                         ("wrong", "primary_unverified"))
        self.assertNotIn("secret_orders", repr(failed))

        def broken(_sql, _cap):
            raise sqlite3.OperationalError("renderer failure")

        self.probes.clear()
        with self.assertRaises(sqlite3.OperationalError):
            select_sql_answer("wrong", plans, attestor, broken)
        self.assertFalse(self.probes)
        with self.assertRaises(ValueError):
            select_sql_answer("missing", plans, attestor, render)
        with self.assertRaises(ValueError):
            select_sql_answer("wrong", plans, SqlAttestor(self.scope, "sqlite", self.read), render)
        self.assertEqual(len(rendered), 3)

    def test_dataagent_renders_before_probing_the_shared_reader(self):
        events = []

        def render(sql, _cap):
            events.append("render")
            return str(self.db.execute(sql).fetchone()[0])

        def failing(_sql):
            events.append("probe")
            self.db.close()  # A failed probe that also takes the shared reader down.
            raise sqlite3.OperationalError("secret_orders")

        plans = {"wrong": "SELECT SUM(amount) FROM orders WHERE region='US'",
                 "right": "SELECT SUM(amount) FROM orders WHERE region='EU'"}
        result = select_sql_answer("wrong", plans, SqlAttestor(self.scope, "sqlite", failing, row_cap=5), render)
        self.assertEqual(events, ["render", "probe"])
        self.assertEqual((result.answer, result.error), ("5", None))
        self.assertEqual(result.review.selection.reason, "primary_unverified")
        self.assertEqual(result.review.attestations["wrong"].errors, ("sqlite3.OperationalError",))


US_SQL = "SELECT SUM(amount) FROM orders WHERE region='US'"
EU_SQL = "SELECT SUM(amount) FROM orders WHERE region='EU'"
REVISED_SQL = "SELECT SUM(amount) FROM orders WHERE region='US' AND kind='claim'"


class BirdShadowTests(SnapshotCase):
    """The runner with an attestor must behave exactly as the runner without one."""

    def episode(self, attestor):
        def action(name, value):
            return json.dumps({"action": name, "value": value})

        responses = iter((action("SUBMIT", US_SQL), action("ASK", "Which region is in scope?"),
                          action("SUBMIT", EU_SQL), action("SUBMIT", US_SQL), action("SUBMIT", EU_SQL)))
        verdicts = iter((agent.GENERIC_PHASE_ONE_REJECTION, agent.GENERIC_PHASE_ONE_REJECTION,
                         "Phase 1 correct!", agent.GENERIC_PHASE_ONE_REJECTION, "Phase 2 correct!"))
        costs = {"submit_sql": 1, "execute_sql": 1, "ask_user": 1}
        state = {"current_phase": 1, "user_query": "Sum of EU orders", "budget_remaining": 12,
                 "initial_budget": 12, "task_id": "orders"}
        calls, prompts = [], []
        self.recorded_at_submit = []

        async def tool(name, args):
            calls.append((name, copy.deepcopy(args)))
            if name == "submit_sql":
                self.recorded_at_submit.append(len(state.get("p1_semantic_attestations", ())))
            state["budget_remaining"] -= costs.get(name, 0)
            if name == "get_schema":
                return "CREATE TABLE orders (id INT, region TEXT, kind TEXT, amount INT);"
            if name in ("get_all_column_meanings", "get_all_knowledge_definitions"):
                return "[]"
            if name == "ask_user":
                return "Only orders from the EU region."
            verdict = next(verdicts)
            if verdict == "Phase 1 correct!":
                state["current_phase"] = 2
            elif verdict == "Phase 2 correct!":
                state["task_done"] = True
            return verdict

        async def complete(system, prompt):
            prompts.append((system, prompt))
            return next(responses)

        async def inspect(_state, _question, _sql, _tool, _costs, *, reserve_clarification=False):
            return REVISED_SQL, {"observed_output_types": "numeric"}

        callbacks = types.ModuleType("system_agent.callbacks")
        callbacks.TOOL_COSTS = costs
        record = {"column_meanings_sha256": agent.digest([]), "glossary": None, "physical_columns": ()}
        with patch.dict(sys.modules, {"system_agent.callbacks": callbacks}), \
                patch.object(agent, "index_sql_columns", return_value={"release": "catalog-r1", "columns": {}}), \
                patch.object(agent, "_read_only_sql", side_effect=lambda sql, _: sql), \
                patch.object(agent, "inspect_rejection", inspect):
            asyncio.run(run_recovery_contract(state, record, tool, complete, p1_attestor=attestor, p1_zero_shot=False))
        observed = state.pop("p1_semantic_attestations", None)
        return {"calls": calls, "prompts": prompts, "state": state}, observed

    def test_runner_flow_is_identical_with_and_without_the_attestor(self):
        baseline, absent = self.episode(None)
        self.assertIsNone(absent)
        self.assertEqual([args["sql"] for name, args in baseline["calls"] if name == "submit_sql"],
                         [US_SQL, REVISED_SQL, EU_SQL, US_SQL, EU_SQL])
        self.assertEqual(sum(name == "ask_user" for name, _ in baseline["calls"]), 1)
        self.assertTrue(baseline["state"]["task_done"])

        def failing(_sql):
            raise sqlite3.OperationalError("no such table: secret_orders")

        class Defective:
            scope = self.scope

            def select(self, _primary, _candidates):
                raise KeyError("secret_orders")

        attestors = {
            "working": self.attestor,
            "driver failure": SqlAttestor(self.scope, "sqlite", failing),
            "internal failure": Defective(),
            "other release": SqlAttestor(replace(self.scope, release="catalog-r0"), "sqlite", self.read),
            "other task": SqlAttestor(replace(self.scope, name="another-task"), "sqlite", self.read),
        }
        records = {}
        for label, attestor in attestors.items():
            with self.subTest(label):
                shadow, records[label] = self.episode(attestor)
                self.assertEqual(shadow, baseline)
                self.assertNotIn("secret_orders", json.dumps(records[label]))

        # Each Phase 1 record is appended only after its own submission; Phase 2 adds none.
        self.episode(self.attestor)
        self.assertEqual(self.recorded_at_submit, [0, 1, 2, 3, 3])
        working = records["working"]
        self.assertEqual([(item["kind"], item["submitted"], item["selection"]["selected"],
                           item["selection"]["reason"]) for item in working], [
            ("draft", candidate_id(US_SQL), None, "no_verified_alternative"),
            ("automatic_revision", candidate_id(REVISED_SQL), None, "no_verified_alternative"),
            ("draft", candidate_id(EU_SQL), candidate_id(EU_SQL), "primary_verified"),
        ])
        self.assertEqual([item["reads"] for item in working], [1, 1, 0])
        self.assertTrue(all(not item["errors"] for item in working))
        driver = records["driver failure"]
        # The last draft repeats the authoritative predicate, so it needs no read at all.
        self.assertEqual([item["selection"]["reason"] for item in driver],
                         ["primary_unverified", "primary_unverified", "primary_verified"])
        self.assertEqual([item["errors"] for item in driver], [
            {candidate_id(US_SQL): ("sqlite3.OperationalError",)},
            {candidate_id(REVISED_SQL): ("sqlite3.OperationalError",)}, {}])
        self.assertEqual([item.get("error") for item in records["internal failure"]], ["KeyError"] * 3)
        self.assertEqual(records["other release"], [{"error": "binding_mismatch"}])
        self.assertEqual(records["other task"], [{"error": "binding_mismatch"}])

    def test_pure_selection_stays_available_for_counterfactual_replay(self):
        selected, review = review_p1_sql(self.attestor, US_SQL, (EU_SQL,))
        self.assertEqual(selected, EU_SQL)
        self.assertEqual(review.selection.reason, "alternative_verified")
        blocked, review = review_p1_sql(self.attestor, US_SQL)
        self.assertIsNone(blocked)
        self.assertEqual(review.selection.reason, "no_verified_alternative")
        kept, _ = review_p1_sql(self.attestor, EU_SQL, (US_SQL,))
        self.assertEqual(kept, EU_SQL)
