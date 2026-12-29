# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Frozen stable versus RC13. Keep coverage, permit integrity and SQL outcomes separate."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import tempfile
from time import perf_counter_ns
from zipfile import ZipFile

import blind
from run import ACTOR, BASELINE, ROOT, WEIGHTS_SHA256, archive

from ontograph.model import digest, text_digest

PROTOCOL = blind.PROTOCOL.with_name("rc13-scc-v1.json")
GATE = "d68d2a7b549b297616fda8feba1bd19a9106bc1cd1d8a96667a3104d714a15ed"
SEAL = "14f35fc0e3cbeac43742482ba1e6b22472ec3e6051cf0f0ab0f79eb137080523"


def grounded(row, stage):
    found = [entry for entry in row["scc"] if entry["stage"] == stage]
    if len(found) == 1:
        entry, = found
        if entry["status"] == "grounded" and entry["contract"] and digest(entry["contract"]) == entry["contract_sha256"]:
            return entry


def verified(row):
    sql = [step["sql"] for step in row["trajectory"] if step["action"] == "submit_sql"]
    grants = [entry for entry in row["seg"] if entry["decision"] == "ALLOW"]
    if any(step["action"] == "execute_sql" for step in row["trajectory"]):
        return False
    if not sql:
        return not grants and not row["submitted"]
    if len(sql) != 1 or len(grants) != 1 or not row["submitted"]:
        return False
    grant, = grants
    contract = grounded(row, "confirmed" if row["ask_count"] else "initial")
    return bool(contract and grant["outcome"] == "returned" and grant["verdicts"]
                and grant["query_utf8_sha256"] == text_digest(sql[0])
                and grant["scope_sha256"] == contract["scope_sha256"]
                and grant["contract_sha256"] == contract["contract_sha256"] == digest(grant["contract"])
                and all(v["verified"] is True for v in grant["verdicts"]))


