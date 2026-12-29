# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Build and serve the OnToGraPh adapter for the BIRD-Interact ADK Query track."""

import argparse
import json
import re
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from ontograph.model import digest, require
from ontograph.sql_context import project_sql_context

from .bird import choose_terms, dataset_file, file_digest, new_release, read_jsonl

DATASET_REVISION = "5d78b0722433c3821e1ebda5d8c39d24070049d7"
DATASET_URL = f"https://huggingface.co/datasets/birdsql/bird-interact-full/tree/{DATASET_REVISION}"
DDL = re.compile(r"^\s*CREATE TABLE\b.*?^\s*\);[ \t]*$", re.MULTILINE | re.DOTALL | re.IGNORECASE)
RECOVERY_MESSAGE = (
    "Adapter completion recovery for the existing Phase 1 request. "
    "If the information you already have supports a read-only PostgreSQL query, "
    "call submit_sql with that query now. Do not ask for more information or explore "
    "the database on this turn. If you cannot justify a query, say so briefly."
)
SEMANTIC_REPAIR_HINT = (
    "For the next submission, compare the rejected query with the original request "
    "and any clarifications. Recheck the business definition and date bounds, the "
    "output columns and row grain, join fan-out, and how NULLs affect filters and "
    "aggregates. Change only what the available schema and definitions support."
)
CLARIFICATION_GLOSSARY_LIMIT = 10
CLARIFICATION_LINE_LIMIT = 140


@dataclass
class CompletionRecovery:
    turns_before: int
    submission_attempted: bool = False
    phase1_finished: bool = False
    blocked_tools: int = 0


def recovery_eligible(state, submit_cost, max_turns):
    """Require the original paid submission and an available model turn."""
    return (
        state.get("current_phase") == 1
        and not state.get("task_done")
        and not state.get("phase1_completed")
        and state.get("budget_remaining", 0) >= submit_cost
        and state.get("model_turns", max_turns) < max_turns
        and not any(event.get("tool") == "submit_sql" for event in state.get("tool_trajectory", ()))
    )


def wrap_completion_recovery(run_turn, active_recovery, submit_cost, max_turns):
    async def run(task_id, mode, message, **kwargs):
        baseline = await run_turn(task_id, mode, message, **kwargs)
        if mode != "a-interact" or not baseline.get("response"):
            return baseline
        state = baseline["state"]
        if not recovery_eligible(state, submit_cost, max_turns):
            return baseline

        recovery = CompletionRecovery(state["model_turns"])
        token = active_recovery.set(recovery)
        try:
            result = await run_turn(task_id, mode, RECOVERY_MESSAGE, **kwargs)
        finally:
            active_recovery.reset(token)

        result["state"]["adk_events"].append({
            "type": "ontograph_completion_recovery",
            "turns_before": recovery.turns_before,
            "submission_attempted": recovery.submission_attempted,
            "blocked_tools": recovery.blocked_tools,
        })
        return result

    return run


def physical_columns(schema):
    from sqlglot import exp, parse_one

    # Several official schema files quote the DDL keywords while formatting mixed-case identifiers.
    schema = re.sub(r'(?mi)^([ \t]*)"(CREATE|PRIMARY|FOREIGN)"(?=\s+(?:TABLE|KEY)\b)', r"\1\2", schema)
    columns = {}
    for sql in DDL.findall(schema):
        create = parse_one(sql, dialect="postgres")
        table = create.this
        require(isinstance(table, exp.Schema) and isinstance(table.this, exp.Table), "Expected a physical CREATE TABLE statement")
        for column in table.expressions:
            if isinstance(column, exp.ColumnDef):
                full_name = f"{table.this.name}.{column.name}"
                key = full_name.lower()
                require(key not in columns, f"Ambiguous PostgreSQL column name {full_name}")
                columns[key] = full_name
    require(columns, "No physical columns in PostgreSQL schema")
    return columns


