# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Score paired BIRD runs with the pinned official evaluator and an independent SQLite replay."""

import argparse
import json
import math
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from pathlib import Path
from random import Random

from ontograph.model import require

from .bird import file_digest, read_jsonl, snapshot_path


def reader(path):
    db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA query_only=ON")

    def authorize(action, _name, column, _database, _source):
        if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_RECURSIVE):
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_FUNCTION and (column or "").lower() not in {"load_extension", "writefile", "readfile"}:
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    db.set_authorizer(authorize)
    return db


def read_rows(path, sql, deadline):
    if not sql:
        return None, "no_sql"
    with closing(reader(path)) as db:
        db.set_progress_handler(lambda: int(time.monotonic() >= deadline), 5000)
        try:
            return db.execute(sql).fetchall(), None
        except sqlite3.Error as error:
            return None, "timeout" if time.monotonic() >= deadline else type(error).__name__


def score_item(item):
    reference, prediction, official_dir, db_path, timeout = item
    if official_dir not in sys.path:
        sys.path.insert(0, official_dir)
    import evaluation_ex
    import evaluation_utils

    def official_readonly(dialect, path):
        if dialect != "SQLite":
            raise ValueError("Only the pinned SQLite track is supported")
        return reader(path)

    evaluation_utils.connect_db = official_readonly
    qid = reference["question_id"]
    sql = prediction.get("sql")
    start = time.monotonic()
    official = evaluation_ex.execute_model(sql, reference["SQL"], db_path, qid, timeout, "SQLite")["res"] if sql else 0
    deadline = time.monotonic() + timeout
    predicted_rows, error = read_rows(db_path, sql, deadline)
    gold_rows, gold_error = read_rows(db_path, reference["SQL"], deadline)
    expected = predicted_rows is not None and gold_rows is not None and set(predicted_rows) == set(gold_rows)
    gold_alone_error = None
    if gold_error:
        _, gold_alone_error = read_rows(db_path, reference["SQL"], time.monotonic() + timeout)
    return {"question_id": qid, "db_id": reference["db_id"], "difficulty": reference["difficulty"],
            "arm": prediction["arm"], "official": int(official), "independent": int(expected),
            "prediction_error": error, "gold_error": gold_error, "gold_alone_error": gold_alone_error,
            "seconds": prediction.get("seconds"), "scoring_seconds": round(time.monotonic() - start, 3)}


def paired(rows, target, control):
    a = {row["question_id"]: row for row in rows if row["arm"] == target}
    b = {row["question_id"]: row for row in rows if row["arm"] == control}
    require(a and a.keys() == b.keys(), "Paired inference requires identical IDs for both arms")
    counts = Counter((row["official"], b[key]["official"]) for key, row in a.items())
    wins, losses = counts[(1, 0)], counts[(0, 1)]
    discordant = wins + losses
    p = min(1.0, sum(math.comb(discordant, i) for i in range(min(wins, losses) + 1)) * (2.0 ** (1 - discordant)))
    clusters = defaultdict(list)
    for key, row in a.items():
        clusters[row["db_id"]].append(row["official"] - b[key]["official"])
    dbs = [(sum(values), len(values)) for _, values in sorted(clusters.items())]
    rng = Random(127)
    distribution = []
    for _ in range(10000):
        sample = rng.choices(dbs, k=len(dbs))
        distribution.append(100 * sum(value for value, _ in sample) / sum(n for _, n in sample))
    distribution.sort()
    loo = [(wins - losses - delta) * 100 / (len(a) - n) for delta, n in dbs if len(a) > n]
    return {"n": len(a), "both_correct": counts[(1, 1)], "both_incorrect": counts[(0, 0)],
            "improved": wins, "regressed": losses, "delta_pp": 100 * (wins - losses) / len(a),
            "exact_mcnemar_p": p, "database_bootstrap_95ci_pp": [distribution[250], distribution[9749]],
            "database_count": len(dbs), "leave_one_database_out_min_pp": min(loo) if loo else None}


