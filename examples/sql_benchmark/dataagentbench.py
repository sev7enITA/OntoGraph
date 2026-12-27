# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Recompute the published paired DataAgentBench aggregates from trial verdicts."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from math import isclose
from pathlib import Path
from statistics import mean

DATA = Path(__file__).resolve().parents[2] / "site" / "research" / "dataagentbench"


def verify(data_dir):
    report = json.loads((data_dir / "results.json").read_text(encoding="utf-8"))
    scope = report["scope"]
    trials_by_run = {run["id"]: {} for run in report["experiments"]}
    with (data_dir / "paired-outcomes.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            trials = trials_by_run[row["experiment"]]
            key = row["dataset"], row["query"], int(row["run"])
            if key in trials:
                raise ValueError(f"Duplicate trial in {row['experiment']}: {key}")
            values = tuple(int(row[field]) for field in ("baseline_passed", "catalog_passed", "catalog_lookup_verified"))
            if any(value not in (0, 1) for value in values):
                raise ValueError(f"Non-binary outcome in {row['experiment']}: {key}")
            trials[key] = values

    summaries = {}
    for run in report["experiments"]:
        name = run["id"]
        trials = trials_by_run[name]
        seeds = defaultdict(set)
        rates = defaultdict(lambda: ([], []))
        paired = Counter()
        for (dataset, query, seed), (baseline, catalog, _) in trials.items():
            seeds[dataset, query].add(seed)
            rates[dataset][0].append(baseline)
            rates[dataset][1].append(catalog)
            paired[baseline, catalog] += 1
        expected_seeds = set(range(scope["repetitions_per_arm"]))
        if (len(rates), len(seeds), len(trials)) != (scope["datasets"], scope["questions"], scope["trials_per_arm"]):
            raise ValueError(f"Unexpected cohort size for {name}")
        if any(members != expected_seeds for members in seeds.values()):
            raise ValueError(f"Incomplete paired repetitions for {name}")
        expected_pairs = {"catalog_only": paired[0, 1], "baseline_only": paired[1, 0],
                          "both_passed": paired[1, 1], "both_failed": paired[0, 0]}
        if expected_pairs != run["paired"]:
            raise ValueError(f"Paired verdict counts disagree for {name}")
        lookups = sum(lookup for _, _, lookup in trials.values())
        if lookups != run["verified_runtime_catalog_lookups"]:
            raise ValueError(f"Catalog lookup count disagrees for {name}")
        summary = {"paired": expected_pairs, "verified_catalog_lookups": lookups}
        for index, arm in enumerate(("baseline", "catalog")):
            passed = sum(outcomes[index] for outcomes in trials.values())
            pass_at_1 = mean(mean(values[index]) for values in rates.values())
            expected = run["arms"][arm]
            if (passed != expected["passed"] or expected["trials"] != len(trials)
                    or not isclose(pass_at_1, expected["macro_pass_at_1"], rel_tol=0, abs_tol=1e-14)):
                raise ValueError(f"Published aggregate disagrees for {name}/{arm}")
            summary[arm] = {"passed": passed, "trials": len(trials), "macro_pass_at_1": pass_at_1}
        summaries[name] = summary
    if sum(2 * len(trials) for trials in trials_by_run.values()) != scope["total_completed_trials"]:
        raise ValueError("Report trial total disagrees with the paired data")
    return summaries


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DATA)
    print(json.dumps(verify(parser.parse_args().data_dir), indent=2))
