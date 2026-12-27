# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Check new enum filters against the paid catalog and a P1 clarification."""

import re
from collections import Counter
from collections.abc import Mapping

from sqlglot import exp, parse
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.normalize_identifiers import normalize_identifiers
from sqlglot.optimizer.scope import Scope, build_scope

from .bird_missing_formula import mentions_term

_DOMAIN = re.compile(r"(?:^|[.\n])\s*Possible values\s*:\s*([^\n]+)", re.I)
_SIMPLE_LABEL = re.compile(r"\w[\w /-]*")
_OPEN_LIST = re.compile(r"\b(?:etc|e\.g|or|and|others|such as|for example|include|may)\b|\.\.\.", re.I)
_DIALECT = "postgres"
_CUSTOM_OUTPUT = re.compile(
    r"\b((?:site[- ]specific|organi[sz]ation[- ]specific|business[- ]defined|custom) "
    r"((?:[a-z][a-z-]* ){0,3}(?:label|category|classification|score|index|band)))\b", re.I,
)


def _words(text):
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def clarification_for_unmapped_output(question, sql, glossary):
    """Find a custom output backed solely by a renamed stored column."""
    outputs = list(_CUSTOM_OUTPUT.finditer(question))
    if len(outputs) != 1 or len(sql) > 16000:
        return None
    phrase, name = outputs[0].groups()
    full, short = _words(phrase), _words(name)
    if any(mentions_term(_words(text), short) for entry in glossary["terms"]
           for text in (entry["term"], entry["definition"]) if isinstance(text, str)):
        return None
    try:
        statements = parse(sql, dialect=_DIALECT)
    except (SqlglotError, RecursionError):
        return None
    if len(statements) != 1 or not isinstance(statements[0], exp.Select) or statements[0].args.get("with_"):
        return None
    projected = [part for part in statements[0].expressions
                 if isinstance(part, exp.Alias) and _words(part.alias) in {full, short}]
    if len(projected) != 1 or not isinstance(projected[0].this, exp.Column):
        return None
    source = _words(projected[0].this.name)
    if source in {full, short} or mentions_term(_words(question), source):
        return None
    return f"What definition or calculation should I use for the {phrase} in this request?"


def _declared_values(definition):
    match = _DOMAIN.search(definition)
    if not match:
        return ()
    text = re.split(r"\.(?=\s|$)", match[1], maxsplit=1)[0].strip()
    if _OPEN_LIST.search(text):
        return ()
    values = tuple(value.strip().strip("'\"`").strip() for value in text.split(","))
    if len(values) < 2 or not all(_SIMPLE_LABEL.fullmatch(value) for value in values):
        return ()
    return values


def _field_domains(column_meanings):
    domains = {}

    def add_fields(field, description):
        if isinstance(description, Mapping):
            for name, child in description.items():
                if isinstance(name, str) and name:
                    add_fields((*field, name), child)
        elif isinstance(description, str):
            values = _declared_values(description)
            if values:
                # Exclude relations that collide when the catalog contains several datasets.
                domains[field] = values if field not in domains else ()

    for physical_name, definition in column_meanings.items():
        if not isinstance(physical_name, str):
            continue
        parts = physical_name.split("|")
        if len(parts) != 3 or not all(parts):
            continue
        field = tuple(parts[1:])
        if isinstance(definition, Mapping):
            add_fields(field, definition.get("column_meaning"))
            add_fields(field, definition.get("fields_meaning"))
        else:
            add_fields(field, definition)
    return domains


def _field_reference(node, sources):
    node = node.unnest()
    if isinstance(node, (exp.Lower, exp.Upper)):
        return _field_reference(node.this, sources)
    if type(node) is exp.Cast and node.to.is_type(exp.DataType.Type.TEXT):
        return _field_reference(node.this, sources)
    if isinstance(node, (exp.JSONExtractScalar, exp.JSONExtract)):
        path = node.expression
        if not isinstance(path, exp.JSONPath):
            return None
        keys = path.expressions[1:]
        if not keys or not all(isinstance(part, exp.JSONPathKey) and isinstance(part.this, str) for part in keys):
            return None
        base = _field_reference(node.this, sources)
        return (*base, *(part.this for part in keys)) if base else None
    if isinstance(node, exp.JSONBExtractScalar):
        path = node.expression
        if not _is_string(path) or not re.fullmatch(r"\{[\w-]+(?:,[\w-]+)*\}", path.this):
            return None
        base = _field_reference(node.this, sources)
        return (*base, *path.this[1:-1].split(",")) if base else None
    if isinstance(node, exp.Anonymous) and node.name.casefold() in {"json_extract_path_text", "jsonb_extract_path_text"}:
        if len(node.expressions) < 2:
            return None
        root, *keys = node.expressions
        base = _field_reference(root, sources)
        return (*base, *(part.this for part in keys)) if base and all(map(_is_string, keys)) else None
    if not isinstance(node, exp.Column) or node.db or node.catalog or not isinstance(node.this, exp.Identifier):
        return None
    if node.table:
        source = sources.get(node.table)
    else:
        source = next(iter(sources.values())) if len(sources) == 1 else None
    if isinstance(source, exp.Table) and source.parts == [source.this] and isinstance(source.this, exp.Identifier):
        alias = source.args.get("alias")
        if alias is None or not alias.args.get("columns"):
            return source.name, node.name
    return None


