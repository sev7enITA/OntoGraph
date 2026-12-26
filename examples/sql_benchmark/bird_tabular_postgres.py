# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Attest a governed tabular result and repair a witnessed inner-join fan-out."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from sqlglot import exp, parse
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.normalize_identifiers import normalize_identifiers

from ontograph.semantic_contract import CONTRADICTED, UNKNOWN, VERIFIED

from .bird_join_cardinality import (
    AggregateGrain,
    TableFacts,
    _column_of,
    _plain_table,
    _safe_predicate,
    _table_name,
    _verified_key,
)
from .sql_attestation import candidate_id


@dataclass(frozen=True)
class OutputColumn:
    name: str
    type_oid: int  # PostgreSQL type OID. Bind this against the governed database schema.


@dataclass(frozen=True)
class OutputOrder:
    position: int  # Zero-based projection.
    descending: bool = False
    nulls_first: bool = False


@dataclass(frozen=True)
class TabularScope:
    release: str
    snapshot: str
    task: str
    columns: tuple[OutputColumn, ...]
    keys: tuple[int, ...]  # Positions that identify one result row.
    contribution: AggregateGrain | None = None  # Authoritative source grain for one SUM or COUNT.
    order: tuple[OutputOrder, ...] = ()


@dataclass(frozen=True)
class NativeResult:
    columns: tuple[OutputColumn, ...]
    rows: tuple[tuple, ...] = ()


@dataclass(frozen=True)
class TabularCheck:
    name: str
    status: str
    reason: str


@dataclass(frozen=True)
class TabularReview:
    checks: tuple[TabularCheck, ...]
    submitted_sql: str
    audit: dict


class _ReadFailure(Exception):
    pass


_SELECT_ARGS = {"expressions", "from_", "joins", "where", "group", "order"}
_MEASURES = (exp.Sum, exp.Count, exp.Min, exp.Max, exp.Avg)
_SQL_LIMIT = 24_000


def _governed_select(sql, tables):
    """Allow only the query shapes and physical fields that can safely enter native probes."""
    if len(sql) > _SQL_LIMIT:
        return None
    statements = parse(sql, dialect="postgres")
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        return None
    select = normalize_identifiers(statements[0], dialect="postgres")
    if any(value for key, value in select.args.items() if key not in _SELECT_ARGS):
        return None
    source = select.args.get("from_")
    joins = select.args.get("joins", ())
    if source is None or len(joins) > 1:
        return None
    relations = [source.this, *(join.this for join in joins)]
    if not all(_plain_table(table) and _table_name(table) in tables for table in relations):
        return None
    facts = {table.alias_or_name: tables[_table_name(table)] for table in relations}
    if len(facts) != len(relations):
        return None
    for join in joins:
        if (join.side not in ("", "LEFT") or join.kind not in ("", "INNER", "OUTER")
                or join.method or join.args.get("pivots") or not join.args.get("on")):
            return None
    filters = [join.args["on"] for join in joins]
    if where := select.args.get("where"):
        filters.append(where.this)
    if not all(_safe_predicate(predicate) for predicate in filters):
        return None

    projections = select.expressions
    for projection in projections:
        value = projection.unalias()
        if isinstance(value, exp.Column):
            continue
        if not isinstance(value, _MEASURES) or value.args.get("expressions"):
            return None
        if not isinstance(value.this, exp.Column) and not (
                isinstance(value, exp.Count) and isinstance(value.this, exp.Star)):
            return None

    if group := select.args.get("group"):
        if (not all(isinstance(value, exp.Column) for value in group.expressions)
                or any(value for key, value in group.args.items() if key != "expressions")):
            return None
    order = select.args.get("order")
    for column in select.find_all(exp.Column):
        if column.find_ancestor(exp.Order) is not None:
            continue
        if column.table not in facts or not _column_of(column, column.table):
            return None
        if column.name not in facts[column.table].column_types:
            return None
    if order and _order_positions(select) is None:
        return None
    return select


def _order_positions(select):
    order = select.args.get("order")
    if order is None:
        return ()
    result = []
    for item in order.expressions:
        value = item.this
        if isinstance(value, exp.Literal) and value.is_int and len(value.this) <= 6:
            positions = [int(value.this) - 1]
        elif isinstance(value, exp.Column):
            positions = [index for index, projection in enumerate(select.expressions)
                         if (value.table and projection.unalias() == value)
                         or (not value.table and projection.alias_or_name == value.name)]
        else:
            return None
        if len(positions) != 1 or not 0 <= positions[0] < len(select.expressions):
            return None
        result.append(OutputOrder(positions[0], bool(item.args.get("desc")), bool(item.args.get("nulls_first"))))
    return tuple(result)


def _semijoin_candidate(select, scope, tables):
    """Keep the original match condition, while contributing each left entity once."""
    grain = scope.contribution
    joins = select.args.get("joins", ())
    group = select.args.get("group")
    if grain is None or len(joins) != 1 or not group:
        return None
    (join,) = joins
    anchor = select.args["from_"].this
    if join.side or join.kind not in ("", "INNER") or _table_name(anchor) != grain.relation:
        return None
    if not _verified_key(grain, tables[grain.relation]):
        return None
    groups = {column.sql("postgres") for column in group.expressions}
    keyed_projections = {select.expressions[index].unalias().sql("postgres") for index in scope.keys}
    if groups != keyed_projections or not all(_column_of(column, anchor.alias_or_name) for column in group.expressions):
        return None
    for index, projection in enumerate(select.expressions):
        measure = projection.unalias()
        if index != grain.projection:
            if measure.sql("postgres") not in groups:
                return None
            continue
        if not isinstance(measure, (exp.Sum, exp.Count)):
            return None
        if not (isinstance(measure, exp.Count) and isinstance(measure.this, exp.Star)):
            if not _column_of(measure.this, anchor.alias_or_name):
                return None
            if isinstance(measure, exp.Sum) and tables[grain.relation].column_types[measure.this.name] not in {
                "smallint", "integer", "bigint", "numeric"
            }:
                return None
    predicate = join.args["on"].copy()
    if where := select.args.get("where"):
        predicate = exp.and_(predicate, where.this.copy())
    existence = exp.select("1").from_(join.this.copy()).where(predicate)
    rewritten = select.copy()
    rewritten.set("joins", None)
    rewritten.set("where", exp.Where(this=exp.Exists(this=existence)))
    return rewritten.sql("postgres")


