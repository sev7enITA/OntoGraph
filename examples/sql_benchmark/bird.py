# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Freeze BIRD metadata and generate paired SQL for the three common-generator arms."""

import argparse
import hashlib
import json
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PureWindowsPath
from random import Random

from ontograph._local_files import open_regular
from ontograph.model import digest, require, text_digest
from ontograph.sql_context import project_sql_context
from ontograph.store import Registry

from .evaluate import table_schema
from .replay import candidate
from .run import ProviderError, complete

NOW = "2026-11-30T12:00:00Z"
ARMS = ("schema_only", "metadata_plain", "ontograph")
MODEL = "ontograph-bird-qwen25:7b"
LIMIT_TERMS = 60
MAX_METADATA_CHARS = 14000
STOP_WORDS = set("a an and are as at by for from give how in is it list me of on or the to was what when which who with".split())
SYSTEM = ("Generate a single read-only SQLite SELECT query. Use only the given tables and columns. "
          "Use any column descriptions to interpret the question. Return exactly the requested columns "
          "in the requested order. Return the SQL as JSON with exactly one string key named sql.")
SQL_RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "sql_answer", "strict": True,
        "schema": {"type": "object", "properties": {"sql": {"type": "string"}},
                   "required": ["sql"], "additionalProperties": False},
    },
}


def dataset_file(root, path):
    """Resolve a regular input belonging to the caller-selected dataset."""
    resolved = path.resolve(strict=True)
    require(resolved.is_relative_to(root.resolve(strict=True)) and resolved.is_file(),
            "Expected a regular file within the selected dataset")
    return resolved


def snapshot_path(root, database, *, directory=""):
    """Resolve a catalog database ID inside the caller-selected dataset."""
    require(isinstance(database, str) and database not in {"", ".", ".."}
            and PureWindowsPath(database).name == database and ":" not in database,
            "Expected a single database identifier")
    return dataset_file(root, root / directory / database / f"{database}.sqlite")


def file_digest(path):
    with open_regular(path) as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else _digest_stream(stream)


def _digest_stream(stream):
    sha = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        sha.update(chunk)
    return sha.hexdigest()


def read_jsonl(path):
    with path.open(encoding="utf-8") as source:
        return [json.loads(line) for line in source if line.strip()]


def read_columns(metadata, allowed):
    by_fold = {label.casefold(): label for label in allowed}
    require(len(by_fold) == len(allowed), "Ambiguous case-insensitive physical column names")
    result = {}
    for table, entry in sorted(metadata.items()):
        for column in entry["columns"]:
            label = by_fold.get(f"{table}.{column['name']}".casefold())
            definition = column.get("description")
            if label and isinstance(definition, str) and definition.strip():
                require(label not in result or result[label] == definition,
                        f"Conflicting descriptions for {label}")
                result[label] = definition
    return result


