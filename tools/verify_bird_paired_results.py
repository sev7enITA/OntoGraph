# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Recompute the Full Query paired sensitivity analysis from public artifacts."""

import argparse
import csv
import json
import random
import zipfile
from collections import Counter, defaultdict
from pathlib import Path


def load_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def flag(row, key):
    value = row[key]
    require(value in {"True", "False"}, f"Invalid {key} for {row['id']}")
    return value == "True"


def paired_summary(pairs):
    counts = Counter((before, after) for _, before, after in pairs)
    by_db = defaultdict(list)
    for db, before, after in pairs:
        by_db[db].append(int(after) - int(before))
    clusters = [(sum(by_db[db]), len(by_db[db])) for db in sorted(by_db)]
    delta = sum(change for change, _ in clusters)
    n = len(pairs)
    rng = random.Random(20261205)
    draws = []
    for _ in range(10000):
        sample = rng.choices(clusters, k=len(clusters))
        draws.append(100 * sum(d for d, _ in sample) / sum(size for _, size in sample))
    draws.sort()
    leave_one_out = [100 * (delta - d) / (n - size) for d, size in clusters]
    return {
        "tasks": n, "databases": len(clusters),
        "before": counts[True, True] + counts[True, False],
        "after": counts[True, True] + counts[False, True],
        "gains": counts[False, True], "losses": counts[True, False],
        "passed_both": counts[True, True], "failed_both": counts[False, False],
        "delta_pp": round(100 * delta / n, 2),
        "cluster_bootstrap_95_pp": [round(draws[i], 2) for i in (249, 9749)],
        "leave_one_database_out_delta_pp": [round(f(leave_one_out), 2) for f in (min, max)],
    }


def audit(research):
    earlier = load_csv(research / "deepseek-full/episodes.csv")
    root = research / "deepseek-recovery"
    revised = load_csv(root / "episodes.csv")
    inspected = load_csv(root / "regressions.csv")
    summary = json.loads((root / "results.json").read_text())
    with zipfile.ZipFile(root / "validation-source.zip") as source:
        protocol = json.loads(source.read("protocol.json"))
    ids = set(protocol["full_ids"])
    require(len(protocol["full_ids"]) == len(ids) == 410, "Expected 410 unique protocol IDs")
    for rows in (earlier, revised):
        require(len(rows) == len(ids) and {r["id"] for r in rows} == ids,
                "ID coverage differs from the frozen protocol")
    old = {r["id"]: r for r in earlier}
    development = {r["id"] for r in earlier if flag(r, "previous_qwen_phase1") and not flag(r, "phase1")}
    require(len(inspected) == len(development) == 24 and {r["id"] for r in inspected} == development,
            "Inspected subset differs from the earlier paired failures")
    all_pairs = []
    outside = []
    for row in revised:
        ident = row["id"]
        previous = old[ident]
        before, after = flag(previous, "phase1"), flag(row, "phase1")
        require(flag(row, "baseline") == before and row["database"] == previous["database"],
                f"Baseline mismatch for {ident}")
        require(flag(row, "inspected") == (ident in development), f"Subset mismatch for {ident}")
        pair = (row["database"], before, after)
        all_pairs.append(pair)
        if ident not in development:
            outside.append(pair)
    full = paired_summary(all_pairs)
    totals = summary["totals"]
    for field in ("first", "phase1", "phase2"):
        require(sum(flag(r, field) for r in revised) == totals[field], f"{field} total differs")
    require(sum(int(r["submissions"]) for r in revised) == totals["sql_replayed"], "SQL total differs")
    require(full["cluster_bootstrap_95_pp"] == summary["database_bootstrap_delta_pp_95"],
            "Published cluster interval differs")
    require(full["gains"] == summary["phase1_gains"] and full["losses"] == summary["phase1_losses"],
            "Published paired counts differ")
    return {"full": full, "outside_24_inspected": paired_summary(outside)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("research", type=Path, help="directory containing the public research artifacts")
    args = parser.parse_args()
    print(json.dumps(audit(args.research), indent=2))
