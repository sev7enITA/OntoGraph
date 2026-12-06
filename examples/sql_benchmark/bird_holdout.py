# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Prepare BIRD Dev questions disjoint from Mini-Dev IDs, text and SQL templates."""

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

from ontograph.model import require

from .bird import file_digest, read_jsonl


def key(row):
    return row["db_id"], row["question_id"]


def question_key(row):
    return row["db_id"], " ".join(re.findall(r"\w+", row["question"].casefold()))


def template_key(row):
    from sqlglot import exp, parse_one

    query = parse_one(row["SQL"], dialect="sqlite")
    query = query.transform(lambda node: exp.Placeholder() if isinstance(node, exp.Literal) else node)
    return row["db_id"], query.sql(dialect="sqlite", normalize=True)


def prepare(dev_path, legacy_archive, mini_path, output):
    from sqlglot.errors import SqlglotError

    dev = json.loads(dev_path.read_text(encoding="utf-8"))
    with ZipFile(legacy_archive) as source:
        legacy = json.loads(source.read("minidev/MINIDEV/mini_dev_sqlite.json"))
    mini = read_jsonl(mini_path)
    require(len(dev) == len({row["question_id"] for row in dev}) == 1534, "Unexpected BIRD Dev cohort")
    require(len(legacy) == len({key(row) for row in legacy}) == len(mini) == 500, "Unexpected Mini-Dev cohorts")
    legacy_ids = {key(row) for row in legacy}
    questions = {question_key(row) for row in [*legacy, *mini]}
    templates = {template_key(row) for row in [*legacy, *mini]}
    excluded = {}
    retained = []
    for row in dev:
        reasons = []
        if key(row) in legacy_ids:
            reasons.append("legacy_id")
        if question_key(row) in questions:
            reasons.append("question_text")
        try:
            if template_key(row) in templates:
                reasons.append("sql_template")
        except SqlglotError:
            reasons.append("unparseable_template")
        if reasons:
            excluded[row["question_id"]] = reasons
        else:
            retained.append(row)

    output.mkdir(parents=True, exist_ok=False)
    for name, keys in (("questions", ("question_id", "db_id", "question", "difficulty")),
                       ("gold", ("question_id", "db_id", "SQL"))):
        with (output / f"{name}.jsonl").open("x", encoding="utf-8") as stream:
            for row in retained:
                print(json.dumps({field: row[field] for field in keys}, ensure_ascii=False), file=stream)
    manifest = {
        "sources_sha256": {path.name: file_digest(path) for path in (dev_path, legacy_archive, mini_path)},
        "input_count": len(dev),
        "excluded_count": len(excluded),
        "excluded_by_reason": Counter(reason for reasons in excluded.values() for reason in reasons),
        "excluded_by_question_id": excluded,
        "retained_count": len(retained),
        "retained_by_database": Counter(row["db_id"] for row in retained),
        "retained_question_ids": [row["question_id"] for row in retained],
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Retained {len(retained)} of {len(dev)} BIRD Dev questions")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("dev", "legacy_archive", "mini", "output"):
        parser.add_argument(argument, type=Path)
    args = parser.parse_args()
    prepare(args.dev, args.legacy_archive, args.mini, args.output)


if __name__ == "__main__":
    main()
