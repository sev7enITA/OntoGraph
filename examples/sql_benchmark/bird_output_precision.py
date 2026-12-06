# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Research policy for one budgeted PostgreSQL output-type check after a rejected result."""

from .bird_gpu_candidate import run_candidate
from .bird_interact import readonly_query


def output_type_probe(sql):
    from sqlglot import exp, parse_one

    if not readonly_query(sql):
        return None
    statement = parse_one(sql, read="postgres")
    if not isinstance(statement, exp.Select) or not 1 <= len(statement.selects) <= 20:
        return None
    if any(column.is_star for column in statement.selects):
        return None

    names = [f"og_{index}" for index in range(len(statement.selects))]
    expressions = ",".join(f"pg_typeof(q.{name})::text" for name in names)
    # A false join exposes PostgreSQL's column types even for an empty result.
    probe = (
        f"SELECT concat_ws('|',{expressions}) AS output_types "
        f"FROM (VALUES (1)) AS one(n) LEFT JOIN ({statement.sql('postgres')}) "
        f"AS q({','.join(names)}) ON FALSE"
    )
    return statement, probe


def decimal_output_sql(statement, types):
    from sqlglot import exp

    if len(statement.selects) != len(types):
        return None
    projections = []
    for column, type_name in zip(statement.selects, types):
        if type_name not in ("real", "double precision"):
            projections.append(column.copy())
            continue
        expression = column.this if isinstance(column, exp.Alias) else column
        cast = exp.Cast(this=expression.copy(), to=exp.DataType.build("numeric", dialect="postgres"))
        if isinstance(column, exp.Alias):
            projected = column.copy()
            projected.set("this", cast)
        elif isinstance(column, exp.Column):
            projected = exp.Alias(this=cast, alias=column.this.copy())
        else:
            projected = cast
        projections.append(projected)

    revised = statement.copy()
    revised.set("expressions", projections)
    sql = revised.sql("postgres")
    return sql if sql != statement.sql("postgres") and readonly_query(sql) else None


async def run_precision_candidate(state, record, tool, complete, *, use_glossary=True):
    from system_agent.callbacks import TOOL_COSTS

    pending_sql = None
    first_submission = True

    async def dispatch(name, args):
        nonlocal pending_sql, first_submission
        first_phase_one = first_submission and name == "submit_sql" and state["current_phase"] == 1
        result = await tool(name, args)
        if not first_phase_one:
            return result
        first_submission = False
        reserve = TOOL_COSTS["execute_sql"] + TOOL_COSTS["submit_sql"]
        if state.get("task_done") or state["budget_remaining"] < reserve:
            return result
        if result.partition("\n")[0] != "SQL failed Phase 1. Your SQL is not correct.":
            return result
        prepared = output_type_probe(args["sql"])
        if prepared is None:
            return result
        statement, probe = prepared
        observed = await tool("execute_sql", {"sql": probe})
        lines = observed.splitlines()
        if len(lines) == 3 and lines[0].strip() == "output_types":
            pending_sql = decimal_output_sql(statement, lines[2].strip().split("|"))
        return result

    async def complete_or_repair(system, prompt):
        nonlocal pending_sql
        if pending_sql is None:
            return await complete(system, prompt)
        sql, pending_sql = pending_sql, None
        # The base policy reserves a model turn before requesting a proposal.
        state["model_turns"] -= 1
        state["decimal_retries"] = state.get("decimal_retries", 0) + 1
        return sql

    await run_candidate(state, record, dispatch, complete_or_repair, use_glossary=use_glossary)
