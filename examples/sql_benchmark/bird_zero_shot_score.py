# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Score the first zero-shot SQL from recorded episodes without using the benchmark services."""

import argparse
import json
from pathlib import Path


FULL_EPISODES = 410
FIRST_SQL_TARGET = 350
INITIAL_METADATA = frozenset({"get_schema", "get_all_column_meanings", "get_all_knowledge_definitions"})


def episode_score(episode):
    prior = set()
    for action in episode["tool_trajectory"]:
        tool = action["tool"]
        if tool == "submit_sql":
            correct = action["result"].startswith("Phase 1 correct!")
            return {"submitted": True, "first_sql_correct": correct,
                    "zero_shot": INITIAL_METADATA == prior, "zero_shot_correct": correct and INITIAL_METADATA == prior}
        prior.add(tool)
    return {"submitted": False, "first_sql_correct": False, "zero_shot": False, "zero_shot_correct": False}


def read_outcomes(folder, ids):
    outcomes = {}
    for ident in ids:
        if not ident or Path(ident).name != ident or ident in (".", ".."):
            raise ValueError(f"Invalid episode identifier: {ident!r}")
        path = folder / f"{ident}.json"
        if path.is_file():
            episode = json.loads(path.read_bytes())
            if episode.get("official_instance_id", episode.get("instance_id")) != ident:
                raise ValueError(f"Episode identity does not match its file: {path.name}")
            outcomes[ident] = episode_score(episode)
    return outcomes


def compare(ids, candidate, baseline=None):
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("The episode manifest must contain unique identifiers")
    if set(candidate) - set(ids):
        raise ValueError("Candidate outcomes fall outside the selected protocol")
    wins, losses = [], []
    compared = set(candidate).intersection(baseline or {})
    for ident in ids:
        if ident in compared:
            prior, current = baseline[ident]["zero_shot_correct"], candidate[ident]["zero_shot_correct"]
            if current and not prior:
                wins.append(ident)
            if prior and not current:
                losses.append(ident)
    correct = sum(case["zero_shot_correct"] for case in candidate.values())
    missing = [ident for ident in ids if ident not in candidate]
    return {
        "planned": len(ids), "completed": len(candidate), "missing": missing,
        "zero_shot_submitted": sum(case["zero_shot"] for case in candidate.values()),
        "first_sql_correct": sum(case["first_sql_correct"] for case in candidate.values()),
        "zero_shot_first_sql_correct": correct,
        "paired": len(compared), "gains": wins, "losses": losses,
        "promotion_gate": (len(ids) == FULL_EPISODES and not missing and len(compared) == FULL_EPISODES
                           and correct >= FIRST_SQL_TARGET and not losses),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("protocol", type=Path)
    parser.add_argument("episodes", type=Path)
    parser.add_argument("--baseline", type=Path, help="Episodes recorded using the same zero-shot protocol")
    parser.add_argument("--limit", type=int, help="Score a prefix for the bounded canary")
    args = parser.parse_args()
    full_ids = json.loads(args.protocol.read_bytes())["full_ids"]
    if args.limit is not None and not 1 <= args.limit <= len(full_ids):
        parser.error("--limit must select a nonempty prefix of the protocol")
    ids = full_ids[:args.limit]
    candidate = read_outcomes(args.episodes, ids)
    baseline = read_outcomes(args.baseline, ids) if args.baseline else None
    print(json.dumps(compare(ids, candidate, baseline), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
