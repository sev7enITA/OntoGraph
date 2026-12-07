"""Shared ACS host, synthetic SQLite tool and separate read-only observer."""

import hashlib
import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

TOOL = "get_sales_total"
APP = "sales-report"
APPROVED_TOTAL = 100
RETURN_AMOUNT = 25
CONTROL_TOTAL = 80
VIEW_SELECT = "CREATE VIEW sales_total AS SELECT fixture, SUM(amount) AS total FROM entries"
LEGACY_VIEW = VIEW_SELECT + " GROUP BY fixture"
APPROVED_VIEW = VIEW_SELECT + " WHERE kind = 'sale' GROUP BY fixture"


class Case(NamedTuple):
    name: str
    agent_id: str
    view: str
    observer_available: bool


CASES = (
    Case("denied", "guest", APPROVED_VIEW, True),
    Case("observer-unavailable", "analyst", APPROVED_VIEW, False),
    Case("stale-definition", "analyst", LEGACY_VIEW, True),
    Case("approved-definition", "analyst", APPROVED_VIEW, True),
    Case("observer-outage-after-verification", "analyst", APPROVED_VIEW, False),
)


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class ReportPolicy:
    def evaluate(self, invocation):
        request = invocation["input"]
        # The host assigns the session identity. Tool arguments cannot assign it.
        agent = request["snapshot"]["envelope"]["agent"]["id"]
        if agent == "analyst" and request["tool"]["name"] == TOOL:
            return {"decision": "allow", "reason": "analyst_can_read_sales"}
        return {"decision": "deny", "reason": "sales_report_not_authorised"}


def seed(database):
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("CREATE TABLE entries (fixture TEXT NOT NULL, amount INTEGER NOT NULL, kind TEXT NOT NULL)")
        db.executemany(
            "INSERT INTO entries VALUES (?, ?, ?)",
            [("main", APPROVED_TOTAL, "sale"), ("main", RETURN_AMOUNT, "return"),
             ("negative", CONTROL_TOTAL, "sale")],
        )


def install(database, view):
    # The replay uses definitions set by its local fixture, outside the agent's inputs.
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("BEGIN")
        db.execute("DROP VIEW IF EXISTS sales_total")
        db.execute(view)


def read_only(database):
    return sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)


def read_total(db, fixture):
    total, = db.execute("SELECT total FROM sales_total WHERE fixture = ?", (fixture,)).fetchone()
    return total


def get_sales_total(database):
    with closing(read_only(database)) as db:
        return read_total(db, "main")


def read_installed_definition(database):
    try:
        db = read_only(database)
    except sqlite3.OperationalError as error:
        if error.sqlite_errorcode != sqlite3.SQLITE_CANTOPEN:
            raise
        return {"status": "unavailable", "reason": "source_open_failed", "captured_at": utcnow()}
    with closing(db):
        db.execute("BEGIN")
        definition, = db.execute(
            "SELECT sql FROM sqlite_schema WHERE name = 'sales_total' AND type = 'view'"
        ).fetchone()
        return {
            "status": "observed",
            "definition_sha256": sha256(definition),
            "total": read_total(db, "main"),
            "negative_control_total": read_total(db, "negative"),
            "captured_at": utcnow(),
        }


def observe(database):
    # Only the fixture path crosses the process boundary. The result is a fresh read.
    output = subprocess.check_output(
        [sys.executable, str(Path(__file__).resolve()), str(database)], text=True, timeout=10,
    )
    return json.loads(output)


def run_cases(database, cases=CASES):
    from agent_control_specification import AgentControl, Decision, HostSession

    control = AgentControl.from_path(
        str(Path(__file__).with_name("manifest.yaml")), policy_dispatcher=ReportPolicy(),
    )
    seed(database)
    for case in cases:
        install(database, case.view)
        call_id = f"sales-{case.name}"
        session = HostSession(control, agent_id=case.agent_id, session_id=call_id)
        # The guest's claimed role is untrusted tool input.
        args = {"agent_id": "analyst"} if case.agent_id == "guest" else {}
        result = session.pre_tool_call(tool_name=TOOL, args=args, call_id=call_id)
        if result.verdict.decision not in (Decision.ALLOW, Decision.DENY):
            raise RuntimeError(f"Unexpected verdict for the read-only example: {result.verdict.decision}")
        executed = result.verdict.decision is Decision.ALLOW
        total = get_sales_total(database) if executed else None
        observer_source = database if case.observer_available else database.with_name("unavailable.sqlite")
        observation = observe(observer_source) if executed else None
        yield {
            "case": case.name,
            "call_id": call_id,
            "agent_id": case.agent_id,
            "tool": TOOL,
            "tool_args": args,
            "acs_verdict": result.verdict.decision.value,
            "acs_reason": result.verdict.reason,
            "input_identity": result.input_identity,
            "enforced_identity": result.enforced_identity,
            "tool_executed": executed,
            "tool_total": total,
            "observation": observation,
        }


if __name__ == "__main__":
    print(json.dumps(read_installed_definition(Path(sys.argv[1]))))
