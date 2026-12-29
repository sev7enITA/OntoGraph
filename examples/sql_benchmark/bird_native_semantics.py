# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Deterministic evidence checks for native PostgreSQL proposals."""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
import re
import unicodedata

from sqlglot import exp, parse_one
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import Scope, traverse_scope

from .bird_identifiers import physical_identifiers
from .bird_interact import readonly_query
from .bird_intent_language import _request_tokens
from .bird_plan_sql import _present


# Business documents explicitly referenced as external authority. The document name is
# bound independently of a model claim and outside quoted examples or category values.
_SOURCE = re.compile(
    r"\b(?:from|under|according to|pursuant to|in accordance with|secondo|ai sensi di|"
    r"previst[oa] da[ll]*|conformemente a|selon|conformement a|en vertu d[eul]*|segun|gemaess)\s+"
    r"[^,;.!?\n]{0,80}?\b(?:signed|ratified|binding|firmat[oa]|sottoscritt[oa]|signe|signee|"
    r"ratifie|ratifiee|firmado|firmada|unterzeichnet\w*)\s+"
    r"(?P<document>(?:[\w-]+\s+){0,5}?(?:rider|agreement|protocol|policy|directive|contract|"
    r"accordo|contratto|appendice|protocollo|convention|accord|contrat|protocole|"
    r"acuerdo|contrato|vereinbarung|vertrag))\b", re.I,
)

# Compiled syntax and identifier scope do not authorize user-defined functions.
_FUNCTIONS = frozenset({
    "AND", "OR", "NOT", "EXISTS", "CAST", "TRY_CAST", "COUNT", "SUM", "AVG", "MIN", "MAX",
    "COALESCE", "NULLIF", "CASE", "IF", "ABS", "ROUND", "CEIL", "FLOOR", "POWER", "SQRT",
    "UPPER", "LOWER", "TRIM", "LENGTH", "SUBSTRING", "CONCAT", "EXTRACT", "DATE_TRUNC",
    "ROW_NUMBER", "RANK", "DENSE_RANK", "LAG", "LEAD", "FIRST_VALUE", "LAST_VALUE",
})
# These findings are based on explicit shape or grounded field bindings. A generic
# "how many" hint alone cannot distinguish counting rows from summing carton counts.
_HARD_FINDINGS = frozenset({
    "projection_width", "projection_columns", "requested_order", "output_grain", "requested_population",
    "scalar_aggregate", "count_recorded_attribute", "retain_unlinked_rows",
    "recorded_count_population", "shared_complete_rows", "column_count_used_as_row_limit",
})
_CATEGORY_WORDING = {
    "sailed": (r"went ahead", r"actually sail\w*", r"reellement effectue\w*", r"effettivamente partit\w*", r"a eu lieu"),
    "cancelled": (r"cancellat\w*", r"annul\w*", r"canceled", r"cancelad\w*", r"ausgefall\w*"),
    "labor": (r"labour", r"main[- ]d['’ ]oeuvre", r"manodopera", r"mano de obra", r"arbeitskosten"),
}
_MONTHS = (
    "january gennaio janvier enero januar", "february febbraio fevrier febrero februar", "march marzo mars marz",
    "april aprile avril abril", "may maggio mai mayo", "june giugno juin junio juni",
    "july luglio juillet julio juli", "august agosto aout", "september settembre septembre septiembre",
    "october ottobre octobre octubre oktober", "november novembre noviembre",
    "december dicembre decembre diciembre dezember",
)
_MONTH = {word: index for index, terms in enumerate(_MONTHS, 1) for word in terms.split()}
_DAY = r"(?:[12]?\d|3[01])(?:st|nd|rd|th|er|°|º)?"
_CALENDAR = re.compile(
    rf"\b(?:(?P<first>{_DAY})\s+(?:au|al|to|bis|a)\s+)?(?:(?P<day>{_DAY})\s+)?"
    rf"(?P<month>{'|'.join(_MONTH)})\b(?:\s+(?P<after>{_DAY})(?=,?\s+\d{{4}}\b))?[,]?\s+"
    r"(?P<year>[12]\d{3})\b"
)
_NUMBERS = {
    0: r"zero|none|aucun\w*|nessun\w*",
    1: r"one|uno|une", 2: r"two|due|deux", 3: r"three|tre|trois", 4: r"four|quattro|quatre",
    5: r"five|cinque|cinq", 6: r"six|sei", 7: r"seven|sette|sept", 8: r"eight|otto|huit",
    9: r"nine|nove|neuf", 10: r"ten|dieci|dix|diez|zehn",
}
_PREDICATES = (exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.Like, exp.ILike, exp.In, exp.Between)
_OPS = {"eq": exp.EQ, "gt": exp.GT, "ge": exp.GTE, "lt": exp.LT, "le": exp.LTE}
# Unary state operators. Only the predicate compiler binds these to an actual field.
_NULL_STATE = re.compile(r"(?P<field>.+?) is (?P<neg>not )?(?P<state>null|absent|missing|recorded|present)$")
_NULL_CUE = re.compile(r"\b(?:null|absent|missing|recorded|present|numeric|unavailable|no\s+\w+\s+date|"
                       r"registrat\w*|mancant\w*|numeric\w*|aucun\w*|enregistr\w*|"
                       r"ausent\w*|fehlend\w*)\b", re.I)


