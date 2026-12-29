# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Counterfactuals for independent grounding and AST verification."""
import json
import unittest
from unittest.mock import patch

from examples.sql_benchmark.bird_contract_agent import run_contract
from examples.sql_benchmark.bird_seg import ExecutionGate
from examples.sql_benchmark.bird_semantic_compiler import SemanticContractCompiler
from test_bird_seg import environment, COSTS, TOTAL, THRESHOLD
from test_bird_seg_population import inputs


DDL = """CREATE TABLE labs (
 lab_id integer PRIMARY KEY,
 city text
);
CREATE TABLE observations (
 obs_id integer PRIMARY KEY,
 lab_id integer NOT NULL REFERENCES labs,
 weight integer,
 status text,
 recorded_date date
);"""
MEANINGS = {"field|observations|weight": "Measured mass in kilograms"}
OPTIONS = inputs(DDL, MEANINGS)


async def bound(question, options=OPTIONS):
    state, record, calls, sink = environment(question, **options)
    gate = ExecutionGate(sink, state, record, COSTS)
    for name in ("get_schema", "get_all_column_meanings", "get_all_knowledge_definitions"):
        await gate(name, {})
    gate.bind()
    return state, gate, calls


class CompilerTests(unittest.IsolatedAsyncioTestCase):
    async def test_pre_generation_contract_and_counterfactual(self):
        state, record, calls, sink = environment("Total volume where volume is greater than 8")
        async def complete(*_):
            self.assertEqual("grounded", state["scc"][0]["status"])
            self.assertEqual("gt", state["scc"][0]["contract"]["predicates"][0]["operator"])
            # The public audit cannot grant a different meaning.
            state["scc"][0]["contract"]["predicates"][0]["operator"] = "lt"
            return json.dumps({"action": "SUBMIT", "value": TOTAL + " WHERE volume < 8"})
        await run_contract(state, record, sink, complete, tool_costs=COSTS)
        self.assertEqual(3, len(calls))
        self.assertEqual("HOLD", state["seg_receipts"][-1]["decision"])

    async def test_roles_and_predicates_across_languages(self):
        for question in ("Show obs_id and weight where weight is greater than 5 kg and status = 'open'",
                         "Mostra obs_id e peso dove peso maggiore di 5 kg e stato = 'open'",
                         "Affichez obs_id et poids où poids plus de 5 kg et statut = 'open'",
                         "Muestra obs_id y peso donde peso mas de 5 kg y estado = 'open'",
                         "Zeige obs_id und Gewicht wo Gewicht mehr als 5 kg und Status = 'open'"):
            with self.subTest(question=question):
                state, gate, calls = await bound(question)
                self.assertEqual("grounded", state["scc"][0]["status"], state["scc"])
                stmt = "SELECT obs_id, weight FROM observations WHERE status = 'open' AND weight > 5"
                with patch.object(SemanticContractCompiler, "compile", side_effect=AssertionError):
                    self.assertIsNone(gate.review(stmt.replace("> 5", ">= 5")))
                    self.assertIsNone(gate.review(stmt.replace("weight > 5", "obs_id > 5")))
                    self.assertIsNone(gate.review(stmt.split(" AND")[0]))
                    permit = gate.review(stmt)
                    self.assertIsNotNone(permit, gate.receipts[-1])
                    self.assertEqual(permit.contract, state["scc"][0]["contract_sha256"])
                    await gate.execute(stmt, permit)
                self.assertEqual([("submit_sql", {"sql": stmt})], calls[3:])

    async def test_relational_binding(self):
        request = "Show total weight by city where status = 'open' and weight >= 3 kg"
        good = ("SELECT l.city, SUM(o.weight) FROM observations o JOIN labs l ON o.lab_id = l.lab_id "
                "WHERE o.weight >= 3 AND o.status = 'open' GROUP BY l.city")
        state, gate, _ = await bound(request)
        self.assertEqual("grounded", state["scc"][0]["status"], state["scc"])
        self.assertIsNone(gate.review(good.replace("o.lab_id", "o.obs_id")))
        self.assertIsNotNone(gate.review(good), gate.receipts[-1])
        for wording in ("net adjusted weight", "weight minus tare", "undefined weighted score"):
            state, gate, _ = await bound(request.replace("total weight", "total " + wording))
            self.assertNotEqual("grounded", state["scc"][0]["status"])
            self.assertIsNone(gate.review(good))

    async def test_authority_is_a_compilation_outcome(self):
        for source in ("per il capitolato", "under the handbook", "selon la directive",
                       "según el protocolo", "gemäß der Vereinbarung"):
            state, gate, _ = await bound("Total volume " + source, {})
            self.assertEqual("missing_authority", state["scc"][0]["status"])
            self.assertIsNone(gate.review(TOTAL))
            self.assertIsNone(gate.review(THRESHOLD))

    async def test_different_coverage_and_dispatch_denominators(self):
        state, gate, calls = await bound("List status, obs_id where weight is null")
        self.assertEqual("grounded", state["scc"][0]["status"])
        self.assertIsNone(gate.review("SELECT status, obs_id FROM observations"))
        self.assertEqual(3, len(calls))
        state, gate, calls = await bound("Total weight after the audit adjustment")
        self.assertNotEqual("grounded", state["scc"][0]["status"])
        self.assertIsNone(gate.review("SELECT SUM(weight) FROM observations"))
        self.assertEqual(3, len(calls))

    async def test_population_and_period_require_context(self):
        for question in ("For each observation, show obs_id and weight where recorded_date in May 2026",
                         "Show obs_id and weight from observations where recorded_date in May 2026"):
            state, gate, _ = await bound(question)
            self.assertEqual("grounded", state["scc"][0]["status"], state["scc"])
            sql = ("SELECT obs_id, weight FROM observations "
                   "WHERE recorded_date >= DATE '2026-05-01' AND recorded_date < DATE '2026-06-01'")
            self.assertIsNone(gate.review(sql.replace("< DATE", "<= DATE")))
            self.assertIsNotNone(gate.review(sql), gate.receipts[-1])
            state, _, _ = await bound(question.replace("observation", "lab"))
            self.assertNotEqual("grounded", state["scc"][0]["status"])