def _difference(original, revised, occupied_names):
    left, right = "og_before", "og_after"
    while left in occupied_names or right in occupied_names:
        left, right = left + "_", right + "_"
    return (
        f"WITH {left} AS ({original}), {right} AS ({revised}) "
        f"SELECT EXISTS (SELECT * FROM {left} EXCEPT ALL SELECT * FROM {right}) "
        f"OR EXISTS (SELECT * FROM {right} EXCEPT ALL SELECT * FROM {left})"
    )


class PostgresTabularAttestor:
    """Use a trusted caller's read-only, time-bounded PostgreSQL snapshot.

    Tables must be approved base relations with trusted keys and field types.
    The same snapshot must supply every read in one review, using a fixed search
    path. The probe reader returns field names and native OIDs even for LIMIT 0.
    """

    def __init__(self, scope: TabularScope, tables: Mapping[tuple[str, ...], TableFacts],
                 read: Callable[[str], NativeResult]):
        positions = [*scope.keys, *(term.position for term in scope.order)]
        if scope.contribution:
            positions.append(scope.contribution.projection)
        if (not scope.release or not scope.snapshot or not scope.task or not scope.columns
                or not scope.keys or len(set(scope.keys)) != len(scope.keys)
                or any(not 0 <= position < len(scope.columns) for position in positions)
                or scope.contribution is not None and scope.contribution.projection in scope.keys):
            raise ValueError("Incomplete tabular contract or invalid output positions")
        self.scope = scope
        self.tables = tables
        self.read = read

    def review(self, sql):
        checks = []
        reads = 0

        def probe(query):
            nonlocal reads
            reads += 1
            try:
                response = self.read(query)
                if not isinstance(response, NativeResult):
                    raise TypeError("Invalid native response")
            except Exception as error:
                raise _ReadFailure(type(error).__name__) from error
            return response

        def finish(statement, decision, **details):
            return TabularReview(tuple(checks), statement, {
                "release": self.scope.release, "snapshot": self.scope.snapshot, "task": self.scope.task,
                "draft_sha256": candidate_id(sql), "submitted_sha256": candidate_id(statement), "reads": reads,
                "decision": decision, **details,
            })

        try:
            select = _governed_select(sql, self.tables)
            if select is None:
                checks.append(TabularCheck("scope", UNKNOWN, "unsupported_sql"))
                return finish(sql, "keep")
            normalized = select.sql("postgres")
            raw = probe(f"SELECT * FROM ({normalized}) AS result LIMIT 0")
            if raw.columns != self.scope.columns:
                checks.append(TabularCheck("projection", CONTRADICTED, "column_names_or_postgres_types"))
                return finish(sql, "keep")
            checks.append(TabularCheck("projection", VERIFIED, "column_names_and_postgres_types"))
            if self.scope.order:
                actual = _order_positions(select)
                ordered = actual[:len(self.scope.order)] == self.scope.order
                checks.append(TabularCheck("ordering", VERIFIED if ordered else CONTRADICTED,
                                           "ordering_matches" if ordered else "ordering_mismatch"))
                if not ordered:
                    return finish(sql, "keep")

            names = ", ".join(f"og_{index}" for index in range(len(self.scope.columns)))
            keys = ", ".join(f"og_{index}" for index in self.scope.keys)
            duplicates = probe(f"SELECT 1 FROM ({normalized}) AS result({names}) "
                               f"GROUP BY {keys} HAVING COUNT(*) > 1 LIMIT 1").rows
            if duplicates:
                checks.append(TabularCheck("row_grain", CONTRADICTED, "duplicate_output_key"))
                return finish(sql, "keep")
            checks.append(TabularCheck("row_grain", VERIFIED, "unique_output_keys_on_snapshot"))
            if self.scope.contribution is None:
                return finish(sql, "keep")

            alternative = _semijoin_candidate(select, self.scope, self.tables)
            if alternative is None:
                checks.append(TabularCheck("aggregate_grain", UNKNOWN, "unsupported_contribution_shape"))
                return finish(sql, "keep")
            comparison = probe(_difference(
                normalized, alternative, {table.name for table in select.find_all(exp.Table)})).rows
            if len(comparison) != 1 or len(comparison[0]) != 1 or type(comparison[0][0]) is not bool:
                raise _ReadFailure("InvalidComparisonResult")
            if not comparison[0][0]:
                checks.append(TabularCheck("aggregate_grain", VERIFIED, "semijoin_yields_same_result"))
                return finish(sql, "keep")
            checks.append(TabularCheck("aggregate_grain", CONTRADICTED, "join_changes_grouped_result"))
            return finish(alternative, "semijoin_repair")
        except (SqlglotError, RecursionError):
            checks.append(TabularCheck("scope", UNKNOWN, "unparseable_sql"))
        except _ReadFailure as error:
            checks.append(TabularCheck("native_read", UNKNOWN, str(error)))
        return finish(sql, "keep")
