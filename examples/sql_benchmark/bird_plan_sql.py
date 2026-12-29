# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Compile per-request relational plans from paid PostgreSQL observations."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from functools import lru_cache
from math import isfinite
from types import MappingProxyType
import json
import re

from sqlglot import exp, parse_one
from sqlglot.errors import SqlglotError

from ontograph.model import digest
from ontograph.sql_grounding import _terms
from .bird_zero_shot import _DDL_START, _paid_fields


PLAN_SYSTEM = (
    "Resolve this request against its paid schema, column meanings and definitions. "
    "Produce a new relational plan for this request. Return the normal JSON action object. "
    "For SUBMIT, value must be a JSON plan object, never SQL or a JSON-encoded string. "
    "Bind measures to exact contributing fields. The compiler derives the contribution relation when those "
    "fields are from one relation. Use from as a hint for plans with multiple possible roots. "
    "joins can name bridge tables needed for the plan. Use only uniquely supported joins. project is an array of objects with name and expr, in requested order. "
    "Field references are table.column or table.column/CaseSensitive/JSON/key. "
    "An expression is a field reference or [operation, operand, ...]. Supported operations: "
    "number, sum, avg, min, max, count, add, sub, mul, div. "
    "For documented arithmetic, sources lists exact definition names. "
    "Optional keys: group is the list of group expressions; order is a list of {expr, desc}; "
    "where is a list of [eq|lt|gt|le|ge, field, literal]; complete is a list of expressions that must be present "
    "on each contribution; limit is a number stated or implied by a singular top request. "
    "For averages of different measurements on a common cohort, include both inputs in complete. "
    "A related definition does not specify another concept's thresholds or formula. "
    "When a required rule, category or unique join remains unresolved return only a JSON plan "
    "with unresolved containing a single focused question string. Keep the plan compact. "
    'Example plan structure: {"from":"sales","joins":["shops"],"project":[{"name":"shop","expr":"shops.id"},'
    '{"name":"total","expr":["sum","sales.amount"]}],"group":["shops.id"]}. '
    '"joins" contains table names. Output names are plain aliases. Always include project for a ready plan.'
)


def planner_response_schema(allowed_actions=("SUBMIT",), evidence=None):
    """Constrain model symbols using the current episode's projected catalog."""
    text = {"type": "string"}
    fields = [entry[0] for entry in evidence["fields"]] if evidence else []
    tables = sorted({field.split(".", 1)[0] for field in fields} | {
        endpoint.split(".", 1)[0] for edge in (evidence or {}).get("joins", ()) for endpoint in edge[:2]
    })
    sources = [entry[0] for entry in evidence["definitions"]] if evidence else []
    field_name = {"type": "string", "enum": fields} if fields else text
    table_name = {"type": "string", "enum": tables} if tables else text
    formula_name = {"type": "string", "enum": sources} if sources else text
    expression = {"$ref": "#/$defs/expression_5"}
    levels = {"expression_0": field_name}
    for level in range(1, 6):
        operand = {"$ref": f"#/$defs/expression_{level - 1}"}
        levels[f"expression_{level}"] = {"anyOf": [field_name, {
            "type": "array", "minItems": 2, "maxItems": 2, "prefixItems": [
                {"type": "string", "enum": ["number", *_AGGREGATE]}, operand,
            ],
        }, {
            "type": "array", "minItems": 3, "maxItems": 3, "prefixItems": [
                {"type": "string", "enum": list(_ARITHMETIC)}, operand, operand,
            ],
        }]}

    def array(items):
        return {"type": "array", "items": items}

    order = {"type": "object", "properties": {"expr": expression, "desc": {"type": "boolean"}},
             "required": ["expr", "desc"], "additionalProperties": False}
    projection = {"type": "object", "properties": {"name": {"type": "string", "pattern": _OUTPUT.pattern},
                                                  "expr": expression},
                  "required": ["name", "expr"], "additionalProperties": False}
    ready = {
        "type": "object", "additionalProperties": False, "required": ["project"],
        "properties": {"from": table_name, "joins": array(table_name), "project": array(projection),
                       "group": array(expression), "order": array(order), "complete": array(expression),
                       "where": array({"type": "array", "minItems": 3, "maxItems": 3, "prefixItems": [
                           {"type": "string", "enum": list(_COMPARE)}, expression,
                           {"anyOf": [text, {"type": "number"}]},
                       ]}),
                       "sources": array(formula_name), "limit": {"type": "integer"}},
    }
    unresolved = {"type": "object", "properties": {"unresolved": text},
                  "required": ["unresolved"], "additionalProperties": False}
    return {
        "type": "object",
        "$defs": levels,
        "properties": {
            "action": {"type": "string", "enum": list(allowed_actions)},
            "value": {"anyOf": [ready, unresolved] + ([text] if "ASK" in allowed_actions else [])},
        },
        "required": ["action", "value"],
        "additionalProperties": False,
    }