def new_release(path, database, descriptions, metadata_sha, *, benchmark="BIRD Mini-Dev", dialect="SQLite",
                source_uri="https://github.com/bird-bench/mini_dev",
                source_description="Database-level metadata normalized by NVIDIA from the official BIRD Complete Package.",
                scope_prefix="bird", owner="BIRD dataset maintainers"):
    scope = scope_prefix + "-" + database.lower().replace("_", "-")
    excerpt = f"{source_description} SHA-256 {metadata_sha}."

    def node(key, kind, label, definition):
        return {"id": key, "kind": kind, "label": label, "definition": definition, "owner": owner}

    nodes = [node("metadata-pinned", "field", "Pinned metadata", "Metadata bytes match the source manifest."),
             node("metadata-control", "control", "Metadata gate", "Accepts an approved metadata export."),
             node("metadata-contract", "contract", "Metadata scope", "The declared database column scope."),
             node("sql-agent", "application", "SQL agent", "Uses source column descriptions.")]
    edges = [{"source": "metadata-control", "predicate": "implements", "target": "metadata-contract"},
             {"source": "sql-agent", "predicate": "consumes", "target": "metadata-contract"}]
    for label, definition in sorted(descriptions.items()):
        key = text_digest(label)[:16]
        field, term = "field-" + key, "term-" + key
        nodes.extend((node(field, "field", label, f"Physical column in the pinned {dialect} schema."),
                      node(term, "concept", label, definition)))
        edges.append({"source": field, "predicate": "mapsTo", "target": term})
    payload = {"format": "ontograph.release/1", "domain": scope, "owner": owner,
               "purpose": f"Project public column descriptions for {benchmark} evaluation.",
               "scope": "Public source metadata. Scripted local review. No question-specific evidence.",
               "effective_at": NOW, "nodes": nodes, "edges": edges,
               "evidence": [{"id": "bird-metadata", "uri": source_uri,
                             "excerpt": excerpt, "sha256": text_digest(excerpt), "observed_at": NOW,
                             "status": "confirmed", "applicability": database}],
               "rules": [{"id": "check-pinning", "control": "metadata-control", "evidence": "bird-metadata",
                          "applies": {}, "requires": {"metadata-pinned": True}}],
               "probes": [{"id": verdict, "application": "sql-agent", "rule": "check-pinning",
                           "facts": {"metadata-pinned": verdict == "allow"}, "expected": verdict}
                          for verdict in ("allow", "hold")]}
    registry = Registry(path, clock=lambda: NOW)
    admin = registry.initialize(scope, "fixture-admin")
    tokens = {role: registry.add_principal(admin, "fixture-" + role, role)
              for role in ("author", "reviewer", "publisher")}
    release = registry.propose(tokens["author"], payload, 0, ["fixture-reviewer"], 1, "Freeze source metadata")
    registry.review(tokens["reviewer"], release, "approve", "Scripted source verification for the benchmark")
    registry.publish(tokens["publisher"], release, 0)
    return registry.export(admin, release), release


def prepare(db_root, output):
    output.mkdir(parents=True, exist_ok=False)
    entries = {}
    databases = sorted(path for path in db_root.glob("*/*.sqlite") if path.stem == path.parent.name)
    require(len(databases) == 11, "Expected the 11 official SQLite databases")
    for db in databases:
        name = db.stem
        metadata_path = dataset_file(db_root, db.with_name("metadata.json"))
        db = dataset_file(db_root, db)
        schema, _, columns = table_schema(db)
        descriptions = read_columns(json.loads(metadata_path.read_text(encoding="utf-8")), columns)
        require(descriptions, f"No usable public metadata for {name}")
        metadata_sha = file_digest(metadata_path)
        package, expected_release = new_release(output / f"{name}.sqlite", name, descriptions, metadata_sha)
        glossary = project_sql_context(package, expected_release, columns)
        require({t["columns"][0]: t["definition"] for t in glossary["terms"]} == descriptions,
                "Glossary and flat metadata arms differ in supplied definitions")
        (output / f"{name}.release.json").write_text(json.dumps(package, ensure_ascii=False) + "\n", encoding="utf-8")
        entries[name] = {"schema": schema, "db_sha256": file_digest(db), "metadata_sha256": metadata_sha,
                         "glossary": glossary}
        print(name, len(descriptions), "validated definitions", flush=True)
    (output / "catalog.json").write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Frozen catalog SHA-256", file_digest(output / "catalog.json"))


def separate_questions(source, output):
    rows = read_jsonl(source)
    require(len(rows) == 500 and len({row["question_id"] for row in rows}) == 500,
            "Expected the complete set of 500 uniquely identified BIRD questions")
    output.mkdir(parents=True, exist_ok=False)
    for name, keys in (("questions", ("question_id", "db_id", "question", "difficulty")),
                       ("gold", ("question_id", "db_id", "SQL"))):
        with (output / f"{name}.jsonl").open("x", encoding="utf-8") as stream:
            for row in rows:
                print(json.dumps({key: row[key] for key in keys}, ensure_ascii=False), file=stream)
    (output / "source_sha256.txt").write_text(file_digest(source) + "\n", encoding="utf-8")


def words(value):
    return set(re.findall(r"[a-z0-9]+", value.lower())) - STOP_WORDS


