# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Fixed component matrix. Only the integrated lane can reach a test sink."""
from dataclasses import asdict, replace
import unittest

from sqlglot import parse_one
from sqlglot.optimizer.qualify import qualify
from sqlglot.errors import SqlglotError

from examples.sql_benchmark.bird_seg_contract import Contract, OrderKey, Predicate, Relationship
from examples.sql_benchmark.bird_seg_validator import compare
from rc14_annotations import EXTENSIONS, REVIEW, UNRESOLVED
from test_bird_seg import run
from test_bird_scc import bound, OPTIONS

ANNOTATIONS = {**REVIEW, **EXTENSIONS}
SCHEMA = {"labs": {"lab_id": "INT", "city": "TEXT"},
          "observations": {"obs_id": "INT", "lab_id": "INT", "weight": "INT", "status": "TEXT",
                           "recorded_date": "DATE"}}
BASE = ("SELECT l.city, SUM(o.weight) AS total FROM observations o JOIN labs l ON o.lab_id = l.lab_id "
        "WHERE o.weight >= 3 AND o.status = 'open' GROUP BY l.city")
NULL = "SELECT status, obs_id FROM observations WHERE weight IS NULL"
CITY = BASE + " ORDER BY l.city"
DESC = BASE + " ORDER BY total DESC"
RANK = DESC + ", l.city LIMIT 2"
TIES = DESC + " FETCH FIRST 2 ROWS WITH TIES"


def annotated(item):
    links = tuple(Relationship(*edge) for edge in item.relations)
    return Contract(item.request, item.aggregate, item.metric, item.grain[0] if item.aggregate else "",
                    tuple(Predicate(*p) for p in item.predicates), tuple((e.child, e.parent) for e in links),
                    item.unit, ("review",), (), projection=item.projection, population=item.population,
                    grain=item.grain, relationships=links, order=tuple(OrderKey(*k) for k in item.order),
                    limit=item.limit, ties=item.ties)


def proposals():
    """Each tuple has at least one valid proposal and one counterfactual."""
    yield "join", BASE, (BASE.replace("o.lab_id", "o.obs_id"), BASE.replace("SUM", "AVG"),
                         BASE.replace(">=", ">"), BASE.replace("'open'", "'closed'"),
                         BASE.replace("JOIN", "LEFT JOIN"), BASE + ", l.lab_id",
                         CITY + " LIMIT 1", BASE + " ORDER BY random()",
                         BASE.replace("JOIN labs", "JOIN observations x ON x.lab_id = o.lab_id JOIN labs"))
    yield "join", CITY, (BASE + " ORDER BY COUNT(*)", CITY + " OFFSET 1")
    yield "ordered", CITY, (BASE, CITY + " DESC", CITY + " NULLS FIRST", CITY + ", total",
                            DESC, CITY + " LIMIT 2", BASE + " ORDER BY lower(l.city)")
    yield "meaning", BASE, (BASE.replace("o.weight)", "o.obs_id)"),)
    yield "null", NULL, (NULL.replace("IS NULL", "IS NOT NULL"),)
    yield "absent", NULL, (NULL.split(" WHERE")[0], NULL.replace("weight", "lab_id"))
    yield "present", NULL.replace("IS NULL", "IS NOT NULL"), (NULL,)
    yield "descending", CITY + " DESC", (CITY, CITY + " DESC NULLS LAST")
    yield "nulls", CITY + " DESC NULLS LAST", (CITY + " DESC",)
    yield "limit", CITY + " LIMIT 2", (CITY, CITY + " LIMIT 3", CITY + " LIMIT 2 OFFSET 1",
                                     CITY + " FETCH FIRST 2 ROWS WITH TIES", BASE + " LIMIT 2")
    yield "secondary", RANK, (DESC + " LIMIT 2", RANK.replace("DESC", "ASC"),
                              RANK.replace("total DESC, l.city", "l.city, total DESC"))
    yield "ties", TIES, (DESC + " LIMIT 2", DESC + " FETCH FIRST 3 ROWS WITH TIES",
                         TIES.replace("total DESC", "total DESC, city"))
    yield "projection", NULL + " ORDER BY obs_id LIMIT 2", (NULL + " ORDER BY status LIMIT 2", NULL)
    yield "quoted", "SELECT status, obs_id FROM observations WHERE status = 'absent order by city limit 5'", (NULL,)


def matrix():
    for key, positive, negatives in proposals():
        yield key, positive, True
        for sql in negatives:
            yield key, sql, False


def validator(key, sql):
    contract = annotated(ANNOTATIONS[key])
    try:
        tree = qualify(parse_one(sql, read="postgres"), dialect="postgres", schema=SCHEMA)
        verdicts = compare(tree, contract)
        return all(v["verified"] for v in verdicts), verdicts
    except (ValueError, SqlglotError) as err:
        return False, str(err)


