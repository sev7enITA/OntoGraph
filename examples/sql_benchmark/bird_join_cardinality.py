# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Verify the effect of PostgreSQL join fan-out on a declared aggregate grain."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass

from sqlglot import exp, parse
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.normalize_identifiers import normalize_identifiers


@dataclass(frozen=True)
class UniqueKey:
    columns: frozenset[str]
    nulls_not_distinct: bool = False


@dataclass(frozen=True)
class TableFacts:
    unique_keys: tuple[UniqueKey, ...]
    not_null: frozenset[str]
    column_types: Mapping[str, str]


@dataclass(frozen=True)
class AggregateGrain:
    relation: tuple[str, ...]
    key: tuple[str, ...]
    projection: int = 0


@dataclass(frozen=True)
class Witness:
    duplicated_keys: int
    max_multiplicity: int
    aggregate_changes: bool | None


@dataclass(frozen=True)
class AggregateOutput:
    output_position: int
    grain_relation: tuple[str, ...]
    grain_key: tuple[str, ...]
    expression: str


@dataclass(frozen=True)
class AggregateRepair:
    outputs: tuple[AggregateOutput, ...]
    candidate_sql: str


@dataclass(frozen=True)
class JoinAudit:
    status: str
    reason: str
    witness: Witness | None = None
    grain: AggregateGrain | None = None
    aggregate_repair: AggregateRepair | None = None


_PREDICATES = (exp.Column, exp.Identifier, exp.Literal, exp.Boolean, exp.Null, exp.Paren, exp.And, exp.Or,
               exp.Not, exp.EQ, exp.NEQ, exp.NullSafeEQ, exp.NullSafeNEQ, exp.Is, exp.GT, exp.GTE,
               exp.LT, exp.LTE)
_EXACT_NUMERIC = frozenset({"smallint", "integer", "bigint", "numeric"})
_EXACT_KEY_TYPES = _EXACT_NUMERIC | {"boolean", "date", "uuid"}


def _plain_table(source):
    if not isinstance(source, exp.Table) or not source.parts:
        return False
    alias = source.args.get("alias")
    return (all(isinstance(part, exp.Identifier) for part in source.parts)
            and not any(value for key, value in source.args.items() if key not in {"this", "db", "catalog", "alias"})
            and (alias is None or not alias.args.get("columns")))


def _table_name(table):
    return tuple(part.name for part in table.parts)


def _column_of(node, alias):
    return (isinstance(node, exp.Column) and isinstance(node.this, exp.Identifier)
            and node.table == alias and not (node.db or node.catalog))


def _right_join_columns(join, anchor, right):
    """Track the left operand and NULL behavior of each right key comparison."""
    if join.args.get("using"):
        return {key.name: {(key.name, True)} for key in join.args["using"]}
    links = defaultdict(set)
    on = join.args.get("on")
    if on is None:
        return links
    for predicate in on.unnest().flatten() if isinstance(on.unnest(), exp.And) else (on,):
        predicate = predicate.unnest()
        if not isinstance(predicate, (exp.EQ, exp.NullSafeEQ)):
            continue
        left, other = predicate.this, predicate.expression
        if _column_of(left, right) and _column_of(other, anchor):
            left, other = other, left
        if _column_of(left, anchor) and _column_of(other, right):
            links[other.name].add((left.name, isinstance(predicate, exp.EQ)))
    return links


def _match_is_unique(links, left, right):
    if right is None:
        return False
    for key in right.unique_keys:
        covered = set()
        for column in key.columns.intersection(links):
            comparison_type = right.column_types.get(column)
            if comparison_type in _EXACT_KEY_TYPES and any(
                    left.column_types.get(peer) == comparison_type
                    and (rejects_null or key.nulls_not_distinct or column in right.not_null)
                    for peer, rejects_null in links[column]):
                covered.add(column)
        if key.columns and key.columns <= covered:
            return True
    return False


def _safe_predicate(predicate):
    return predicate is None or all(isinstance(part, _PREDICATES) for part in predicate.walk())


def _key_column(name, anchor):
    alias = anchor.args.get("alias")
    table = alias.this.copy() if alias is not None else anchor.this.copy()
    return exp.Column(this=exp.to_identifier(name, quoted=True), table=table)


