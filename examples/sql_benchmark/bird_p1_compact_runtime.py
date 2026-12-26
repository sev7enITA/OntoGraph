# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Bind the frozen P1 pilot to an isolated official ADK and metered OpenRouter."""

import argparse
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace
from zipfile import ZipFile

from ontograph.model import digest

from .bird_p1_compact_driver import (
    Authorization, RateCard, ServedCompletion, ToolOutcome, need, run_frozen_pilot,
)
from .bird_p1_compact_preflight import FREEZE_SHA256, certify, checked_bytes, load_freeze, milli_coins


OPENROUTER = "https://openrouter.ai/api/v1"
TOKENIZER_SHA = "8f9f37ca37fdc4f5fd36d5cf4d3b0e8392edb4e894fd10cc0d70b4957c8633cf"
PUBLIC_TOOLS = {
    "get_schema": ("/schema", "schema"),
    "get_all_column_meanings": ("/all_column_meanings", "column_meanings"),
    "get_all_knowledge_definitions": ("/knowledge", "knowledge"),
}


def repository_head(path):
    head = subprocess.check_output(["git", "-C", str(path), "rev-parse", "HEAD"], text=True).strip()
    diff = subprocess.check_output(["git", "-C", str(path), "diff", "--name-only", "HEAD", "--", "."], text=True)
    need(not diff.strip(), "The pinned upstream evaluator source is modified")
    return head


def snapshot_manifest(path):
    need(path.is_dir() and not (path / "postmaster.pid").exists(), "The source database must be stopped")
    manifest = sha256()
    count = size = 0
    for entry in sorted(path.rglob("*")):
        need(not entry.is_symlink(), "Unexpected symlink in the database snapshot")
        if entry.is_file():
            content = entry.read_bytes()
            manifest.update(f"{sha256(content).hexdigest()}  {entry.relative_to(path).as_posix()}\n".encode())
            count += 1
            size += len(content)
    return manifest.hexdigest(), count, size


def validate_runtime(adk, runtime, original_snapshot, evaluation_copy, pg_controldata, query_path, catalog, pins):
    from shared.config import settings
    from db_environment import server as db
    from system_agent import callbacks
    from user_simulator import server as simulator
    import psycopg2

    for module in (db, callbacks, simulator):
        need(Path(module.__file__).resolve().is_relative_to(adk), "Loaded source is outside the pinned ADK checkout")
    need(repository_head(adk) == pins["adk_commit"], "Upstream ADK revision differs from the freeze")
    with ZipFile(runtime) as package:
        sums = package.read("ADK-SHA256SUMS")
        need(sha256(sums).hexdigest() == pins["adk_manifest_sha256"], "ADK file manifest differs from the freeze")
        for line in sums.decode().splitlines():
            checksum, name = line.split(maxsplit=1)
            path = (adk / name).resolve()
            need(path.is_relative_to(adk), "Invalid path in the ADK file manifest")
            checked_bytes(path, checksum)
        protocol = package.read("protocol.json")
        dependencies = package.read("requirements-validation.txt")
        need(sha256(protocol).hexdigest() == pins["ordered_task_protocol_sha256"] and
             sha256(dependencies).hexdigest() == pins["python_lock_sha256"], "Protocol or Python lock differs")
        for line in dependencies.decode().splitlines():
            name, expected = line.split("==")
            need(version(name) == expected, f"Runtime dependency version differs: {name}")
    checked_bytes(query_path, pins["authorized_evaluator_input_sha256"])
    checked_bytes(catalog, pins["catalog_sha256"])
    need({name: milli_coins(cost) for name, cost in callbacks.TOOL_COSTS.items()} == pins["tool_tariffs_milli"],
         "ADK tool tariffs differ from the freeze")
    need(settings.dataset == "full" and settings.patience == 3 and settings.prompt_version == "v2",
         "ADK must use Full Stress patience 3 and simulator prompt v2")
    host = Path(settings.pg_host)
    need(host.is_absolute() and (host / f".s.PGSQL.{settings.pg_port}").is_socket(),
         "The evaluator must use the private PostgreSQL socket")
    source_hash = snapshot_manifest(original_snapshot)
    expected = pins["database_snapshot"]
    need(source_hash == (expected["sha256"], expected["files"], expected["bytes"]), "Database snapshot differs")
    controls = subprocess.check_output([str(pg_controldata), str(original_snapshot)], text=True,
                                       env={**os.environ, "LC_ALL": "C"})
    system_id = next(line.rsplit(":", 1)[1].strip() for line in controls.splitlines()
                     if line.startswith("Database system identifier:"))
    with psycopg2.connect(host=str(host), port=settings.pg_port, user=settings.pg_user,
                          password=settings.pg_password, dbname="postgres") as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_setting('data_directory'), current_setting('server_version'), "
                           "(pg_control_system()).system_identifier::text, current_setting('listen_addresses')")
            data, release, actual_id, listeners = cursor.fetchone()
    connection.close()
    need(evaluation_copy != original_snapshot and Path(data).resolve() == evaluation_copy and
         release.split()[0] == pins["postgresql"] and actual_id == system_id and listeners == "",
         "The active database is outside the isolated frozen PostgreSQL copy")
    return db, callbacks, simulator