async def compiler(item):
    state, _, calls = await bound(item.request if not isinstance(item, str) else item)
    assert len(calls) == 3
    receipt = state["scc"][0]
    if isinstance(item, str):
        return receipt, [], []
    expected = asdict(annotated(item))
    actual = receipt["contract"] or {}
    missing, incorrect = [], []
    for field, value in expected.items():
        if field in ("sources", "request"):
            continue
        if field not in actual or (value and actual[field] in (None, (), "")):
            missing.append(field)
        elif actual[field] != value:
            incorrect.append(field)
    return receipt, missing, incorrect


class ValidatorTests(unittest.TestCase):
    def test_isolated_contract_ast_pairs(self):
        for key, sql, expected in matrix():
            with self.subTest(key=key, sql=sql):
                ok, evidence = validator(key, sql)
                self.assertEqual(ok, expected, evidence)

    def test_population_proof_is_required(self):
        tree = qualify(parse_one(BASE, read="postgres"), dialect="postgres", schema=SCHEMA)
        c = annotated(REVIEW["join"])
        for bad in (replace(c, population="labs"), replace(c, relationships=()),
                    replace(c, grain=("labs.lab_id",)),
                    replace(c, relationships=(replace(c.relationships[0], multiplicity="one_to_many"),))):
            try:
                self.assertFalse(all(item["verified"] for item in compare(tree, bad)))
            except ValueError:
                pass


class CompilerTests(unittest.IsolatedAsyncioTestCase):
    async def test_annotations_without_sql(self):
        for key, item in ANNOTATIONS.items():
            with self.subTest(key=key):
                receipt, missing, incorrect = await compiler(item)
                self.assertEqual((receipt["status"], missing, incorrect), ("grounded", [], []), receipt)
        for question in UNRESOLVED:
            with self.subTest(question=question):
                receipt, _, _ = await compiler(question)
                self.assertIsNone(receipt["contract"], receipt)


class IntegratedTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_controller_and_sink(self):
        for key, sql, expected in matrix():
            with self.subTest(key=key, sql=sql):
                row = await run(ANNOTATIONS[key].request, sql, **OPTIONS)
                self.assertEqual(row["sql_calls"], [sql] if expected else [], row["trace"]["decisions"])

    async def test_unresolved_cannot_execute(self):
        for question in UNRESOLVED:
            with self.subTest(question=question):
                self.assertEqual((await run(question, CITY + " LIMIT 2", **OPTIONS))["sql_calls"], [])

    async def test_documented_label_and_collision(self):
        from test_bird_seg_population import inputs
        from test_bird_scc import DDL

        q = "Total measured mass in kilograms"
        schema = DDL.replace("weight integer", "x27 integer")
        facts = {"catalog|observations|x27": "Measured mass in kilograms"}
        options = inputs(schema, facts)
        sql = "SELECT SUM(x27) FROM observations"
        state, gate, _ = await bound(q, options)
        self.assertEqual(state["scc"][0]["contract"]["unit"], "kg")
        self.assertIn("meaning:observations.x27", state["scc"][0]["contract"]["sources"])
        self.assertIsNotNone(gate.review(sql))
        self.assertIsNone(gate.review("SELECT SUM(obs_id) FROM observations"))
        both = {**facts, "catalog|observations|obs_id": "Measured mass in kilograms"}
        for label in (both, {}, {"catalog|observations|x27": "Measured mass in kilograms plus tare"}):
            self.assertEqual((await run(q, sql, **inputs(schema, label)))["sql_calls"], [])
        self.assertEqual((await run(q, sql, **{**options, "grants": ("observations.obs_id",)}))["sql_calls"], [])

    async def test_null_synonym_not_a_category_or_literal(self):
        from test_bird_seg_population import inputs
        from test_bird_scc import DDL
        schema = DDL.replace("status text", "status text CHECK (status IN ('absent','open'))")
        _, gate, _ = await bound("List status, obs_id where status is absent", inputs(schema))
        self.assertIsNone(gate.review("SELECT status, obs_id FROM observations WHERE status IS NULL"))

    async def test_ordered_permit_cannot_be_reused_or_mutated(self):
        _, gate, calls = await bound(REVIEW["ordered"].request)
        issued = gate.review(CITY)
        self.assertIsNotNone(issued)
        with self.assertRaises(PermissionError):
            await gate.execute(CITY + " DESC", issued)
        with self.assertRaises(PermissionError):
            await gate.execute(CITY, issued)
        self.assertEqual(len(calls), 3)
