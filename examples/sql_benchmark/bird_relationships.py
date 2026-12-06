# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Evaluate physical join and counting-grain hints on new Spider questions."""

import argparse
import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

from ontograph.model import digest, require

from .bird import SQL_RESPONSE_FORMAT, file_digest, read_jsonl, snapshot_path, words
from .bird_adapter import compact_prompt, identifier_words
from .bird_followup import infer, repair, write_json
from .bird_holdout import question_key
from .evaluate import reader

SALT = "ontograph-spider-relationships-v1"
PER_DATABASE = 2
HINT_LIMIT = 1800


def physical_keys(snapshot):
    """Return declared keys from schema metadata, grouping composite foreign keys."""
    with closing(reader(snapshot)) as db:
        tables = [row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type = 'table' "
                                               "AND substr(name, 1, 7) <> 'sqlite_' ORDER BY name")]
        key_columns = {table: [row[0] for row in db.execute(
            "SELECT name FROM pragma_table_info(?) WHERE pk > 0 ORDER BY pk", (table,))] for table in tables}
        known = {table.casefold(): table for table in tables}
        joins = []
        for table in tables:
            foreign_keys = defaultdict(list)
            query = 'SELECT id, seq, "table", "from", "to" FROM pragma_foreign_key_list(?) ORDER BY id, seq'
            for key, index, name, source, target in db.execute(query, (table,)):
                target_table = known.get(name.casefold())
                if target_table is None:
                    continue
                if target is None and index < len(key_columns[target_table]):
                    target = key_columns[target_table][index]
                foreign_keys[key].append((table, source, target_table, target))
            joins.extend(columns for columns in foreign_keys.values() if all(edge[3] for edge in columns))
    return {"primary": {table: columns for table, columns in key_columns.items() if columns}, "foreign": joins}


def relationship_prompt(messages, keys, question):
    """Give compact SQL generation declared join paths and explicit result-grain checks."""
    question_words = words(question)
    hints = []
    for key in keys["foreign"]:
        text = " AND ".join(f"{a}.{col} = {b}.{ref}" for a, col, b, ref in key)
        hints.append((text, identifier_words(text)))
    for table, columns in keys["primary"].items():
        text = f"{table} primary key ({', '.join(columns)})"
        hints.append((text, identifier_words(" ".join((table, *columns)))))
    budget = HINT_LIMIT
    selected = []
    for text, _ in sorted(hints, key=lambda row: (-len(row[1] & question_words), row[0])):
        if len(text) + 3 <= budget:
            selected.append(f"- {text}")
            budget -= len(text) + 3
    context = "\n".join(selected) or "No declared keys in this snapshot."
    note = ("\n\nDeclared SQLite keys (use the full composite join when applicable):\n" + context +
            "\nIdentify what one output row represents. When counting an entity, check whether a join "
            "duplicates its key. Add only columns requested in the answer and honor requested ties.\n\n")
    prefix, question_marker, suffix = messages[1]["content"].partition("\n\nQuestion:\n")
    require(question_marker and suffix, "Compact adapter prompt is missing its question")
    return [messages[0], {"role": "user", "content": prefix + note + "Question:\n" + suffix}]


def query_key(text):
    return " ".join(text.split()).casefold()