def _is_string(node):
    return isinstance(node, exp.Literal) and node.is_string


def _enum_filter(predicate, sources):
    predicate = predicate.unnest()
    if isinstance(predicate, exp.EQ):
        left, right = predicate.this, predicate.expression
        if _is_string(left):
            left, right = right, left
        values = (right,)
    elif isinstance(predicate, exp.In) and not any(
        predicate.args.get(key) is not None for key in ("query", "unnest", "field")
    ):
        left, values = predicate.this, predicate.expressions
    elif isinstance(predicate, exp.Or):
        # A disjunction is an enum list only when every arm uses the same expression.
        arms = [_enum_filter(arm, sources) for arm in predicate.flatten()]
        if arms and all(arm and arm[0] == arms[0][0] and arm[1] == arms[0][1] for arm in arms):
            return arms[0][0], arms[0][1], tuple(value for arm in arms for value in arm[2])
        return None
    else:
        return None
    if values and all(map(_is_string, values)):
        field = _field_reference(left, sources)
        if field:
            return field, left.unnest(), tuple(value.this for value in values)
    return None


def _positive_enum_filters(sql):
    if not isinstance(sql, str) or not sql.strip() or len(sql) > 16000:
        return None
    statements = parse(sql, dialect=_DIALECT)
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        return None
    query = normalize_identifiers(statements[0], dialect=_DIALECT)
    root = build_scope(query)
    if root is None:
        return None
    pending, visited = [root], set()
    result = []
    while pending:
        scope = pending.pop()
        if scope in visited or not isinstance(scope.expression, exp.Select):
            continue
        visited.add(scope)
        sources = {alias: source for alias, (_, source) in scope.selected_sources.items()}
        pending.extend(source for source in sources.values() if isinstance(source, Scope))
        where = scope.expression.args.get("where")
        if not where:
            continue
        condition = where.this.unnest()
        predicates = condition.flatten() if isinstance(condition, exp.And) else (condition,)
        for predicate in predicates:
            found = _enum_filter(predicate, sources)
            if found:
                field, _, values = found
                result.append((field, values))
    return result


def _mentioned(value, clarification):
    return bool(re.search(r"(?<!\w)" + re.escape(value) + r"(?!\w)", clarification, re.I))


def _exclusive_literals(field, values, clarification):
    name = re.escape(field[-1]).replace("_", "[_ ]")
    prefix = rf"(?<!\w){name}\s+(?:is|equals|=)\s+(?:exactly|only)\s+"
    quote = r"(?P<quote>['\"`]?)"
    end = r"(?P=quote)(?!\w|\s*(?:[,/]|or\b|and\b))"
    return tuple(value for value in values if re.search(prefix + quote + re.escape(value) + end, clarification, re.I))


def review_clarification_predicates(sql, column_meanings, clarification, *, prior_sql=""):
    """Return JSON-safe findings for new positive enum filters after a pertinent P1 reply.

    The caller selects the fresh, pertinent reply and passes the digest-verified
    paid column mapping. Out-of-domain values contradict a declared field domain.
    Unconfirmed alternatives are feedback for review because a reply can paraphrase
    a catalog label. An empty result means that this check has no finding.
    """
    if not isinstance(column_meanings, Mapping) or not isinstance(clarification, str) or not clarification.strip():
        return ()
    try:
        domains = _field_domains(column_meanings)
        if not domains:
            return ()
        revised = _positive_enum_filters(sql)
        previous = _positive_enum_filters(prior_sql) if prior_sql else ()
    except (SqlglotError, RecursionError):
        return ()
    if revised is None or previous is None:
        return ()
    known = {(field, value.casefold()) for field, values in previous for value in values}
    field_names = Counter(field[-1].casefold() for field, values in domains.items() if values)
    findings = []
    for field, values in revised:
        declared = domains.get(field)
        if not declared:
            continue
        exclusive = _exclusive_literals(field, declared, clarification) if field_names[field[-1].casefold()] == 1 else ()
        mentioned = exclusive or tuple(value for value in declared if _mentioned(value, clarification))
        if not mentioned and not any(_mentioned(value, clarification) for value in values):
            continue
        declared_names = {value.casefold() for value in declared}
        mentioned_names = {value.casefold() for value in mentioned}
        new_values = tuple(dict.fromkeys(value for value in values if (field, value.casefold()) not in known))
        outside = tuple(value for value in new_values if value.casefold() not in declared_names)
        widening = ()
        if any(value.casefold() in mentioned_names for value in values):
            widening = tuple(value for value in new_values if value.casefold() in declared_names - mentioned_names)
        for reason, problems in (("enum_outside_declared_domain", outside), ("enum_alternative_not_confirmed", widening)):
            if problems:
                finding = {"reason": reason, "field": list(field), "values": list(problems),
                           "declared_values": list(declared), "clarification_values": list(mentioned)}
                if finding not in findings:
                    findings.append(finding)
    return tuple(findings)


