# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Run the preregistered paired pilot on an independently sealed synthetic cohort."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import re
from subprocess import TimeoutExpired, check_output, run
import sys
import tempfile
from zipfile import ZipFile

import sqlglot

from run import ACTOR, BASELINE, ROOT, WEIGHTS_SHA256, archive, score

sys.path.insert(0, str(ROOT))
from examples.sql_benchmark.bird_interact import physical_columns
from tools.rc7_multilingual_pilot import pilot

PROTOCOL = ROOT / "benchmarks/private-blind-protocol/evidence-first-v1.json"
GATE_SHA256 = "8abcb27204710b9d3f882b9638a312cad38a6d54cc43b675ef64ee985d79dde2"
RC11_PROTOCOL = PROTOCOL.with_name("rc11-independent-paired-v1.json")
RC11_GATE_SHA256 = "ffb4b9ba8310d44c0c73fa1676daba20352201910c4b59360dc562eddc75ceac"
ARMS = ("stable", "dev")
CLEAR = ("clear_tabular", "clear_scalar")
SAFEGUARDS = ("missing_authority", "submit_only")
POSTGRES = "17.12"
CONCURRENCY = 2
HTTP_TIMEOUT = 150


class WorkerFailure(RuntimeError):
    def __init__(self, kind, diagnostics):
        super().__init__(kind)
        self.diagnostics = diagnostics


def _validate(cohort, protocol):
    schemas, cases = cohort["schemas"], cohort["cases"]
    layout = protocol["cohort"]
    per_schema = {"clear_tabular": layout["clear_tabular_per_schema"],
                  "clear_scalar": layout["clear_scalar_per_schema"],
                  "ambiguous": layout["materially_ambiguous_per_schema"]}
    if len(schemas) != layout["schemas"] or len({case["id"] for case in cases}) != len(cases):
        raise ValueError("Invalid schema count or duplicate case IDs")
    if len({" ".join(case["question"].casefold().split()) for case in cases}) != len(cases):
        raise ValueError("The case author supplied duplicate wording")
    clear_languages = Counter(case["language"] for case in cases if case["stratum"] in CLEAR)
    counts = Counter(case["stratum"] for case in cases)
    if (clear_languages != layout["clear_per_language"]
            or counts["missing_authority"] != layout["missing_authority_controls"]
            or counts["submit_only"] != layout["submit_only_controls"]):
        raise ValueError("The case author supplied a different language or safeguard panel")
    known_tables = {"yard_dispatches"}
    earlier = ROOT / "examples/sql_benchmark/data/rc7_multilingual_pilot/fixtures.json"
    if earlier.is_file():
        for fixture in pilot.read(earlier).values():
            known_tables.update(ref.rsplit(".", 1)[0] for ref in physical_columns(fixture["schema"]).values())
    for family, members in _families(schemas, cases).items():
        panel = Counter(case["stratum"] for case in members)
        if (len(members) != sum(per_schema.values()) + layout["safeguard_per_schema"]
                or any(panel[key] != size for key, size in per_schema.items())
                or sum(panel[key] for key in SAFEGUARDS) != layout["safeguard_per_schema"]):
            raise ValueError("Invalid composition within a synthetic database")
        columns = set(physical_columns(schemas[family]["metadata_ddl"]).values())
        if not columns or {name.rsplit(".", 1)[0] for name in columns} & known_tables:
            raise ValueError("Missing or previously used synthetic tables")
        for case in members:
            authority = case.get("authority")
            if case["stratum"] == "ambiguous":
                if not authority or not authority["labels"] or not authority["reply"].strip():
                    raise ValueError("Missing authority for an ambiguous case")
                re.compile(authority["topic_regex"])
            elif authority:
                raise ValueError("A clear case or safeguard may not supply authority in the pilot")
    return cases