def prepare(dataset, output, *, synthetic_screen=False):
    entries = {}
    source = "urn:ontograph:synthetic-postgresql-screen" if synthetic_screen else DATASET_URL
    benchmark = "OnToGraPh synthetic PostgreSQL screen" if synthetic_screen else "BIRD-Interact Full Query"
    source_description = ("Authored column meanings for the synthetic PostgreSQL screen." if synthetic_screen
                          else "The official BIRD-Interact database-level column meanings.")
    output.mkdir(parents=True, exist_ok=False)
    for entry in sorted(dataset.glob("*/*_column_meaning_base.json")):
        db = entry.parent.name
        schema_path = dataset_file(dataset, entry.with_name(f"{db}_schema.txt"))
        metadata_path = dataset_file(dataset, entry)
        allowed = physical_columns(schema_path.read_text(encoding="utf-8"))
        raw = json.loads(metadata_path.read_text(encoding="utf-8"))
        meanings = {key.lower(): value for key, value in raw.items()}
        require(len(raw) == len(meanings), f"Ambiguous metadata keys for {db}")
        mapped = {}
        excluded = []
        for key, definition in meanings.items():
            prefix, table, column = key.split("|")
            require(prefix == db.lower(), f"Metadata database mismatch for {db}")
            label = allowed.get(f"{table}.{column}")
            if label and isinstance(definition, str) and definition.strip():
                mapped[label] = definition
            else:
                excluded.append(key)
        require(mapped, f"No usable public column descriptions for {db}")
        source_hash = file_digest(metadata_path)
        address = f"urn:sha256:{source_hash}" if synthetic_screen else f"{source}/{db}/{entry.name}"
        package, release = new_release(output / f"{db}.sqlite", db, mapped, source_hash,
                                       benchmark=benchmark, dialect="PostgreSQL",
                                       source_uri=address, source_description=source_description)
        release_name = f"{db}.release.json"
        (output / release_name).write_text(json.dumps(package, ensure_ascii=False) + "\n", encoding="utf-8")
        entries[db] = {"release": release, "file": release_name, "column_meanings_sha256": digest(meanings),
                       "schema_sha256": file_digest(schema_path), "metadata_sha256": source_hash,
                       "physical_columns": sorted(allowed.values()), "mapped": len(mapped), "excluded": sorted(excluded)}
        print(f"{db}: {len(mapped)} mapped, {len(excluded)} excluded", flush=True)
    require(entries, "No public BIRD-Interact schema metadata found")
    (output / "catalog.json").write_text(json.dumps({"source": source, "databases": entries}, indent=2) + "\n", encoding="utf-8")


def load_catalog(path):
    records = json.loads(path.read_text(encoding="utf-8"))["databases"]
    for record in records.values():
        release_path = dataset_file(path.parent, path.with_name(record["file"]))
        bundle = json.loads(release_path.read_text(encoding="utf-8"))
        record["glossary"] = project_sql_context(bundle, record["release"], set(record["physical_columns"]))
    return records


def select_query_tasks(public_path, merged_path, output):
    public = read_jsonl(public_path)
    merged = read_jsonl(merged_path)
    expected = {row["instance_id"]: row for row in public if row["category"].lower() == "query"}
    tasks = {row["instance_id"]: row for row in merged if row["instance_id"] in expected}
    require(len(public) == len(merged) == 600 and len(expected) == 410 and tasks.keys() == expected.keys(),
            "Expected the official 410 BIRD-Interact Full Query tasks")
    require(len({row["instance_id"] for row in merged}) == len(merged), "Duplicate evaluator IDs")
    require(all(row["category"].lower() == "query" and row.get("sol_sql")
                and row["selected_database"] == expected[key]["selected_database"]
                and row["amb_user_query"] == expected[key]["amb_user_query"] for key, row in tasks.items()),
            "Combined evaluator data has missing references or differs from public inputs")
    with output.open("x", encoding="utf-8") as stream:
        for key in expected:
            print(json.dumps(tasks[key], ensure_ascii=False), file=stream)


