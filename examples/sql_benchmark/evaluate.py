# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Execute model SQL on read-only warehouse snapshots and compare result bags."""

import sqlite3
from collections import Counter
from contextlib import closing

from ontograph.model import digest, require

FUNCTIONS = frozenset("""
    abs avg cast coalesce count date datetime group_concat ifnull iif instr length lower ltrim
    max min nullif replace round rtrim strftime substr sum total trim typeof unixepoch upper
""".split())


def reader(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    db.execute("PRAGMA trusted_schema=OFF")
    return db


def table_schema(path):
    with closing(reader(path)) as db:
        rows = db.execute("SELECT name, sql FROM sqlite_schema WHERE type='table' "
                          "AND substr(name, 1, 7) <> 'sqlite_' ORDER BY name").fetchall()
        columns = {f"{table}.{column[0]}" for table, _ in rows
                   for column in db.execute("SELECT name FROM pragma_table_info(?)", (table,))}
    require(rows, "Expected at least one warehouse table")
    return "\n".join(sql + ";" for _, sql in rows), {name.lower() for name, _ in rows}, columns


def warehouse_digest(path):
    with closing(reader(path)) as db:
        return digest(list(db.iterdump()))


def execute(path, tables, statement):
    def authorize(action, name, column, database, _source):
        if action == sqlite3.SQLITE_SELECT:
            return sqlite3.SQLITE_OK
        if (action == sqlite3.SQLITE_READ and name.lower() in tables
                and (database == "main" or (database is None and column == ""))):
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_FUNCTION and (column or "").lower() in FUNCTIONS:
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    budget = 200

    def check_budget():
        nonlocal budget
        budget -= 1
        return budget <= 0

    if len(statement) > 8000:
        raise ValueError("SQL length limit exceeded")
    with closing(reader(path)) as db:
        if hasattr(db, "setlimit"):
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1_000_000)
        db.set_authorizer(authorize)
        db.set_progress_handler(check_budget, 1000)
        try:
            cursor = db.execute(statement)
        except sqlite3.Warning as exc:
            # Python 3.10 reports multiple statements as Warning instead of ProgrammingError.
            raise sqlite3.ProgrammingError(str(exc)) from exc
        if cursor.description is None:
            raise ValueError("Expected a SELECT result")
        rows = cursor.fetchmany(10001)
        if len(rows) > 10000:
            raise ValueError("SQL result row limit exceeded")
    return len(cursor.description), Counter(rows)
