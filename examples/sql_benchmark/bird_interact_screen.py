# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Run a paired OnToGraPh engineering screen on new synthetic PostgreSQL cases."""

import argparse
import asyncio
import json
import random
from pathlib import Path

from .bird import file_digest, read_jsonl

FIXTURE = Path(__file__).with_name("data") / "bird_interact_screen.json"
ARMS = ("release", "release_recovery", "flat", "flat_recovery")
ORDER_SEED = 127


def write_json(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False)
        stream.write("\n")


def prepare(output):
    databases = json.loads(FIXTURE.read_text(encoding="utf-8"))
    output.mkdir(parents=True, exist_ok=False)
    tasks, scenarios = [], {}
    for db, fixture in databases.items():
        target = output / db
        target.mkdir()
        schema = fixture["schema"].replace(");", "\n);")
        (target / f"{db}_schema.txt").write_text(schema + "\n", encoding="utf-8")
        (target / f"{db}_kb.jsonl").touch()
        (target / "seed.sql").write_text(fixture["schema"] + "\n" + fixture["seed"] + "\n", encoding="utf-8")
        write_json(target / f"{db}_column_meaning_base.json",
                   {f"{db}|{key}": text for key, text in fixture["meanings"].items()})
        for index, case in enumerate(fixture["cases"], 1):
            task_id = f"{db}_{index}"
            clarification = case.get("clarification")
            task = {"instance_id": task_id, "selected_database": db, "category": "Query",
                    "amb_user_query": case["question"], "sol_sql": case["sql"]}
            if clarification:
                task["user_query_ambiguity"] = {"critical_ambiguity": [{"type": "business definition"}]}
            if case.get("follow_up"):
                follow_up = case["follow_up"]
                task["follow_up"] = {"query": follow_up["question"], "sol_sql": follow_up["sql"]}
            tasks.append(task)
            scenarios[task_id] = clarification or "The original request and the glossary give the required definition."
    with (output / "scorer-tasks.jsonl").open("x", encoding="utf-8") as stream:
        for task in tasks:
            print(json.dumps(task), file=stream)
    write_json(output / "simulator.json", scenarios)


def verify_reference_rows():
    import psycopg2
    from shared.config import settings

    databases = json.loads(FIXTURE.read_text(encoding="utf-8"))
    checked = 0
    for db, fixture in databases.items():
        connection = psycopg2.connect(
            host=settings.pg_host, port=settings.pg_port, user=settings.pg_user,
            password=settings.pg_password, dbname=f"{db}_template",
        )
        try:
            connection.set_session(readonly=True)
            with connection.cursor() as cursor:
                for case in fixture["cases"]:
                    for phase in (case, case.get("follow_up")):
                        if phase:
                            cursor.execute(phase["sql"])
                            if sorted(cursor.fetchall()) != sorted(map(tuple, phase["expected"])):
                                raise AssertionError(f"Independently authored result disagrees with SQL in {db}")
                            checked += 1
        finally:
            connection.close()
    print(f"Verified {checked} PostgreSQL reference results against authored expectations.")


def simulate(scenarios_path):
    import uvicorn
    from fastapi import FastAPI, HTTPException
    from shared.config import settings
    from shared.models import AskUserRequest, InitTaskRequest, PhaseTransitionRequest

    scenarios = json.loads(scenarios_path.read_text(encoding="utf-8"))
    active = {}
    app = FastAPI(title="Synthetic PostgreSQL screen simulator")

    @app.get("/health")
    async def health():
        return {"status": "healthy"}

    @app.post("/init_task")
    async def init_task(request: InitTaskRequest):
        if request.task_id not in scenarios:
            raise HTTPException(404, "Unknown synthetic task")
        active[request.task_id] = 1
        return {"status": "ok"}

    @app.post("/ask")
    async def ask(request: AskUserRequest):
        if request.task_id not in active:
            raise HTTPException(404, "Synthetic task not initialized")
        return {"answer": scenarios[request.task_id] if active[request.task_id] == 1
                else "Use the same business definitions as in the original request."}

    @app.post("/phase_transition")
    async def phase_transition(request: PhaseTransitionRequest):
        if request.task_id not in active:
            raise HTTPException(404, "Synthetic task not initialized")
        active[request.task_id] = 2
        return {"status": "ok", "phase": 2}

    uvicorn.run(app, host="127.0.0.1", port=settings.user_sim_port)


async def run(tasks_path, output, first_agent_port, lock_path):
    from orchestrator import ainteract

    tasks = read_jsonl(tasks_path)
    if len(tasks) != 8 or len({task["instance_id"] for task in tasks}) != 8:
        raise ValueError("Expected the eight frozen, unique synthetic screen cases")
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    if lock["fixture_sha256"] != file_digest(FIXTURE) or lock["tasks_sha256"] != file_digest(tasks_path):
        raise ValueError("Fixture or evaluator input changed after the screen was locked")
    rng = random.Random(ORDER_SEED)
    rng.shuffle(tasks)
    with output.open("x", encoding="utf-8") as stream:
        for task in tasks:
            order = list(enumerate(ARMS, first_agent_port))
            rng.shuffle(order)
            for port, arm in order:
                ainteract.SYSTEM_AGENT_URL = f"http://127.0.0.1:{port}"
                try:
                    result = await ainteract.run_single_task(task)
                except Exception as error:
                    result = {"instance_id": task["instance_id"], "database": task["selected_database"],
                              "error": f"{type(error).__name__}: {error}"}
                result["arm"] = arm
                print(json.dumps(result, default=str), file=stream, flush=True)
                print(f"{task['instance_id']} {arm} phase1={result.get('phase1_passed')} "
                      f"phase2={result.get('phase2_passed')} error={bool(result.get('error'))}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("prepare").add_argument("output", type=Path)
    modes.add_parser("verify-reference")
    modes.add_parser("simulate").add_argument("scenarios", type=Path)
    run_args = modes.add_parser("run")
    run_args.add_argument("tasks", type=Path)
    run_args.add_argument("output", type=Path)
    run_args.add_argument("lock", type=Path)
    run_args.add_argument("--first-agent-port", type=int, required=True)
    args = parser.parse_args()
    if args.mode == "prepare":
        prepare(args.output)
    elif args.mode == "verify-reference":
        verify_reference_rows()
    elif args.mode == "simulate":
        simulate(args.scenarios)
    else:
        asyncio.run(run(args.tasks, args.output, args.first_agent_port, args.lock))


if __name__ == "__main__":
    main()