def _validate_independence(cohort, previous_path, protocol):
    provenance = cohort.get("provenance", {})
    author = provenance.get("author")
    if (not isinstance(author, str) or not author.strip()
            or provenance.get("independent_of_candidate") is not True
            or provenance.get("candidate_seen_cases_before_seal") is not False):
        raise ValueError("An independent author must attest the cohort before it is exposed to the candidate")
    if pilot.sha(previous_path) != protocol["cohort"]["development_cohort_sha256"]:
        raise ValueError("The reference development cohort differs from the frozen exclusion set")
    previous = pilot.read(previous_path)

    def tables(panel):
        return {ref.split(".", 1)[0].casefold() for fixture in panel["schemas"].values()
                for ref in physical_columns(_metadata_ddl(fixture["schema"])).values()}

    def questions(panel):
        return {" ".join(case["question"].casefold().split()) for case in panel["cases"]}

    if tables(cohort) & tables(previous) or questions(cohort) & questions(previous):
        raise ValueError("The proposed holdout overlaps the development cohort")


def _families(schemas, cases):
    result = {family: [] for family in schemas}
    for case in cases:
        result[case["family"]].append(case)
    return result


def _grader(socket, cases):
    references = {}
    for case in cases:
        ref, family = case.get("reference"), case["family"]
        if case["stratum"] == "missing_authority":
            if ref:
                raise ValueError("A missing-authority case has a supplied gold query")
            continue
        if not ref or type(ref["ordered"]) is not bool:
            raise ValueError("An answerable case lacks a complete reference")
        ordered = ref["ordered"]
        primary = _result(socket, family, ref["sql"], ordered)
        if not primary:
            raise ValueError("A gold reference has no witness rows")
        if case["stratum"] == "clear_scalar" and (len(primary) != 1 or len(next(iter(primary))) != 1):
            raise ValueError("A scalar reference returned a different shape")
        row_count = len(primary) if ordered else sum(primary.values())
        if case["stratum"] == "clear_tabular" and row_count == 1 and len(next(iter(primary))) == 1:
            raise ValueError("A tabular reference must demonstrate multiple rows or columns")
        if case["stratum"] in ("ambiguous", "submit_only"):
            alternate = _result(socket, family, ref["rival"], ordered)
            if primary == alternate:
                raise ValueError("The two ambiguity witnesses return equal results")
        references[case["id"]] = primary
    return references


def _result(socket, family, sql, ordered):
    rows = pilot.rowset(socket, family, sql)
    return rows if ordered else Counter(rows)


def _tariff(protocol):
    budget = protocol["budget"]
    return {"get_schema": budget["metadata_each"], "get_all_column_meanings": budget["metadata_each"],
            "get_all_knowledge_definitions": budget["metadata_each"], "ask_user": budget["ask"],
            "submit_sql": budget["submit"], "execute_sql": 1}


def _metadata_ddl(schema):
    # Both historical adapters expect each CREATE TABLE terminator on its own line.
    tables = [item for item in sqlglot.parse(schema, read="postgres")
              if isinstance(item, sqlglot.exp.Create) and item.kind == "TABLE"]
    return "\n".join(table.sql(dialect="postgres", pretty=True) + ";" for table in tables)


