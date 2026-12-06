# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Render verified column definitions and repair one SQLite compilation error."""

import re
import sqlite3
from contextlib import closing

from .bird import LIMIT_TERMS, MAX_METADATA_CHARS, SYSTEM, words
from .bird_score import reader

IDENTIFIER_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
REPAIRABLE = ("no such column:", "no such table:", "ambiguous column name:",
              "misuse of aggregate", "no such function:", "near ", "incomplete input")


def identifier_words(value):
    return words(IDENTIFIER_BOUNDARY.sub(" ", value))


def compact_prompt(entry, question):
    """Render the already verified physical mappings once, under a fixed budget."""
    question_words = words(question)

    def priority(term):
        columns = term["columns"]
        field_words = set().union(*(identifier_words(column.split(".", 1)[-1]) for column in columns))
        table_words = set().union(*(identifier_words(column.split(".", 1)[0]) for column in columns))
        evidence = words(term["definition"])
        relevance = 4 * len(field_words & question_words) + len((table_words | evidence) & question_words)
        return (-relevance, term["term"])

    glossary = entry["glossary"]
    rendered = []
    remaining = MAX_METADATA_CHARS
    for term in sorted(glossary["terms"], key=priority)[:LIMIT_TERMS]:
        definition = " ".join(term["definition"].split())
        line = f"- {', '.join(term['columns'])}: {definition}"
        if len(line) + 1 <= remaining:
            rendered.append(line)
            remaining -= len(line) + 1
    context = "\n".join(rendered)
    prompt = f"SQLite schema:\n{entry['schema']}\n\nColumn descriptions:\n{context}\n\nQuestion:\n{question}"
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]


def compile_error(snapshot, sql):
    """Compile against the physical schema without stepping through the query."""
    with closing(reader(snapshot)) as db:
        try:
            db.execute("EXPLAIN " + sql)
        except sqlite3.DatabaseError as error:
            message = str(error)
            if message.casefold().startswith(REPAIRABLE):
                return message.replace("\n", " ")[:200]
    return None


def repair_prompt(messages, raw, feedback):
    return [*messages, {"role": "assistant", "content": raw},
            {"role": "user", "content": (
                f"The SQLite compiler rejected your query: {feedback}\n"
                "Correct the SQL using the physical schema above. Preserve the question, "
                "requested columns and column order. Return the corrected SQL as JSON."
            )}]
