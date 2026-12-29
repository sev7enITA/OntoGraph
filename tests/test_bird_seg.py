# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Discriminator fixtures and raw tool-spy checks on the public execution entry."""
import ast
from pathlib import Path
import json
import sqlite3
import unittest
from copy import deepcopy
from contextlib import closing

from examples.sql_benchmark.bird_contract_agent import run_recovery_contract
from ontograph.model import digest, text_digest
from test_bird_pre_sql_ambiguity import COSTS, GLOSSARY, GRANTS, MEANINGS, SCHEMA


TOTAL = "SELECT SUM(volume) FROM yard_dispatches"
REGION = "SELECT {0}, SUM(volume) FROM yard_dispatches GROUP BY {0}"
SHIP, HOME = (REGION.format(field) for field in ("shipping_region", "residence_region"))
SOURCE = "Total volume using the threshold specified in our service agreement"
RULE = {"knowledge": "Service agreement", "definition": "Above eight",
        "authority": {"document": "service agreement", "status": "active", "version": "2026-03",
                      "predicates": [{"field": "yard_dispatches.volume", "op": "gt", "value": 8}]}}
THRESHOLD = TOTAL + " WHERE volume > 8"
JOINT = "Total volume by region after 2026-03-04"
CHOSEN = "yard_dispatches.shipping_region, yard_dispatches.created_date"
DATED = SHIP.replace(" GROUP", " WHERE created_date > DATE '2026-03-04' GROUP")
NOVEL = {"id": "cold", "term": "frost-adjusted volume", "definition": "Measured in the adjusted column",
         "columns": ["yard_dispatches.net_adjustment"], "metric_definition": {"field": "yard_dispatches.net_adjustment"}}
ADJUSTED = TOTAL.replace("volume", "net_adjustment")
QUESTIONS = [
    ("Total volume by shipping region", "Total volume by residence region"),
    ("Volume totale per regione di spedizione", "Volume totale per regione di residenza"),
    ("Volume total par région d’expédition", "Volume total par région de résidence"),
    ("Volumen total por región de envío", "Volumen total por región de residencia"),
    ("Gesamtvolumen nach Versandregion", "Gesamtvolumen nach Wohnregion"),
    ("Mostra total volume by Versandregion", "Mostra total volume by región de residencia"),
]


def environment(request, *, wallet=8, terms=(), definitions=(), pin=True, answer="", schema=SCHEMA,
                grants=GRANTS, meanings=MEANINGS, extra=None):
    state = {"user_query": request, "current_phase": 1, "initial_budget": wallet, "budget_remaining": wallet}
    glossary = deepcopy(GLOSSARY)
    glossary["terms"] = [t for t in glossary["terms"] if set(t["columns"]) <= set(grants)] + list(terms)
    record = {"glossary": glossary, "column_meanings_sha256": digest(meanings),
              "schema_sha256": text_digest(schema), "physical_columns": grants, **(extra or {})}
    if pin:
        record["knowledge_definitions_sha256"] = digest(definitions)
    calls = []
    data = {"get_schema": schema, "get_all_column_meanings": json.dumps(meanings),
            "get_all_knowledge_definitions": json.dumps(definitions), "ask_user": answer}

    async def sink(name, args):
        calls.append((name, args))
        state["budget_remaining"] -= COSTS[name]
        if name == "submit_sql":
            state["task_done"] = True
            return "captured"
        return data[name]
    return state, record, calls, sink


async def run(request, sql, *, mutate=None, truncated=False, **kwargs):
    state, record, calls, sink = environment(request, **kwargs)
    raw = json.dumps({"action": "SUBMIT", "value": sql, "citations": ["irrelevant"]})
    class Cut(str):
        finish_reason = "length"

    async def complete(*_):
        if mutate:
            mutate(state, record)
        return Cut(raw) if truncated else raw

    await run_recovery_contract(state, record, sink, complete, tool_costs=COSTS, p1_atomic_native=True)
    return {"request": request, "proposal": sql, "calls": calls, "trace": state["p1_atomic_native"],
            "receipts": state.get("seg_receipts", []),
            "sql_calls": [args["sql"] for name, args in calls if name in ("submit_sql", "execute_sql")]}


