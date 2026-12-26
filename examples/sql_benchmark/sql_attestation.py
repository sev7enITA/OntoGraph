# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Attest a restricted class of SQL queries against a governed native snapshot."""

from dataclasses import dataclass
from hashlib import sha256
from typing import Callable

from sqlglot import exp, parse, parse_one
from sqlglot.errors import SqlglotError

from ontograph.semantic_contract import Contract, Selection, Witness, choose_candidate


@dataclass(frozen=True)
class Population:
    """An authoritative SQL predicate in the approved relation's namespace."""

    name: str
    predicate: str
    filtered_output: int | None = None  # Zero-based FILTER projection, when applicable.


@dataclass(frozen=True)
class OutputGrain:
    name: str
    position: int  # Zero-based projection.
    keys: tuple[str, ...]


@dataclass(frozen=True)
class Scope:
    release: str
    snapshot: str
    name: str
    relation: str
    columns: tuple[str, ...]
    population: tuple[Population, ...] = ()
    grain: tuple[OutputGrain, ...] = ()
    row_keys: tuple[str, ...] = ()
    top: int | None = None
    requires_complete: bool = True


@dataclass(frozen=True)
class Attestation:
    witness: Witness | None
    reads: int
    limitations: tuple[str, ...]
    errors: tuple[str, ...] = ()  # Exception type names from the read callback, never their text.


@dataclass(frozen=True)
class Review:
    selection: Selection
    attestations: dict[str, Attestation]


# Only these expressions can be copied into an independently generated probe.
# Projections, ORDER BY expressions and SQL from external observations are never run.
_PROBE_EXPRESSIONS = (
    exp.Column, exp.Identifier, exp.Literal, exp.Null, exp.Boolean, exp.Paren,
    exp.And, exp.Or, exp.Not, exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE,
    exp.Is, exp.In, exp.Between, exp.Like, exp.Neg,
    exp.JSONExtract, exp.JSONExtractScalar, exp.JSONPath, exp.JSONPathRoot, exp.JSONPathKey,
)
_SELECT_ARGS = frozenset({"expressions", "from_", "where", "order", "group", "limit", "offset"})
_UNSUPPORTED_PROJECTION = (exp.Subquery, exp.Select, exp.Window, exp.UDTF)
_AGGREGATES = (exp.Count, exp.Avg, exp.Sum, exp.Min, exp.Max)
_SCALAR_FUNCTIONS = (
    exp.Cast, exp.TryCast, exp.Case, exp.If, exp.Coalesce, exp.Nullif, exp.Round, exp.Abs, exp.And, exp.Or,
    exp.JSONExtract, exp.JSONExtractScalar, exp.Lower, exp.Upper, exp.Length, exp.RegexpExtract, exp.Replace,
)
_CONDITIONALS = (exp.Case, exp.If, exp.Nullif)
_INT_LIMIT = 5000
_SQL_LIMIT = 24000


class _NativeReadError(Exception):
    """The caller-owned read callback failed, so the evidence it would give stays unknown."""


def _identifier(node, dialect):
    name = node.name
    return name if dialect == "postgres" and node.quoted else name.lower()


def _relation_parts(table, dialect):
    return tuple(_identifier(part, dialect) for part in table.parts)


def _literal_integer(node):
    if node is None:
        return None
    if isinstance(node, exp.Literal) and node.is_int and len(node.this) <= 9:
        return int(node.this)
    raise ValueError("LIMIT and OFFSET must be non-negative integer literals")


def candidate_id(sql: str) -> str:
    return sha256(sql.encode("utf-8")).hexdigest()


