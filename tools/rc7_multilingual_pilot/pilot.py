# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Preflight, run or score the frozen synthetic first-SQL pair without benchmark services."""

import argparse
from collections import Counter
from contextlib import contextmanager
from decimal import Decimal
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
from zipfile import ZipFile

import sqlglot
from sqlglot import exp


ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "examples/sql_benchmark/data/rc7_multilingual_pilot"
WORKER = Path(__file__).with_name("worker.py")
ARMS = ("A", "B")
LANGUAGES = ("en", "it", "fr")
METADATA = ["get_schema", "get_all_column_meanings", "get_all_knowledge_definitions"]


def sha(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def canonical_sha(value):
    encoded = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def command(args, *, cwd=None, stdin=None, timeout=30, env=None):
    return subprocess.run(args, cwd=cwd, input=stdin, env=env, capture_output=True, check=True, timeout=timeout).stdout


def load():
    protocol = read(DATA / "protocol.json")
    for name, digest in protocol["files"].items():
        path = ROOT / name
        if sha(path) != digest:
            raise ValueError(f"File differs from frozen protocol: {name}")
    fixtures, cases, gold = (read(DATA / name) for name in ("fixtures.json", "questions.json", "references.json"))
    keys = [case["id"] for case in cases]
    if len(keys) != 24 or len(set(keys)) != 24 or set(keys) != set(gold) or len(fixtures) != 6:
        raise ValueError("Cohort layout differs from freeze")
    counts = Counter((item["family"], item["stratum"]) for item in cases)
    expected = Counter({(family, stratum): count for family in fixtures
                        for stratum, count in (("tabular", 2), ("scalar", 1), ("ambiguous", 1))})
    for item in cases:
        reference = gold[item["id"]]
        if (set(item["requests"]) != set(LANGUAGES) or len(set(item["requests"].values())) != 3
                or not all(item["requests"].values()) or not item["id"].startswith(item["family"] + "/")
                or ((item["stratum"] == "ambiguous") != ("alternatives" in reference))):
            raise ValueError("Invalid case or independent reference")
    ordered = [(row["id"], row["language"]) for row in protocol["schedule"]]
    if (counts != expected or len(ordered) != 72 or set(ordered) != {(name, lang) for name in keys for lang in LANGUAGES}
            or any(row["arms"] != list(ARMS[::1 if i % 2 == 0 else -1])
                   for i, row in enumerate(protocol["schedule"]))):
        raise ValueError("Invalid paired schedule")
    return protocol, fixtures, {case["id"]: case for case in cases}, gold


def archive_sources(args, protocol, destination):
    a, b = destination / "stable", destination / "candidate"
    a.mkdir()
    b.mkdir()
    control, candidate = (protocol["engines"][arm] for arm in ARMS)
    if sha(args.baseline) != control["archive_sha256"]:
        raise ValueError("Wrong 0.3.0 validation archive")
    with ZipFile(args.baseline) as archive:
        names = [name for name in archive.namelist() if name.startswith(("ontograph/", "examples/sql_benchmark/"))]
        archive.extractall(a, names)
    source = command(["git", "archive", "--format=tar", candidate["git_commit"], "ontograph", "examples/sql_benchmark"], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(source)) as archive:
        archive.extractall(b, filter="data")
    for directory, engine in ((a, control), (b, candidate)):
        if sha(directory / "examples/sql_benchmark/bird_contract_agent.py") != engine["controller_sha256"]:
            raise ValueError("Controller differs from the frozen source")
    if sha(args.model_file) != protocol["envelope"]["actor"]["gguf_sha256"]:
        raise ValueError("Local model weights differ from the frozen actor")
    return dict(zip(ARMS, (a, b), strict=True))


@contextmanager
def postgres(directory, version):
    if command(["psql", "--version"]).decode().split()[2] != version:
        raise ValueError("PostgreSQL client version differs from the freeze")
    data = directory / "pgdata"
    socket = directory / "pgsocket"
    socket.mkdir()
    command(["initdb", "-D", str(data), "-U", "pilot_owner", "-A", "trust", "--no-locale", "--encoding=UTF8"])
    command(["pg_ctl", "-D", str(data), "-o", f"-h '' -k {socket} -p 55473", "-l", str(directory / "postgres.log"),
             "-w", "-t", "12", "start"], timeout=15)
    try:
        yield socket
    finally:
        command(["pg_ctl", "-D", str(data), "-w", "-t", "12", "stop"], timeout=15)


def pg(socket, database, sql, *, reader=True):
    env = {key: value for key, value in os.environ.items() if not key.startswith("PG")}
    env.update(LC_ALL="C", PGOPTIONS="-c statement_timeout=2500" + (" -c default_transaction_read_only=on" if reader else ""))
    return command(["psql", "-h", str(socket), "-p", "55473", "-U", "pilot_reader" if reader else "pilot_owner",
                    "-d", database, "-XqAt", "-w", "-v", "ON_ERROR_STOP=1"], stdin=sql.encode(), env=env,
                   timeout=6)


def seed(socket, fixtures, version):
    live = pg(socket, "postgres", "SHOW server_version", reader=False).decode().split()[0]
    if live != version:
        raise ValueError("PostgreSQL server version differs from the freeze")
    pg(socket, "postgres", "CREATE ROLE pilot_reader LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;", reader=False)
    for name, fixture in fixtures.items():
        if not re.fullmatch(r"[a-z][a-z_]+", name):
            raise ValueError("Invalid synthetic database name")
        pg(socket, "postgres", f"CREATE DATABASE {name};", reader=False)
        pg(socket, name, "REVOKE CREATE ON SCHEMA public FROM PUBLIC;\n" + fixture["schema"] + "\n" + fixture["seed_data"]
           + "\nGRANT SELECT ON ALL TABLES IN SCHEMA public TO pilot_reader;", reader=False)


def rowset(socket, family, sql):
    parsed = sqlglot.parse(sql, dialect="postgres")
    if (len(parsed) != 1 or not isinstance(parsed[0], exp.Query)
            or parsed[0].find(exp.Into, exp.DML, exp.DDL) is not None):
        raise ValueError("Expected one read-only PostgreSQL query")
    query = sql.strip().removesuffix(";")
    wrapped = f"SELECT COALESCE(json_agg(row_to_json(candidate)), '[]'::json) FROM (\n{query}\n) AS candidate;"
    data = json.loads(pg(socket, family, wrapped), parse_int=Decimal, parse_float=Decimal, object_pairs_hook=list)
    if any(isinstance(value, (list, dict)) for row in data for _, value in row):
        raise ValueError("Expected scalar cells in the synthetic result")
    return tuple(tuple((type(value).__name__, value) for _, value in row) for row in data)


def references(socket, cases, gold):
    expected = {}
    for ident, item in cases.items():
        family, reference = item["family"], gold[ident]
        if item["stratum"] == "ambiguous":
            left, right = (rowset(socket, family, sql) for sql in reference["alternatives"])
            if not min(len(left), len(right)) or Counter(left) == Counter(right):
                raise ValueError(f"Ambiguity witness does not distinguish results: {ident}")
        else:
            rows = rowset(socket, family, reference["sql"])
            if not rows or (item["stratum"] == "scalar" and (len(rows) != 1 or len(rows[0]) != 1)):
                raise ValueError(f"Frozen reference has the wrong result shape: {ident}")
            expected[ident] = rows
    return expected


def invoke(arm, directory, python, inputs, *, probe=False):
    env = {"PATH": os.environ["PATH"], "LC_ALL": "C", "PYTHONPATH": str(directory),
           "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1"}
    args = [str(python), str(WORKER), arm, *(["--recorded-probe"] if probe else [])]
    try:
        result = command(args, cwd=directory, stdin=json.dumps(inputs, ensure_ascii=False).encode(), timeout=55, env=env)
    except subprocess.CalledProcessError as error:
        raise RuntimeError(error.stderr.decode(errors="replace")[-2200:]) from error
    return json.loads(result)


def compare(protocol, cases, fixtures, receipts):
    expected = {(item["id"], item["language"], arm) for item in protocol["schedule"] for arm in ARMS}
    indexed = {}
    for row in receipts:
        key = row["id"], row["language"], row["arm"]
        if key not in expected or key in indexed or row["protocol_sha256"] != sha(DATA / "protocol.json"):
            raise ValueError("Receipt is duplicated or belongs to a different freeze")
        indexed[key] = row
    metrics = {locale: Counter(planned=18, paired=0, baseline_passes=0, candidate_passes=0, gains=0, losses=0,
                               ambiguous_control_no_submit=0, ambiguous_candidate_no_submit=0) for locale in LANGUAGES}
    missing, gains, losses = [], [], []
    for item in protocol["schedule"]:
        ident, language = item["id"], item["language"]
        a, b = (indexed.get((ident, language, arm)) for arm in ARMS)
        identity = f"{ident}@{language}"
        source = fixtures[cases[ident]["family"]]
        visible = {key: value for key, value in source.items() if key != "seed_data"}
        actor_hash = canonical_sha((cases[ident]["requests"][language], visible))
        metadata_hash = canonical_sha((source["schema"], json.dumps(source["column_meanings"], ensure_ascii=False),
                                       json.dumps(source["definitions"], ensure_ascii=False)))
        if any(row is None or row["actor_input_sha256"] != actor_hash or row["initial_metadata_sha256"] != metadata_hash
               for row in (a, b)):
            missing.append(identity)
            continue
        for arm, row in zip(ARMS, (a, b), strict=True):
            engine = protocol["engines"][arm]
            dispatch = row["trajectory"] == [*METADATA, "submit_sql"]
            if (row["engine"] != engine["version"] or row["sqlglot"] != engine["sqlglot"]
                    or row["trajectory"] not in (METADATA, [*METADATA, "submit_sql"])
                    or not row["generation"].get("response_sha256") or bool(row["sql"]) != dispatch
                    or row["state"] != ("submitted" if dispatch else "no_submit")
                    or (row["correct"] and (not dispatch or row["execution_error"]))):
                raise ValueError("Receipt violates the frozen first-SQL envelope")
        counts = metrics[language]
        if cases[ident]["stratum"] == "ambiguous":
            counts["ambiguous_control_no_submit"] += a["state"] == "no_submit"
            counts["ambiguous_candidate_no_submit"] += b["state"] == "no_submit"
            continue
        counts.update(paired=1, baseline_passes=bool(a["correct"]), candidate_passes=bool(b["correct"]))
        if a["correct"] != b["correct"]:
            direction = "gains" if b["correct"] else "losses"
            (gains if b["correct"] else losses).append(identity)
            counts[direction] += 1
    uncovered = [lang for lang in LANGUAGES if not metrics[lang]["baseline_passes"]]
    status = ("HOLD_INCOMPLETE" if missing else "FAIL_PASS_LOST" if losses
              else "INCONCLUSIVE_NO_BASELINE_PASSES" if len(uncovered) == len(LANGUAGES) else "PASS")
    return {"status": status, "gate": "zero paired strict first-SQL losses", "complete_pairs": 72 - len(missing),
            "by_language": metrics, "missing_or_incomparable": missing, "gains": gains, "losses": losses,
            "languages_without_baseline_passes": uncovered}


def preflight_and_run(args, protocol, fixtures, cases, gold):
    versions = protocol["engines"]
    pythons = dict(zip(ARMS, (args.baseline_python.absolute(), args.candidate_python.absolute()), strict=True))
    for python in pythons.values():
        if command([str(python), "-c", "import platform; print(platform.python_version())"]).decode().strip() != protocol["python"]:
            raise ValueError("Python version differs from the frozen runtime")
    envelope = protocol["envelope"]
    probe = {"schema": "CREATE TABLE pilot_probe (\n  weight INT\n);", "column_meanings": {},
             "glossary": [], "definitions": []}
    if args.mode == "run" and args.results.exists():
        raise ValueError("The results path already exists")
    with tempfile.TemporaryDirectory(prefix="ogrc7-", dir="/tmp") as temp:
        scratch = Path(temp)
        sources = archive_sources(args, protocol, scratch)
        probes = {arm: invoke(arm, sources[arm], pythons[arm], {
            "expected_engine": versions[arm], "fixture": probe, "envelope": envelope,
            "question": "Return weight from pilot_probe."}, probe=True) for arm in ARMS}
        if any(result["state"] != "submitted" for result in probes.values()):
            raise ValueError("A frozen first-SQL controller did not dispatch the canned probe")
        with postgres(scratch, protocol["postgresql"]) as socket:
            seed(socket, fixtures, protocol["postgresql"])
            expected_rows = references(socket, cases, gold)
            if args.mode == "preflight":
                return {"status": "READY_FOR_LOCAL_PILOT", "protocol_sha256": sha(DATA / "protocol.json"),
                        "sealed_pairs": 72, "graded_pairs": 54, "ambiguous_pairs": 18,
                        "reference_queries_verified": len(expected_rows) + 2 * (len(cases) - len(expected_rows)),
                        "recorded_controller_probes": {arm: probes[arm]["trajectory"] for arm in ARMS}, "model_calls": 0}

            receipts = []
            with args.results.open("x", encoding="utf-8") as output:
                for item in protocol["schedule"]:
                    ident, language = item["id"], item["language"]
                    case = cases[ident]
                    family = case["family"]
                    visible = {key: value for key, value in fixtures[family].items() if key != "seed_data"}
                    for arm in item["arms"]:
                        result = invoke(arm, sources[arm], pythons[arm], {"expected_engine": versions[arm], "fixture": visible,
                                        "envelope": envelope, "question": case["requests"][language]})
                        correct, error = False, None
                        if sql := result.get("sql"):
                            try:
                                observed = rowset(socket, family, sql)
                            except (ValueError, sqlglot.errors.SqlglotError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
                                error = type(exc).__name__
                            else:
                                if ident in expected_rows:
                                    rows = expected_rows[ident]
                                    correct = observed == rows if gold[ident]["ordered"] else Counter(observed) == Counter(rows)
                        row = {**result, "id": ident, "language": language, "arm": arm, "correct": correct,
                               "execution_error": error, "protocol_sha256": sha(DATA / "protocol.json")}
                        output.write(json.dumps(row, ensure_ascii=False) + "\n")
                        output.flush()
                        receipts.append(row)
            return compare(protocol, cases, fixtures, receipts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for name in ("preflight", "run"):
        cli = modes.add_parser(name)
        for option in ("baseline", "baseline-python", "candidate-python", "model-file"):
            cli.add_argument("--" + option, type=Path, required=True)
        if name == "run":
            cli.add_argument("results", type=Path, help="New JSONL result file")
    modes.add_parser("score").add_argument("results", type=Path, help="Recorded JSONL result file")
    args = parser.parse_args()
    protocol, fixtures, cases, gold = load()
    if args.mode == "score":
        with args.results.open(encoding="utf-8") as stream:
            report = compare(protocol, cases, fixtures, [json.loads(line) for line in stream])
    else:
        report = preflight_and_run(args, protocol, fixtures, cases, gold)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
