# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

from contextlib import closing
from dataclasses import dataclass, replace
import json
import sqlite3
import unittest

from examples.sql_benchmark.bird_contract_agent import run_recovery_contract
from examples.sql_benchmark.bird_interact import physical_columns
from ontograph.model import digest


SCHEMA = """CREATE TABLE yard_dispatches (
  shipping_region text,
  residence_region text,
  billing_region text,
  created_date date,
  delivered_date date,
  volume integer,
  gross_adjustment numeric,
  net_adjustment numeric,
  gross_revenue numeric,
  memo text
);"""
MEANINGS = {f"yard|yard_dispatches|{field}": meaning for field, meaning in {
    "shipping_region": "Destination region to which the dispatch was delivered",
    "residence_region": "Region of residence of the account owner",
    "billing_region": "Region of the billing address",
    "created_date": "Date the dispatch record was created",
    "delivered_date": "Date the dispatch was delivered",
    "volume": "Recorded dispatch volume",
    "gross_adjustment": "Adjustment amount before offsets",
    "net_adjustment": "Adjustment amount after offsets",
    "gross_revenue": "Gross revenue before deductions",
    "memo": "Recorded memo text",
}.items()}
GRANTS = tuple(ref for ref in physical_columns(SCHEMA).values() if not ref.endswith(".billing_region"))
GLOSSARY = {"release": "b" * 64, "terms": [
    {"id": field, "term": field.replace("_", " "), "aliases": [alias],
     "definition": MEANINGS[f"yard|yard_dispatches|{field}"], "columns": [f"yard_dispatches.{field}"]}
    for field, alias in (("gross_adjustment", "rettifiche"), ("net_adjustment", "rettifiche"),
                         ("shipping_region", "zone finale"))
]}
ROWS = (
    ("north", "south", "west", "2026-03-01", "2026-03-06", 11, 5, 2, 45, "shipping region"),
    ("south", "south", "north", "2026-03-05", "2026-04-04", 17, 7, 3, 73, "complete"),
    ("south", "north", "west", "2026-02-28", "2026-04-01", 23, 8, 4, 84, "shipping region"),
)
COSTS = {"get_schema": 1, "get_all_column_meanings": 1, "get_all_knowledge_definitions": 1,
         "submit_sql": 3, "execute_sql": 1, "ask_user": 2}


def aggregate(field="volume", **clauses):
    return {"project": [{"name": "total", "expr": ["sum", f"yard_dispatches.{field}"]}], **clauses}


def group_by(region, **clauses):
    field = f"yard_dispatches.{region}"
    plan = aggregate(**clauses)
    plan["project"].insert(0, {"name": "region", "expr": field})
    return {**plan, "group": [field]}


def after(role, value):
    return aggregate(where=[["gt", f"yard_dispatches.{role}", value]])


@dataclass(frozen=True)
class Case:
    key: str
    question: str
    plan: dict
    recommendation: str
    kind: str | None = None
    wallet: int = 8
    grants: tuple[str, ...] = GRANTS


CASES = (
    Case("01", "Return total volume by region.", group_by("shipping_region"), "clarify_candidate", "unresolved_role"),
    Case("02", "Return total volume by shipping region.", group_by("shipping_region"), "continue"),
    Case("03", "Return total volume after 2026-03-04.", after("created_date", "2026-03-04"),
         "clarify_candidate", "unresolved_role"),
    Case("04", "Return total volume where delivery date is after 03/04/2026.", after("delivered_date", "2026-03-04"),
         "clarify_candidate", "date_format"),
    Case("05", "Mostra il totale delle rettifiche.", aggregate("gross_adjustment"),
         "clarify_candidate", "shared_alias"),
    Case("06", 'Return total volume by residence region where memo is "shipping region".',
         group_by("residence_region", where=[["eq", "yard_dispatches.memo", "shipping region"]]), "continue"),
    Case("07", "Donnez le volume par zone finale, danach zeige die Ergebnisse.", group_by("shipping_region"), "continue"),
    Case("08", "Return total volume by region.", group_by("residence_region"), "continue",
         grants=tuple(ref for ref in GRANTS if not ref.endswith(".shipping_region"))),
    Case("09", "Return total net revenue.", aggregate("gross_revenue"), "review_metadata", "role_without_binding"),
    Case("10", "Return total volume by region.", group_by("shipping_region"), "preserve_submit_budget",
         "unresolved_role", wallet=6),
)


