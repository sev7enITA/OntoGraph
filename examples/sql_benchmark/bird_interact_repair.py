# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Screen BIRD-Interact result-mismatch feedback from a shared first proposal."""

import argparse
import hashlib
import json
import random
import re
from pathlib import Path

from .bird import choose_terms, file_digest, read_jsonl
from .bird_interact import load_catalog, readonly_query, semantic_repair_feedback

MODEL = "qwen3.8-27b-uncensored"
SEED = 127
MAX_TOKENS = 1024
ARMS = ("stock", "reflection", "checklist")
STOCK = "SQL failed Phase 1. Your SQL is not correct."
REFLECTION = (
    "Before your next submission, take time to review the previous query against the original request "
    "and the information already supplied. Consider whether another interpretation is better supported. "
    "Use the available information to decide what needs to change and give the best supported revision."
)
SYSTEM = (
    "Write one read-only PostgreSQL query that answers the request. Use the supplied schema and definitions. "
    "Return SQL only. Preserve the requested columns, ordering and meaning. /no_think"
)


def save(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False)
        stream.write("\n")


def freeze(args):
    public = {row["instance_id"]: row for row in read_jsonl(args.dataset / "bird_interact_data.jsonl")
              if row["category"].lower() == "query"}
    references = read_jsonl(args.references)
    if len(public) != 410 or len(references) != 410 or set(public) != {row["instance_id"] for row in references}:
        raise ValueError("Expected the pinned 410 public Query cases and matching references")
    catalog = load_catalog(args.catalog)
    excluded = set(args.exclude)
    groups = {}
    for row in public.values():
        db = row["selected_database"]
        if db not in excluded:
            groups.setdefault(db, []).append(row)
    rng = random.Random(SEED)
    selected = []
    for db in sorted(rng.sample(sorted(groups), 8)):
        schema = (args.dataset / db / f"{db}_schema.txt").read_text(encoding="utf-8")
        for row in rng.sample(sorted(groups[db], key=lambda item: item["instance_id"]), 2):
            question = row["amb_user_query"]
            glossary = catalog[db]["glossary"]
            context = dict(glossary, terms=choose_terms(glossary, question))
            selected.append({"id": row["instance_id"], "db": db,
                             "user": f"Schema:\n{schema}\nVersioned column descriptions:\n"
                                     f"{json.dumps(context, ensure_ascii=False)}\nRequest:\n{question}"})
    rng.shuffle(selected)
    args.output.mkdir()
    save(args.output / "cohort.private.json", selected)
    save(args.output / "lock.json", {
        "scope": "Single-step repair ablation on fresh public BIRD-Interact Full Query questions",
        "seed": SEED, "selected_cases": 16, "database_count": 8, "excluded_databases": sorted(excluded),
        "public_data_sha256": file_digest(args.dataset / "bird_interact_data.jsonl"),
        "reference_input_sha256": file_digest(args.references),
        "cohort_sha256": file_digest(args.output / "cohort.private.json"),
        "adapter_sha256": file_digest(Path(__file__).with_name("bird_interact.py")),
        "runner_sha256": file_digest(Path(__file__)), "catalog_index_sha256": file_digest(args.catalog),
        "model": MODEL, "context_tokens": 16384, "max_completion_tokens": MAX_TOKENS,
        "arms": list(ARMS), "submit_cost": 3, "max_submissions_per_arm": 2,
        "selection": "Eight databases sampled without replacement from those outside completed prior runs, two public queries per database.",
        "scoring": "Pinned ADK Query result comparison, read-only templates and separate references.",
        "promotion": "Engineering screen only. Advancement requires positive net checklist pairs against both controls with wins in at least two databases.",
    })


def sql_text(response):
    text = (response or "").rsplit("</think>", 1)[-1].strip()
    header, separator, body = text.partition("\n")
    if separator and header.rstrip().lower() in {"```", "```sql", "```postgresql"} and body.endswith("\n```"):
        return body[:-4].strip()
    return text


def ask(client, messages):
    response = client.post("http://127.0.0.1:1234/v1/chat/completions", json={
        "model": MODEL, "messages": messages, "max_tokens": MAX_TOKENS,
        "temperature": 0, "seed": SEED, "reasoning_effort": "none",
    })
    response.raise_for_status()
    data = response.json()
    choice = data["choices"][0]
    return {"text": sql_text(choice["message"].get("content")), "finish": choice["finish_reason"],
            "usage": data["usage"], "served_model": data["model"]}