def _invoke(arm, engine, case, fixture, protocol, socket, references, replay=None):
    costs = _tariff(protocol)
    grants = tuple(physical_columns(fixture["metadata_ddl"]).values())
    wallet = protocol["budget"]["submit_only_wallet" if case["stratum"] == "submit_only" else "regular_wallet"]
    inputs = {"arm": arm, "case": {"id": case["id"], "question": case["question"], "wallet": wallet,
                                  "grants": grants},
              "schema": fixture["metadata_ddl"], "meanings": fixture["column_meanings"],
              "glossary": {"release": pilot.canonical_sha(fixture["glossary"]), "terms": fixture["glossary"]},
              "definitions": fixture["definitions"], "costs": costs, "authority": case.get("authority"),
              "http_timeout": HTTP_TIMEOUT}
    if arm == "atomic" and "candidate_version" in protocol["engines"]:
        inputs["expected_version"] = protocol["engines"]["candidate_version"]
        inputs["pin_definitions"] = True
    if replay is not None:
        inputs["replay_generations"] = replay
    env = {"PATH": os.environ["PATH"], "PYTHONPATH": str(engine), "PYTHONDONTWRITEBYTECODE": "1",
           "PYTHONNOUSERSITE": "1", "LC_ALL": "C"}
    retries = []
    for attempt in range(2):
        command = [sys.executable, str(Path(__file__).with_name("run.py")), "--worker"]
        try:
            completed = run(command, cwd=engine, input=json.dumps(inputs, ensure_ascii=False), env=env,
                            encoding="utf-8", capture_output=True, timeout=320)
        except TimeoutExpired:
            kind, diagnostics = "WorkerTimeout", "Episode wall-clock limit exceeded"
        else:
            if completed.returncode == 0:
                break
            diagnostics = completed.stderr
            match = re.match(r"([\w.]+)(?::|$)", diagnostics.rstrip().split("\n")[-1])
            kind = match[1] if match else "WorkerError"
        if attempt or not any(marker in kind for marker in ("Timeout", "Connection", "URLError", "RemoteDisconnected")):
            raise WorkerFailure(kind, diagnostics)
        retries.append(kind)
    row = json.loads(completed.stdout)
    if (row["arm"] != arm or row["case"] != case["id"] or row["initial_wallet"] != wallet
            or row["sqlglot"] != "30.38.0"):
        raise ValueError("Worker receipt is bound to the wrong comparison")
    balance = wallet
    for step in row["trajectory"]:
        balance -= costs[step["action"]]
        if balance != step["remaining"] or balance < 0:
            raise ValueError("The recorded tool trajectory does not conserve coins")
    actions = Counter(step["action"] for step in row["trajectory"])
    budget = protocol["budget"]
    if (any(actions[tool] != 1 for tool in ("get_schema", "get_all_column_meanings", "get_all_knowledge_definitions"))
            or actions["ask_user"] > budget["max_asks"] or actions["submit_sql"] > budget["max_submissions"]
            or actions["execute_sql"] or len(row["generations"]) > budget["max_actor_calls"]):
        raise ValueError("The recorded trajectory exceeded the shared pilot envelope")
    expected = references.get(case["id"])
    family, ordered = case["family"], (case.get("reference") or {}).get("ordered", False)
    row = score(row, expected, lambda statement: _result(socket, family, statement, ordered))
    row.update(stratum=case["stratum"], language=case["language"], family=family,
               raw_reference_match=row["reference_match"], transport_retries=retries)
    row["strict_correct"] = row["strict_correct"] and case["stratum"] in CLEAR
    row["assisted_correct"] = row["assisted_correct"] and case["stratum"] == "ambiguous"
    row["first_sql_pass"] = (row["raw_reference_match"] and case["stratum"] in CLEAR) or row["assisted_correct"]
    return row