def _verified_key(grain, facts):
    key = frozenset(grain.key)
    return (facts is not None and bool(key) and len(key) == len(grain.key) and key <= facts.not_null
            and any(item.columns == key for item in facts.unique_keys)
            and all(facts.column_types.get(column) in _EXACT_KEY_TYPES for column in key))


def _split_aggregate_grains(select, anchor, right, grains, tables):
    projections = select.expressions
    sources = {_table_name(anchor): anchor, _table_name(right): right}
    by_position = {item.projection: item for item in grains}
    if (len(sources) != 2 or set(item.relation for item in grains) != sources.keys()
            or len(grains) != len(projections) or by_position.keys() != set(range(len(projections)))):
        return None

    fields, branches, outputs = [], [], []
    input_name = "p1_join_rows"
    while input_name in {anchor.name, right.name}:
        input_name += "_"
    for position, projection in enumerate(projections):
        grain = by_position[position]
        source, facts = sources[grain.relation], tables.get(grain.relation)
        measure = projection.unalias()
        if (not _verified_key(grain, facts) or not isinstance(measure, (exp.Sum, exp.Count))
                or measure.args.get("expressions")):
            return None
        argument = measure.this
        is_sum = isinstance(measure, exp.Sum)
        count_star = not is_sum and isinstance(argument, exp.Star)
        if count_star:
            if source is not anchor:
                # The outer join's null-extended row does not represent a right entity.
                return None
        elif (not _column_of(argument, source.alias_or_name) or argument.name not in facts.column_types
              or is_sum and facts.column_types[argument.name] not in _EXACT_NUMERIC):
            return None

        columns = []
        for index, key in enumerate(grain.key):
            name = f"key_{position}_{index}"
            fields.append(exp.alias_(_key_column(key, source), name))
            columns.append(name)
        aggregate_argument = "*"
        if not count_star:
            aggregate_argument = f"value_{position}"
            fields.append(exp.alias_(argument.copy(), aggregate_argument))
            columns.append(aggregate_argument)
        function = "SUM" if is_sum else "COUNT"
        label = projection.args["alias"] if isinstance(projection, exp.Alias) else exp.to_identifier(function.lower())
        branches.append(
            f"(SELECT {function}({aggregate_argument}) FROM "
            f"(SELECT DISTINCT {', '.join(columns)} FROM {input_name}) AS per_key) "
            f"AS {label.sql(dialect='postgres')}"
        )
        outputs.append(AggregateOutput(position + 1, grain.relation, grain.key, measure.sql(dialect="postgres")))

    inputs = select.copy()
    inputs.set("expressions", fields)
    candidate = f"WITH {input_name} AS ({inputs.sql(dialect='postgres')}) SELECT {', '.join(branches)}"
    return AggregateRepair(tuple(outputs), candidate)


def _witness_sql(select, anchor, key, argument, sum_input):
    groups = [_key_column(name, anchor) for name in key]
    inputs = select.copy()
    inputs.set("expressions", [exp.alias_(exp.Count(this=exp.Star()), "copies")])
    if argument is not None:
        if sum_input:
            groups.append(argument.copy())
            inputs.append("expressions", exp.alias_(argument.copy(), "amount"))
        inputs = inputs.where(exp.Not(this=exp.Is(this=argument.copy(), expression=exp.Null())), copy=False)
    inputs.set("group", exp.Group(expressions=groups))
    # Exact numeric contributions avoid floating-point order effects. A positive
    # fan-out can leave a SUM unchanged through zeros or signed cancellation.
    changes = ("CASE WHEN BOOL_OR(CAST(amount AS TEXT) IN ('NaN', 'Infinity', '-Infinity')) THEN NULL "
               "ELSE COALESCE(SUM((copies - 1) * CAST(amount AS NUMERIC)), 0) <> 0 END"
               if sum_input else "COALESCE(MAX(copies), 0) > 1")
    return ("SELECT COUNT(*) FILTER (WHERE copies > 1) AS duplicated_keys, "
            "COALESCE(MAX(copies), 0) AS max_multiplicity, "
            f"{changes} AS aggregate_changes FROM ({inputs.sql(dialect='postgres')}) AS grain_inputs")