def clarification_for_enum_conflict(findings, reply):
    """Ask for authoritative categories when a draft mixes invalid and unconfirmed values."""
    alternatives = {tuple(item["field"]) for item in findings
                    if item["reason"] == "enum_alternative_not_confirmed"}
    for item in findings:
        field = tuple(item["field"])
        if item["reason"] != "enum_outside_declared_domain" or field not in alternatives:
            continue
        declared = item["declared_values"]
        if not _exclusive_literals(field, declared, reply):
            labels = ", ".join(declared)
            name = ".".join(field[:2]) + ("/" + "/".join(field[2:]) if len(field) > 2 else "")
            return f"Which exact documented values of {name} should be included: {labels}?"
    return None


def _where_snapshot(sql, targets):
    """Keep structural identity outside the reported positive WHERE predicates."""
    statements = parse(sql, dialect=_DIALECT)
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        return None
    query = normalize_identifiers(statements[0], dialect=_DIALECT)
    scope = build_scope(query)
    if scope is None or query.args.get("with_") or query.find(exp.Subquery):
        return None
    sources = {alias: source for alias, (_, source) in scope.selected_sources.items()}
    if any(not isinstance(source, exp.Table) for source in sources.values()):
        return None
    if len({source.name for source in sources.values()}) != len(sources):
        return None
    where = query.args.get("where")
    condition = where.this.unnest() if where else None
    predicates = condition.flatten() if isinstance(condition, exp.And) else (() if condition is None else (condition,))
    unchanged, changed = Counter(), {}
    for predicate in predicates:
        found = _enum_filter(predicate, sources)
        if not found or found[0] not in targets:
            unchanged[predicate.unnest().sql(dialect=_DIALECT)] += 1
            continue
        field, expression, values = found
        if field in changed or not isinstance(predicate.unnest(), (exp.EQ, exp.In)):
            return None
        changed[field] = (expression, set(values))
    query.set("where", None)
    return query, unchanged, changed


def verified_clarification_revision(original, alternative, column_meanings, clarification, findings, *, prior_sql):
    """Select a conservative narrowing driven by a catalog finding and an exact reply."""
    if not findings or not alternative or len(alternative) > 16000:
        return False
    targets = {tuple(finding["field"]) for finding in findings}
    try:
        before = _where_snapshot(original, targets)
        after = _where_snapshot(alternative, targets)
        prior_filters = _positive_enum_filters(prior_sql)
        field_names = Counter(field[-1].casefold() for field, values in _field_domains(column_meanings).items() if values)
    except (SqlglotError, RecursionError):
        return False
    if before is None or after is None or prior_filters is None or before[:2] != after[:2]:
        return False
    existing, proposed = before[2], after[2]
    if set(existing) != targets or not proposed or not set(proposed) <= targets:
        return False
    prev_fields = {field for field, _ in prior_filters}
    for field in targets:
        expression, values = existing[field]
        related = [item for item in findings if tuple(item["field"]) == field]
        outside = {value for item in related if item["reason"] == "enum_outside_declared_domain"
                   for value in item["values"]}
        unsupported = {value for item in related for value in item["values"]}
        affirmed = set(related[0]["clarification_values"])
        if field not in proposed:
            if field in prev_fields or values != outside or affirmed:
                return False
            continue
        new_expression, new_values = proposed[field]
        if new_expression != expression or new_values != values - unsupported:
            return False
        if unsupported - outside and (field_names[field[-1].casefold()] != 1
                                      or not _exclusive_literals(field, new_values, clarification)):
            return False
    return not review_clarification_predicates(alternative, column_meanings, clarification, prior_sql=prior_sql)