@dataclass(frozen=True)
class NativeEvidence:
    sql: str | None
    tree: exp.Query | None
    gates: tuple[str, ...]
    reason: str | None = None


def _fold(text):
    text = text.casefold().replace("œ", "oe").replace("ä", "ae").replace("ß", "ss")
    return "".join(char for char in unicodedata.normalize("NFKD", text) if not unicodedata.combining(char))


def _normalize(text):
    return " ".join(re.findall(r"[^\W_]+", _fold(text)))


def _unquoted(request):
    _, _, spans = _request_tokens(request)
    return "".join(" " if any(start <= index < end for start, end in spans) else char
                   for index, char in enumerate(request))


def required_authority(request, definitions):
    """Match explicit source references to versioned, machine-checkable paid authority."""
    matches = tuple(_SOURCE.finditer(_fold(_unquoted(request))))
    required = {_normalize(match["document"]) for match in matches}
    external = re.search(r"\b(?:our|the) (?:signed )?([\w-]+(?: (?!the |our )[\w-]+){0,3} "
                         r"(?:agreement|policy|contract|rider|protocol))\b", _fold(_unquoted(request)))
    if external and not required:
        required.add(_normalize(external[1]))
    if not required:
        return None, ()
    resolved = {}
    for entry in definitions:
        authority = entry.get("authority") if isinstance(entry, dict) else None
        if not isinstance(authority, dict):
            continue
        name, version, predicates = (authority.get(key) for key in ("document", "version", "predicates"))
        if (isinstance(name, str) and isinstance(version, str) and version.strip()
                and authority.get("status") == "active" and isinstance(predicates, list) and predicates):
            key = _normalize(name)
            if key not in required:
                continue
            if (authority.get("applicable", True) is not True
                    or any(key in authority for key in ("expires", "effective_from", "effective_until", "scope"))):
                return "missing_authority", ()
            if key in resolved and resolved[key] != authority:
                return "conflicting_authority", ()
            resolved[key] = authority
    if not required <= resolved.keys():
        return "missing_authority", ()
    predicates = tuple(predicate for name in sorted(required) for predicate in resolved[name]["predicates"])
    return None, predicates


def _calendar_literals(request):
    dates, months = set(), set()
    for match in _CALENDAR.finditer(_fold(request).replace("märz", "marz").replace("maerz", "marz")):
        year, month = int(match["year"]), _MONTH[match["month"]]
        months.add(month)
        days = [int(re.match(r"\d+", raw)[0]) for raw in (
            match["first"], match["day"], match["after"]) if raw]
        limit = monthrange(year, month)[1]
        dates.update(date(year, month, day).isoformat() for day in days if 1 <= day <= limit)
        if not days:
            dates.update((date(year, month, 1).isoformat(), date(year, month, limit).isoformat()))
            if year < 9999 or month < 12:
                dates.add(date(year + int(month == 12), month % 12 + 1, 1).isoformat())
    return dates, months