def projected_observation(record, observation, question, context_format="release"):
    text = observation["result"] if isinstance(observation, dict) else observation
    source = json.loads(text)
    require(digest(source) == record["column_meanings_sha256"], "Benchmark metadata differs from the frozen release")
    glossary = record["glossary"]
    terms = choose_terms(glossary, question)
    if context_format == "flat":
        return json.dumps({term["term"]: term["definition"] for term in terms}, ensure_ascii=False)
    return json.dumps(dict(glossary, terms=terms), ensure_ascii=False)


def readonly_query(sql, dialect="postgres"):
    from sqlglot import exp, parse
    from sqlglot.errors import SqlglotError

    try:
        statements = parse(sql, dialect=dialect)
    except SqlglotError:
        return False
    return (len(statements) == 1 and isinstance(statements[0], exp.Query)
            and statements[0].find(exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Into, exp.Lock) is None)


def semantic_repair_feedback(response, state, *, submit_cost, max_turns):
    """Add one checklist per phase when stock feedback reports a result mismatch."""
    phase = state.get("current_phase")
    if phase not in (1, 2) or not isinstance(response, str):
        return response
    status = f"SQL failed Phase {phase}. Your SQL is not correct."
    key = f"ontograph_semantic_hint_phase_{phase}"
    if (response.split("\n", 1)[0] != status or state.get("_last_submit_raw") != status
            or state.get(key) or state.get("task_done")
            or state.get("budget_remaining", 0) < submit_cost
            or state.get("model_turns", max_turns) >= max_turns):
        return response
    state[key] = True
    return response + "\n\n" + SEMANTIC_REPAIR_HINT


def clarification_glossary_feedback(response, state, catalog, mode):
    """Append a bounded selection to a recorded Phase 1 clarification."""
    if (mode == "off" or state.get("current_phase") != 1
            or not isinstance(response, str) or not response.strip()
            or response.startswith("Error:") or response == "No response from user."):
        return response
    history = state.get("dialogue_history", ())
    if not history or history[-1] != {"role": "user", "content": response}:
        return response
    record = catalog.get(state.get("db_name"))
    if record is None:
        return response
    glossary = record["glossary"]
    question = state.get("user_query", "")
    clarifications = [
        entry["content"] for entry in history
        if entry.get("role") == "user" and isinstance(entry.get("content"), str)
        and entry["content"] != "No response from user."
    ]
    original = choose_terms(glossary, question)
    clarified = choose_terms(glossary, "\n".join([question, *clarifications]))
    count = min(CLARIFICATION_GLOSSARY_LIMIT, len(original), len(clarified))
    if not count:
        return response
    selected = clarified if mode == "clarified" else original
    lines = []
    for term in selected[:count]:
        definition = " ".join(term["definition"].split())
        prefix = f'{term["term"]}: '
        allowance = max(0, CLARIFICATION_LINE_LIMIT - len(prefix))
        if len(definition) > allowance:
            definition = definition[:max(0, allowance - 1)].rstrip() + ("…" if allowance else "")
        lines.append(prefix + definition)
    source = glossary["release"]
    return "\n".join([response, "", f"OnToGraPh glossary ({source})", *lines])


