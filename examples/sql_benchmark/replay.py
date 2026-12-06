# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Recheck a recorded pilot, accepting bare SELECT or WITH as a sensitivity check."""

import argparse
import json
import re
import sqlite3
import sys
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from ontograph.model import Rejected, digest, require

from .cases import CASES
from .evaluate import execute, warehouse_digest
from .run import ARMS, prepare, prompt, sql_from_message, summarize


def candidate(content):
    try:
        return sql_from_message(content), True
    except ValueError:
        if isinstance(content, str):
            content = content.strip()
            # Accept a statement as emitted. Never rewrite SQL or extract it from prose.
            if re.match(r"(?:SELECT|WITH)\b", content, flags=re.IGNORECASE):
                return content, False
    return None, False


def replay(folder, workspace):
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    manifest = report["manifest"]
    require(manifest == json.loads((folder / "manifest.json").read_text(encoding="utf-8")),
            "Run manifest disagrees with the report")
    paths, schema, tables, glossaries, gold = prepare(workspace)
    require(manifest.get("warehouse_sha256") == [warehouse_digest(path) for path in paths]
            and manifest["schema_sha256"] == digest(schema)
            and manifest["cases_sha256"] == digest([asdict(case) for case in CASES])
            and manifest["glossary_sha256"] == {name: digest(value) for name, value in glossaries.items()},
            "Local cases, schema or glossaries differ from the recorded run")
    questions = {case.id: case.question for case in CASES}
    results, original = {}, {}
    with (folder / "predictions.jsonl").open(encoding="utf-8") as log:
        for line in log:
            row = json.loads(line)
            case_id, arm = row["task"], row["arm"]
            require(case_id in manifest["selected_tasks"] and arm in ARMS
                    and arm not in results.get(case_id, {}), "Unexpected or duplicate prediction")
            messages = prompt(schema, questions[case_id], glossaries.get(arm))
            require(row["prompt_sha256"] == digest(messages), "Prediction prompt digest mismatch")
            require(row["served_model"] == report["served_model"], "Served model mismatch")
            correct, satisfies_contract = False, False
            if row["finish_reason"] in ("stop", None):
                sql, satisfies_contract = candidate(row["response"])
                if sql is not None:
                    try:
                        correct = [execute(path, tables, sql) for path in paths] == gold[case_id]
                    except (sqlite3.Error, ValueError):
                        pass
            strict_correct = correct and satisfies_contract
            require(strict_correct == row["correct"], "Strict replay disagrees with the logged prediction")
            results.setdefault(case_id, {})[arm] = {"correct": correct}
            original.setdefault(case_id, {})[arm] = {"correct": strict_correct}
    require(set(results) == set(manifest["selected_tasks"]) and all(set(arms) == set(ARMS) for arms in results.values()),
            "Prediction log does not contain every paired response")
    strict = summarize(original)
    require(strict == report["summary"], "Prediction log disagrees with the recorded summary")
    return {"model": report["served_model"], "strict": strict, "allow_bare_sql": summarize(results)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    args = parser.parse_args()
    try:
        with TemporaryDirectory(prefix="ontograph-replay-") as temp:
            print(json.dumps(replay(args.run_dir, Path(temp)), indent=2))
    except (OSError, Rejected, ValueError, KeyError, sqlite3.Error) as error:
        print(f"SQL replay: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