def audit_join_cardinality(sql, grain, tables, observe=None, *, aggregate_grains=()):
    """Use trusted schema facts and, optionally, a read-only local witness executor."""
    try:
        statements = parse(sql, dialect="postgres")
        if len(statements) != 1 or not isinstance(statements[0], exp.Select):
            return JoinAudit("abstain", "unsupported_query")
        select = normalize_identifiers(statements[0], dialect="postgres")
        joins = select.args.get("joins", ())
        if not joins:
            return JoinAudit("clear", "no_join_at_aggregate_scope")
        if grain is None:
            return JoinAudit("abstain", "no_authoritative_grain")
        if len(joins) != 1 or any(value for key, value in select.args.items()
                                  if key not in {"expressions", "from_", "joins", "where"}):
            return JoinAudit("abstain", "unsupported_query_shape")
        if not 0 <= grain.projection < len(select.expressions):
            return JoinAudit("abstain", "missing_aggregate_projection")
        measure = select.expressions[grain.projection].unalias()
        argument = measure.this
        if isinstance(measure, (exp.Min, exp.Max)) or (
                isinstance(measure, (exp.Count, exp.Sum)) and isinstance(argument, exp.Distinct)):
            return JoinAudit("clear", "duplicate_insensitive_aggregate")
        if not isinstance(measure, (exp.Count, exp.Sum)) or measure.args.get("expressions"):
            return JoinAudit("abstain", "unsupported_aggregate")
        join, = joins
        source = select.args.get("from_")
        anchor, right = source.this if source else None, join.this
        if not _plain_table(anchor) or not _plain_table(right) or join.side not in ("", "LEFT") or (
                join.kind not in ("", "INNER", "OUTER") or join.method or join.args.get("pivots")):
            return JoinAudit("abstain", "unsupported_join")
        anchor_alias, right_alias = anchor.alias_or_name, right.alias_or_name
        if _table_name(anchor) != grain.relation or anchor_alias == right_alias:
            return JoinAudit("abstain", "declared_grain_not_on_left")
        facts = tables.get(grain.relation)
        if not _verified_key(grain, facts):
            return JoinAudit("abstain", "unverified_grain_key")
        sum_input = isinstance(measure, exp.Sum)
        if isinstance(argument, exp.Star) and not sum_input:
            argument = None
        elif not _column_of(argument, anchor_alias) or (
                sum_input and facts.column_types.get(argument.name) not in _EXACT_NUMERIC):
            return JoinAudit("abstain", "unverified_aggregate_input")
        links = _right_join_columns(join, anchor_alias, right_alias)
        if _match_is_unique(links, facts, tables.get(_table_name(right))):
            return JoinAudit("clear", "right_join_key_is_unique")
        where = select.args.get("where")
        if not links or not _safe_predicate(join.args.get("on")) or not _safe_predicate(where.this if where else None):
            return JoinAudit("abstain", "unsupported_join_predicate")
        if observe is None:
            return JoinAudit("abstain", "local_witness_required")
        witness = observe(_witness_sql(select, anchor, grain.key, argument, sum_input))
    except (SqlglotError, RecursionError):
        return JoinAudit("abstain", "unparseable_sql")
    if not isinstance(witness, Witness) or witness.duplicated_keys < 0 or witness.max_multiplicity < 0 or (
            bool(witness.duplicated_keys) != (witness.max_multiplicity > 1)
            or witness.aggregate_changes and not witness.duplicated_keys):
        return JoinAudit("abstain", "invalid_local_witness")
    if witness.aggregate_changes is None:
        return JoinAudit("abstain", "nonfinite_numeric_input", witness)
    if witness.aggregate_changes:
        repair = None
        if grain in aggregate_grains:
            try:
                repair = _split_aggregate_grains(select, anchor, right, aggregate_grains, tables)
            except (SqlglotError, RecursionError):
                # Preserve the confirmed observation if compilation is unsupported.
                pass
        return JoinAudit("finding", "fanout_changes_aggregate", witness, grain, repair)
    reason = "fanout_without_aggregate_change" if witness.duplicated_keys else "no_duplicate_contribution"
    return JoinAudit("clear", reason, witness)