def plan_action(raw):
    try:
        action = json.loads(raw)
    except (TypeError, ValueError, RecursionError):
        return None
    if isinstance(action, dict):
        if action.get("action") == "SUBMIT" and isinstance(action.get("value"), dict):
            return "SUBMIT", action["value"]
        if action.get("action") == "ASK" and isinstance(action.get("value"), str) and action["value"].strip():
            return "ASK", action["value"].strip()
    return None


class PlanError(ValueError):
    """The plan cannot be compiled from the available evidence."""

    def __init__(self, message, *, code="plan_compile_error", path=None):
        super().__init__(message)
        self.code = code
        self.path = path


class PlanJoinError(PlanError):
    """A malformed bridge hint with a precise location in the recovery plan."""

    def __init__(self, reason, root, path):
        super().__init__(reason)
        self.root = root
        self.path = path


@dataclass(frozen=True)
class Field:
    reference: str
    table: str
    column: str
    kind: str
    path: tuple[str, ...] = ()
    meaning: str = ""
    primary_key: bool = False
    labels: tuple[str, ...] = ()
    nonnull: bool = False


@dataclass(frozen=True)
class Join:
    left: tuple[str, str]
    right: tuple[str, str]
    check_uniqueness: bool = False


@dataclass(frozen=True)
class PlanCatalog:
    fields: Mapping[str, Field]
    joins: tuple[Join, ...]
    composite: tuple[tuple[tuple[str, str], ...], ...] = ()


def planner_evidence(request, catalog, definitions, *, anchored_fields=()):
    """Project a small request-local catalog. The compiler retains the full paid evidence."""
    query_terms = _terms(request)
    meaningful = [entry for entry in definitions if isinstance(entry.get("knowledge"), str)
                  and isinstance(entry.get("definition"), str)]

    def related(left, right):
        return sum(any(term == candidate or (min(len(term), len(candidate)) >= 5
                   and (term.startswith(candidate) or candidate.startswith(term))) for candidate in right)
                   for term in left)

    def match(entry):
        title = _terms(entry["knowledge"])
        body = _terms(entry["definition"] + " " + str(entry.get("description", "")))
        return 6 * related(query_terms, title) + 2 * related(query_terms, body)

    ranked = sorted(meaningful, key=lambda entry: (-match(entry), entry["knowledge"]))
    seeds = [entry for entry in ranked[:6] if match(entry)]
    definition_terms = _terms(" ".join(entry["definition"] for entry in seeds))
    remaining = [entry for entry in ranked if entry not in seeds]
    ranked = seeds + sorted(remaining, key=lambda entry: (
        -match(entry) - 2 * len(definition_terms & _terms(entry["definition"])), entry["knowledge"]
    ))[:14-len(seeds)]
    definition_terms.update(_terms(" ".join(entry["definition"] for entry in ranked)))
    candidates = []
    anchored_fields = frozenset(anchored_fields)
    for field in catalog.fields.values():
        reference = _terms(field.reference)
        meaning = _terms(field.meaning)
        score = (6 * len(query_terms & reference) + 4 * len(query_terms & meaning)
                 + 2 * len(definition_terms & reference) + len(definition_terms & meaning))
        candidates.append((field.reference not in anchored_fields, -score, field.reference, field))
    fields = [field for _, _, _, field in sorted(candidates)[:56]]
    relations = {field.table for field in fields}
    edges = [edge for edge in catalog.joins if edge.left[0] in relations or edge.right[0] in relations]
    return {
        "fields": [[field.reference, field.kind, field.meaning[:150]] for field in fields],
        "joins": [[".".join(edge.left), ".".join(edge.right), *(
            ["require unique target"] if edge.check_uniqueness else [])] for edge in edges[:80]],
        "definitions": [[entry["knowledge"], entry["definition"][:600]] for entry in ranked
                        if isinstance(entry.get("knowledge"), str) and isinstance(entry.get("definition"), str)],
    }


def _identifier(name):
    return exp.Identifier(this=name, quoted=True)