class SqlAttestor:
    """Read evidence through a scalar probe on a caller-owned read-only snapshot.

    The caller provisions the bound release/scope, physical relation and column
    allowlist. It must keep the reader on a single snapshot with a statement
    timeout. For bounded consumers it supplies the effective transport row cap.

    Unfiltered population rules are one conjunction compared with the top-level
    WHERE. Rules naming an output position join that conjunction and are
    compared with WHERE and that output's own filter. An exception raised by the
    read callback leaves the affected evidence unknown and records its type name.
    """

    def __init__(self, scope: Scope, dialect: str, read_scalar: Callable[[str], int], *, row_cap=None):
        if dialect not in {"postgres", "duckdb", "sqlite"}:
            raise ValueError("Unsupported SQL dialect")
        if any(value is not None and (type(value) is not int or not 1 <= value <= _INT_LIMIT)
               for value in (scope.top, row_cap)):
            raise ValueError("Top and row cap must be bounded positive integers")
        self.scope = scope
        self.dialect = dialect
        self.read_scalar = read_scalar
        self.row_cap = row_cap
        self.columns = {name if dialect == "postgres" else name.lower(): name for name in scope.columns}
        if len(self.columns) != len(scope.columns):
            raise ValueError("Ambiguous physical column case")
        self.table = parse_one(scope.relation, into=exp.Table, read=dialect)
        if self.table.alias or not self.table.parts or any(not isinstance(part, exp.Identifier)
                                                         for part in self.table.parts):
            raise ValueError("Expected a single physical table")
        self.from_sql = self.table.sql(dialect=dialect, comments=False)
        self.expected = tuple(self._standalone(item.predicate) for item in scope.population)
        grouped = {}
        for rule, predicate in zip(scope.population, self.expected):
            grouped.setdefault(rule.filtered_output, []).append((rule.name, predicate))
        unfiltered = grouped.pop(None, [])
        # One obligation per query scope. Unfiltered rules hold for every output, so each filtered output
        # states them together with its own rules. The WHERE alone is compared when some governed output,
        # or the whole query, has no rule of its own.
        if unfiltered and (not grouped or not scope.grain
                           or any(output.position not in grouped for output in scope.grain)):
            grouped[None] = []
        self.obligations = {}
        for position, own in grouped.items():
            rules = unfiltered + own
            predicate = rules[0][1] if len(rules) == 1 else " AND ".join(f"({item})" for _, item in rules)
            self.obligations[position] = (tuple(name for name, _ in rules), predicate)
        self.row_keys = tuple(self._standalone(key) for key in scope.row_keys)
        self.contract = Contract(
            scope.release, scope.snapshot, scope.name,
            tuple(rule.name for rule in scope.population),
            {output.name: tuple(self._standalone(key) for key in output.keys) for output in scope.grain},
            scope.requires_complete,
        )
        if (len(self.contract.population) != len(scope.population) or len(self.contract.grain) != len(scope.grain)
                or any(not isinstance(i, int) or i < 0 for i in
                       [out.position for out in scope.grain] +
                       [rule.filtered_output for rule in scope.population if rule.filtered_output is not None])):
            raise ValueError("Duplicate or invalid contract positions")

    def _standalone(self, sql):
        statements = parse(sql, read=self.dialect)
        if len(statements) != 1 or statements[0] is None:
            raise ValueError("Expected one contract expression")
        return self._probe_expression(statements[0], None)

    def _probe_expression(self, expression, qualifier):
        for node in expression.walk():
            if not isinstance(node, _PROBE_EXPRESSIONS) and not (
                    self.dialect == "duckdb" and isinstance(node, exp.RegexpExtract)):
                raise ValueError("Unsupported expression in semantic probe")
            if isinstance(node, exp.Column) and not self._physical_column(node, qualifier):
                raise ValueError("Column outside the approved relation")
        clean = expression.copy()
        for column in clean.find_all(exp.Column):
            column.set("table", None)
            # Preserve the physical name and its case as declared in the allowlist.
            column.set("this", exp.to_identifier(self.columns[self._column_name(column)], quoted=True))
        return clean.sql(dialect=self.dialect, comments=False)

    def _column_name(self, column):
        return _identifier(column.this, self.dialect)

    def _physical_column(self, column, qualifier):
        return (isinstance(column.this, exp.Identifier) and self._column_name(column) in self.columns
                and not (column.db or column.catalog)
                and (not column.table or _identifier(column.args["table"], self.dialect) == qualifier))

    def _query(self, sql):
        if not sql or len(sql) > _SQL_LIMIT:
            raise ValueError("Candidate exceeds SQL bounds")
        statements = parse(sql, read=self.dialect)
        if len(statements) != 1 or not isinstance(query := statements[0], exp.Select):
            raise ValueError("Expected one SELECT")
        if any(value for name, value in query.args.items() if name not in _SELECT_ARGS):
            raise ValueError("Unsupported SELECT scope")
        source = query.args.get("from_")
        table = source.this if source else None
        if not isinstance(table, exp.Table) or any(
                value for name, value in table.args.items() if name not in {"this", "db", "catalog", "alias"}):
            raise ValueError("Unsupported FROM clause")
        if _relation_parts(table, self.dialect) != _relation_parts(self.table, self.dialect):
            raise ValueError("Candidate relation differs from the governed source")
        if table.args.get("alias") and table.args["alias"].args.get("columns"):
            raise ValueError("Column-renaming table aliases are unsupported")
        qualifier = _identifier(table.args["alias"].this if table.alias else table.this, self.dialect)
        if any(output.find(_UNSUPPORTED_PROJECTION) or
               any(not isinstance(node, _AGGREGATES + _SCALAR_FUNCTIONS) for node in output.find_all(exp.Func)) or
               any(not self._physical_column(node, qualifier) for node in output.find_all(exp.Column))
               for output in query.expressions):
            raise ValueError("Unknown projection or aggregate scope")
        return query, qualifier

    def _grain(self, query, qualifier):
        group = query.args.get("group")
        if group is None:
            return () if self._scalar(query) else self.row_keys or None
        if any(value for name, value in group.args.items() if name != "expressions"):
            raise ValueError("Unsupported grouping sets")
        outputs = query.expressions
        aliases = {}
        for output in outputs:
            if isinstance(output, exp.Alias):
                alias = _identifier(output.args["alias"], self.dialect)
                if alias in aliases:
                    raise ValueError("Ambiguous output alias")
                aliases[alias] = output.this
        keys = []
        for expression in group.expressions:
            if expression.is_int:
                position = int(expression.this) - 1
                if not 0 <= position < len(outputs):
                    raise ValueError("Invalid group position")
                expression = outputs[position].unalias()
            elif (isinstance(expression, exp.Column) and isinstance(expression.this, exp.Identifier)
                  and not expression.table and self._column_name(expression) not in self.columns):
                expression = aliases.get(_identifier(expression.this, self.dialect), expression)
            keys.append(self._probe_expression(expression, qualifier))
        if not keys:
            raise ValueError("Empty GROUP BY")
        return tuple(keys)

    def _filter(self, query, qualifier, position, base):
        """Return the predicate selecting the rows of one obligation, or raise when it is not provable."""
        projections = query.expressions
        if position is None:
            return base
        if position >= len(projections):
            raise ValueError("Referenced population projection is missing")
        predicate = self._narrowing(projections[position], qualifier)
        return f"({base}) AND ({predicate})" if predicate else base

    def _unnarrowed(self, query, qualifier):
        """Raise when a governed output without a rule of its own reads fewer rows than the WHERE."""
        projections = query.expressions
        if any(output.position not in self.obligations and output.position < len(projections)
               and self._narrowing(projections[output.position], qualifier) for output in self.scope.grain):
            raise ValueError("A governed output narrows the unfiltered population")

    def _narrowing(self, projection, qualifier):
        """Return the row predicate one projection adds to the WHERE, or None.

        Only FILTER on the single aggregate and the CASE forms that equal it are
        resolved: a searched CASE with one branch as the whole aggregate argument
        and no ELSE, ELSE NULL or, for SUM, ELSE 0. Other conditional forms raise.
        """
        filters = list(projection.find_all(exp.Filter))
        conditionals = [node for node in projection.find_all(*_CONDITIONALS)
                        if not isinstance(node.parent, exp.Case)]
        if not filters and not conditionals:
            return None
        aggregates = list(projection.find_all(exp.AggFunc))
        if len(aggregates) != 1 or len(filters) + len(conditionals) != 1 or not isinstance(
                aggregates[0], _AGGREGATES):
            raise ValueError("Unresolved aggregate population")
        aggregate = aggregates[0]
        if filters:
            if filters[0].this is not aggregate:
                raise ValueError("Unresolved aggregate population")
            return self._probe_expression(filters[0].expression.this, qualifier)
        case = aggregate.this.unnest() if isinstance(aggregate.this, exp.Expression) else None
        branches = case.args.get("ifs") or () if case is conditionals[0] and isinstance(case, exp.Case) else ()
        default = case.args.get("default") if branches else None
        zero = (isinstance(aggregate, exp.Sum) and isinstance(default, exp.Literal) and default.is_number
                and float(default.this) == 0)
        if (len(branches) != 1 or case.this is not None
                or not (default is None or isinstance(default, exp.Null) or zero)):
            raise ValueError("Unresolved conditional aggregate")
        return self._probe_expression(branches[0].this, qualifier)

    def _groups_sql(self, base, keys):
        rows = f"SELECT 1 FROM {self.from_sql} WHERE {base} GROUP BY {', '.join(sorted(set(keys)))}"
        return f"SELECT COUNT(*) FROM ({rows}) AS attestation_groups"

    def _same_partition(self, base, keys, declared, read):
        """Prove on the snapshot whether two non-empty key sets split the selected rows identically.

        The union of both key sets refines each partition, so the three group
        counts agree only when the partitions are the same. Equal counts of the
        two key sets alone would not show it.
        """
        def groups(key_set):
            return read(self._groups_sql(base, key_set))

        return groups(keys) == groups(tuple(keys) + tuple(declared)) == groups(declared)

    @staticmethod
    def _scalar(query):
        return any(output.find(exp.AggFunc) for output in query.expressions)

    def _coverage(self, query, base, grain, read):
        limit_node, offset_node = query.args.get("limit"), query.args.get("offset")
        if limit_node and (not isinstance(limit_node, exp.Limit) or limit_node.expression is None
                           or any(value for name, value in limit_node.args.items() if name != "expression")):
            raise ValueError("Unsupported row-limit form")
        if offset_node and (not isinstance(offset_node, exp.Offset) or offset_node.expression is None):
            raise ValueError("Unsupported offset form")
        limit = _literal_integer(limit_node.expression if limit_node else None)
        offset = _literal_integer(offset_node.expression if offset_node else None) or 0
        groups = query.args.get("group")
        if groups and grain is None:
            raise ValueError("Grouping not verified")
        if groups:
            total = read(self._groups_sql(base, grain))
        elif self._scalar(query):
            total = 1  # A scalar aggregate always emits one row in the supported subset.
        else:
            total = read(f"SELECT COUNT(*) FROM {self.from_sql} WHERE {base}")
        needed = min(total, self.scope.top) if self.scope.top is not None else total
        delivered = max(0, total - offset)
        for cap in (limit, self.row_cap):
            if cap is not None:
                delivered = min(delivered, cap)
        if (needed and offset) or delivered < needed:
            return False
        if self.scope.top is not None and needed < total and query.args.get("order") is None:
            return None
        return True

    def attest(self, sql: str) -> Attestation:
        limitations = []
        errors = []
        counts = {}
        reads = 0

        def read(statement):
            nonlocal reads
            if statement in counts:
                return counts[statement]
            reads += 1
            try:
                value = self.read_scalar(statement)
            except Exception as error:  # Boundary of the caller-owned driver callback only.
                errors.append(f"{type(error).__module__}.{type(error).__qualname__}")
                raise _NativeReadError from None
            if type(value) is not int or value < 0:
                raise ValueError("Native read returned no attested count")
            counts[statement] = value
            return value

        try:
            query, qualifier = self._query(sql)
        except (ValueError, SqlglotError):
            return Attestation(None, reads, ("unsupported_query",))

        where = query.args.get("where")
        try:
            base = self._probe_expression(where.this, qualifier) if where else "TRUE"
        except (ValueError, SqlglotError):
            base = None
        try:
            keys = self._grain(query, qualifier)
        except (ValueError, SqlglotError):
            keys = None
        output_grain = {}
        for item in self.scope.grain:
            if (keys is None or item.position >= len(query.expressions)
                    or query.expressions[item.position].unalias().is_star):
                continue
            declared = self.contract.grain[item.name]
            if set(keys) == set(declared) or not keys or not declared:
                # A scalar and a keyed grain differ in shape, even when the snapshot holds a single group.
                output_grain[item.name] = keys
            elif base is not None:
                # Different key text is a contradiction only when the snapshot shows different partitions.
                try:
                    same = self._same_partition(base, keys, declared, read)
                except (ValueError, _NativeReadError):
                    continue
                output_grain[item.name] = declared if same else keys
        if len(output_grain) != len(self.scope.grain):
            limitations.append("unresolved_grain")

        population = None
        if base is not None:
            resolved = 0
            for position, (names, expected) in self.obligations.items():
                try:
                    actual = self._filter(query, qualifier, position, base)
                    if actual != expected:
                        mismatch = (
                            f"SELECT COUNT(*) FROM (SELECT 1 FROM {self.from_sql} "
                            f"WHERE COALESCE(({actual}), FALSE) <> COALESCE(({expected}), FALSE) "
                            "LIMIT 1) AS attestation_difference"
                        )
                        if read(mismatch):
                            # A counterexample on the bound snapshot disproves this scoped population.
                            population = tuple(sorted(set(self.contract.population) - set(names)))
                            break
                    if position is None:
                        # The WHERE agrees. An output with its own condition still leaves the claim unconfirmed.
                        self._unnarrowed(query, qualifier)
                    resolved += 1
                except (ValueError, SqlglotError, _NativeReadError):
                    continue
            else:
                if resolved == len(self.obligations):
                    population = self.contract.population
        if population is None and self.scope.population:
            limitations.append("unresolved_population")

        complete = None
        if self.scope.requires_complete:
            if base is not None:
                try:
                    complete = self._coverage(query, base, keys, read)
                except (ValueError, SqlglotError, _NativeReadError):
                    pass
            if complete is None:
                limitations.append("unresolved_coverage")
        if errors:
            limitations.append("native_read_error")
        witness = Witness(
            self.scope.release, self.scope.snapshot, self.scope.name,
            source=f"{self.dialect}:{self.from_sql}:{candidate_id(sql)}",
            population=population, grain=output_grain, complete=complete,
        )
        return Attestation(witness, reads, tuple(limitations), tuple(dict.fromkeys(errors)))

    def select(self, primary: str, candidates: dict[str, str]) -> Review:
        attestations = {name: self.attest(sql) for name, sql in candidates.items()}
        return Review(choose_candidate(primary, {name: item.witness for name, item in attestations.items()},
                                       self.contract), attestations)
