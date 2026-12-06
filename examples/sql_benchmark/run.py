# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Run the same SQLite questions with schema, current terms or historical terms."""

import argparse
import io
import json
import os
import sqlite3
import sys
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from ontograph import sql_context
from ontograph.__main__ import load
from ontograph.model import Rejected, digest, require
from ontograph.sql_context import project_sql_context

from .cases import CASES
from .evaluate import execute, table_schema, warehouse_digest
from .pilot import NOW, SNAPSHOTS, create_warehouse, release_pair

ARMS = ("schema", "current", "historical")
SYSTEM = (
    "You write SQLite queries for an analytics warehouse. Use only the provided schema. If a glossary is "
    "provided, apply its definitions to the business terms in the question. Monetary values in the schema "
    "are already in cents. Return a single read-only SQL statement as JSON with just a string field named sql. "
    "Return columns in the requested order. Do not include markdown, prose or sample results."
)
TEMPERATURE = 0
ORDER_SEED = 331


class ProviderError(RuntimeError):
    pass


def prompt(schema, question, glossary):
    parts = ["SQLite schema:\n" + schema]
    if glossary is not None:
        parts.append("Business glossary:\n" + json.dumps(glossary, ensure_ascii=False))
    parts.append("Question:\n" + question)
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "\n\n".join(parts)}]


def sql_from_message(content):
    if not isinstance(content, str):
        raise ValueError("Model returned no textual result")
    lines = content.strip().splitlines()
    if len(lines) >= 3 and lines[0] in ("```", "```json") and lines[-1] == "```":
        content = "\n".join(lines[1:-1])
    result = load(io.StringIO(content))
    if not isinstance(result, dict) or set(result) != {"sql"}:
        raise ValueError("Expected a JSON object with only a sql field")
    if not isinstance(result["sql"], str) or not result["sql"].strip():
        raise ValueError("The sql field must be a nonempty string")
    return result["sql"].strip()


def complete(args, token, messages):
    body = {"model": args.model, "messages": messages, "temperature": TEMPERATURE,
            "max_tokens": args.max_tokens}
    response_format = getattr(args, "response_format", None)
    if response_format is not None:
        body["response_format"] = response_format
    request_seed = getattr(args, "request_seed", None)
    if request_seed is not None:
        body["seed"] = request_seed
    if args.reasoning_effort:
        body["reasoning_effort"] = args.reasoning_effort
    if args.no_thinking:
        body["reasoning_effort"] = "none"
        body["chat_template_kwargs"] = {"enable_thinking": False}
    request = Request(args.base_url.rstrip("/") + "/chat/completions", json.dumps(body).encode(),
                      {"Content-Type": "application/json"})
    if token:
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    for attempt in range(2):
        try:
            with urlopen(request, timeout=args.timeout) as response:
                result = json.load(response)
            choice = result["choices"][0]
            return choice, result["model"], result.get("usage")
        except HTTPError as error:
            code = error.code
            error.close()
            if attempt == 0 and code in (429, 500, 502, 503, 504):
                time.sleep(2)
                continue
            raise ProviderError(f"Provider returned HTTP {code}") from None
        except (URLError, TimeoutError) as error:
            if attempt == 0:
                time.sleep(2)
                continue
            raise ProviderError(f"Connection failed ({type(error).__name__})") from None
        except (ValueError, KeyError, IndexError, TypeError):
            raise ProviderError("Provider returned an invalid completion response") from None
    raise AssertionError("Unreachable")


def prepare(folder):
    paths = []
    for seed in SNAPSHOTS:
        path = folder / f"warehouse-{seed}.sqlite"
        create_warehouse(path, seed)
        paths.append(path)
    schema, tables, columns = table_schema(paths[0])
    bundles = release_pair(folder / "registry.sqlite")
    glossaries = {arm: project_sql_context(bundle, bundle["release"], columns)
                  for arm, bundle in bundles.items()}
    require(glossaries["current"]["terms"], "Current glossary has no SQL mappings")
    gold = {}
    for case in CASES:
        gold[case.id] = [execute(path, tables, case.gold) for path in paths]
        if case.historical_gold is not None:
            historical = [execute(path, tables, case.historical_gold) for path in paths]
            require(historical != gold[case.id], f"Snapshots fail to discriminate {case.id}")
    return paths, schema, tables, glossaries, gold


def evaluate_case(args, token, paths, tables, expected, messages):
    started = time.monotonic()
    result = {"correct": False}
    try:
        choice, served_model, usage = complete(args, token, messages)
        result.update(served_model=served_model, usage=usage, finish_reason=choice.get("finish_reason"))
        result["response"] = choice["message"].get("content")
        if result["finish_reason"] not in ("stop", None):
            result["outcome"] = "incomplete_response"
            return result
        try:
            result["sql"] = sql_from_message(result["response"])
        except (Rejected, ValueError):
            result["outcome"] = "invalid_response"
            return result
        try:
            observed = [execute(path, tables, result["sql"]) for path in paths]
        except (sqlite3.Error, ValueError) as error:
            result.update(outcome="sql_error", error=str(error))
            return result
        result["snapshots_correct"] = sum(actual == target for actual, target in zip(observed, expected))
        result["correct"] = observed == expected
        result["outcome"] = "correct" if result["correct"] else "wrong_rows"
    except ProviderError as error:
        result.update(outcome="provider_error", error=str(error))
    finally:
        result["elapsed_seconds"] = round(time.monotonic() - started, 3)
    return result


