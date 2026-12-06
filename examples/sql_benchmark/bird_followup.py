# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Lock a schema-disjoint Spider Dev sample and compare the SQLite adapters."""

import argparse
import json
import shutil
import sqlite3
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

from ontograph.model import digest, require

from .bird import (SQL_RESPONSE_FORMAT, file_digest, new_release, question_prompt,
                   read_jsonl, snapshot_path)
from .bird_adapter import compact_prompt, compile_error, repair_prompt
from .bird_holdout import question_key
from .bird_score import reader
from .evaluate import table_schema
from .replay import candidate
from .run import ProviderError, complete

SALT = "ontograph-spider-transfer-v1"
PER_DATABASE = 3
ARMS = ("ontograph", "ontograph_compact", "ontograph_repair", "metadata_repair")


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def prepare(archive, reference, output):
    old_questions = read_jsonl(reference)
    old_databases = {row["db_id"] for row in old_questions}
    old_text = {question_key(row)[1] for row in old_questions}
    output.mkdir(parents=True, exist_ok=False)
    (output / "releases").mkdir()
    catalog, selected, gold = {}, [], []
    with ZipFile(archive) as source:
        members = source.namelist()
        root, = (name.removesuffix("/dev.json") for name in members
                 if name.endswith("/dev.json") and not name.startswith("__MACOSX/"))
        tables = {r["db_id"]: r for r in json.loads(source.read(f"{root}/tables.json"))}
        by_db = defaultdict(list)
        for index, row in enumerate(json.loads(source.read(f"{root}/dev.json"))):
            if row["db_id"] not in old_databases and question_key(row)[1] not in old_text:
                by_db[row["db_id"]].append((index, row))
        require(len(by_db) == 20, "Expected 20 schema-disjoint Spider Dev databases")
        for db_id, available in sorted(by_db.items()):
            require(db_id.replace("_", "").isalnum(), "Invalid database identifier")
            folder = output / "databases" / db_id
            folder.mkdir(parents=True)
            snapshot = folder / f"{db_id}.sqlite"
            with source.open(f"{root}/database/{db_id}/{db_id}.sqlite") as item, snapshot.open("xb") as target:
                shutil.copyfileobj(item, target)
            schema, _, physical = table_schema(snapshot)
            metadata = tables[db_id]
            descriptions = {}
            for (table, name), (_, label) in zip(metadata["column_names_original"], metadata["column_names"], strict=True):
                if table >= 0:
                    column = f"{metadata['table_names_original'][table]}.{name}"
                    if column in physical:
                        descriptions[column] = f"{metadata['table_names'][table]}. {label}."
            require(descriptions, f"No verified physical mappings for {db_id}")
            release, expected = new_release(output / "releases" / f"{db_id}.sqlite", db_id, descriptions,
                                            digest(metadata), benchmark="Spider Dev",
                                            source_uri="https://yale-lily.github.io/spider",
                                            source_description="Normalized table and column labels from Spider tables.json.",
                                            scope_prefix="spider", owner="Spider dataset maintainers")
            from ontograph.sql_context import project_sql_context
            glossary = project_sql_context(release, expected, physical)
            catalog[db_id] = {"schema": schema, "db_sha256": file_digest(snapshot), "glossary": glossary}
            write_json(output / "releases" / f"{db_id}.json", release)
            seen_queries, seen_text = set(), set()
            count = 0
            attempts = sorted(available, key=lambda pair: digest([SALT, db_id, pair[0]]))
            with closing(reader(snapshot)) as db:
                db.set_progress_handler(lambda: int(time.monotonic() > deadline), 5000)
                for index, row in attempts:
                    query_key = " ".join(row["query"].split()).casefold()
                    text_key = question_key(row)[1]
                    if query_key in seen_queries or text_key in seen_text:
                        continue
                    deadline = time.monotonic() + 15
                    try:
                        if db.execute(row["query"]).fetchone() is None:
                            continue
                    except sqlite3.Error:
                        continue
                    seen_queries.add(query_key)
                    seen_text.add(text_key)
                    selected.append({"question_id": index, "db_id": db_id, "question": row["question"], "difficulty": "dev"})
                    gold.append({"question_id": index, "db_id": db_id, "SQL": row["query"]})
                    count += 1
                    if count == PER_DATABASE:
                        break
            require(count == PER_DATABASE, f"Insufficient eligible questions for {db_id}")
    for name, rows in (("questions", selected), ("gold", gold)):
        with (output / f"{name}.jsonl").open("x", encoding="utf-8") as file:
            for row in rows:
                print(json.dumps(row, ensure_ascii=False), file=file)
    write_json(output / "catalog.json", catalog)
    write_json(output / "selection.json", {"protocol": SALT, "source": "Spider 1.0 Dev",
        "archive": file_digest(archive), "prior_questions": file_digest(reference),
        "questions": file_digest(output / "questions.jsonl"), "gold": file_digest(output / "gold.jsonl"),
        "catalog": file_digest(output / "catalog.json"), "question_ids": [row["question_id"] for row in selected],
        "database_count": len(catalog), "per_database": PER_DATABASE})


