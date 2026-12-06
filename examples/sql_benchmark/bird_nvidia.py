# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Record native Auto Ontology SQL using the official pinned in-process request path."""

import argparse
import hashlib
import json
import logging
import os
import socket
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from threading import local
from urllib.parse import urlsplit

from ontograph.model import digest, require

from .bird import file_digest, read_jsonl

TRANSIENT_ERROR_TYPES = {
    "APIConnectionError", "APITimeoutError", "ConnectTimeout", "ConnectionError", "ConnectError",
    "InternalServerError", "RateLimitError", "ReadTimeout", "Timeout", "TimeoutError",
}
REACT_LOOP_LOGGER = "auto_ontology.retrieval.text_to_sql.react.loop"
REACT_AGENT_LOGGER = "auto_ontology.retrieval.text_to_sql.base.react_sql_agent"


def is_transport_error(result):
    return bool(result.get("provider_error")) and result.get("error_type") in TRANSIENT_ERROR_TYPES


class EpisodeObserver(logging.Handler):
    """Associate upstream episode outcomes with the task's worker thread."""

    def __init__(self):
        super().__init__()
        self.worker = local()

    def begin(self):
        self.worker.end_reason = None
        self.worker.failure = None

    def emit(self, record):
        if record.msg == "ReAct episode ended without an answer: %s":
            self.worker.end_reason = str(record.args[0])
        elif record.msg == "ReAct turn failed: %s" and record.exc_info:
            error = record.exc_info[1]
            self.worker.failure = (type(error).__name__, str(error))

    def apply(self, result):
        if result.get("sql"):
            result["react_outcome"] = "sql"
            return
        result["react_outcome"] = self.worker.end_reason or "no_sql"
        failure = self.worker.failure
        if not result.get("provider_error") and failure and failure[0] in TRANSIENT_ERROR_TYPES:
            result["error_type"], result["provider_error"] = failure


def check_local_services():
    embedding = urlsplit(os.environ["EMBED_ENDPOINT"])
    addresses = {"catalog": (os.environ["POSTGRES_HOST"], int(os.environ["POSTGRES_PORT"])),
                 "embeddings": (embedding.hostname, embedding.port)}
    for service, address in addresses.items():
        try:
            with socket.create_connection(address, timeout=2):
                pass
        except OSError as error:
            raise ConnectionError(f"NVIDIA local {service} endpoint is unavailable") from error