def summarize(results):
    groups = {"all": list(results)}
    for case in CASES:
        if case.id in results:
            groups.setdefault(case.group, []).append(case.id)
    summary = {}
    for group, ids in groups.items():
        scores = {arm: sum(results[case_id][arm]["correct"] for case_id in ids) for arm in ARMS}
        paired = {}
        for baseline in ("schema", "historical"):
            improved, regressed = [], []
            for case_id in ids:
                current = results[case_id]["current"]["correct"]
                other = results[case_id][baseline]["correct"]
                if current and not other:
                    improved.append(case_id)
                if other and not current:
                    regressed.append(case_id)
            paired[f"current_vs_{baseline}"] = {"improved": improved, "regressed": regressed}
        summary[group] = {"tasks": len(ids), "correct": scores, "paired": paired}
    return summary


def run(args, token, output, workspace):
    paths, schema, tables, glossaries, gold = prepare(workspace)
    selected = CASES if args.limit is None else CASES[:args.limit]
    manifest = {
        "format": "ontograph.sql-pilot/1", "dataset": "synthetic order analytics",
        "started_at": datetime.now(timezone.utc).isoformat(), "synthetic_as_of": NOW,
        "model": args.model, "reasoning_effort": "none" if args.no_thinking else args.reasoning_effort,
        "adapter_sha256": digest(Path(sql_context.__file__).read_text(encoding="utf-8")),
        "max_tokens": args.max_tokens, "temperature": TEMPERATURE, "timeout_seconds": args.timeout,
        "schema_sha256": digest(schema), "cases_sha256": digest([asdict(case) for case in CASES]),
        "warehouse_sha256": [warehouse_digest(path) for path in paths],
        "sqlite_version": sqlite3.sqlite_version,
        "protocol_sha256": digest({name: Path(__file__).with_name(name).read_text(encoding="utf-8")
                                   for name in ("run.py", "pilot.py", "evaluate.py", "cases.py")}),
        "selected_tasks": [case.id for case in selected], "snapshots": list(SNAPSHOTS),
        "releases": {arm: glossary["release"] for arm, glossary in glossaries.items()},
        "glossary_sha256": {arm: digest(glossary) for arm, glossary in glossaries.items()},
        "arm_order_seed": ORDER_SEED,
    }
    output.mkdir(parents=True, exist_ok=False)
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    if args.prepare_only:
        print(json.dumps(manifest, indent=2))
        return 0
    rng = Random(ORDER_SEED)
    results = {}
    served_models = set()
    with (output / "predictions.jsonl").open("x", encoding="utf-8") as log:
        for case in selected:
            arms = list(ARMS)
            # Reproduce treatment order from the recorded benchmark seed.
            rng.shuffle(arms)
            per_case = results[case.id] = {}
            for arm in arms:
                request_messages = prompt(schema, case.question, glossaries.get(arm))
                row = evaluate_case(args, token, paths, tables, gold[case.id], request_messages)
                row.update(task=case.id, group=case.group, arm=arm, prompt_sha256=digest(request_messages))
                print(json.dumps(row, ensure_ascii=False), file=log, flush=True)
                per_case[arm] = row
                if row["outcome"] == "provider_error":
                    raise ProviderError(row["error"] + "; partial predictions were retained")
                served_models.add(row["served_model"])
                require(len(served_models) == 1, "The endpoint changed the served model during the run")
            print(case.id, *(f"{arm}={per_case[arm]['outcome']}" for arm in ARMS), flush=True)
    report = {"manifest": manifest, "served_model": next(iter(served_models)), "summary": summarize(results)}
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"]["all"], indent=2))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:1234/v1")
    parser.add_argument("--model", required=True, help="Model ID exposed by the endpoint")
    parser.add_argument("--api-key-env", help="Environment variable containing a bearer token, if required")
    reasoning = parser.add_mutually_exclusive_group()
    reasoning.add_argument("--reasoning-effort", choices=("low", "medium", "high", "xhigh"))
    reasoning.add_argument("--no-thinking", action="store_true",
                           help="Disable thinking on an endpoint that supports the Qwen chat template")
    parser.add_argument("--max-tokens", type=int, default=512)
    parser.add_argument("--timeout", type=int, default=100)
    parser.add_argument("--limit", type=int, help="Evaluate only the first N questions for a smoke run")
    parser.add_argument("--prepare-only", action="store_true", help="Freeze and validate the experiment without inference")
    parser.add_argument("--output", required=True, type=Path, help="New directory for the manifest and results")
    args = parser.parse_args()
    try:
        endpoint = urlsplit(args.base_url)
        require(endpoint.hostname and endpoint.username is None and endpoint.password is None
                and not endpoint.query and not endpoint.fragment, "Supply an endpoint without embedded credentials")
        require(endpoint.scheme == "https" or (endpoint.scheme == "http" and
                endpoint.hostname in ("localhost", "127.0.0.1", "::1")), "Use HTTPS or a loopback HTTP endpoint")
        require(args.max_tokens > 0 and args.timeout > 0, "Token limit and timeout must be positive")
        require(args.limit is None or 1 <= args.limit <= len(CASES), "Limit is outside the dataset")
        token = os.getenv(args.api_key_env) if args.api_key_env else None
        require(args.prepare_only or not args.api_key_env or token, "The configured API key variable is empty")
        with TemporaryDirectory(prefix="ontograph-sql-") as temp:
            return run(args, token, args.output, Path(temp))
    except (OSError, ValueError, Rejected, ProviderError, sqlite3.Error) as error:
        print(f"SQL benchmark: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