def choose_terms(glossary, question):
    question_words = words(question)

    def priority(term):
        return (-3 * len(question_words & words(term["term"]))
                - len(question_words & words(term["definition"])), term["term"])

    selected, size = [], 0
    for term in sorted(glossary["terms"], key=priority)[:LIMIT_TERMS]:
        size += len(json.dumps(term, ensure_ascii=False))
        if size > MAX_METADATA_CHARS:
            break
        selected.append(term)
    return selected


def question_prompt(data, question, arm):
    parts = ["SQLite schema:\n" + data["schema"]]
    if arm != "schema_only":
        terms = choose_terms(data["glossary"], question)
        if arm in ("metadata_plain", "nvidia_semantics"):
            context = {term["columns"][0]: term["definition"] for term in terms}
        else:
            context = dict(data["glossary"], terms=terms)
        parts.append("Column descriptions:\n" + json.dumps(context, ensure_ascii=False))
    parts.append("Question:\n" + question)
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "\n\n".join(parts)}]


def predict(args):
    catalog = json.loads(args.catalog.read_text(encoding="utf-8"))
    arms = ARMS
    native_snapshot = None
    if args.nvidia_glossary:
        native_snapshot = json.loads(args.nvidia_glossary.read_text(encoding="utf-8"))
        require(native_snapshot["catalog_sha256"] == file_digest(args.catalog), "NVIDIA snapshot refers to a different schema catalog")
        require(set(native_snapshot["glossaries"]) == catalog.keys(), "NVIDIA snapshot does not cover the same databases")
        arms = ("nvidia_semantics",)
    rows = read_jsonl(args.questions)
    require(all(set(row) == {"question_id", "db_id", "question", "difficulty"} for row in rows),
            "Prediction accepts only the redacted questions file")
    require(set(row["db_id"] for row in rows) <= catalog.keys(), "Missing catalog database")
    work = [(row, arm) for row in rows for arm in arms]
    Random(127).shuffle(work)
    manifest = {"catalog_sha256": file_digest(args.catalog), "questions_sha256": file_digest(args.questions),
                "runner_sha256": file_digest(Path(__file__)), "model": args.model, "max_tokens": args.max_tokens,
                "temperature": 0, "seed": 127, "arms": arms, "work_items": len(work), "workers": args.workers}
    if native_snapshot:
        manifest["nvidia_glossary_sha256"] = file_digest(args.nvidia_glossary)
    if args.response_format or args.request_seed is not None or args.no_thinking:
        manifest["request_options"] = {"base_url": args.base_url, "response_format": args.response_format,
                                       "request_seed": args.request_seed, "no_thinking": args.no_thinking}
    manifest_path = args.output / "manifest.json"
    predictions_path = args.output / "predictions.jsonl"

    def messages_for(item):
        row, arm = item
        data = catalog[row["db_id"]]
        if native_snapshot:
            data = dict(data, glossary=native_snapshot["glossaries"][row["db_id"]])
        return question_prompt(data, row["question"], arm)

    completed = 0
    if args.resume:
        previous = json.loads(manifest_path.read_text(encoding="utf-8"))
        current = json.loads(json.dumps(manifest))
        require({k: v for k, v in previous.items() if k != "runner_sha256"}
                == {k: v for k, v in current.items() if k != "runner_sha256"}, "Resume configuration differs")
        original = predictions_path.read_bytes()
        retained = [json.loads(line) for line in original.splitlines() if line.strip()]
        expected = {(row["question_id"], arm): (row, arm) for row, arm in work}
        saved_keys = set()
        accepted = []
        for saved in retained:
            key = saved["question_id"], saved["arm"]
            require(key in expected and key not in saved_keys, "Resume prediction key differs")
            saved_keys.add(key)
            item = expected[key]
            row, arm = item
            require(saved["db_id"] == row["db_id"]
                    and saved["prompt_sha256"] == digest(messages_for(item)), "Resume prediction provenance differs")
            if not saved.get("provider_error"):
                require(saved.get("served_model") == args.model, "Resume prediction model differs")
                accepted.append(saved)
        accepted_keys = {(saved["question_id"], saved["arm"]) for saved in accepted}
        pending = [item for key, item in expected.items() if key not in accepted_keys]
        completed = len(accepted)
        archive = None
        if completed != len(retained):
            sha256 = hashlib.sha256(original).hexdigest()
            archive = args.output / f"predictions-before-retry-{sha256[:16]}.jsonl"
            if archive.exists():
                require(file_digest(archive) == sha256, "Retry archive differs")
            else:
                with archive.open("xb") as stream:
                    stream.write(original)
            replacement = predictions_path.with_suffix(".recovery")
            with replacement.open("w", encoding="utf-8") as stream:
                for saved in accepted:
                    print(json.dumps(saved, ensure_ascii=False), file=stream)
            replacement.replace(predictions_path)
        with (args.output / "resumes.jsonl").open("a", encoding="utf-8") as history:
            print(json.dumps({"retained_predictions": completed, "provider_errors_to_retry": len(retained) - completed,
                              "archived_predictions": archive.name if archive else None,
                              "runner_sha256": manifest["runner_sha256"]}), file=history)
        print(f"Resuming after {completed}/{len(work)} verified predictions", flush=True)
    else:
        pending = work
        args.output.mkdir(parents=True, exist_ok=False)
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    def answer(item):
        row, arm = item
        messages = messages_for(item)
        result = {"question_id": row["question_id"], "db_id": row["db_id"], "arm": arm, "sql": None,
                  "prompt_sha256": digest(messages)}
        started = time.monotonic()
        try:
            choice, served_model, usage = complete(args, None, messages)
            result.update(served_model=served_model, usage=usage, finish_reason=choice.get("finish_reason"),
                          raw=choice["message"].get("content"))
            if result["finish_reason"] in ("stop", None):
                result["sql"], _ = candidate(result["raw"])
        except (ProviderError, KeyError, TypeError) as error:
            result["provider_error"] = str(error)
        result["seconds"] = round(time.monotonic() - started, 3)
        return result

    failures = Counter()
    with predictions_path.open("a" if args.resume else "x", encoding="utf-8") as log:
        with ThreadPoolExecutor(max_workers=args.workers) as workers:
            for index, result in enumerate(workers.map(answer, pending), completed + 1):
                print(json.dumps(result, ensure_ascii=False), file=log, flush=True)
                if "provider_error" in result:
                    failures[result["arm"]] += 1
                if index % 50 == 0:
                    print(f"{index}/{len(work)} completed, provider errors {dict(failures)}", flush=True)
    require(not failures, f"Prediction run has provider failures {dict(failures)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("db_root", type=Path)
    prep.add_argument("output", type=Path)
    split = sub.add_parser("split")
    split.add_argument("source", type=Path)
    split.add_argument("output", type=Path)
    gen = sub.add_parser("predict")
    gen.add_argument("catalog", type=Path)
    gen.add_argument("questions", type=Path)
    gen.add_argument("output", type=Path)
    gen.add_argument("--model", default=MODEL)
    gen.add_argument("--base-url", default="http://127.0.0.1:11434/v1")
    gen.add_argument("--max-tokens", type=int, default=1024)
    gen.add_argument("--timeout", type=int, default=110)
    gen.add_argument("--workers", type=int, default=3)
    gen.add_argument("--nvidia-glossary", type=Path, help="Run only the matched-generator NVIDIA semantics arm")
    gen.add_argument("--resume", action="store_true", help="Keep verified responses and retry failed provider calls")
    gen.add_argument("--sql-json-schema", action="store_const", const=SQL_RESPONSE_FORMAT, dest="response_format",
                     help="Request strict SQL JSON from a provider supporting response_format")
    gen.add_argument("--request-seed", type=int, help="Send an explicit sampling seed to the provider")
    gen.set_defaults(reasoning_effort=None, no_thinking=False)
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.db_root, args.output)
    elif args.command == "split":
        separate_questions(args.source, args.output)
    else:
        predict(args)


if __name__ == "__main__":
    main()
