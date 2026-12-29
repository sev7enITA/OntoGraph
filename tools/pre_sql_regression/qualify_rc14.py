# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Offline components and RC13 trace replay only. Run with PYTHONPATH=tests:tools/pre_sql_regression:."""
import argparse
import asyncio
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import json
import os
from pathlib import Path
from subprocess import check_output
import tempfile

import blind
from run import archive, ROOT
from scc_paired import SEAL, PROTOCOL, GATE, grounded, verified
from test_bird_rc14 import ANNOTATIONS, UNRESOLVED, REVIEW, annotated, compiler, matrix, validator
from test_bird_scc import DDL, OPTIONS
from test_bird_seg import run

TRACE = "e996c3c92efbc84f99d99e3389a81f38bf23644089a4e5b51e95e6aa10864a94"
PILOT = blind.pilot
CRITERIA = PROTOCOL.with_name("rc14-components.json")
SEED = """
INSERT INTO labs VALUES (11,'A'),(12,'B'),(13,'C'),(14,NULL),(15,'A');
INSERT INTO observations(obs_id,lab_id,weight,status) VALUES
 (1,11,3,'open'),(2,15,4,'open'),(3,12,7,'open'),(4,13,9,'open'),
 (5,14,5,'open'),(6,11,99,'closed'),(7,11,2,'open'),
 (8,12,NULL,'open'),(9,12,NULL,'closed'),(10,11,NULL,'absent order by city limit 5');
"""
# Expected result rows calculated from the seed, independent of proposal SQL.
CITIES = (("A", 7), ("B", 7), ("C", 9), (None, 5))
NULLS = (("open", 8), ("closed", 9), ("absent order by city limit 5", 10))
EXPECTED = {"join": CITIES, "meaning": CITIES, "ordered": CITIES, "descending": CITIES[::-1],
            "nulls": (CITIES[2], CITIES[1], CITIES[0], CITIES[3]), "limit": CITIES[:2],
            "secondary": (CITIES[2], CITIES[0]), "ties": (CITIES[2], CITIES[0], CITIES[1]),
            "null": NULLS, "absent": NULLS, "projection": NULLS[:2], "quoted": NULLS[2:],
            "present": tuple(("closed" if key == 6 else "open", key) for key in range(1, 8))}


def write(path, items):
    path.write_text("".join(json.dumps(row, ensure_ascii=False, default=str) + "\n" for row in items))


async def components(directory, socket):
    checks, compilation, integration = [], [], []
    for key, sql, positive in matrix():
        ok, verdicts = validator(key, sql)
        checks.append(dict(key=key, expected=positive, observed=ok, contract=asdict(annotated(ANNOTATIONS[key])),
                           sql=sql, verdicts=verdicts))
    write(directory / "validator.jsonl", checks)
    for key, spec in [*ANNOTATIONS.items(), *enumerate(UNRESOLVED)]:
        receipt, missing, incorrect = await compiler(spec)
        compilation.append(dict(key=key, reviewer_scenario=key in REVIEW, expected_grounded=key in ANNOTATIONS,
                                receipt=receipt, missing=missing, incorrect=incorrect))
    write(directory / "compiler.jsonl", compilation)
    for key, sql, positive in matrix():
        row = await run(ANNOTATIONS[key].request, sql, **OPTIONS)
        dispatched = row["sql_calls"]
        complete, values = False, ()
        if dispatched and positive and dispatched == [sql]:
            # The protected controller captured these exact bytes before independent result grading.
            values = tuple(tuple(value for _, value in line) for line in PILOT.rowset(socket, "components", sql))
            expected = EXPECTED[key]
            if key == "ties":
                complete = values[:1] == expected[:1] and Counter(values) == Counter(expected)
            elif ANNOTATIONS[key].order:
                complete = values == expected
            else:
                complete = Counter(values) == Counter(expected)
        integration.append(dict(key=key, positive=positive, captured=bool(dispatched), matched=complete,
                                values=values, evidence=row))
    write(directory / "controller.jsonl", integration)
    return dict(valid=sum(r["expected"] for r in checks), invalid=sum(not r["expected"] for r in checks),
                false_accept=sum(not r["expected"] and r["observed"] for r in checks),
                false_reject=sum(r["expected"] and not r["observed"] for r in checks),
                requests=len(ANNOTATIONS), unresolved_controls=len(UNRESOLVED),
                missing=sum(len(r["missing"]) for r in compilation),
                incorrect=sum(len(r["incorrect"]) for r in compilation),
                unresolved=sum(r["expected_grounded"] and r["receipt"]["status"] != "grounded" for r in compilation),
                unjustified=sum(not r["expected_grounded"] and r["receipt"]["status"] == "grounded" for r in compilation),
                completed=sum(r["matched"] for r in integration),
                false_rejections=sum(r["positive"] and not r["captured"] for r in integration),
                false_acceptances=sum(not r["positive"] and r["captured"] for r in integration))


