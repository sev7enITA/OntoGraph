# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Same sealed inputs and frozen RC11 tariff, with a third RC12 lane."""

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

RC11 = "e48a10cdb2e305c7ea497012bc4b83d9d682bc2b"
SEAL = "f59c6e01fe413c2146567fad2c0061bc27b9a75191491bcb308cfc2be153ad67"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def main(args):
    os.umask(0o077)
    pilot = blind.pilot
    require(pilot.sha(blind.RC11_PROTOCOL) == blind.RC11_GATE_SHA256, "Protocol mismatch")
    require(pilot.sha(args.baseline) == BASELINE and pilot.sha(args.model_file) == WEIGHTS_SHA256, "Input mismatch")
    require(args.seal.read_text().strip() == pilot.sha(args.cohort) == SEAL
            and not args.cohort.stat().st_mode & 0o222, "Seal mismatch")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    require(revision == args.freeze and not subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT),
            "Use the clean frozen RC12 checkout")
    protocol = pilot.read(blind.RC11_PROTOCOL)
    cohort = pilot.read(args.cohort)
    blind._validate_independence(cohort, args.development_cohort, protocol)
    for fixture in cohort["schemas"].values():
        fixture["metadata_ddl"] = blind._metadata_ddl(fixture["schema"])
    cases = blind._validate(cohort, protocol)
    directory = args.output
    directory.mkdir(parents=True, exist_ok=False)
    lanes = ("stable", "rc11", "rc12")
    manifest = {"rc11": RC11, "rc12": revision, "seal": SEAL, "protocol": blind.RC11_GATE_SHA256,
                "stable": BASELINE, "actor": ACTOR, "weights": WEIGHTS_SHA256,
                "timeout": blind.HTTP_TIMEOUT, "concurrency": blind.CONCURRENCY, "budget": protocol["budget"]}
    (directory / "run.json").write_text(json.dumps(manifest, indent=2))
    with tempfile.TemporaryDirectory(prefix="seg-", dir="/tmp") as work:
        area = Path(work)
        with ZipFile(args.baseline) as frozen:
            frozen.extractall(area / "stable", [name for name in frozen.namelist()
                                               if name.startswith(("examples/sql_benchmark/", "ontograph/"))])
        archive(RC11, area / "rc11")
        archive(revision, area / "rc12")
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
                profile = deepcopy(protocol)
                if lane == "rc12":
                    profile["engines"]["candidate_version"] = "1.0.0rc12"
                item = blind._invoke("stable" if lane == "stable" else "atomic", area / lane, case,
                                     cohort["schemas"][case["family"]], profile, socket, gold)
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
    summaries = {}
    for control, candidate in (("stable", "rc11"), ("stable", "rc12"), ("rc11", "rc12")):
        paired = [dict(row, arm="stable" if row["lane"] == control else "atomic")
                  for row in rows if row["lane"] in (control, candidate)]
        summaries[f"{control}_vs_{candidate}"] = blind.summarize(paired, protocol, candidate="atomic")
    (directory / "summary.json").write_text(json.dumps(summaries, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cohort", "seal", "baseline", "model-file", "development-cohort", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--freeze", required=True)
    main(parser.parse_args())