class Evaluator:
    def __init__(self, client, callbacks, simulator, task_id, task, initial_wallet):
        self.client = client
        self.callbacks = callbacks
        self.state = {"task_id": task_id, "budget_remaining": initial_wallet, "initial_budget": initial_wallet,
                      "dialogue_history": []}
        self.simulator_module = simulator
        self.simulator_state = simulator.TaskSimState(task)

    async def call(self, endpoint, arguments=None):
        response = await self.client.post(endpoint, json={"task_id": self.state["task_id"], **(arguments or {})})
        need(response.status_code == 200, f"Local ADK {endpoint} returned HTTP {response.status_code}")
        return response.json()

    async def apply_tool(self, name, arguments, *, answer):
        context = SimpleNamespace(state=self.state)
        tool = SimpleNamespace(name=name)
        declined = await self.callbacks.before_tool_callback(tool, arguments, context)
        need(declined is None, "The official ADK refused a tool action")
        passed = False
        if name in PUBLIC_TOOLS:
            endpoint, field = PUBLIC_TOOLS[name]
            observation = (await self.call(endpoint, arguments))[field]
        elif name == "execute_sql":
            result = await self.call("/execute", arguments)
            observation = result["result"] if result["success"] else "SQL Error: " + (result["error"] or "Execution failed")
        elif name == "submit_sql":
            result = await self.call("/submit", arguments)
            need(not result["passed"] or result["phase_completed"] == 1, "The evaluator returned a non-P1 verdict")
            passed = result["passed"]
            parts = [result["message"].replace("[exec_err_flg] ", "")]
            if result["reward"] > 0:
                parts.append(f"Reward: {result['reward']}")
            if result["has_follow_up"]:
                parts.append(f"Follow-up question: {result['follow_up_query']}")
            parts.append(f"Budget remaining: {self.state['budget_remaining']} bird-coins")
            observation = "\n".join(parts)
        else:
            need(name == "ask_user" and isinstance(answer, str) and bool(answer.strip()),
                 "ASK must receive its answer from the metered ADK simulator")
            self.state["dialogue_history"].extend(({"role": "agent", "content": arguments["question"]},
                                                   {"role": "user", "content": answer}))
            observation = answer
        await self.callbacks.after_tool_callback(tool, arguments, context, observation)
        return ToolOutcome(observation, milli_coins(self.state["budget_remaining"]), passed)


class Runtime:
    def __init__(self, db, callbacks, simulator, query, pins, tokenizer):
        import httpx
        from orchestrator.ainteract import calculate_initial_budget

        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=db.app), base_url="http://local-adk")
        self.tasks = {task["instance_id"]: task for task in map(json.loads, query.read_bytes().splitlines())}
        self.callbacks, self.simulator, self.tokenizer = callbacks, simulator, tokenizer
        self.calculate_initial_budget = calculate_initial_budget
        self.evaluator_provenance = {key: pins[key] for key in
            ("adk_commit", "adk_manifest_sha256", "database_snapshot", "catalog_sha256",
             "authorized_evaluator_input_sha256", "ordered_task_protocol_sha256", "python_lock_sha256",
             "tool_tariffs_milli")}

    @asynccontextmanager
    async def open_evaluator(self, episode_id, database, arm):
        task = {**self.tasks[episode_id], "_interact_mode": "a-interact"}
        need(task["selected_database"] == database, "The evaluator task must use the frozen database")
        # A short disposable PostgreSQL identifier leaves room for the ADK's P1 snapshot suffix.
        task_id = "p1_" + digest([FREEZE_SHA256, episode_id, arm])[:14]
        worker = Evaluator(self.client, self.callbacks, self.simulator, task_id, task,
                           self.calculate_initial_budget(task))
        try:
            await worker.call("/init_task", {"task_data": task})
            worker.simulator_state.db_schema = (await worker.call("/schema"))["schema"]
            yield worker
        finally:
            await worker.call("/cleanup_task")

    def billable_input_upper_bound(self, role, payload):
        if role == "actor":
            values = [msg["content"] for msg in payload["messages"]]
            values.append(json.dumps(payload["response_format"], separators=(",", ":"), ensure_ascii=False))
            return sum(len(self.tokenizer.encode(text).ids) for text in values) + 768
        return sum(len(msg["content"].encode()) for msg in payload["messages"]) + 256


async def openrouter_data(client, path):
    response = await client.get(OPENROUTER + path)
    need(response.status_code == 200, f"OpenRouter metadata HTTP {response.status_code}")
    return response.json(parse_float=Decimal)["data"]


def money(value, factor):
    number = Decimal(str(value)) * factor
    need(number.is_finite() and number >= 0 and number == int(number), "Provider price is not a valid monetary number")
    return int(number)