def _literal_support(literal, predicate, request, glossary, dates, months):
    value = literal.this
    numeric_text = re.fullmatch(r"[+-]?\d+(?:\.\d+)?", value)
    midnight_date, suffix = value[:10], value[10:]
    parent = literal.parent
    if ((not numeric_text and _present(value, request)) or value in dates
            or (midnight_date in dates and suffix == " 00:00:00" and isinstance(parent, exp.Cast)
                and parent.to.sql(dialect="postgres") == "TIMESTAMP")):
        return True
    folded = _fold(request)
    if value in _CATEGORY_WORDING and any(re.search(rf"\b(?:{pattern})\b", folded)
                                          for pattern in _CATEGORY_WORDING[value]):
        return True
    # A pinned glossary may document exact enum labels under a physical field.
    for term in glossary.get("terms", ()):
        rule = term.get("value_binding")
        if not isinstance(rule, dict) or rule.get("value") != value:
            continue
        fields = {f"{column.table}.{column.name}" for column in predicate.find_all(exp.Column)}
        if fields.intersection(term.get("columns", ())) and any(
                isinstance(alias, str) and alias and _present(alias, request) for alias in term.get("aliases", ())):
            return True
    if not numeric_text:
        return False
    numeric = Decimal(value)
    if any(numeric == Decimal(token.replace(",", ".")) for token in
           re.findall(r"(?<![\w.,+-])[+-]?\d+(?:[.,]\d+)?(?!\w|[.,]\d)", request)):
        return True
    if (numeric == 0 and isinstance(predicate, exp.GT) and isinstance(predicate.this, exp.Count)
            and predicate.expression is literal and predicate.find_ancestor(exp.Having)
            and re.search(r"\b(?:at least one|almeno un[ao]?|au moins un[e]?|al menos un[ao]?|"
                          r"mindestens ein(?:e|en)?)\b", _fold(_unquoted(request)))):
        return True
    if any(numeric == n and re.search(rf"\b(?:{terms})\b", folded) for n, terms in _NUMBERS.items()):
        return True
    extract = predicate.find(exp.Extract)
    return bool(extract and extract.this.name.casefold() == "month" and numeric in months)


def documented_population(request, catalog, relation):
    """Bind the requested operational outcome to its paid categorical definition."""
    if not re.search(r"\bcompleted sailings?\b", _fold(_unquoted(request))):
        return ()
    fields = [field.reference for field in catalog.fields.values()
              if field.table == relation and not field.path
              and re.search(r"\beither sailed or cancel(?:l)?ed\b", _fold(field.meaning))]
    return ({"op": "eq", "field": fields[0], "value": "sailed"},) if len(fields) == 1 else ()


def _filter_literals(tree):
    for predicate in tree.find_all(*_PREDICATES):
        if not predicate.find_ancestor(exp.Where, exp.Having, exp.Join, exp.Filter):
            continue
        for literal in predicate.find_all(exp.Literal):
            if (literal.find_ancestor(*_PREDICATES) is predicate
                    and literal.find_ancestor(exp.Query) is predicate.find_ancestor(exp.Query)):
                yield predicate, literal


def _conjuncts(node):
    if isinstance(node, exp.Paren):
        yield from _conjuncts(node.this)
    elif isinstance(node, exp.And):
        yield from _conjuncts(node.this)
        yield from _conjuncts(node.expression)
    else:
        yield node


def _null_propagates(node, column):
    if isinstance(node, exp.Column):
        return node == column
    if isinstance(node, (exp.Paren, exp.Cast)):
        return _null_propagates(node.this, column)
    if isinstance(node, exp.Extract):
        return _null_propagates(node.expression, column)
    if isinstance(node, (exp.Add, exp.Sub, exp.Mul, exp.Div)):
        return _null_propagates(node.this, column) or _null_propagates(node.expression, column)
    return False


def _redundant_nonnull(check, clause):
    """An ANDed strict comparison already rejects a NULL on its own operands."""
    term = check
    while isinstance(term.parent, exp.Paren):
        term = term.parent
    if not check.args.get("negate") and isinstance(term.parent, exp.Not):
        term = term.parent
    elif not check.args.get("negate"):
        return False
    if not isinstance(check.this, exp.Column):
        return False
    root = clause.args.get("on") if isinstance(clause, exp.Join) else clause.this
    terms = tuple(_conjuncts(root))
    if not any(item is term or item is check for item in terms):
        return False
    for term in terms:
        if isinstance(term, (exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE)) and (
                _null_propagates(term.this, check.this) or _null_propagates(term.expression, check.this)):
            return True
        if isinstance(term, (exp.Between, exp.In)) and _null_propagates(term.this, check.this):
            return True
    return False


def _reference(scope, column):
    selected = scope.selected_sources.get(column.table)
    source = selected[1] if selected else None
    return f"{source.name}.{column.name}" if isinstance(source, exp.Table) else None