def classifier(connection, db, reference):
    from shared.db_utils import execute_queries, test_case_default

    gold = reference["sol_sql"]
    gold = [gold] if isinstance(gold, str) else gold
    if not gold or not all(readonly_query(query) for query in gold):
        raise ValueError("Reference falls outside the read-only Query contract")

    def compare(sql):
        if not sql or not readonly_query(sql):
            return "no_valid_sql"
        _, error, timeout, _ = execute_queries([sql], db, connection)
        if error or timeout:
            return "execution_error"
        try:
            test_case_default([sql], gold, db, connection, reference.get("conditions"))
        except AssertionError:
            return "result_mismatch"
        return "pass"

    test_case_default(gold, gold, db, connection, reference.get("conditions"))
    return compare


def audit_case(client, case, reference, rng):
    import psycopg2

    db = case["db"] + "_template"
    conn = psycopg2.connect(dbname=db, connect_timeout=5)
    try:
        conn.set_session(readonly=True)
        try:
            compare = classifier(conn, db, reference)
        except (ValueError, AssertionError) as error:
            return {"id": case["id"], "db": case["db"], "first": "reference_ineligible",
                    "diagnostic": type(error).__name__, "arms": {}}
        prefix = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": case["user"]}]
        first = ask(client, prefix)
        outcome = compare(first["text"])
        row = {"id": case["id"], "db": case["db"], "first": outcome, "first_trace": first, "arms": {}}
        if outcome != "result_mismatch":
            return row
        feedback = STOCK + "\nBudget remaining: 3 bird-coins"
        treatment = semantic_repair_feedback(
            feedback, {"current_phase": 1, "budget_remaining": 3, "model_turns": 1, "_last_submit_raw": STOCK},
            submit_cost=3, max_turns=60,
        )
        messages = dict(zip(ARMS, (feedback, feedback + "\n\n" + REFLECTION, treatment)))
        # All arms see the same first-answer history. The seed randomizes retry order.
        fork = prefix + [{"role": "assistant", "content": first["text"]}]
        row["prefix_sha256"] = hashlib.sha256(json.dumps(fork).encode()).hexdigest()
        for arm in rng.sample(list(ARMS), len(ARMS)):
            reply = ask(client, fork + [{"role": "user",
                "content": "Evaluator feedback:\n" + messages[arm] +
                           "\nYou have one retry. Return one revised PostgreSQL query only. /no_think"}])
            row["arms"][arm] = {"outcome": compare(reply["text"]), **reply}
        return row
    finally:
        conn.close()


def run(args):
    import httpx

    lock = json.loads((args.output / "lock.json").read_text(encoding="utf-8"))
    cohort = args.output / "cohort.private.json"
    if (lock["cohort_sha256"] != file_digest(cohort)
            or lock["reference_input_sha256"] != file_digest(args.references)
            or lock["runner_sha256"] != file_digest(Path(__file__))
            or lock["adapter_sha256"] != file_digest(Path(__file__).with_name("bird_interact.py"))):
        raise ValueError("The study inputs or code changed after the cohort was frozen")
    references = {row["instance_id"]: row for row in read_jsonl(args.references)}
    selections = json.loads(cohort.read_text(encoding="utf-8"))
    rng = random.Random(SEED)
    traces = args.output / "traces.private.jsonl"
    done = {row["id"] for row in read_jsonl(traces)} if traces.exists() else set()
    with httpx.Client(timeout=180, trust_env=False) as client, traces.open("a", encoding="utf-8") as stream:
        for case in selections:
            # Keep the same arm order on restart, independent of how many cases were eligible.
            order = random.Random(f"{rng.getrandbits(64)}:{case['id']}")
            if case["id"] in done:
                continue
            row = audit_case(client, case, references[case["id"]], order)
            print(json.dumps(row), file=stream, flush=True)
            print(case["id"], row["first"], {k: v["outcome"] for k, v in row["arms"].items()}, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    prepare = modes.add_parser("freeze")
    prepare.add_argument("dataset", type=Path)
    prepare.add_argument("catalog", type=Path)
    prepare.add_argument("--exclude", nargs="+", required=True)
    execute = modes.add_parser("run")
    for command in (prepare, execute):
        command.add_argument("references", type=Path)
        command.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.mode == "freeze":
        freeze(args)
    else:
        run(args)


if __name__ == "__main__":
    main()