async def rate_cards(client, freeze):
    rates = {}
    # The outgoing request reapplies provider price ceilings. Cover the full
    # operational window plus the local certification that precedes dispatch.
    horizon = freeze["limits"]["operational_deadline_minutes"] + 5
    expiry = datetime.now(timezone.utc) + timedelta(minutes=horizon)
    for role in ("actor", "simulator"):
        expected = freeze["route"][role]
        data = await openrouter_data(client, "/models/" + expected["model"] + "/endpoints")
        slug = expected["openrouter_route"]
        endpoints = [row for row in data["endpoints"] if row["tag"] == slug or row["tag"].startswith(slug + "/")]
        need(len(endpoints) == 1 and endpoints[0]["tag"] == slug and
             endpoints[0]["provider_name"] == expected["expected_serving_provider"], "Provider route is absent or ambiguous")
        offer = endpoints[0]
        pricing = offer["pricing"]
        pricing_id = digest([expected["model"], slug, {key: str(value) for key, value in pricing.items()}])
        rates[role] = RateCard(expected["model"], slug, pricing_id, expiry,
                               money(pricing["prompt"], 10**15), money(pricing["completion"], 10**15),
                               money(pricing.get("request", 0), 10**9))
    return rates


async def send_openrouter(client, rates, role, payload):
    quote = rates[role]
    routing = {**payload["provider"], "require_parameters": True,
               "max_price": {"prompt": quote.input_nano_usd_per_million / 10**9,
                             "completion": quote.output_nano_usd_per_million / 10**9,
                             "request": quote.other_nano_usd_per_request / 10**9}}
    need(routing["only"] == [quote.route] and routing["allow_fallbacks"] is False,
         "OpenRouter request left the sole attested endpoint")
    # Per-request price ceilings and the sole endpoint are part of the actual outbound request.
    response = await client.post(OPENROUTER + "/chat/completions",
                                 json={**payload, "provider": routing, "service_tier": "default"})
    need(response.status_code == 200, f"OpenRouter inference HTTP {response.status_code}")
    return ServedCompletion(response.json(), quote.route)


async def main(args):
    import httpx
    from tokenizers import Tokenizer

    freeze = load_freeze()
    pins = freeze["benchmark_pins"]
    db, callbacks, simulator = validate_runtime(args.adk.resolve(), args.runtime_package, args.snapshot.resolve(),
                                                args.evaluation_copy.resolve(), args.pg_controldata, args.query,
                                                args.catalog, pins)
    tokenizer = Tokenizer.from_str(checked_bytes(args.tokenizer, TOKENIZER_SHA).decode())
    certification, cases = await certify(args.archive, args.query, args.catalog)
    need(certification["disposition"] == "CERTIFIED_OFFLINE", "Offline cohort certification is incomplete")
    runtime = Runtime(db, callbacks, simulator, args.query, pins, tokenizer)
    schema = next(iter(cases.values())).events[3]["payload"]["response_format"]
    try:
        # Validate all archived prefork tools against the running official evaluator before any provider call.
        for episode, case in cases.items():
            async with runtime.open_evaluator(episode, case.spec["database"], "preflight") as emulator:
                for archived in case.events[:3]:
                    observation = await emulator.apply_tool(archived["action"], archived["arguments"], answer=None)
                    need(observation.observation == archived["observation"] and
                         observation.wallet_milli == milli_coins(archived["budget_after_raw"]),
                         f"Running ADK prefork evidence differs for {episode}")
        print(f"Official ADK prefork checks: {len(cases)}/{len(cases)}", flush=True)
        if args.journal is None:
            return
        need(bool(args.approval_id), "Live execution requires a specific authorization identifier")
        key = os.environ.get("OPENROUTER_API_KEY")
        need(bool(key), "OpenRouter credential missing")
        async with httpx.AsyncClient(headers={"Authorization": "Bearer " + key}, timeout=180, trust_env=False,
                                     follow_redirects=False, transport=httpx.AsyncHTTPTransport(retries=0)) as client:
            rates = await rate_cards(client, freeze)
            account = await openrouter_data(client, "/credits")
            key_status = await openrouter_data(client, "/key")
            cap = freeze["limits"]["study_cap_nano_usd"]
            balance = Decimal(str(account["total_credits"])) - Decimal(str(account["total_usage"]))
            key_limit = key_status.get("limit_remaining")
            need(balance * 10**9 >= cap and (key_limit is None or Decimal(str(key_limit))*10**9 >= cap),
                 "Existing authorized OpenRouter funds do not cover the frozen cap")
            runtime.send = lambda role, payload: send_openrouter(client, rates, role, payload)
            duration = timedelta(minutes=freeze["limits"]["operational_deadline_minutes"])
            grant = Authorization(FREEZE_SHA256, cap, args.approval_id, args.journal,
                                  datetime.now(timezone.utc) + duration, digest(certification))
            report = await run_frozen_pilot(args.archive, args.query, args.catalog, grant=grant, rates=rates,
                                            services=runtime, response_format=schema)
            print(json.dumps(report, indent=2))
    finally:
        await runtime.client.aclose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("adk", "runtime-package", "snapshot", "evaluation-copy", "pg-controldata", "archive",
                 "query", "catalog", "tokenizer"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--journal", type=Path)
    parser.add_argument("--approval-id")
    asyncio.run(main(parser.parse_args()))