def _authority_applied(tree, predicates):
    root = tree.args.get("where")
    if not root or root.find(exp.Or, exp.Not):
        return False
    scope = next((scope for scope in traverse_scope(tree) if scope.expression is tree), None)
    if scope is None:
        return False
    actual = set()
    for op, cls in _OPS.items():
        for predicate in root.find_all(cls):
            if (predicate.find_ancestor(exp.Where) is root and isinstance(predicate.this, exp.Column)
                    and isinstance(predicate.expression, exp.Literal)):
                actual.add((op, _reference(scope, predicate.this), predicate.expression.this))
    return all(isinstance(item, dict) and set(item) == {"op", "field", "value"}
               and all(type(value) in (str, int, float) for value in item.values())
               and (item["op"], item["field"], str(item["value"])) in actual for item in predicates)


def _authority_literal(predicate, literal, scopes, authority):
    if not authority or literal is not predicate.expression or not isinstance(predicate.this, exp.Column):
        return False
    key = next((name for name, cls in _OPS.items() if isinstance(predicate, cls)), None)
    ref = next((_reference(scope, predicate.this) for scope in scopes
                if any(column is predicate.this for column in scope.columns)), None)
    return any(item["op"] == key and item["field"] == ref and str(item["value"]) == literal.this
               for item in authority)


def validate_native(sql, *, request, catalog, grants, glossary, contract, predicates=(), population=(),
                    clarification=None):
    if not readonly_query(sql):
        return NativeEvidence(None, None, (), "read_only_query_required")
    physical = {field.reference: field for field in catalog.fields.values()
                if not field.path and field.reference in grants}
    schema = {}
    for field in physical.values():
        schema.setdefault(field.table, {})[field.column] = field.kind
    statement = physical_identifiers(sql, tuple(grants))
    try:
        tree = parse_one(statement, read="postgres")
        if tree.find(exp.DDL, exp.DML, exp.Parameter, exp.Placeholder, exp.Dot):
            return NativeEvidence(None, None, (), "unsupported_expression")
        if any(isinstance(func, exp.Anonymous) or func.sql_name() not in _FUNCTIONS
               for func in tree.find_all(exp.Func)):
            return NativeEvidence(None, None, (), "function_outside_approved_sql")
        if any(not isinstance(node.parent, exp.Count) for node in tree.find_all(exp.Star)):
            return NativeEvidence(None, None, (), "unscoped_star")
        scoped = qualify(tree.copy(), dialect="postgres", schema=schema, validate_qualify_columns=True)
        for scope in traverse_scope(scoped):
            for _, source in scope.selected_sources.values():
                if isinstance(source, Scope):
                    # Derived tables still undergo their own column checks below.
                    if source.scope_type.name == "UDTF":
                        return NativeEvidence(None, None, (), "unscoped_source")
                elif (not isinstance(source, exp.Table) or not isinstance(source.this, exp.Identifier)
                      or source.catalog or source.db not in ("", "public") or source.name not in schema):
                    return NativeEvidence(None, None, (), "unscoped_source")
            for column in scope.columns:
                reference = _reference(scope, column)
                if reference is not None and reference not in grants:
                    return NativeEvidence(None, None, (), "unscoped_column")
    except (SqlglotError, ValueError, RecursionError):
        return NativeEvidence(None, None, (), "unresolved_sql_scope")
    gates = ("read_only", "qualified_catalog_scope")
    review = contract.review(statement)
    anchor = next((item["code"] for item in review["findings"] if item["code"] in _HARD_FINDINGS), None)
    if anchor:
        return NativeEvidence(None, None, gates, anchor)
    if predicates and not _authority_applied(scoped, predicates):
        return NativeEvidence(None, None, gates, "authority_predicates_unbound")
    if population and not _authority_applied(scoped, population):
        return NativeEvidence(None, None, gates, "documented_population_unbound")
    dates, months = _calendar_literals(request)
    scopes = traverse_scope(scoped)
    for predicate, value in _filter_literals(scoped):
        if (_authority_literal(predicate, value, scopes, predicates + population)
                or clarification == value.this
                or _literal_support(value, predicate, request, glossary, dates, months)):
            continue
        return NativeEvidence(None, None, gates, "filter_without_request_evidence")
    if not _NULL_CUE.search(_fold(_unquoted(request))):
        for check in scoped.find_all(exp.Is):
            clause = check.find_ancestor(exp.Where, exp.Having, exp.Join, exp.Filter)
            if clause and isinstance(check.expression, exp.Null) and not _redundant_nonnull(check, clause):
                return NativeEvidence(None, None, gates, "null_filter_without_request_evidence")
    return NativeEvidence(statement, scoped, gates + ("response_contract", "authority", "predicate_evidence"))