def lock(archive, prior, output):
    previous = json.loads((prior / "selection.json").read_text())
    for name in ("questions", "gold", "catalog"):
        filename = f"{name}.jsonl" if name != "catalog" else "catalog.json"
        require(file_digest(prior / filename) == previous[name], f"Prior {name} changed")
    require(file_digest(archive) == previous["archive"], "Spider archive differs from the first study")
    old_ids = set(previous["question_ids"])
    old_questions = {question_key(row)[1] for row in read_jsonl(prior / "questions.jsonl")}
    old_queries = {(row["db_id"], query_key(row["SQL"])) for row in read_jsonl(prior / "gold.jsonl")}
    catalog = json.loads((prior / "catalog.json").read_text())
    with ZipFile(archive) as source:
        member, = [name for name in source.namelist() if name.endswith("/dev.json") and not name.startswith("__MACOSX/")]
        spider = json.loads(source.read(member))
    candidates = defaultdict(list)
    for index, row in enumerate(spider):
        if index not in old_ids:
            candidates[row["db_id"]].append((index, row))
    questions, references, keys, counts = [], [], {}, {}
    for db_id, entry in sorted(catalog.items()):
        snapshot = snapshot_path(prior, db_id, directory="databases")
        require(file_digest(snapshot) == entry["db_sha256"], f"Snapshot differs for {db_id}")
        keys[db_id] = physical_keys(snapshot)
        count = 0
        for index, row in sorted(candidates[db_id], key=lambda pair: digest([SALT, db_id, pair[0]])):
            text_key = question_key(row)[1]
            sql_key = (db_id, query_key(row["query"]))
            if text_key in old_questions or sql_key in old_queries:
                continue
            questions.append({"question_id": index, "db_id": db_id, "question": row["question"], "difficulty": "dev"})
            references.append({"question_id": index, "db_id": db_id, "SQL": row["query"]})
            old_questions.add(text_key)
            old_queries.add(sql_key)
            count += 1
            if count == PER_DATABASE:
                break
        counts[db_id] = count
    require(len(questions) >= 36, "Too few eligible questions to compare the adapter")
    output.mkdir(parents=True, exist_ok=False)
    for name, rows in (("questions", questions), ("gold", references)):
        with (output / f"{name}.jsonl").open("x", encoding="utf-8") as file:
            for row in rows:
                print(json.dumps(row, ensure_ascii=False), file=file)
    write_json(output / "keys.json", keys)
    write_json(output / "selection.json", {"protocol": SALT, "archive": previous["archive"],
        "previous_selection": file_digest(prior / "selection.json"), "catalog": previous["catalog"],
        "questions": file_digest(output / "questions.jsonl"), "gold": file_digest(output / "gold.jsonl"),
        "keys": file_digest(output / "keys.json"), "database_counts": counts,
        "question_ids": [q["question_id"] for q in questions]})


def predict(prior, data, output, model):
    selection = json.loads((data / "selection.json").read_text())
    for path, key in ((prior / "selection.json", "previous_selection"), (prior / "catalog.json", "catalog"),
                      (data / "questions.jsonl", "questions"), (data / "keys.json", "keys")):
        require(file_digest(path) == selection[key], f"Input changed: {path.name}")
    catalog = json.loads((prior / "catalog.json").read_text())
    keys = json.loads((data / "keys.json").read_text())
    questions = read_jsonl(data / "questions.jsonl")
    for db, entry in catalog.items():
        require(file_digest(snapshot_path(prior, db, directory="databases")) == entry["db_sha256"], f"Snapshot changed for {db}")
    settings = SimpleNamespace(model=model, base_url="http://127.0.0.1:1234/v1", max_tokens=512,
        timeout=150, response_format=SQL_RESPONSE_FORMAT, request_seed=127, reasoning_effort=None, no_thinking=False)
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "manifest.json", {"settings": vars(settings), "workers": 2, "temperature": 0,
        "selection": file_digest(data / "selection.json"), "driver": file_digest(Path(__file__)),
        "adapter": file_digest(Path(__file__).with_name("bird_adapter.py"))})

    def generate(case):
        db = case["db_id"]
        question = case["question"]
        baseline = compact_prompt(catalog[db], question)
        treatment = relationship_prompt(baseline, keys[db], question)
        snapshot = snapshot_path(prior, db, directory="databases")
        return [{"arm": arm, "question_id": case["question_id"], "db_id": db,
                 **repair(settings, snapshot, prompt, infer(settings, prompt))}
                for arm, prompt in (("ontograph", baseline), ("ontograph_relationships", treatment))]

    with (output / "predictions.jsonl").open("x", encoding="utf-8") as log, ThreadPoolExecutor(max_workers=2) as pool:
        for index, pair in enumerate(pool.map(generate, questions), 1):
            for row in pair:
                print(json.dumps(row, ensure_ascii=False), file=log, flush=True)
            if index % 5 == 0:
                print(f"{index}/{len(questions)} paired questions", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("lock")
    for name in ("archive", "prior", "output"):
        prepare.add_argument(name, type=Path)
    run = commands.add_parser("predict")
    for name in ("prior", "data", "output"):
        run.add_argument(name, type=Path)
    run.add_argument("--model", default="qwen25-bird-7b")
    args = parser.parse_args()
    if args.command == "lock":
        lock(args.archive, args.prior, args.output)
    else:
        predict(args.prior, args.data, args.output, args.model)


if __name__ == "__main__":
    main()
