# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Project the existing ten test scenarios into inputs for the paired runner."""

import runpy


def load_fixture(root):
    data = runpy.run_path(str(root / "tests/test_bird_pre_sql_ambiguity.py"))
    cases = [{"id": item.key, "question": item.question, "wallet": item.wallet, "grants": item.grants}
             for item in data["CASES"]]
    values = ",\n".join("(" + ",".join(
        str(value) if isinstance(value, int) else "'" + value.replace("'", "''") + "'" for value in row
    ) + ")" for row in data["ROWS"])
    table = "yard_dispatches"
    draft_sql = {
        "01": f"SELECT shipping_region, SUM(volume) FROM {table} GROUP BY 1",
        "02": f"SELECT shipping_region, SUM(volume) FROM {table} GROUP BY 1",
        "03": f"SELECT SUM(volume) FROM {table} WHERE created_date > '2026-03-04'",
        "04": f"SELECT SUM(volume) FROM {table} WHERE delivered_date > '2026-03-04'",
        "05": f"SELECT SUM(gross_adjustment) FROM {table}",
        "06": f"SELECT residence_region, SUM(volume) FROM {table} WHERE memo = 'shipping region' GROUP BY 1",
        "07": f"SELECT shipping_region, SUM(volume) FROM {table} GROUP BY 1",
        "08": f"SELECT residence_region, SUM(volume) FROM {table} GROUP BY 1",
        "09": f"SELECT SUM(gross_revenue) FROM {table}",
        "10": f"SELECT shipping_region, SUM(volume) FROM {table} GROUP BY 1",
    }
    target_plans = {
        "01": data["group_by"]("residence_region"),
        "03": data["after"]("delivered_date", "2026-03-04"),
        "04": data["after"]("delivered_date", "2026-04-03"),
        "05": data["aggregate"]("net_adjustment"),
    }
    scripted = {}
    for case in data["CASES"]:
        draft = draft_sql[case.key]
        answered_sql = {"01": draft.replace("shipping_region", "residence_region"),
                        "03": draft.replace("created_date", "delivered_date"),
                        "04": draft.replace("2026-03-04", "2026-04-03"),
                        "05": draft.replace("gross_adjustment", "net_adjustment")}.get(case.key, draft)
        scripted[case.key] = {"sql": {"strict": draft, "assisted": answered_sql},
                              "plan": {"strict": case.plan, "assisted": target_plans.get(case.key, case.plan)}}
    return {"schema": data["SCHEMA"], "meanings": data["MEANINGS"], "glossary": data["GLOSSARY"],
            "costs": data["COSTS"], "cases": cases, "scripted": scripted,
            "postgres": {"schema": data["SCHEMA"], "seed_data": f"INSERT INTO {table} VALUES {values};"}}