def install_adapter(catalog, *, context_format="release", completion_recovery=False,
                    semantic_repair=False, clarification_glossary="off"):
    from system_agent import agent, callbacks

    build_original = agent.build_agent
    after_original = callbacks.after_tool_callback
    before_original = callbacks.before_tool_callback
    active_recovery = ContextVar("ontograph_completion_recovery", default=None)

    async def before_model(callback_context, llm_request):
        recovery = active_recovery.get()
        if recovery is not None and callback_context.state["model_turns"] > recovery.turns_before:
            if not callback_context.state.get("phase1_completed"):
                return callbacks.LlmResponse(content=callbacks.genai_types.Content(
                    role="model",
                    parts=[callbacks.genai_types.Part.from_text(text="Completion recovery ended.")],
                ))
            recovery.phase1_finished = True
        return await callbacks.before_model_callback(callback_context, llm_request)

    async def before_tool(tool, args, tool_context):
        if tool.name in {"execute_sql", "submit_sql"}:
            return {"error": "SEG authorization required. Use the guarded native server."}
        recovery = active_recovery.get()
        if recovery is not None and not recovery.phase1_finished:
            if tool.name != "submit_sql" or recovery.submission_attempted:
                recovery.blocked_tools += 1
                return {"error": "Only one submit_sql call is available during completion recovery."}
            recovery.submission_attempted = True
        result = await before_original(tool, args, tool_context)
        if result is None and tool.name in {"execute_sql", "submit_sql"} and not readonly_query(args["sql"]):
            return {"error": "The Query track accepts a single read-only PostgreSQL query."}
        return result

    async def after_tool(tool, args, tool_context, tool_response):
        if tool.name == "get_all_column_meanings":
            state = tool_context.state
            record = catalog.get(state["db_name"])
            if record is not None:
                try:
                    tool_response = projected_observation(
                        record, tool_response, state.get("user_query", ""), context_format,
                    )
                except (KeyError, TypeError, ValueError):
                    tool_response = {"error": "The live column metadata could not be verified against OnToGraPh."}
        if clarification_glossary != "off" and tool.name == "ask_user":
            tool_response = clarification_glossary_feedback(
                tool_response, tool_context.state, catalog, clarification_glossary,
            )
        if semantic_repair and tool.name == "submit_sql":
            tool_response = semantic_repair_feedback(
                tool_response, tool_context.state,
                submit_cost=callbacks.TOOL_COSTS["submit_sql"], max_turns=callbacks.MAX_MODEL_TURNS,
            )
        return await after_original(tool, args, tool_context, tool_response)

    def build(mode="a-interact"):
        require(mode == "a-interact", "This adapter is for the a-Interact Query track")
        model = build_original(mode)
        model.instruction += ("\nUse get_all_column_meanings to retrieve OnToGraPh's pinned glossary. "
                              "Its columns are verified physical identifiers. Use get_schema to verify syntax "
                              "and ask the user to clarify ambiguous business terms before submitting SQL.")
        model.before_tool_callback = before_tool
        model.after_tool_callback = after_tool
        if completion_recovery:
            model.before_model_callback = before_model
        return model

    agent.build_agent = build
    if completion_recovery:
        from system_agent.server import runtime

        runtime.run_turn = wrap_completion_recovery(
            runtime.run_turn, active_recovery, callbacks.TOOL_COSTS["submit_sql"], callbacks.MAX_MODEL_TURNS,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    prep = modes.add_parser("prepare")
    prep.add_argument("dataset", type=Path)
    prep.add_argument("output", type=Path)
    prep.add_argument("--synthetic-screen", action="store_true")
    subset = modes.add_parser("select-query")
    subset.add_argument("public", type=Path)
    subset.add_argument("merged", type=Path)
    subset.add_argument("output", type=Path)
    serve = modes.add_parser("serve")
    serve.add_argument("catalog", type=Path)
    serve.add_argument("--context-format", choices=("release", "flat"), default="release")
    serve.add_argument("--completion-recovery", action="store_true")
    serve.add_argument("--semantic-repair", action="store_true")
    serve.add_argument("--clarification-glossary", choices=("off", "original", "clarified"), default="off")
    args = parser.parse_args()
    if args.mode == "prepare":
        prepare(args.dataset, args.output, synthetic_screen=args.synthetic_screen)
    elif args.mode == "select-query":
        select_query_tasks(args.public, args.merged, args.output)
    else:
        import uvicorn
        from shared.config import settings

        install_adapter(load_catalog(args.catalog), context_format=args.context_format,
                        completion_recovery=args.completion_recovery, semantic_repair=args.semantic_repair,
                        clarification_glossary=args.clarification_glossary)
        uvicorn.run("system_agent.server:app", host="127.0.0.1", port=settings.system_agent_port)


if __name__ == "__main__":
    main()