def probes():
    for forward, reverse in QUESTIONS:
        for question, good, bad in ((forward, SHIP, HOME), (reverse, HOME, SHIP)):
            yield question, good, bad, {}
    for comparator, op, opposite in (
            ("greater than", ">", "<"), ("less than", "<", ">"), (">=", ">=", ">"),
            ("<=", "<=", "<"), ("=", "=", "<>"), ("not greater than", "<=", ">")):
        yield ("Total volume where volume is " + comparator + " 8",
               TOTAL + f" WHERE volume {op} 8", TOTAL + f" WHERE volume {opposite} 8", {})
    yield "How many yard_dispatches?", "SELECT COUNT(*) FROM yard_dispatches", TOTAL, {}
    yield "Average volume", TOTAL.replace("SUM", "AVG"), TOTAL, {}
    yield "Total volume", TOTAL, THRESHOLD, {}
    yield "Total volume", TOTAL, TOTAL + " LIMIT 0", {}
    yield SOURCE, THRESHOLD, TOTAL, {"definitions": [RULE]}
    yield "Total frost-adjusted volume", ADJUSTED, TOTAL, {"terms": [NOVEL]}
    yield JOINT, DATED, DATED.replace("created_date", "delivered_date"), {"answer": CHOSEN}


def discriminator():
    db = sqlite3.connect(":memory:")
    db.executescript(SCHEMA)
    db.executemany("INSERT INTO yard_dispatches (shipping_region,residence_region,created_date,delivered_date,"
                   "volume,net_adjustment) VALUES (?,?,?,?,?,?)",
                   [("east", "south", "2026-03-03", "2026-03-09", 7, 17),
                    ("east", "north", "2026-03-04", "2026-03-08", 8, 24),
                    ("west", "north", "2026-03-06", "2026-03-11", 11, 45)])
    return db