def _column(table, field):
    return exp.Column(this=_identifier(field), table=_identifier(table))


def _reference_columns(schema):
    if not isinstance(schema, exp.Schema) or not isinstance(schema.this, exp.Table):
        return None
    if schema.this.db not in ("", "public") or schema.this.catalog:
        return None
    return schema.this.name, tuple(column.name for column in schema.expressions)


def _plan_declarations(schema):
    for section in _DDL_START.split(schema):
        ddl, end, _ = section.partition(");")
        if end and _DDL_START.match(ddl):
            ddl = re.sub(r'(?mi)^([ \t]*)"(CREATE|PRIMARY|FOREIGN)"(?=\s+(?:TABLE|KEY)\b)', r"\1\2", ddl)
            yield ddl.rstrip() + "\n);"


def plan_prediction_scope(namespace, record, schema, paid, definitions):
    """Derive a reusable scope from the current authorized declarations and glossary.

    The caller supplies its application and dataset namespace. Representative rows
    attached to schema responses are not part of the DDL or the cache identity.
    """
    from ontograph.sql_prediction import PredictionScope

    glossary = record["glossary"]
    metadata = {
        "declarations": list(_plan_declarations(schema)),
        "column_meanings": list(paid.items()),
        "definitions": definitions,
    }
    authority = {"glossary": glossary, "physical_columns": sorted(record["physical_columns"])}
    return PredictionScope(namespace, glossary["release"], digest(metadata), digest(authority))


@lru_cache(maxsize=24)
def _cached_plan_catalog(scope_digest, declarations, meanings, grants):
    catalog = build_plan_catalog("\n".join(declarations), json.loads(meanings))
    allowed = frozenset(grants)
    fields = {reference: field for reference, field in catalog.fields.items()
              if f"{field.table}.{field.column}" in allowed}
    joins = tuple(edge for edge in catalog.joins
                  if ".".join(edge.left) in allowed and ".".join(edge.right) in allowed)
    composite = tuple(edge for edge in catalog.composite if all(r in fields for pair in edge for r in pair))
    return PlanCatalog(MappingProxyType(fields), joins, composite)