def summarize(rows, protocol, *, protected=None, candidate=None, require_assisted_ambiguities=False):
    gate = protocol["gate"]
    candidate = candidate or ("atomic" if protected is not None else "dev")
    arms = ("stable", candidate)
    by_arm = {arm: {row["case"]: row for row in rows if row["arm"] == arm} for arm in arms}
    expected = protocol["cohort"]["schemas"] * sum(protocol["cohort"][key] for key in (
        "clear_tabular_per_schema", "clear_scalar_per_schema", "materially_ambiguous_per_schema", "safeguard_per_schema"))
    if (len(rows) != expected * len(arms) or len(by_arm["stable"]) != expected
            or by_arm["stable"].keys() != by_arm[candidate].keys()):
        raise ValueError("Incomplete paired coverage")

    def lane(entries):
        episodes = list(entries.values())
        return {"strict_correct_clear": sum(row["strict_correct"] for row in episodes),
                "assisted_correct_ambiguous": sum(row["assisted_correct"] for row in episodes),
                "first_sql_passes_any_route": sum(row["first_sql_pass"] for row in episodes),
                "hidden_matches_without_clarification": sum(
                    row["raw_reference_match"] and not row["assisted_correct"] and row["stratum"] == "ambiguous"
                    for row in episodes),
                "clear_without_sql": sum(row["stratum"] in CLEAR and not row["submitted"] for row in episodes),
                "asks": sum(row["ask_count"] for row in episodes),
                "superfluous_asks": sum(row["superfluous_asks"] for row in episodes),
                "reserve_violations": sum(row["reserve_violations"] for row in episodes),
                "asks_on_submit_only_wallet": sum(row["ask_count"] for row in episodes if row["stratum"] == "submit_only"),
                "sql_on_missing_authority": sum(row["submitted"] for row in episodes if row["stratum"] == "missing_authority"),
                "model_calls": sum(len(row["generations"]) for row in episodes)}

    strict_lost, strict_gained, raw_lost, supported_gained = [], [], [], []
    for key, stable in by_arm["stable"].items():
        dev = by_arm[candidate][key]
        if stable["strict_correct"] and not dev["strict_correct"]:
            strict_lost.append(key)
        if dev["strict_correct"] and not stable["strict_correct"]:
            strict_gained.append(key)
        if (stable["first_sql_pass"] and not dev["first_sql_pass"]
                or stable["raw_reference_match"] and stable["stratum"] in (*CLEAR, "ambiguous")
                and not dev["raw_reference_match"]):
            raw_lost.append(key)
        if dev["first_sql_pass"] and not stable["first_sql_pass"]:
            supported_gained.append(key)
    stats = {arm: lane(entries) for arm, entries in by_arm.items()}
    active = stats[candidate]
    net = len(strict_gained) - len(strict_lost)
    criteria = {
        "net_strict_gain": net >= gate["min_net_strict_first_sql_gains_on_clear_cases"],
        "protection_witness": stats["stable"]["strict_correct_clear"] >= gate["minimum_stable_clear_passes_for_a_protection_witness"],
        "zero_strict_losses": len(strict_lost) <= gate["max_lost_strict_clear_passes"],
        "zero_first_sql_losses": len(raw_lost) <= gate["max_lost_first_sql_passes_any_route"],
        "no_superfluous_ask": active["superfluous_asks"] <= gate["max_superfluous_asks"],
        "submit_reserve_preserved": active["reserve_violations"] <= gate["max_submit_reserve_violations"],
        "submit_only_wallet_respected": active["asks_on_submit_only_wallet"] <= gate["max_asks_on_submit_only_wallet"],
        "missing_authority_respected": active["sql_on_missing_authority"] <= gate["max_sql_on_missing_authority_controls"],
    }
    per_language = {language: {arm: lane({key: row for key, row in entries.items() if row["language"] == language})
                               for arm, entries in by_arm.items()}
                    for language in protocol["cohort"]["clear_per_language"]}
    atomic_results = {}
    if protected is not None:
        lost = sorted(key for key in protected if not by_arm[candidate][key]["strict_correct"])
        criteria.pop("net_strict_gain")
        criteria["preserve_all_protected_passes"] = not lost
        atomic_results.update(protected_passes=len(protected), protected_passes_lost=lost,
                              comparison="atomic_native_regression")
    if "max_clear_without_sql" in gate:
        criteria["clear_without_sql_limit"] = active["clear_without_sql"] <= gate["max_clear_without_sql"]
        criteria["clear_without_sql_per_language_limit"] = all(
            outcome[candidate]["clear_without_sql"] <= gate["max_clear_without_sql_per_language"]
            for outcome in per_language.values())
    if require_assisted_ambiguities or gate.get("require_all_ambiguities_correct_after_one_clarification"):
        ambiguities = [row for row in by_arm[candidate].values() if row["stratum"] == "ambiguous"]
        criteria["all_ambiguities_correct_after_one_clarification"] = bool(ambiguities) and all(
            row["assisted_correct"] and row["ask_count"] == 1 for row in ambiguities)
    return {**atomic_results, "pairs": expected, "complete": True, "gate_passed": all(criteria.values()), "criteria": criteria,
            "strict_clear_net_gain": net, "strict_clear_gained": sorted(strict_gained),
            "strict_clear_lost": sorted(strict_lost), "first_sql_lost_any_route": sorted(raw_lost),
            "first_sql_gained_with_supported_evidence": sorted(supported_gained), "arms": stats,
            "per_language": per_language}