def run(args):
    from auto_ontology.connectors import get_connectors
    from auto_ontology.retrieval.text_to_sql.main import stream_agent_response
    from auto_ontology.retrieval.text_to_sql.state import AgentRequest
    from auto_ontology_eval.catalog_migrations import installed_commit
    from auto_ontology_eval.gym.agent_request import build_request
    from auto_ontology_eval.gym.connectors import connector_for

    rows = read_jsonl(args.questions)
    require(all(set(row) == {"question_id", "db_id", "question", "difficulty"} for row in rows),
            "Prediction accepts only the redacted questions file")
    if args.smoke:
        rows = list({row["db_id"]: row for row in reversed(rows)}.values())
    if args.require_local_services:
        check_local_services()
    connectors = {c.database_name: c for c in get_connectors()}
    require(all(connector_for(connectors, row["db_id"]) is not None for row in rows), "Missing NVIDIA connector")
    manifest = {"questions_sha256": file_digest(args.questions), "runner_sha256": file_digest(Path(__file__)),
                "nvidia_commit": installed_commit()[1], "arm": "nvidia_native", "n": len(rows),
                "model": args.model, "workers": args.workers, "smoke": args.smoke,
                "max_transport_attempts": 2}
    manifest_path = args.output / "manifest.json"
    predictions_path = args.output / "predictions.jsonl"
    retained = 0
    pending = rows
    if args.resume:
        previous = json.loads(manifest_path.read_text(encoding="utf-8"))
        settings = set(manifest) - {"runner_sha256"}
        require(all(previous.get(key) == manifest[key] for key in settings), "NVIDIA resume settings differ")
        saved = predictions_path.read_bytes()
        expected = {row["question_id"]: row for row in rows}
        seen, accepted = set(), {}
        for line in saved.splitlines(keepends=True):
            record = json.loads(line)
            qid = record["question_id"]
            row = expected.get(qid)
            require(row is not None and qid not in seen and record["arm"] == "nvidia_native"
                    and record["db_id"] == row["db_id"] and record["question_sha256"] == digest(row["question"]),
                    "NVIDIA resume prediction provenance differs")
            seen.add(qid)
            if not is_transport_error(record):
                accepted[qid] = line if line.endswith(b"\n") else line + b"\n"
        retained = len(accepted)
        pending = [row for row in rows if row["question_id"] not in accepted]
        archive = None
        if retained != len(seen):
            sha256 = hashlib.sha256(saved).hexdigest()
            archive = args.output / f"predictions-before-retry-{sha256[:16]}.jsonl"
            if archive.exists():
                require(file_digest(archive) == sha256, "NVIDIA retry archive differs")
            else:
                with archive.open("xb") as stream:
                    stream.write(saved)
            replacement = predictions_path.with_suffix(".recovery")
            replacement.write_bytes(b"".join(accepted.values()))
            replacement.replace(predictions_path)
        else:
            require(not saved or saved.endswith(b"\n"), "Incomplete NVIDIA checkpoint line")
        with (args.output / "resumes.jsonl").open("a", encoding="utf-8") as history:
            print(json.dumps({"retained_predictions": retained, "provider_errors_to_retry": len(seen) - retained,
                              "archived_predictions": archive.name if archive else None,
                              "runner_sha256": manifest["runner_sha256"]}), file=history)
        print(f"Resuming NVIDIA after {retained}/{len(rows)} verified predictions", flush=True)
    else:
        args.output.mkdir(parents=True, exist_ok=False)
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    observer = EpisodeObserver()

    def answer(row):
        started = time.monotonic()
        observer.begin()
        connector = connector_for(connectors, row["db_id"])
        state = build_request(question=row["question"], evidence="", connector=connector)
        result = {"question_id": row["question_id"], "db_id": row["db_id"], "arm": "nvidia_native",
                  "question_sha256": digest(row["question"]), "sql": None, "nodes": []}
        output = {}
        try:
            if args.require_local_services:
                check_local_services()
            for event in stream_agent_response(AgentRequest(**state)):
                kind = event.get("type")
                if kind == "step" and event.get("phase") == "end":
                    result["nodes"].append(event.get("node") or "")
                elif kind == "sql" and event.get("sql"):
                    output["sql_code"] = event["sql"]
                elif kind == "result":
                    output = event.get("answer") or output
                elif kind == "error":
                    result["provider_error"] = str(event.get("message") or "agent runtime error")
                    result["error_type"] = event.get("error_type")
                    output = event.get("partial_answer") or output
            if args.require_local_services:
                check_local_services()
            result["sql"] = str(output.get("sql_code") or "").strip() or None
            result["answer"] = str(output.get("response") or "")
        except Exception as error:
            result["provider_error"] = f"{type(error).__name__}: {error}"
            result["error_type"] = type(error).__name__
            logging.exception("NVIDIA adapter failed for task %s", row["question_id"])
        observer.apply(result)
        result["seconds"] = round(time.monotonic() - started, 3)
        return result

    def answer_with_transport_retry(row):
        first = answer(row)
        if not is_transport_error(first):
            return first
        time.sleep(2)
        result = answer(row)
        result["prior_transport_error"] = first["provider_error"]
        result["seconds"] = round(first["seconds"] + result["seconds"] + 2, 3)
        return result

    loop_logger = logging.getLogger(REACT_LOOP_LOGGER)
    agent_logger = logging.getLogger(REACT_AGENT_LOGGER)
    level = agent_logger.level
    loop_logger.addHandler(observer)
    agent_logger.addHandler(observer)
    agent_logger.setLevel(logging.INFO)
    try:
        with ThreadPoolExecutor(max_workers=args.workers) as pool, predictions_path.open("a" if args.resume else "x", encoding="utf-8") as log:
            tasks = [pool.submit(answer_with_transport_retry, row) for row in pending]
            for index, task in enumerate(as_completed(tasks), retained + 1):
                result = task.result()
                print(json.dumps(result, ensure_ascii=False), file=log, flush=True)
                if args.require_local_services and is_transport_error(result):
                    try:
                        check_local_services()
                    except ConnectionError:
                        pool.shutdown(cancel_futures=True)
                        raise
                if args.smoke or index % 20 == 0:
                    print(f"{index}/{len(rows)} NVIDIA requests, latest SQL present={bool(result['sql'])}", flush=True)
    finally:
        loop_logger.removeHandler(observer)
        agent_logger.removeHandler(observer)
        agent_logger.setLevel(level)
    # Upstream SQLite handles belong to worker threads. This command owns the
    # connector cache until process exit, so the main thread does not close it.


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("questions", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--model", required=True)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--smoke", action="store_true", help="Single task per database, for transport qualification")
    parser.add_argument("--resume", action="store_true", help="Keep verified NVIDIA responses and retry failed provider calls")
    parser.add_argument("--require-local-services", action="store_true", help="Treat disconnected local catalog or embedding services as transport failures")
    args = parser.parse_args()
    run(args)


if __name__ == "__main__":
    main()