def cached_plan_catalog(scope, schema, paid, allowed_columns):
    """Reuse the grant-filtered, read-only catalogue index within an opt-in scope."""
    declarations = tuple(_plan_declarations(schema))
    meanings = json.dumps(paid, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return _cached_plan_catalog(scope.digest, declarations, meanings, tuple(sorted(allowed_columns)))


def build_plan_catalog(schema, paid):
    fields, keys, references = {}, set(), []
    composite_keys, composite = {}, []
    for ddl in _plan_declarations(schema):
        try:
            statement = parse_one(ddl, dialect="postgres")
        except SqlglotError:
            continue
        table = statement.this
        if not isinstance(table, exp.Schema) or not isinstance(table.this, exp.Table):
            continue
        if table.this.db not in ("", "public") or table.this.catalog:
            continue
        name = table.this.name
        for item in table.expressions:
            if isinstance(item, exp.ColumnDef):
                reference = f"{name}.{item.name}"
                fields[reference] = Field(reference, name, item.name, item.kind.sql(dialect="postgres"))
                for constraint in item.constraints:
                    kind = constraint.kind
                    if isinstance(kind, (exp.PrimaryKeyColumnConstraint, exp.UniqueColumnConstraint)):
                        keys.add((name, item.name))
                    if isinstance(kind, exp.PrimaryKeyColumnConstraint):
                        fields[reference] = replace(fields[reference], primary_key=True)
                    if isinstance(kind, (exp.PrimaryKeyColumnConstraint, exp.NotNullColumnConstraint)):
                        fields[reference] = replace(fields[reference], nonnull=True)
                    if isinstance(kind, exp.CheckColumnConstraint) and isinstance(kind.this, exp.In):
                        check = kind.this
                        if (isinstance(check.this, exp.Column) and check.this.name == item.name
                                and all(isinstance(v, exp.Literal) and v.is_string for v in check.expressions)):
                            fields[reference] = replace(fields[reference], labels=tuple(v.this for v in check.expressions))
                    if isinstance(kind, exp.Reference):
                        references.append((name, (item.name,), kind))
            for constraint in item.expressions if isinstance(item, exp.Constraint) else (item,):
                if isinstance(constraint, exp.ForeignKey):
                    references.append((name, tuple(key.name for key in constraint.expressions), constraint.args.get("reference")))
                elif isinstance(constraint, exp.PrimaryKey) and len(constraint.expressions) > 1:
                    composite_keys[name] = tuple(col.name for col in constraint.expressions)
                elif isinstance(constraint, exp.PrimaryKey) and len(constraint.expressions) == 1:
                    column = constraint.expressions[0].name
                    keys.add((name, column))
                    reference = f"{name}.{column}"
                    if reference in fields:
                        fields[reference] = replace(fields[reference], primary_key=True)
                elif isinstance(constraint, exp.UniqueColumnConstraint) and isinstance(constraint.this, exp.Schema):
                    if len(constraint.this.expressions) == 1:
                        keys.add((name, constraint.this.expressions[0].name))
    names = {name.casefold(): field for name, field in fields.items()}
    for key, definition in paid.items():
        parts = key.split("|")
        if len(parts) != 3:
            continue
        field = names.get(".".join(parts[1:]).casefold())
        if field is None:
            continue
        meaning = definition.get("column_meaning") if isinstance(definition, dict) else definition
        if isinstance(meaning, str):
            fields[field.reference] = replace(field, meaning=meaning)
        if not isinstance(definition, dict) or field.kind not in ("JSON", "JSONB"):
            continue
        for leaf in _paid_fields((field.table, field.column), definition.get("fields_meaning")):
            if leaf.path and all("/" not in segment and "\x00" not in segment for segment in leaf.path):
                reference = "/".join((field.reference, *leaf.path))
                fields[reference] = Field(reference, field.table, field.column, "JSON_TEXT", leaf.path, leaf.meaning)

    joins = set()
    for table, columns, reference in references:
        target = _reference_columns(reference.this) if isinstance(reference, exp.Reference) else None
        if isinstance(reference, exp.Reference) and isinstance(reference.this, exp.Table):
            # PostgreSQL REFERENCES relation without a target list names its primary key.
            relation = reference.this
            primary = tuple(f.column for f in fields.values() if f.table == relation.name and f.primary_key)
            if not relation.catalog and relation.db in ("", "public") and relation.name in composite_keys:
                target = (relation.name, composite_keys[relation.name])
            if not relation.catalog and relation.db in ("", "public") and len(primary) == 1:
                target = (relation.name, primary)
        if target and target[1] == composite_keys.get(target[0]) and len(columns) == len(target[1]):
            composite.append(tuple((f"{table}.{left}", f"{target[0]}.{right}") for left, right in zip(columns, target[1])))
        if len(columns) != 1 or target is None or len(target[1]) != 1:
            continue
        left, right = (table, columns[0]), (target[0], target[1][0])
        right_field = fields.get(".".join(right))
        if ".".join(left) not in fields or right_field is None:
            continue
        if right in keys:
            joins.add(Join(left, right))
        elif re.search(r"^unique\b|\bmust be unique across all records\b", right_field.meaning, re.I):
            joins.add(Join(left, right, check_uniqueness=True))
        if left in keys:
            joins.add(Join(right, left))
    return PlanCatalog(MappingProxyType(fields), tuple(sorted(joins, key=lambda edge: (edge.left, edge.right))), tuple(composite))


_ARITHMETIC = {"add": exp.Add, "sub": exp.Sub, "mul": exp.Mul, "div": exp.Div}
_AGGREGATE = {"sum": exp.Sum, "avg": exp.Avg, "min": exp.Min, "max": exp.Max, "count": exp.Count}
_COMPARE = {"eq": exp.EQ, "lt": exp.LT, "gt": exp.GT, "le": exp.LTE, "ge": exp.GTE}
_ARITHMETIC_EVIDENCE = {
    "add": r"(?<!\w)(?:sum|plus|add(?:ed)?)\b|\+",
    "sub": r"(?<!\w)(?:subtract(?:ed)?|difference|minus)\b|\s-\s",
    "mul": r"(?<!\w)(?:product|times|multipl(?:ied|y))\b|\\times|×|\*",
    "div": r"(?<!\w)(?:ratio|divide(?:d)?|per)\b|\\frac|\s/\s",
}
_NUMERIC = re.compile(r"^(?:SMALLINT|BIGINT|INT(?:EGER)?|DECIMAL|NUMERIC|REAL|DOUBLE|FLOAT)(?:[ (]|$)", re.I)
_OUTPUT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")
_NUMBER_TEXT = r"^[+-]?(?:[0-9]+(?:[.][0-9]+)?|[.][0-9]+)$"
_MINUTE_TEXT = r"^[[:space:]]*([0-9]+(?:[.][0-9]+)?)(?:[[:space:]]+(?:minutes?|mins?)(?:[[:space:]]+[[:alpha:]]+){0,3})?[[:space:]]*$"


def _present(value, text):
    boundary = r"(?![\w]|[.]\d)" if type(value) in (int, float) else r"(?!\w)"
    start = r"(?<![\w.+-])" if type(value) in (int, float) else r"(?<!\w)"
    return re.search(start + re.escape(str(value)) + boundary, text, re.I) is not None


def _list(obj, name, maximum):
    values = obj.get(name, [])
    if not isinstance(values, list) or len(values) > maximum:
        raise PlanError(f"Invalid {name} list")
    return values


def _expression(value, catalog, active, authority, *, depth=0, recovery=False):
    if depth > 8:
        raise PlanError("Expression depth exceeded")
    if isinstance(value, str):
        field = catalog.fields.get(value)
        if field is None or field.table not in active:
            raise PlanError(f"Unknown or disconnected field: {value[:100]}")
        expression = _column(field.table, field.column)
        for i, key in enumerate(field.path):
            operation = exp.JSONExtractScalar if i == len(field.path) - 1 else exp.JSONExtract
            expression = operation(this=expression, expression=exp.Literal.string(key), only_json_types=True)
        return expression, bool(_NUMERIC.search(field.kind))
    if isinstance(value, list) and len(value) == 7 and value[0] == "band":
        argument, low, first, middle, second, high = value[1:]
        if not all(isinstance(item, str) and _present(item, authority) for item in (low, first, middle, second, high)):
            raise PlanError("Classification thresholds and labels require a source")
        if not all(re.fullmatch(r"[0-9]+(?:[.][0-9]+)?", edge) for edge in (first, second)):
            raise PlanError("Invalid classification boundary")
        if not float(first) < float(second):
            raise PlanError("Classification boundaries are not strictly increasing")
        operand, numeric = _expression(argument, catalog, active, authority, depth=depth+1, recovery=recovery)
        if not numeric:
            raise PlanError("Classification needs a numeric measure")
        return exp.Case(ifs=[
            exp.If(this=exp.Is(this=operand.copy(), expression=exp.Null()), true=exp.Null()),
            exp.If(this=exp.LT(this=operand.copy(), expression=exp.Literal.number(first)), true=exp.Literal.string(low)),
            exp.If(this=exp.LT(this=operand, expression=exp.Literal.number(second)), true=exp.Literal.string(middle)),
        ], default=exp.Literal.string(high)), False
    if not isinstance(value, list) or len(value) not in (2, 3) or not isinstance(value[0], str):
        raise PlanError("Invalid expression")
    operation, *operands = value
    if recovery and operation == "scale" and len(operands) == 2:
        field, bins = operands
        if not isinstance(field, str) or not isinstance(bins, list) or not 1 <= len(bins) <= 12:
            raise PlanError("A scale needs one text field and a bounded mapping")
        operand, numeric = _expression(field, catalog, active, authority, depth=depth+1, recovery=True)
        if numeric or catalog.fields[field].kind not in ("TEXT", "JSON_TEXT"):
            raise PlanError("A scale needs a text field")
        conditions, seen = [], set()
        for pair in bins:
            if (not isinstance(pair, list) or len(pair) != 2 or not isinstance(pair[0], str)
                    or not pair[0].strip() or type(pair[1]) is not int):
                raise PlanError("Each scale entry needs a label and an integer score")
            label, score = pair
            left = r"(?<!\w)" + re.escape(label) + r"(?!\w)"
            right = r"(?<![\w.+-])" + re.escape(str(score)) + r"(?!\w|\.\d)"
            if not any(re.search(pattern, authority, re.I) for pattern in (
                    left + r"['\"]?\s*(?:=|:|is)\s*" + right,
                    right + r"\s+for\s+[^.;:\n\d]{0,80}" + left)):
                raise PlanError("A categorical score lacks an explicit label-to-value source")
            folded = label.lower()
            if folded in seen:
                raise PlanError("Repeated scale label")
            seen.add(folded)
            conditions.append(exp.If(this=exp.EQ(this=exp.Lower(this=operand.copy()),
                                                  expression=exp.Literal.string(folded)),
                                     true=exp.Literal.number(score)))
        return exp.Case(ifs=conditions, default=exp.Null()), True
    compiled = [_expression(arg, catalog, active, authority, depth=depth+1, recovery=recovery) for arg in operands]
    left, numeric = compiled[0]
    if recovery and operation == "decimal" and len(compiled) == 1 and numeric:
        return exp.cast(left, "numeric"), True
    if recovery and operation == "count_distinct" and len(compiled) == 1 and left.find(exp.AggFunc) is None:
        return exp.Count(this=exp.Distinct(expressions=[left])), True
    if operation == "minutes" and len(compiled) == 1 and isinstance(operands[0], str):
        if not re.search(r"\btime in minutes\b|\bduration in minutes\b", catalog.fields[operands[0]].meaning, re.I):
            raise PlanError("Duration unit needs paid evidence")
        parsed = exp.Substring(this=exp.cast(left, "text"), start=exp.Literal.string(_MINUTE_TEXT))
        return exp.cast(parsed, "numeric"), True
    if operation == "number" and len(compiled) == 1:
        if numeric:
            return left, True
        text = exp.cast(left.copy(), "text")
        return exp.Case(ifs=[exp.If(this=exp.RegexpLike(this=text, expression=exp.Literal.string(_NUMBER_TEXT)),
                                    true=exp.cast(text.copy(), "numeric"))]), True
    if operation in _AGGREGATE and len(compiled) == 1 and (numeric or operation == "count"):
        if left.find(exp.AggFunc) is not None:
            raise PlanError("Nested aggregates require an independent grain")
        return _AGGREGATE[operation](this=left), True
    if operation in _ARITHMETIC and len(compiled) == 2 and all(kind for _, kind in compiled):
        stated_sum = recovery and operation == "add" and re.search(r"\b(?:combine both|composed of)\b", authority, re.I)
        if not stated_sum and not re.search(_ARITHMETIC_EVIDENCE[operation], authority, re.I):
            raise PlanError(f"Arithmetic operation {operation} lacks a source")
        right = compiled[1][0]
        if operation == "div":
            left = exp.cast(left, "numeric")
            right = exp.Nullif(this=right, expression=exp.Literal.number(0))
        return _ARITHMETIC[operation](this=left, expression=right), True
    raise PlanError(f"Unsupported operation or nonnumeric input: {operation[:100]}", code="operator_type_mismatch")


def _bound_relations(value, catalog, *, in_aggregate=False, depth=0):
    if depth > 8:
        raise PlanError("Expression depth exceeded")
    if isinstance(value, str) and value in catalog.fields:
        yield catalog.fields[value].table, in_aggregate
    elif isinstance(value, list) and value and isinstance(value[0], str):
        for operand in value[1:]:
            yield from _bound_relations(operand, catalog,
                                        in_aggregate=in_aggregate or value[0] in (*_AGGREGATE, "count_distinct"),
                                        depth=depth+1)


def _contribution_graph(plan, catalog, *, recovery=False):
    result = [item["expr"] for key in ("project", "order") for item in _list(plan, key, 16)
              if isinstance(item, dict) and "expr" in item]
    predicates = [item[1] for item in _list(plan, "where", 12) if isinstance(item, list) and len(item) == 3]
    needed = result + predicates + _list(plan, "group", 8) + _list(plan, "complete", 12)
    bound = {item for value in needed for item in _bound_relations(value, catalog)}
    relations = {relation for relation, _ in bound}
    aggregate_roots = {relation for relation, aggregate in bound if aggregate}
    roots = aggregate_roots or relations
    population_roots = {relation for value in predicates for relation, _ in _bound_relations(value, catalog)}
    if len(roots) > 1 and len(population_roots) == 1:
        roots = population_roots
    explicit = plan.get("from")
    if recovery and isinstance(explicit, str) and explicit in relations:
        roots = {explicit}
    root = next(iter(roots)) if len(roots) == 1 else explicit
    if not isinstance(root, str) or root not in roots:
        raise PlanError("No unique contributing table from the bound fields")
    if recovery:
        bridges = plan.get("joins", [])
        if not isinstance(bridges, list) or len(bridges) > 8:
            raise PlanJoinError("Expected a list of at most eight bridge table names", root, ("joins",))
        seen = set()
        for index, table in enumerate(bridges):
            position = ("joins", index)
            if not isinstance(table, str) or not table:
                raise PlanJoinError("Expected a physical bridge table name", root, position)
            if table in seen:
                raise PlanJoinError(f"Repeated bridge table {table[:100]!r}", root, position)
            seen.add(table)
    else:
        bridges = _list(plan, "joins", 8)
    if any(not isinstance(table, str) for table in bridges) or len(bridges) != len(set(bridges)):
        raise PlanError("Repeated or invalid joined table")
    targets = set(bridges).union(relations) - {root}
    if len(targets) > 8:
        raise PlanError("The plan requires too many joined tables")
    edges = []
    active = {root}
    while targets:
        reachable = {edge.right[0] for edge in catalog.joins if edge.left[0] in active and edge.right[0] in targets}
        if not reachable:
            raise PlanError(f"No unique key-preserving join for {', '.join(sorted(targets))[:100]}")
        round_edges = []
        for target in sorted(reachable):
            choices = [edge for edge in catalog.joins if edge.left[0] in active and edge.right[0] == target]
            if len(choices) != 1:
                raise PlanError(f"No unique key-preserving join for {target[:100]}")
            round_edges.append(choices[0])
        edges.extend(round_edges)
        active.update(reachable)
        targets.difference_update(reachable)
    return root, active, edges


def compile_plan(plan, catalog, request, definitions, *, clarifications=(), recovery=False):
    """Build read-only SQL by construction. Evidence binds structure, not inferred user intent."""
    if not isinstance(plan, dict):
        raise PlanError("Expected a JSON plan")
    if "unresolved" in plan:
        if set(plan) != {"unresolved"} or not isinstance(plan["unresolved"], str) or not plan["unresolved"].strip():
            raise PlanError("An unresolved plan needs one focused question")
        raise PlanError(f"Unresolved: {plan['unresolved'].strip()[:240]}")
    allowed = {"from", "joins", "project", "group", "where", "order", "complete", "sources", "limit"}
    if recovery:
        allowed.add("exists")
    if set(plan) - allowed:
        raise PlanError("Unsupported plan keys")
    root, active, edges = _contribution_graph(plan, catalog, recovery=recovery)
    statement = exp.select().from_(exp.Table(this=_identifier(root)))
    uniqueness_checks = []
    for edge in edges:
        target = edge.right[0]
        statement = statement.join(exp.Table(this=_identifier(target)),
                                   on=exp.EQ(this=_column(*edge.left), expression=_column(*edge.right)))
        if edge.check_uniqueness:
            key = _column(*edge.right)
            duplicated = (exp.select(exp.Literal.number(1)).from_(exp.Table(this=_identifier(target)))
                          .where(exp.Not(this=exp.Is(this=key.copy(), expression=exp.Null())))
                          .group_by(key)
                          .having(exp.GT(this=exp.Count(this=exp.Star()), expression=exp.Literal.number(1))))
            uniqueness_checks.append(exp.Not(this=exp.Exists(this=duplicated)))

    sources = _list(plan, "sources", 8)
    meanings = {}
    for item in definitions:
        if isinstance(item, dict) and isinstance(item.get("knowledge"), str) and isinstance(item.get("definition"), str):
            meanings.setdefault(item["knowledge"], set()).add(item["definition"])
    if any(not isinstance(name, str) or len(meanings.get(name, ())) != 1 for name in sources):
        raise PlanError("A cited definition is missing or conflicting")
    supplied = "\n".join((request, *clarifications))
    authority = "\n".join((supplied, *(next(iter(meanings[name])) for name in sources)))
    authority = authority.replace("\t" + "imes", r"\times").replace("\f" + "rac", r"\frac")

    def expression(value):
        return _expression(value, catalog, active, authority, recovery=recovery)[0]

    projections = []
    aliases = set()
    for index, item in enumerate(_list(plan, "project", 16)):
        if not isinstance(item, dict) or set(item) != {"name", "expr"}:
            raise PlanError("Each output requires a name and expression")
        name = item["name"]
        if not isinstance(name, str) or not _OUTPUT.fullmatch(name) or name in aliases:
            raise PlanError("Invalid or duplicate output name")
        aliases.add(name)
        try:
            value = expression(item["expr"])
        except PlanError as error:
            raise PlanError(str(error), code=error.code, path=f"/project/{index}/expr") from error
        projections.append(exp.Alias(this=value, alias=_identifier(name)))
    if not projections:
        raise PlanError("No outputs")
    groups = [expression(item) for item in _list(plan, "group", 8)]
    orders = []
    for item in _list(plan, "order", 8):
        if not isinstance(item, dict) or set(item) != {"expr", "desc"} or type(item["desc"]) is not bool:
            raise PlanError("Invalid order specification")
        orders.append(exp.Ordered(this=expression(item["expr"]), desc=item["desc"], nulls_first=False))
    result_expressions = [(f"/{slot}/{index}/expr", item.this) for slot, items in (
        ("project", projections), ("order", orders)) for index, item in enumerate(items)]
    if groups or any(item.find(exp.AggFunc) for _, item in result_expressions):
        for path, item in result_expressions:
            if item in groups:
                continue
            if any(not column.find_ancestor(exp.AggFunc) for column in item.find_all(exp.Column)):
                raise PlanError("An output or order expression escapes the grouping grain", code="grain_mismatch", path=path)
    if any(group.find(exp.AggFunc) for group in groups):
        raise PlanError("Group expressions cannot aggregate")

    def predicate(item, resolve, path=None):
        if (recovery and isinstance(item, list) and len(item) == 3 and item[0] == "in_ci"):
            _, field, values = item
            if (not isinstance(field, str) or not isinstance(values, list) or not 1 <= len(values) <= 20
                    or any(not isinstance(value, str) or not value.strip() or not _present(value, supplied)
                           for value in values)):
                raise PlanError("Every category requires request or clarification evidence")
            if field not in catalog.fields or catalog.fields[field].kind not in ("TEXT", "JSON_TEXT"):
                raise PlanError("Case-insensitive membership needs an evidenced text field")
            return exp.In(this=exp.Lower(this=resolve(field)),
                          expressions=[exp.Literal.string(value.lower()) for value in values])
        if (not isinstance(item, list) or len(item) != 3 or not isinstance(item[0], str)
                or item[0] not in _COMPARE or type(item[2]) not in (str, int, float)):
            raise PlanError("Invalid population predicate")
        op, field, value = item
        # A proposed literal must be in the request or clarification, even when it exists in the database.
        if (type(value) is float and not isfinite(value)) or not _present(value, supplied):
            raise PlanError(f"Unresolved population cutoff for {str(field)[:100]}: {str(value)[:80]!r} has no request source",
                            code="unbound_literal", path=path)
        left = resolve(field)
        right = exp.Literal.string(value) if isinstance(value, str) else exp.Literal.number(value)
        return _COMPARE[op](this=left, expression=right)

    predicates = [predicate(item, expression, f"/where/{index}/2") for index, item in enumerate(_list(plan, "where", 12))]
    for item in _list(plan, "complete", 12):
        predicates.append(exp.Not(this=exp.Is(this=expression(item), expression=exp.Null())))
    if any(predicate.find(exp.AggFunc) for predicate in predicates):
        raise PlanError("Population filters cannot contain aggregates")
    for relation in _list(plan, "exists", 6) if recovery else ():
        if not isinstance(relation, dict) or set(relation) != {"from", "where"} or not isinstance(relation["from"], str):
            raise PlanError("An existence filter needs one relation and its predicates")
        child = relation["from"]
        allowed_edges = [edge for edge in catalog.joins if edge.left[0] == child and edge.right[0] == root]
        if child in active or len(allowed_edges) != 1 or not relation["where"]:
            raise PlanError("An existence filter needs a unique child-to-root link and a condition")
        edge = allowed_edges[0]
        conditions = [predicate(item, lambda value: _expression(value, catalog, {child}, authority, recovery=True)[0])
                      for item in _list(relation, "where", 12)]
        if any(condition.find(exp.AggFunc) for condition in conditions):
            raise PlanError("Existence filters cannot aggregate")
        predicate_key = exp.EQ(this=_column(*edge.left), expression=_column(*edge.right))
        subquery = exp.select(exp.Literal.number(1)).from_(exp.Table(this=_identifier(child)))
        predicates.append(exp.Exists(this=subquery.where(exp.and_(predicate_key, *conditions))))
    statement = statement.select(*projections)
    if predicates or uniqueness_checks:
        statement = statement.where(exp.and_(*predicates, *uniqueness_checks))
    if groups:
        statement = statement.group_by(*groups)
    if orders:
        statement = statement.order_by(*orders)
    limit = plan.get("limit")
    if limit is not None:
        singular = limit == 1 and orders and re.search(r"\b(?:which|highest|lowest|most|least|top one)\b", supplied, re.I)
        if type(limit) is not int or not 1 <= limit <= 10000 or not (singular or _present(limit, supplied)):
            raise PlanError("Limit has no request source", code="unbound_limit", path="/limit")
        statement = statement.limit(limit)
    return statement.sql(dialect="postgres")