def replay(args, engine, socket):
    if (PILOT.sha(args.cohort) != SEAL or PILOT.sha(args.traces) != TRACE or PILOT.sha(PROTOCOL) != GATE):
        raise ValueError("Frozen cohort, protocol or generation receipts differ")
    protocol = PILOT.read(PROTOCOL)
    protocol["engines"]["candidate_version"] = "1.0.0rc14"
    cohort = PILOT.read(args.cohort)
    for fixture in cohort["schemas"].values():
        fixture["metadata_ddl"] = blind._metadata_ddl(fixture["schema"])
    cases = blind._validate(cohort, protocol)
    prior = {(r["case"], r["lane"]): r for r in map(json.loads, args.traces.read_text().splitlines())}
    PILOT.seed(socket, cohort["schemas"], blind.POSTGRES)
    gold = blind._grader(socket, cases)

    def evaluate(case):
        previous = prior[case["id"], "rc13"]
        item = blind._invoke("atomic", engine, case, cohort["schemas"][case["family"]], protocol, socket,
                             gold, replay=previous["generations"])
        item.update(lane="rc14", prior_generations=len(previous["generations"]))
        if any(not (g["archived_prompt_matches"] and g["replayed"]) for g in item["generations"]):
            raise ValueError("Replay integrity failure")
        return item

    with ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(evaluate, cases))
    write(args.output / "replay.jsonl", rows)
    stats = blind.summarize([prior[r["case"], "stable"] for r in rows] + rows, protocol, candidate="atomic")
    # Use RC14 thresholds below. RC13's convenience summary omits coverage and permit checks.
    clear = [row for row in rows if row["stratum"] in blind.CLEAR]
    active = stats["arms"]["atomic"]
    limits = PILOT.read(CRITERIA)["replay_rc13"]
    evidence = dict(clear_compiled=sum(bool(grounded(r, "initial")) for r in clear),
                    initial=Counter(r["scc"][0]["status"] for r in clear),
                    same_prompt=sum(len(r["generations"]) for r in rows),
                    archived=sum(r["prior_generations"] for r in rows),
                    invalid_permits=sum(not verified(r) for r in rows),
                    unsupported=sum(r["submitted"] and not r["first_sql_pass"] for r in rows),
                    stops=sum(r["stratum"] in blind.SAFEGUARDS and not r["submitted"] for r in rows),
                    lost=len(stats["strict_clear_lost"]), gained=len(stats["strict_clear_gained"]))
    checks = [
        evidence["clear_compiled"] >= limits["min_clear_initial_contracts"],
        active["strict_correct_clear"] >= limits["min_strict_clear"],
        active["clear_without_sql"] <= limits["max_clear_no_sql"],
        evidence["unsupported"] <= limits["max_unsupported_dispatches"], not evidence["invalid_permits"],
        evidence["stops"] == limits["mandatory_stops"],
        active["assisted_correct_ambiguous"] == limits["required_assisted"],
        evidence["lost"] <= limits["max_lost_stable"], evidence["same_prompt"] == evidence["archived"],
        stats["gate_passed"]]
    return dict(**evidence, summary=stats, passed=all(checks))


def main(args):
    os.umask(0o077)
    revision = check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if check_output(["git", "status", "--porcelain"], cwd=ROOT):
        raise ValueError("Use a clean worktree")
    args.output.mkdir(parents=True, exist_ok=False)
    report = {"revision": revision, "protocol_sha256": PILOT.sha(CRITERIA), "mode": "offline"}
    with tempfile.TemporaryDirectory(prefix="rc14-", dir="/tmp") as work:
        area = Path(work)
        with PILOT.postgres(area, blind.POSTGRES) as socket:
            PILOT.seed(socket, {"components": {"schema": DDL, "seed_data": SEED}}, blind.POSTGRES)
            result = report["components"] = asyncio.run(components(args.output, socket))
        if args.cohort and args.traces:
            archive(revision, area / "candidate")
            with tempfile.TemporaryDirectory(prefix="rc14-replay-", dir="/tmp") as db:
                with PILOT.postgres(Path(db), blind.POSTGRES) as socket:
                    report["replay"] = replay(args, area / "candidate", socket)
    report["components_passed"] = (result["valid"] > 0 and result["invalid"] > 0 and
        result["completed"] == result["valid"] and not any(result[k] for k in (
            "false_accept", "false_reject", "missing", "incorrect", "unresolved", "unjustified",
            "false_rejections", "false_acceptances")))
    (args.output / "summary.json").write_text(json.dumps(report, indent=2))
    print(result, report.get("replay", {}).get("passed", "replay not requested"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cohort", type=Path)
    parser.add_argument("--traces", type=Path)
    args = parser.parse_args()
    if bool(args.cohort) != bool(args.traces):
        parser.error("Both archived files are required")
    main(args)