def infer(options, messages):
    response, model, usage = complete(options, None, messages)
    require(model == options.model, "Provider returned another model")
    raw = response["message"].get("content") or ""
    sql = candidate(raw)[0] if response.get("finish_reason") in (None, "stop") else None
    return {"sql": sql, "raw": raw, "finish_reason": response.get("finish_reason"),
            "usage": usage, "prompt_sha256": digest(messages)}


def repair(options, snapshot, messages, initial):
    feedback = compile_error(snapshot, initial["sql"]) if initial["sql"] else None
    if feedback is None:
        return {**initial, "repair": None}
    revised = infer(options, repair_prompt(messages, initial["raw"], feedback))
    return {**revised, "repair": feedback, "first_attempt": initial}


def predict(data, output, model, workers):
    case_list = read_jsonl(data / "questions.jsonl")
    catalog = json.loads((data / "catalog.json").read_text())
    lock = json.loads((data / "selection.json").read_text())
    require(file_digest(data / "questions.jsonl") == lock["questions"]
            and file_digest(data / "catalog.json") == lock["catalog"], "Holdout lock changed")
    for database, entry in catalog.items():
        path = snapshot_path(data, database, directory="databases")
        require(file_digest(path) == entry["db_sha256"], f"Physical snapshot changed for {database}")
    options = SimpleNamespace(model=model, base_url="http://127.0.0.1:1234/v1", max_tokens=512,
                              timeout=150, response_format=SQL_RESPONSE_FORMAT, request_seed=127,
                              reasoning_effort=None, no_thinking=False)
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "manifest.json", {"arms": ARMS, "selection": file_digest(data / "selection.json"),
        "driver": file_digest(Path(__file__)), "adapter": file_digest(Path(__file__).with_name("bird_adapter.py")),
        "settings": vars(options), "workers": workers, "temperature": 0})

    def run_case(case):
        db_id, text = case["db_id"], case["question"]
        entry = catalog[db_id]
        snapshot = snapshot_path(data, db_id, directory="databases")
        started = time.monotonic()
        v1 = infer(options, question_prompt(entry, text, "ontograph"))
        compact = compact_prompt(entry, text)
        v2 = infer(options, compact)
        flat = question_prompt(entry, text, "metadata_plain")
        repaired = repair(options, snapshot, compact, v2)
        flat_repaired = repair(options, snapshot, flat, infer(options, flat))
        elapsed = round(time.monotonic() - started, 3)
        return [{"question_id": case["question_id"], "db_id": db_id, "arm": arm, "pair_seconds": elapsed,
                 **outcome} for arm, outcome in zip(ARMS, (v1, v2, repaired, flat_repaired), strict=True)]

    with (output / "predictions.jsonl").open("x", encoding="utf-8") as file, ThreadPoolExecutor(max_workers=workers) as pool:
        for index, results in enumerate(pool.map(run_case, case_list), 1):
            for result in results:
                print(json.dumps(result, ensure_ascii=False), file=file, flush=True)
            if index % 5 == 0:
                print(f"{index}/{len(case_list)} paired questions", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare")
    for name in ("archive", "reference", "output"):
        prep.add_argument(name, type=Path)
    run = sub.add_parser("predict")
    for name in ("data", "output"):
        run.add_argument(name, type=Path)
    run.add_argument("--model", default="qwen25-bird-7b")
    run.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.archive, args.reference, args.output)
    else:
        predict(args.data, args.output, args.model, args.workers)


if __name__ == "__main__":
    main()