def summarize(rows):
    arms = sorted({row["arm"] for row in rows})
    output = {}
    for arm in arms:
        selected = [row for row in rows if row["arm"] == arm]
        databases = defaultdict(list)
        difficulties = defaultdict(list)
        for row in selected:
            databases[row["db_id"]].append(row["official"])
            difficulties[row["difficulty"]].append(row["official"])
        output[arm] = {"n": len(selected), "correct": sum(row["official"] for row in selected),
                       "independent_correct": sum(row["independent"] for row in selected),
                       "scorer_disagreements": [row["question_id"] for row in selected if row["official"] != row["independent"]],
                       "gold_alone_failures": [row["question_id"] for row in selected if row["gold_alone_error"]],
                       "by_database": {key: [sum(value), len(value)] for key, value in sorted(databases.items())},
                       "by_difficulty": {key: [sum(value), len(value)] for key, value in sorted(difficulties.items())},
                       "macro_database_ex": sum(sum(v) / len(v) for v in databases.values()) / len(databases),
                       "prediction_errors": dict(Counter(row["prediction_error"] for row in selected if row["prediction_error"]))}
    contrasts = {"ontograph_vs_" + control: paired(rows, "ontograph", control)
                 for control in arms if control != "ontograph" and "ontograph" in arms}
    if {"nvidia_semantics", "metadata_plain"} <= set(arms):
        contrasts["nvidia_semantics_vs_metadata_plain"] = paired(rows, "nvidia_semantics", "metadata_plain")
    return {"arms": output, "contrasts": contrasts}


def run(args):
    question_rows = read_jsonl(args.questions)
    gold = {row["question_id"]: row for row in read_jsonl(args.gold)}
    require(len(question_rows) == len(gold) == args.expected_count > 0, "Question and gold counts do not match the specified cohort")
    by_question = {}
    for row in question_rows:
        truth = gold[row["question_id"]]
        require(truth["db_id"] == row["db_id"], "Question and gold database ID mismatch")
        by_question[row["question_id"]] = dict(truth, difficulty=row["difficulty"])
    catalog = json.loads(args.catalog.read_text(encoding="utf-8"))
    for db_id, entry in catalog.items():
        db_path = snapshot_path(args.db_root, db_id)
        require(file_digest(db_path) == entry["db_sha256"], f"Database bytes changed for {db_id}")
    predicted = defaultdict(dict)
    for path in args.predictions:
        for row in read_jsonl(path):
            key = row["question_id"]
            require(row["db_id"] == by_question[key]["db_id"], "Predicted database ID mismatch")
            require(key not in predicted[row["arm"]], "Duplicate prediction")
            require(not row.get("provider_error"), "Provider errors invalidate the comparison")
            predicted[row["arm"]][key] = row
    require(predicted and all(arm.keys() == by_question.keys() for arm in predicted.values()),
            "Every reported arm must cover the same complete split")
    items = []
    for key, reference in by_question.items():
        db_id = reference["db_id"]
        db_path = snapshot_path(args.db_root, db_id)
        for arm in predicted.values():
            items.append((reference, arm[key], str(args.official.resolve()), str(db_path), float(args.timeout)))
    args.output.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(max_workers=args.workers) as pool, (args.output / "rows.jsonl").open("x", encoding="utf-8") as log:
        results = []
        for index, row in enumerate(pool.map(score_item, items), 1):
            print(json.dumps(row), file=log, flush=True)
            results.append(row)
            if index % 100 == 0:
                print(f"Scored {index}/{len(items)} predictions", flush=True)
    report = summarize(results)
    report["provenance"] = {"questions_sha256": file_digest(args.questions), "gold_sha256": file_digest(args.gold),
                            "official_scorer_sha256": file_digest(args.official / "evaluation_ex.py"),
                            "predictions_sha256": {str(path): file_digest(path) for path in args.predictions},
                            "expected_count": args.expected_count,
                            "timeout_seconds": args.timeout, "sqlite_version": sqlite3.sqlite_version}
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("db_root", "official", "catalog", "questions", "gold", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("predictions", nargs="+", type=Path)
    parser.add_argument("--timeout", type=int, default=30)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--expected-count", type=int, default=500, help="Use the full split by default or an explicitly sized exploratory cohort")
    run(parser.parse_args())


if __name__ == "__main__":
    main()