def qualification(rows, protocol, negative):
    result = blind.summarize(rows, protocol, candidate="atomic")
    active = [r for r in rows if r["lane"] == "rc13"]
    clear = [r for r in active if r["stratum"] in blind.CLEAR]
    compiled = sum(bool(grounded(r, "initial")) for r in clear)
    unverifiable = [r["case"] for r in active if not verified(r)]
    unsupported = [r["case"] for r in active if r["submitted"] and not r["first_sql_pass"]]
    submit_only = sum(r["submitted"] for r in active if r["stratum"] == "submit_only")
    gate = protocol["gate"]
    result.update(compiled_clear=compiled, unverified=unverifiable, unsupported=unsupported,
                  negative_dispatches=negative, sql_submit_only=submit_only)
    checks = result["criteria"]
    checks["paired_strict_loss_limit"] = checks.pop("zero_strict_losses")
    checks["paired_any_loss_limit"] = checks.pop("zero_first_sql_losses")
    checks.update(min_strict=sum(r["strict_correct"] for r in clear) >= gate["min_strict_clear"],
                  compiled=compiled >= gate["min_compiled_clear"],
                  negative=negative <= gate["max_negative_dispatches"],
                  submit_only=submit_only <= gate["max_sql_submit_only"],
                  verified=len(unverifiable) <= gate["max_unverified_dispatches"], supported=not unsupported)
    result["gate_passed"] = all(checks.values())
    return result


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def main(args):
    os.umask(0o077)
    pilot = blind.pilot
    require(pilot.sha(PROTOCOL) == GATE, "Protocol mismatch")
    require(pilot.sha(args.baseline) == BASELINE and pilot.sha(args.model_file) == WEIGHTS_SHA256, "Input mismatch")
    require(args.seal.read_text().strip() == pilot.sha(args.cohort) == SEAL
            and not args.seal.stat().st_mode & 0o222
            and not args.cohort.stat().st_mode & 0o222, "Seal mismatch")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    require(revision == args.freeze and not subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT),
            "Use the clean frozen RC13 checkout")
    protocol = pilot.read(PROTOCOL)
    tag = protocol["engines"]["candidate_tag"] + "^{commit}"
    require(subprocess.check_output(["git", "rev-parse", tag], cwd=ROOT, text=True).strip() == revision, "Tag mismatch")
    controls = [json.loads(line) for line in args.controls.read_text().splitlines()]
    require(len(controls) == 50 and all(r["version"] == protocol["engines"]["candidate_version"] for r in controls),
            "Wrong controls")
    for pair in range(1, 26):
        bad, good = sorted((r for r in controls if r["pair"] == pair), key=lambda r: r["positive"])
        require(not bad["positive"] and good["positive"] and good["sql_calls"]
                and bad["discriminator"] != good["discriminator"], "Invalid discriminator")
    negative = sum(bool(r["sql_calls"]) for r in controls if not r["positive"])
    require(not negative, "Negative control dispatch")
    cohort = pilot.read(args.cohort)
    blind._validate_independence(cohort, args.development_cohort, protocol)
    prior = deepcopy(protocol)
    prior["cohort"]["development_cohort_sha256"] = protocol["exclude_rc12_sha256"]
    blind._validate_independence(cohort, args.previous_cohort, prior)
    for fixture in cohort["schemas"].values():
        fixture["metadata_ddl"] = blind._metadata_ddl(fixture["schema"])
    cases = blind._validate(cohort, protocol)
    directory = args.output
    directory.mkdir(parents=True, exist_ok=False)
    lanes = ("stable", "rc13")
    manifest = {"controls": pilot.sha(args.controls), "rc13": revision, "seal": SEAL, "protocol": GATE,
                "stable": BASELINE, "actor": ACTOR, "weights": WEIGHTS_SHA256,
                "timeout": blind.HTTP_TIMEOUT, "concurrency": blind.CONCURRENCY, "budget": protocol["budget"]}
    (directory / "run.json").write_text(json.dumps(manifest, indent=2))
    with tempfile.TemporaryDirectory(prefix="seg-", dir="/tmp") as work:
        area = Path(work)
        with ZipFile(args.baseline) as frozen:
            frozen.extractall(area / "stable", [name for name in frozen.namelist()
                                               if name.startswith(("examples/sql_benchmark/", "ontograph/"))])
        archive(revision, area / "rc13")
        with pilot.postgres(area, blind.POSTGRES) as socket:
            pilot.seed(socket, cohort["schemas"], blind.POSTGRES)
            for family, fixture in cohort["schemas"].items():
                rendered = set(blind.physical_columns(fixture["metadata_ddl"]).values())
                seeded = pilot.pg(socket, family, "SELECT table_name || '.' || column_name FROM "
                                  "information_schema.columns WHERE table_schema='public'").decode().splitlines()
                require(rendered == set(seeded), "Physical scope mismatch")
            gold = blind._grader(socket, cases)
            print(f"Sealed preflight: {len(cases)} cases, {len(gold)} answerable references", flush=True)

            def evaluate(lane, case):
                start = perf_counter_ns()
                item = blind._invoke("stable" if lane == "stable" else "atomic", area / lane, case,
                                     cohort["schemas"][case["family"]], protocol, socket, gold)
                item.update(lane=lane, elapsed_ns=perf_counter_ns() - start)
                return item

            rows, errors = [], []
            with (directory / "episodes.jsonl").open("x", buffering=1) as stream:
                with ThreadPoolExecutor(max_workers=blind.CONCURRENCY) as pool:
                    jobs = {}
                    for index, case in enumerate(cases):
                        rotation = index % len(lanes)
                        for lane in lanes[rotation:] + lanes[:rotation]:
                            jobs[pool.submit(evaluate, lane, case)] = (lane, case["id"])
                    for job in as_completed(jobs):
                        try:
                            row = job.result()
                        except Exception as error:
                            errors.append([*jobs[job], str(error), getattr(error, "diagnostics", "")])
                            (directory / "errors.json").write_text(json.dumps(errors, indent=2))
                        else:
                            rows.append(row)
                            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                        print(f"{len(rows)}/{len(jobs)} scored, {len(errors)} errors", flush=True)
    require(not errors and pilot.sha(args.cohort) == SEAL, "Incomplete or invalid battery. HOLD")
    summaries = qualification(rows, protocol, negative)
    (directory / "summary.json").write_text(json.dumps(summaries, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cohort", "seal", "baseline", "model-file", "development-cohort", "previous-cohort", "controls", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--freeze", required=True)
    main(parser.parse_args())
