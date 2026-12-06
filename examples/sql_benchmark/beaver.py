# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Generate Setting 0 MySQL predictions for the official BEAVER evaluator."""

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

from ontograph.model import digest, require
from ontograph.sql_context import project_sql_context

from .bird import SQL_RESPONSE_FORMAT, choose_terms, file_digest, new_release, read_jsonl
from .bird_interact import readonly_query
from .replay import candidate
from .run import ProviderError, complete

SOURCE = "https://huggingface.co/datasets/beaverbench/beaver-table"
FIELDS = {"id", "db", "question"}


def identifier(value):
    return "`" + value.replace("`", "``") + "`"


def prepare(tables_path, output):
    tables = json.loads(tables_path.read_text(encoding="utf-8"))
    output.mkdir(parents=True, exist_ok=False)
    source_hash = file_digest(tables_path)
    grouped = defaultdict(dict)
    for key, row in tables.items():
        require(key == row["table_name"], "BEAVER table metadata key mismatch")
        columns, types = row["column_names"], row["column_types"]
        require(len(columns) == len(types) and columns and len(set(columns)) == len(columns), "Invalid BEAVER column metadata")
        grouped[row["db"]][key] = list(zip(columns, types))
    require(grouped, "No BEAVER tables supplied")
    catalog = {}
    for ordinal, (db, schema) in enumerate(sorted(grouped.items())):
        descriptions = {f"{table}.{column}": f"Physical MySQL column {column} of type {kind} in {table}."
                        for table, columns in sorted(schema.items()) for column, kind in columns}
        package, pinned = new_release(output / f"schema-{ordinal}.sqlite", db, descriptions, source_hash,
                                      benchmark="BEAVER Setting 0", dialect="MySQL", source_uri=SOURCE,
                                      source_description="The official BEAVER table and column inventory.",
                                      scope_prefix="beaver", owner="BEAVER dataset maintainers")
        catalog[db] = {"schema": schema, "glossary": project_sql_context(package, pinned, set(descriptions))}
        (output / f"schema-{ordinal}.release.json").write_text(json.dumps(package, ensure_ascii=False) + "\n", encoding="utf-8")
    (output / "catalog.json").write_text(json.dumps({"metadata_sha256": source_hash, "databases": catalog}, indent=2) + "\n", encoding="utf-8")


def split(source, output):
    rows = json.loads(source.read_text(encoding="utf-8"))
    ids = [str(row["id"]) for row in rows]
    require(rows and len(set(ids)) == len(rows) and all(re.fullmatch(r"[\w-]+", key) for key in ids), "Invalid BEAVER IDs")
    output.mkdir(parents=True, exist_ok=False)
    gold = output / "gold"
    gold.mkdir()
    with (output / "questions.jsonl").open("x", encoding="utf-8") as questions:
        for key, row in zip(ids, rows):
            print(json.dumps({field: row[field] for field in sorted(FIELDS)}, ensure_ascii=False), file=questions)
            (gold / f"{key}.sql").write_text(row["sql"] + "\n", encoding="utf-8")


def prompt(row, catalog):
    schema, glossary = catalog["schema"], catalog["glossary"]
    ranked = choose_terms(glossary, row["question"])
    names = list(dict.fromkeys([t["columns"][0].rsplit(".", 1)[0] for t in ranked] + sorted(schema)))[:8]
    ddl = [f"CREATE TABLE {identifier(name)} (" + ", ".join(f"{identifier(col)} {kind}" for col, kind in schema[name]) + ");"
           for name in names]
    terms = [term for term in ranked if term["columns"][0].rsplit(".", 1)[0] in names]
    system = ("Generate a single read-only MySQL query using the quoted physical table and column names. "
              "Return one JSON object with the sql key. Use only the supplied schema and definitions.")
    context = json.dumps(dict(glossary, terms=terms), ensure_ascii=False)
    return [{"role": "system", "content": system},
            {"role": "user", "content": "\n".join(ddl) + "\nOnToGraPh context:\n" + context + "\nQuestion:\n" + row["question"]}]


def predict(args):
    catalog = json.loads(args.catalog.read_text(encoding="utf-8"))["databases"]
    rows = read_jsonl(args.questions)
    keys = [str(row["id"]) for row in rows]
    require(rows and all(set(row) == FIELDS and row["db"] in catalog for row in rows), "Expected redacted BEAVER questions with known databases")
    require(len(set(keys)) == len(keys) and all(re.fullmatch(r"[\w-]+", key) for key in keys), "Invalid BEAVER IDs")
    generated = args.output / "generated"
    generated.mkdir(parents=True, exist_ok=False)
    manifest = {"setting": 0, "model": args.model, "request_seed": args.request_seed, "completion_tokens": args.max_tokens,
                "catalog_sha256": file_digest(args.catalog), "questions_sha256": file_digest(args.questions)}
    (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    with (args.output / "records.jsonl").open("x", encoding="utf-8") as log:
        for key, row in zip(keys, rows):
            messages = prompt(row, catalog[row["db"]])
            record = {"id": row["id"], "db": row["db"], "prompt_sha256": digest(messages)}
            try:
                choice, model, usage = complete(args, None, messages)
                sql, _ = candidate(choice["message"]["content"]) if choice.get("finish_reason") == "stop" else (None, None)
                record.update(served_model=model, usage=usage, finish_reason=choice.get("finish_reason"))
                if sql and readonly_query(sql, "mysql"):
                    (generated / f"{key}.sql").write_text(sql + "\n", encoding="utf-8")
                else:
                    record["no_valid_query"] = True
            except ProviderError as error:
                record["provider_error"] = str(error)
            print(json.dumps(record, ensure_ascii=False), file=log, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_subparsers(dest="mode", required=True)
    prep = mode.add_parser("prepare")
    prep.add_argument("tables", type=Path)
    prep.add_argument("output", type=Path)
    partition = mode.add_parser("split")
    partition.add_argument("source", type=Path)
    partition.add_argument("output", type=Path)
    gen = mode.add_parser("predict")
    gen.add_argument("catalog", type=Path)
    gen.add_argument("questions", type=Path)
    gen.add_argument("output", type=Path)
    gen.add_argument("--model", required=True)
    gen.add_argument("--base-url", default="http://127.0.0.1:1234/v1")
    gen.add_argument("--max-tokens", type=int, default=2048)
    gen.add_argument("--timeout", type=int, default=900)
    gen.set_defaults(reasoning_effort=None, no_thinking=False, response_format=SQL_RESPONSE_FORMAT, request_seed=127)
    args = parser.parse_args()
    if args.mode == "prepare":
        prepare(args.tables, args.output)
    elif args.mode == "split":
        split(args.source, args.output)
    else:
        predict(args)


if __name__ == "__main__":
    main()
