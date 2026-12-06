# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Add symmetric SQLite repair controls from the frozen Spider first attempts."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

from ontograph.model import require

from .bird import file_digest, question_prompt, read_jsonl, snapshot_path
from .bird_followup import ARMS, repair


def augment(root):
    data = root / "locked-spider"
    experiment = root / "lmstudio-run"
    manifest = json.loads((experiment / "manifest.json").read_text())
    lock = json.loads((data / "selection.json").read_text())
    require(manifest["selection"] == file_digest(data / "selection.json")
            and lock["questions"] == file_digest(data / "questions.jsonl")
            and lock["catalog"] == file_digest(data / "catalog.json"),
            "The original predictions refer to a different holdout")
    adapter = Path(__file__).with_name("bird_adapter.py")
    require(manifest["adapter"] == file_digest(adapter), "The repair implementation changed")
    options = SimpleNamespace(**manifest["settings"])
    initial = read_jsonl(experiment / "predictions.jsonl")
    by_case = {(row["question_id"], row["arm"]): row for row in initial}
    cases = read_jsonl(data / "questions.jsonl")
    expected = {(case["question_id"], arm) for case in cases for arm in ARMS}
    require(by_case.keys() == expected and len(initial) == len(expected), "The paired run is incomplete")
    catalog = json.loads((data / "catalog.json").read_text())
    for db_id, entry in catalog.items():
        path = snapshot_path(data, db_id, directory="databases")
        require(file_digest(path) == entry["db_sha256"], f"Physical snapshot changed for {db_id}")

    def pair(case):
        qid, db_id = case["question_id"], case["db_id"]
        flat = by_case[qid, "metadata_repair"]
        baseline = by_case[qid, "ontograph"]
        messages = question_prompt(catalog[db_id], case["question"], "ontograph")
        snapshot = snapshot_path(data, db_id, directory="databases")
        legacy = repair(options, snapshot, messages, baseline)
        return ({**flat.get("first_attempt", flat), "question_id": qid, "db_id": db_id,
                 "arm": "metadata_plain", "repair": None},
                {**legacy, "question_id": qid, "db_id": db_id, "arm": "ontograph_legacy_repair"})

    with (root / "controls-predictions.jsonl").open("x", encoding="utf-8") as file, \
            ThreadPoolExecutor(max_workers=manifest["workers"]) as pool:
        for results in pool.map(pair, cases):
            for row in results:
                print(json.dumps(row, ensure_ascii=False), file=file, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    augment(parser.parse_args().run)


if __name__ == "__main__":
    main()