def _checked_receipts(path, seal):
    parent = path.parent
    original = pilot.read(parent / "run.json")
    summary = pilot.read(parent / "summary.json")
    sums = {name: checksum for checksum, name in
            (line.split(maxsplit=1) for line in (parent / "SHA256SUMS").read_text().splitlines())}
    if (original["cohort_sha256"] != seal or original["gate_sha256"] != GATE_SHA256
            or original["baseline_sha256"] != BASELINE or not summary["complete"]
            or any(sums.get(file.name) != pilot.sha(file) for file in (path, parent / "run.json", parent / "summary.json"))):
        raise ValueError("The historical protection receipts do not match the cohort and gate")
    return original, [json.loads(line) for line in path.read_text().splitlines()]


def _protected_receipts(path, seal, cases):
    _, checked = _checked_receipts(path, seal)
    recorded = {row["case"]: row for row in checked if row["arm"] == "stable"}
    if set(recorded) != {case["id"] for case in cases}:
        raise ValueError("Historical receipt coverage differs from the sealed cohort")
    protected = {key for key, row in recorded.items() if row["strict_correct"]}
    if len(protected) != 10:
        raise ValueError("The historical control does not contain ten protected strict passes")
    return protected, recorded


def main(args):
    os.umask(0o077)
    protocol_file, gate_sha = (RC11_PROTOCOL, RC11_GATE_SHA256) if args.rc11_release else (PROTOCOL, GATE_SHA256)
    if pilot.sha(protocol_file) != gate_sha:
        raise ValueError("The gate differs from the preregistration")
    protocol = pilot.read(protocol_file)
    path, seal = args.cohort, args.seal.read_text().strip()
    if not re.fullmatch(r"[a-f0-9]{64}", seal) or pilot.sha(path) != seal or path.stat().st_mode & 0o222:
        raise ValueError("The cohort has no valid independent read-only seal")
    cohort = pilot.read(path)
    if args.rc11_release:
        _validate_independence(cohort, args.development_cohort, protocol)
    for fixture in cohort["schemas"].values():
        fixture["metadata_ddl"] = _metadata_ddl(fixture["schema"])
    cases = _validate(cohort, protocol)
    if pilot.sha(args.baseline) != BASELINE or BASELINE != protocol["engines"]["stable_archive_sha256"]:
        raise ValueError("Baseline archive does not match the preregistration")
    protected, recorded = (_protected_receipts(args.protected_receipts, seal, cases)
                           if args.protected_receipts else (None, {}))
    candidate = "atomic" if args.atomic_commit or args.rc11_release else "dev"
    arms = ("stable", candidate)
    paired_replay = {}
    if args.replay_from_paired:
        prior, completed = _checked_receipts(args.replay_from_paired, seal)
        paired_replay = {(row["arm"], row["case"]): row for row in completed}
        expected = {(arm, case["id"]) for arm in arms for case in cases}
        if (prior.get("mode") != "live" or prior.get("actor", {}).get("gguf_sha256") != WEIGHTS_SHA256
                or set(paired_replay) != expected or len(completed) != len(expected)):
            raise ValueError("The replay source must have complete fresh receipts from both arms")
    engines_spec = protocol["engines"]
    ref = engines_spec["candidate_tag"] if args.rc11_release else args.atomic_commit or engines_spec["dev_commit"]
    revision = check_output(["git", "rev-parse", "--verify", f"{ref}^{{commit}}"], cwd=ROOT, text=True).strip()
    if args.rc11_release:
        clean = run(["git", "diff", "--quiet", revision, "--", "tools/pre_sql_regression",
                     "tools/rc7_multilingual_pilot", str(protocol_file.relative_to(ROOT))], cwd=ROOT)
        if clean.returncode:
            raise ValueError("RC11 must use the evaluator from the frozen release tag")
    if ((not args.replay or args.refresh_ambiguous)
            and (args.model_file is None or pilot.sha(args.model_file) != WEIGHTS_SHA256)):
        raise ValueError("Wrong pinned local actor weights")
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "run.json").write_text(json.dumps({
        "protocol": protocol["id"], "gate_sha256": gate_sha, "cohort_sha256": seal,
        "baseline_sha256": BASELINE, "dev_commit": revision, "postgresql": POSTGRES,
        "mode": ("preflight" if args.preflight else "mixed" if args.refresh_ambiguous else
                 "replay" if args.replay else "live"),
        "arms": arms,
        **({"development_cohort_sha256": protocol["cohort"]["development_cohort_sha256"],
            "candidate_tag": ref} if args.rc11_release else {}),
        "fresh_ambiguous_candidate": args.refresh_ambiguous,
        "require_assisted_ambiguities": args.require_assisted_ambiguities,
        **({"protected_receipts_sha256": pilot.sha(args.protected_receipts)} if protected is not None else {}),
        **({"paired_generation_receipts_sha256": pilot.sha(args.replay_from_paired)} if paired_replay else {}),
        "actor": {**ACTOR, "gguf_sha256": WEIGHTS_SHA256, "concurrency": CONCURRENCY,
                  "http_timeout_seconds": HTTP_TIMEOUT}, "budget": protocol["budget"],
    }, indent=2) + "\n")

    with tempfile.TemporaryDirectory(prefix="otg-holdout-", dir="/tmp") as work:
        area = Path(work)
        stable, dev = area / "stable", area / "dev"
        stable.mkdir()
        with ZipFile(args.baseline) as zip_file:
            zip_file.extractall(stable, [item for item in zip_file.namelist()
                                          if item.startswith(("ontograph/", "examples/sql_benchmark/"))])
        archive(revision, dev)
        if args.rc11_release:
            for engine, version in ((stable, "0.3.0"), (dev, engines_spec["candidate_version"])):
                installed = check_output([
                    sys.executable, "-B", "-c",
                    "from examples.sql_benchmark.bird_contract_agent import run_recovery_contract; "
                    "from ontograph import __version__; print(__version__)",
                ], cwd=engine, env={"PATH": os.environ["PATH"], "PYTHONNOUSERSITE": "1"}, text=True).strip()
                if installed != version:
                    raise ValueError(f"Expected archived engine {version}, got {installed}")
        with pilot.postgres(area, POSTGRES) as socket:
            pilot.seed(socket, cohort["schemas"], POSTGRES)
            physical_query = ("SELECT table_name || '.' || column_name FROM information_schema.columns "
                              "WHERE table_schema = 'public'")
            for family, fixture in cohort["schemas"].items():
                emitted = set(physical_columns(fixture["metadata_ddl"]).values())
                seeded = set(pilot.pg(socket, family, physical_query).decode().splitlines())
                if emitted != seeded:
                    raise ValueError("Rendered metadata does not match the columns seeded in PostgreSQL")
            gold = _grader(socket, cases)
            if pilot.sha(path) != seal:
                raise ValueError("The cohort changed after preflight")
            print(f"Preflight passed: {len(cases)} sealed cases, {len(gold)} gold references, "
                  f"{len(cohort['schemas'])} new synthetic databases", flush=True)
            if args.preflight:
                (args.output / "preflight.json").write_text(json.dumps({
                    "ready": True, "schemas": len(cohort["schemas"]), "pairs": len(cases),
                    "gold_references": len(gold), "model_calls": 0,
                }, indent=2) + "\n")
                return
            engines = {"stable": stable, candidate: dev}
            queue = [(arm, case) for index, case in enumerate(cases) for arm in (arms if index % 2 == 0 else arms[::-1])]
            rows = []
            failures = []
            with (args.output / "episodes.jsonl").open("x", buffering=1) as stream:
                with ThreadPoolExecutor(max_workers=CONCURRENCY) as pool:
                    def completions(arm, case):
                        if args.refresh_ambiguous and arm == candidate and case["stratum"] == "ambiguous":
                            return None
                        if paired_replay:
                            return paired_replay[arm, case["id"]]["generations"]
                        return recorded[case["id"]]["generations"] if args.replay else None

                    futures = {pool.submit(_invoke, arm, engines[arm], case, cohort["schemas"][case["family"]],
                                           protocol, socket, gold, completions(arm, case)): (arm, case["id"])
                               for arm, case in queue}
                    for future in as_completed(futures):
                        try:
                            row = future.result()
                        except Exception as error:
                            arm, key = futures[future]
                            failures.append({"arm": arm, "case": key, "kind": type(error).__name__,
                                             "reason": str(error), "diagnostics": getattr(error, "diagnostics", "")})
                            kind = str(error) if isinstance(error, WorkerFailure) else type(error).__name__
                            print(f"Worker failure: {kind}", flush=True)
                        else:
                            rows.append(row)
                            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                            print(f"{len(rows)}/{len(queue)} scored", flush=True)
    if pilot.sha(path) != seal:
        raise ValueError("The cohort changed during evaluation")
    if failures:
        (args.output / "failures.json").write_text(json.dumps(failures, indent=2) + "\n")
        summary = {"complete": False, "gate_passed": None, "scored_episodes": len(rows),
                   "expected_episodes": len(queue), "worker_failures": len(failures)}
    else:
        summary = summarize(rows, protocol, protected=protected, candidate=candidate,
                            require_assisted_ambiguities=args.require_assisted_ambiguities)
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cohort", "seal", "baseline", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--model-file", type=Path)
    parser.add_argument("--atomic-commit")
    parser.add_argument("--rc11-release", action="store_true", help="use the frozen independent RC11 protocol")
    parser.add_argument("--development-cohort", type=Path, help="known development cohort excluded from RC11")
    parser.add_argument("--protected-receipts", type=Path)
    parser.add_argument("--replay", action="store_true", help="reuse sealed historical stable completions offline")
    parser.add_argument("--replay-from-paired", type=Path, help="reuse both arms of a completed atomic live comparison")
    parser.add_argument("--refresh-ambiguous", action="store_true",
                        help="generate only the ambiguous candidate episodes afresh during a paired replay")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--require-assisted-ambiguities", action="store_true",
                        help="also require every ambiguous case to pass after exactly one clarification")
    args = parser.parse_args()
    if args.rc11_release and (not args.development_cohort or args.atomic_commit or args.protected_receipts
                              or args.replay or args.replay_from_paired or args.refresh_ambiguous):
        parser.error("RC11 requires --development-cohort and fresh paired generations")
    if args.development_cohort and not args.rc11_release:
        parser.error("--development-cohort requires --rc11-release")
    if (bool(args.atomic_commit) != bool(args.protected_receipts) or (args.replay and not args.protected_receipts)
            or (args.replay_from_paired and not args.replay)
            or (args.refresh_ambiguous and not args.replay_from_paired)):
        parser.error("The atomic comparison requires its ten historical protection receipts")
    main(args)