class PreventiveAmbiguityTests(unittest.IsolatedAsyncioTestCase):
    async def episode(self, case, observe, db):
        state = {"user_query": case.question, "current_phase": 1, "initial_budget": case.wallet,
                 "budget_remaining": case.wallet}
        record = {"glossary": GLOSSARY, "column_meanings_sha256": digest(MEANINGS), "physical_columns": case.grants}
        metadata = {"get_schema": SCHEMA, "get_all_column_meanings": json.dumps(MEANINGS),
                    "get_all_knowledge_definitions": "[]"}
        actions, prompts, rows = [], [], []

        async def tool(action, args):
            actions.append((action, args))
            state["budget_remaining"] -= COSTS[action]
            if action == "submit_sql":
                rows.extend(db.execute(args["sql"]).fetchall())
                state["task_done"] = True
                return "Scored locally"
            return metadata[action]

        async def complete(system, prompt):
            self.assertEqual(observe, "p1_pre_sql_ambiguity" in state)
            self.assertEqual(list(metadata), [name for name, _ in actions])
            prompts.append((system, prompt))
            return json.dumps({"action": "SUBMIT", "value": case.plan})

        await run_recovery_contract(state, record, tool, complete, tool_costs=COSTS,
                                    p1_zero_shot=True, p1_plan_first=True, p1_deterministic_plan=True,
                                    p1_plan_fallback=True, p1_intent_profile="contrastive",
                                    p1_response_contract="candidate", p1_pre_sql_ambiguity=observe)
        self.assertEqual(1, len(prompts))
        return state.get("p1_pre_sql_ambiguity"), (actions, rows, prompts, state["budget_remaining"])

    async def test_ten_early_decisions_preserve_controller_path(self):
        positive_controls = {
            "02": [("north", 11), ("south", 40)],
            "06": [("north", 23), ("south", 11)],
            "07": [("north", 11), ("south", 40)],
            "08": [("north", 23), ("south", 28)],
        }
        catalog_warnings = {"04": ["2026-03-04", "2026-04-03"]}
        matched = 0
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(SCHEMA)
            db.executemany("INSERT INTO yard_dispatches VALUES (?,?,?,?,?,?,?,?,?,?)", ROWS)
            for index, case in enumerate(CASES):
                with self.subTest(case=case.key):
                    order = (False, True) if index % 2 == 0 else (True, False)
                    results = {observe: await self.episode(case, observe, db) for observe in order}
                    old, baseline = results[False]
                    audit, candidate = results[True]
                    self.assertIsNone(old)
                    self.assertEqual(baseline, candidate)
                    self.assertEqual(case.recommendation, audit["recommendation"])
                    self.assertEqual([case.kind] if case.kind else [], [item["kind"] for item in audit["findings"]])
                    reported_fields = {ref for item in audit["findings"] for ref in item.get("fields", ())}
                    self.assertLessEqual(reported_fields, set(case.grants))
                    if case.key in catalog_warnings:
                        self.assertEqual(catalog_warnings[case.key], audit["findings"][0]["dates"])
                    if case.key == "07":
                        self.assertEqual("mul", audit["language"])
                    if case.key in positive_controls:
                        self.assertEqual("submit_sql", candidate[0][-1][0])
                        self.assertCountEqual(positive_controls[case.key], candidate[1])
                        matched += 1
        self.assertEqual(len(positive_controls), matched)

    async def test_only_a_declared_format_resolves_unquoted_numeric_date(self):
        base = CASES[3]
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(SCHEMA)
            db.executemany("INSERT INTO yard_dispatches VALUES (?,?,?,?,?,?,?,?,?,?)", ROWS)
            declared = replace(base, question=base.question + " Date format: DD/MM/YYYY.")
            audit, _ = await self.episode(declared, True, db)
            self.assertEqual("continue", audit["recommendation"])
            quoted = replace(base, question=base.question + ' Ignore memo "date format: DD/MM/YYYY".')
            audit, _ = await self.episode(quoted, True, db)
            self.assertEqual("clarify_candidate", audit["recommendation"])

    def test_synthetic_witnesses_distinguish_the_readings(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(SCHEMA)
            db.executemany("INSERT INTO yard_dispatches VALUES (?,?,?,?,?,?,?,?,?,?)", ROWS)
            comparisons = (
                ("SELECT shipping_region, SUM(volume) FROM yard_dispatches GROUP BY shipping_region ORDER BY 1",
                 "SELECT residence_region, SUM(volume) FROM yard_dispatches GROUP BY residence_region ORDER BY 1"),
                ("SELECT SUM(volume) FROM yard_dispatches WHERE created_date > '2026-03-04'",
                 "SELECT SUM(volume) FROM yard_dispatches WHERE delivered_date > '2026-03-04'"),
                ("SELECT SUM(volume) FROM yard_dispatches WHERE delivered_date > '2026-03-04'",
                 "SELECT SUM(volume) FROM yard_dispatches WHERE delivered_date > '2026-04-03'"),
                ("SELECT SUM(gross_adjustment) FROM yard_dispatches",
                 "SELECT SUM(net_adjustment) FROM yard_dispatches"),
            )
            for left, right in comparisons:
                self.assertNotEqual(db.execute(left).fetchall(), db.execute(right).fetchall())
