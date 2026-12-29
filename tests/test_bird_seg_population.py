# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Counterfactual controls for the post-freeze population compiler."""
from contextlib import closing
import re
import sqlite3
import unittest

from examples.sql_benchmark.bird_interact import physical_columns
from test_bird_seg import run


def inputs(ddl, meanings=None):
    return {"schema": ddl, "meanings": meanings or {}, "grants": tuple(physical_columns(ddl).values())}


class PopulationTests(unittest.IsolatedAsyncioTestCase):
    async def test_names_are_not_entity_keys(self):
        ddl = """CREATE TABLE galleries (
 gallery_id integer PRIMARY KEY,
 gallery_name text NOT NULL
);
CREATE TABLE rentals (
 rental_id integer PRIMARY KEY,
 gallery_id integer NOT NULL REFERENCES galleries,
 due_on date NOT NULL,
 received_on date
);"""
        options = inputs(ddl)
        options.update(terms=[{"term": name, "id": column, "columns": ["rentals." + column],
                               "definition": name + " of the rental"}
                              for column, name in (("due_on", "scheduled return date"),
                                                   ("received_on", "actual return date"))],
                       answer="scheduled return date")
        request = ("For the March 2027 returns report, which galleries had at least one return, "
                   "and how many returns were there at each? Give the gallery name and count.")
        seed = ("SELECT g.gallery_name, COUNT(*) FROM rentals r JOIN galleries g ON r.gallery_id = g.gallery_id "
                "WHERE r.due_on >= DATE '2027-03-01' AND r.due_on < DATE '2027-04-01' GROUP BY g.gallery_name")
        audit = await run(request, seed, **options)
        self.assertEqual(1, len(audit["sql_calls"]), audit["receipts"])
        executed, = audit["sql_calls"]
        self.assertNotEqual(seed, executed)
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(ddl + """
                INSERT INTO galleries VALUES (1,'West'), (2,'West');
                INSERT INTO rentals VALUES (11,1,'2027-03-02',NULL), (12,2,'2027-03-03',NULL);""")
            self.assertEqual([("West", 2)], db.execute(seed.replace("DATE '", "'")).fetchall())
            portable = re.sub(r"CAST\(('[^']+') AS DATE\)", r"\1", executed)
            self.assertEqual([("West", 1), ("West", 1)], db.execute(portable).fetchall())
        options["answer"] = "Use rentals.due_on and exclude the second gallery."
        self.assertFalse((await run(request, seed, **options))["sql_calls"])

    async def test_threshold_witness_is_correlated_and_zero_inclusive(self):
        ddl = """CREATE TABLE stores (
 store_id integer PRIMARY KEY,
 store_label text
);
CREATE TABLE deliveries (
 delivery_id integer PRIMARY KEY,
 store_id integer NOT NULL REFERENCES stores,
 created_on date
);
CREATE TABLE readings (
 reading_id integer PRIMARY KEY,
 delivery_id integer REFERENCES deliveries,
 mass numeric
);"""
        options = inputs(ddl, {"log|readings|mass": "Weight in kilograms"})
        question = ("List each store id and label with the count of deliveries created in May 2028 "
                    "that had at least one measured weight at least 3 kg. Include stores with a count of zero.")
        good = ("SELECT d.store_id,d.store_label,COUNT(s.delivery_id) FROM stores d LEFT JOIN deliveries s "
                "ON s.store_id=d.store_id AND s.created_on >= DATE '2028-05-01' AND s.created_on < DATE '2028-06-01' "
                "AND EXISTS(SELECT 1 FROM readings r WHERE r.delivery_id=s.delivery_id AND r.mass>=3) "
                "GROUP BY d.store_id,d.store_label")
        self.assertEqual([good], (await run(question, good, **options))["sql_calls"])
        for bad in (good.replace("LEFT JOIN", "JOIN"), good.replace(">=3", ">3"),
                    good.replace("r.delivery_id=s.delivery_id", "r.delivery_id=r.delivery_id"),
                    good.replace("COUNT(s.delivery_id)", "COUNT(*)"), good.replace(">=3", ">=3 OR r.mass IS NULL")):
            self.assertFalse((await run(question, bad, **options))["sql_calls"])

    async def test_scope_and_calendar_nulls(self):
        ddl = """CREATE TABLE packages (
 shipped_on date,
 received_on date,
 palettes integer
);"""
        request = "Combien de palettes au total ont été expédiées en mai 2027 et n’ont aucune date de réception ?"
        good = ("SELECT SUM(palettes) FROM packages WHERE shipped_on>=DATE '2027-05-01' "
                "AND shipped_on<DATE '2027-06-01' AND received_on IS NULL")
        options = inputs(ddl)
        self.assertEqual([good], (await run(request, good, **options))["sql_calls"])
        for bad in (good.replace(" IS NULL", " IS NOT NULL"), good.replace("shipped_on", "received_on"),
                    good.replace("AND shipped_on<", "AND shipped_on<="), good.replace("SUM", "AVG")):
            self.assertFalse((await run(request, bad, **options))["sql_calls"])