class GateTests(unittest.IsolatedAsyncioTestCase):
    async def test_paired_discriminators(self):
        with closing(discriminator()) as db:
            for request, good, bad, kwargs in probes():
                with self.subTest(request=request, bad=bad):
                    rows = [db.execute(sql.replace("DATE '", "'")).fetchall() for sql in (good, bad)]
                    self.assertNotEqual(*rows)
                    denied = await run(request, bad, **kwargs)
                    self.assertEqual([], denied["sql_calls"])
                    allowed = await run(request, good, **kwargs)
                    self.assertEqual([good], allowed["sql_calls"], allowed["receipts"])
                    self.assertEqual("ALLOW", allowed["receipts"][-1]["decision"])

    async def test_authority_concept_and_context(self):
        for text in (SOURCE, "Total volume under our service agreement",
                     "Total volume above the threshold in our service agreement"):
            for options in ({}, {"pin": False, "definitions": [RULE]},
                            {"definitions": [{**RULE, "authority": {**RULE["authority"], "applicable": False}}]}):
                self.assertFalse((await run(text, TOTAL, **options))["sql_calls"])
            self.assertEqual([THRESHOLD], (await run(text, THRESHOLD, definitions=[RULE]))["sql_calls"])
        for text in ("sale", "Total sale", "Total frost-adjusted volume"):
            self.assertFalse((await run(text, TOTAL))["sql_calls"])
        sale = {**NOVEL, "id": "revenue", "term": "sale"}
        self.assertEqual([ADJUSTED], (await run("Total sale", ADJUSTED, terms=[sale]))["sql_calls"])
        self.assertFalse((await run("Total sale", ADJUSTED, terms=[sale, {**sale, "id": "other"}]))["sql_calls"])
        explicit = "Total frost-adjusted volume. By frost-adjusted volume I mean net adjustment."
        self.assertEqual([ADJUSTED], (await run(explicit, ADJUSTED))["sql_calls"])
        self.assertFalse((await run(JOINT, DATED, answer="yard_dispatches.shipping_region"))["sql_calls"])
        self.assertFalse((await run(JOINT, DATED, answer=CHOSEN, wallet=6))["sql_calls"])
        self.assertFalse((await run("Total volume", TOTAL, extra={"authorization_valid": False}))["sql_calls"])
        self.assertFalse((await run("Total volume", TOTAL, extra={"schema_sha256": "stale"}))["sql_calls"])
        for target in ("db_name", "principal", "context_version"):
            result = await run("Total volume", TOTAL, mutate=lambda s, r: s.update({target: "changed"}))
            self.assertFalse(result["sql_calls"])

    async def test_join_grain_and_units(self):
        schema = """CREATE TABLE customers (
 customer_id integer PRIMARY KEY,
 shipping_region text
);
CREATE TABLE shipments (
 shipment_id integer PRIMARY KEY,
 customer_id integer REFERENCES customers(customer_id),
 volume integer
);"""
        fields = ("customers.customer_id", "customers.shipping_region", "shipments.shipment_id",
                  "shipments.customer_id", "shipments.volume")
        params = dict(schema=schema, grants=fields, meanings={"db|shipments|volume": "Measured volume in litres"})
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(schema + """
                INSERT INTO customers VALUES(1,'A'),(2,'B');
                INSERT INTO shipments VALUES(1,2,8),(2,2,9),(3,1,7),(4,1,NULL);""")
            self.assertNotEqual(db.execute("SELECT customer_id,SUM(volume) FROM shipments GROUP BY 1").fetchall(),
                                db.execute("SELECT shipment_id,SUM(volume) FROM shipments GROUP BY 1").fetchall())
        for key in ("customer", "shipment"):
            sql = f"SELECT {key}_id, SUM(volume) FROM shipments GROUP BY {key}_id"
            other = sql.replace(key + "_id", ("customer" if key == "shipment" else "shipment") + "_id")
            question = "Total volume per " + key
            self.assertFalse((await run(question, other, **params))["sql_calls"])
            self.assertEqual([sql], (await run(question, sql, **params))["sql_calls"])
        sql = ("SELECT c.shipping_region, SUM(s.volume) FROM shipments s JOIN customers c "
               "ON s.customer_id = c.customer_id WHERE s.volume >= 8 GROUP BY c.shipping_region")
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(schema + """
                INSERT INTO customers VALUES(1,'A'),(2,'B');
                INSERT INTO shipments VALUES(1,2,8),(2,2,9),(3,1,7),(4,1,NULL);""")
            for wrong in (sql.replace("s.customer_id", "s.shipment_id"), sql.replace(" WHERE s.volume >= 8", "")):
                self.assertNotEqual(db.execute(sql).fetchall(), db.execute(wrong).fetchall())
        request = "Total volume by shipping region where volume >= 8 litres"
        self.assertEqual([sql], (await run(request, sql, **params))["sql_calls"])
        self.assertFalse((await run(request.replace("litres", "kg"), sql, **params))["sql_calls"])
        self.assertFalse((await run(request, sql.replace("s.customer_id", "s.shipment_id"), **params))["sql_calls"])
        self.assertFalse((await run(request, sql.replace(" WHERE s.volume >= 8", ""), **params))["sql_calls"])

    async def test_raw_dispatch_capabilities_and_timeout(self):
        from examples.sql_benchmark.bird_seg import ExecutionGate, Permit
        for event in ("sql", "scope", "contract", "forgery", "source", "valid"):
            state, record, calls, sink = environment("Total volume")
            gate = ExecutionGate(sink, state, record, COSTS)
            for name in ("submit_sql", "execute_sql"):
                with self.assertRaises(PermissionError):
                    await gate(name, {"sql": TOTAL})
            for name in ("get_schema", "get_all_column_meanings", "get_all_knowledge_definitions"):
                await gate(name, {})
            gate.bind()
            token = gate.review(TOTAL)
            self.assertIsNotNone(token)
            if event == "scope":
                record["physical_columns"] = ()
            if event == "contract":
                gate.receipts[-1]["contract"]["metric"] = "changed"
            if event == "source":
                record["knowledge_definitions_sha256"] = "changed"
            if event == "forgery":
                token = Permit(token.query, token.context, token.contract)
            if event == "valid":
                await gate.execute(TOTAL, token)
            else:
                with self.assertRaises(PermissionError):
                    await gate.execute(THRESHOLD if event == "sql" else TOTAL, token)
            with self.assertRaises(PermissionError):
                await gate.execute(TOTAL, token)
            self.assertEqual(int(event == "valid"), len(calls) - 3)
        cut = await run("Total volume", TOTAL, truncated=True)
        self.assertFalse(cut["sql_calls"])
        self.assertEqual("truncated_generation", cut["trace"]["decisions"][-1]["reason"])
        self.assertEqual([TOTAL], (await run("Total volume", TOTAL, wallet=6))["sql_calls"])
        self.assertFalse((await run("Total volume", TOTAL, wallet=5))["sql_calls"])


    async def test_refusal_and_evidence_lifecycle(self):
        class Missing(str):
            evidence_status = "incomplete"

        for change in ({"schema": Missing(SCHEMA)}, {"extra": {"authorization_valid": None}}):
            self.assertFalse((await run("Total volume", TOTAL, **change))["sql_calls"])
        for attr in ("status", "version", "applicable"):
            rule = {**RULE, "authority": {**RULE["authority"], attr: {"status": "superseded",
                    "version": "", "applicable": None}[attr]}}
            self.assertFalse((await run(SOURCE, THRESHOLD, definitions=[rule]))["sql_calls"])
        for attr in ("authorization_valid", "glossary_version", "grants_version", "schema_version", "tenant_id"):
            self.assertFalse((await run("Total volume", TOTAL,
                                       mutate=lambda state, _: state.update({attr: False})))["sql_calls"])
        for tail in (" TABLESAMPLE SYSTEM (5)", " AS y(volume)", "; SELECT 1", " HAVING COUNT(*) > 0"):
            self.assertFalse((await run("Total volume", TOTAL + tail))["sql_calls"])
        state, record, calls, sink = environment("Total volume")
        async def wrong(*_):
            return json.dumps({"action": "SUBMIT", "value": THRESHOLD})
        async def right(*_):
            return json.dumps({"action": "SUBMIT", "value": TOTAL})
        for propose in (wrong, right):
            await run_recovery_contract(state, record, sink, propose, tool_costs=COSTS, p1_atomic_native=False)
        self.assertEqual(len(calls), 3)
        class Cut(str):
            finish_reason = "length"
        state, record, calls, sink = environment("Total volume", wallet=6)
        replies = iter([Cut(await wrong()), await right()])
        async def complete(*_):
            return next(replies)
        await run_recovery_contract(state, record, sink, complete, tool_costs=COSTS)
        self.assertEqual([("submit_sql", {"sql": TOTAL})], calls[3:])
        self.assertEqual(0, state["budget_remaining"])
        self.assertEqual("truncated_generation", state["p1_atomic_native"]["repairs"][0]["reason"])

    def test_only_one_literal_sql_tool_call_in_candidate(self):
        directory = Path(__file__).resolve().parents[1] / "examples/sql_benchmark"
        calls = []
        for path in directory.glob("bird*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.Await) and isinstance(node.value, ast.Call) and node.value.args:
                    name = node.value.args[0]
                    if isinstance(name, ast.Constant) and name.value in ("submit_sql", "execute_sql"):
                        calls.append((path.name, ast.unparse(node.value.func), name.value))
        self.assertEqual([("bird_seg.py", "self.__sink", "submit_sql")], calls)
