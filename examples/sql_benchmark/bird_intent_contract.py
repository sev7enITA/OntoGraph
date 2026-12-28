# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Bind narrow first-SQL obligations to request spans and authorized catalog fields."""

from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
import re

from .bird_intent_language import _catalog_phrases, _matches, _request_tokens, _words
from .bird_plan_sql import _present


_GRAIN = re.compile(r"\b(?:for each|one row per|group(?:ed)? by|per(?: ogni| ciascun[ao]?)?|"
                    r"pour chaque|une ligne par|group(?:é|ée) par|par)\s+(?:(?:the|each|il|la|le)\s+|l[’'])?", re.I)
_ROW_CAP = re.compile(r"\b(?:top|bottom|limit|first|last|highest|lowest|primi?|ultimi?|"
                      r"massimo di|au plus|premi[eè]r(?:e|s|es)?|derni[eè]r(?:e|s|es)?|"
                      r"(?:only|just) one|(?:solo|soltanto) un[ao]?|(?:seulement|uniquement) un[e]?|"
                      r"(?:exactly|esattamente|exactement)\s+\d+\s+(?:rows?|righe|lignes?))\b", re.I)
_ORDER = re.compile(r"\b(?:order(?:ed)? by|sort(?:ed)? by|ascend(?:ing)?|descend(?:ing)?|alphabetical|"
                    r"ordina|ordinati|crescente|decrescente|tri(?:ez|é|er) par|croissant|décroissant)\b", re.I)
_COUNT = re.compile(r"\b(?:number of|how many|count of|numero di|quante|quanti|nombre d[e’']|combien de)\b", re.I)
_AGGREGATE_OF_COUNT = re.compile(r"\b(?:average|mean|median|minimum|maximum|media|mediana|moyenne|médiane)\b", re.I)
_NULL = re.compile(r"\b(?:non[-\s]+null|not\s+null)\b", re.I)
_RECORDED = re.compile(r"\b(?:only\b[^.!?;]{0,80}\brecorded|"
                       r"solo\b[^.!?;]{0,80}\bregistrat[oa]|uniquement\b[^.!?;]{0,80}\benregistré)\b", re.I)
_ENUM = re.compile(r"\b(?:codes?|values?|literal|means|one of|periods? are)\b", re.I)
_EXCLUSIVE = re.compile(r"\b(?:or|ou|oppure|exclude|except|tranne|sauf|without|senza|sans|pas|versus|vs|"
                        r"example|esempio|exemple|rename|label|not(?!\s+null\b)|non(?![\s-]+null\b))\b", re.I)
_GRAIN_NEGATION = re.compile(r"\b(?:not|don[’']t|never|instead of|rather than|non|anziché|invece di|pas|sans|au lieu de)\b", re.I)
_DISJUNCTION = re.compile(r"\b(?:or|ou|oppure)\b", re.I)
_CODE = re.compile(r"\b[A-Z][A-Z0-9_]*\b")
_SQL_QUOTES = re.compile(r"'([A-Za-z0-9_]+|\d{4}-\d{2}-\d{2})'\Z")
_AGG = frozenset({"sum", "avg", "min", "max", "count"})
_DIMENSIONS = (
    ("venue", "teatro", "sede", "salle"),
    ("room", "sala", "salle"),
    ("district", "distretto", "quartiere"),
    ("species", "specie", "espèce"),
    ("station", "stazione"),
    ("collection", "collezione"),
)
_FORMS = tuple(frozenset(map(_words, terms)) for terms in _DIMENSIONS)
_NAME_NOISE = frozenset({"id", "code", "kg", "db", "cents", "kwh", "amount", "value"})
_COVERAGE_CUES = {"weight": {"weight", "peso", "poids"}, "refund": {"refund", "rimborso", "remboursement"}}


@dataclass(frozen=True)
class RequestObligations:
    grain: dict | None
    categories: tuple
    coverage: dict | None
    count: bool
    scalar_count: bool
    has_cap: bool
    has_order: bool

    def prompt(self):
        return {key: value for key, value in (("grain", self.grain), ("population", self.categories),
                                             ("non_null", self.coverage), ("count", self.count)) if value}


def _anchor(request, span, **values):
    return {**values, "span": list(span), "text": request[slice(*span)]}


def _requested_grain(request, catalog, glossary):
    vocabulary = defaultdict(set)
    for field, phrases, _ in _catalog_phrases(catalog, glossary):
        names = {_words(phrase.text) for phrase in phrases}
        variants = names.union(*(forms for forms in _FORMS if names & forms))
        for form in variants:
            vocabulary[form].add(field)

    matches = {}
    tokens, blocked, _ = _request_tokens(request)
    for form, span in _matches(request, tokens, blocked, vocabulary):
        marker = next((match for match in _GRAIN.finditer(request, 0, span[0]) if match.end() == span[0]), None)
        if marker is not None:
            prefix = re.split(r"[,.;?!]", request[:marker.start()])[-1]
            if not _GRAIN_NEGATION.search(prefix):
                matches.setdefault(span[0], []).append((span, vocabulary[form]))
    selected = {}
    for values in matches.values():
        span, fields = max(values, key=lambda match: match[0][1])
        if len(fields) != 1 or re.match(r"\s+(?:and|e|et|or|o|ou)\s+(?!the (?:total|sum|average|number)\b)", request[span[1]:], re.I):
            return None
        field = next(iter(fields))
        selected[field] = _anchor(request, span, field=field)
    return next(iter(selected.values())) if len(selected) == 1 else None


def _category_requests(request, catalog):
    values = defaultdict(set)
    for field in catalog.fields.values():
        if field.kind.startswith(("TEXT", "VARCHAR", "CHAR")) and _ENUM.search(field.meaning):
            for value in set(_CODE.findall(field.meaning)) - {"NULL", "SQL"}:
                values[value].add(field.reference)
    proposed = defaultdict(list)
    for token in _CODE.finditer(request):
        if len(values[token[0]]) == 1:
            field = next(iter(values[token[0]]))
            proposed[field].append(_anchor(request, token.span(), field=field, op="eq", value=token[0]))
    result = []
    for entries in proposed.values():
        if len({item["value"] for item in entries}) != 1:
            continue
        first = entries[0]
        clause = re.split(r"[.!?;]", request[:first["span"][0]])[-1]
        clause += re.split(r"[.!?;]", request[first["span"][0]:])[0]
        if not _EXCLUSIVE.search(clause):
            result.append(first)
    return tuple(result)


def _coverage_request(request, catalog):
    marks = list(_NULL.finditer(request)) + list(_RECORDED.finditer(request))
    matches = {}
    for mark in marks:
        start, end = max(0, mark.start() - 34), min(len(request), mark.end() + 34)
        if _DISJUNCTION.search(request[start:end]):
            continue
        words = set(_words(request[start:end]))
        specific, related = set(), set()
        for ref, field in catalog.fields.items():
            names = set(_words(field.path[-1] if field.path else field.column)) - _NAME_NOISE
            names |= {base for base in _COVERAGE_CUES if base in _words(field.meaning.split('.')[0])}
            if any(names.intersection({base}) and words.intersection(aliases) for base, aliases in _COVERAGE_CUES.items()):
                specific.add(ref)
            elif any(len(word) > 3 for word in words & names):
                related.add(ref)
        eligible = specific or related
        if len(eligible) == 1:
            field = next(iter(eligible))
            matches[field] = _anchor(request, mark.span(), field=field)
    return next(iter(matches.values())) if len(matches) == 1 else None


def request_obligations(request, catalog, glossary=None):
    grain = _requested_grain(request, catalog, glossary)
    count = bool(_COUNT.search(request)) and not _AGGREGATE_OF_COUNT.search(request)
    return RequestObligations(grain, _category_requests(request, catalog), _coverage_request(request, catalog),
                              count, count and not _GRAIN.search(request), bool(_ROW_CAP.search(request)),
                              bool(_ORDER.search(request)))


def _top_aggregate(expr):
    return isinstance(expr, list) and len(expr) == 2 and isinstance(expr[0], str) and expr[0] in _AGG


def revise_plan(plan, request, obligations):
    """Repair the bounded cases with direct evidence, leaving other proposals to the compiler."""
    project = plan.get("project")
    where = plan.get("where", [])
    groups = plan.get("group", [])
    order = plan.get("order", [])
    complete = plan.get("complete", [])
    if (not isinstance(project, list) or not project or not all(isinstance(item, dict) and set(item) == {"name", "expr"} for item in project)
            or not isinstance(where, list) or not all(isinstance(item, list) and len(item) == 3 for item in where)
            or not isinstance(groups, list) or not isinstance(order, list) or not isinstance(complete, list)):
        return plan, []
    result, edits = deepcopy(plan), []
    categories = {(item["field"], item["value"]): item for item in obligations.categories}
    for index, predicate in enumerate(result.get("where", [])):
        value = predicate[2]
        if (isinstance(predicate[1], str) and isinstance(value, str) and (token := _SQL_QUOTES.fullmatch(value))
                and (predicate[1], token[1]) in categories and _present(token[1], request)):
            predicate[2] = token[1]
            edits.append({"path": f"/where/{index}/2", "code": "literal_delimiters", "evidence": categories[predicate[1], token[1]]})

    aggregates = [item for item in result["project"] if _top_aggregate(item["expr"])]
    dimensions = [item for item in result["project"] if not _top_aggregate(item["expr"])]
    if obligations.grain and len(dimensions) == 1 and aggregates and isinstance(dimensions[0]["expr"], str) and len(groups) <= 1:
        field = obligations.grain["field"]
        dimension = dimensions[0]
        matching_alias = (isinstance(dimension["name"], str) and _words(dimension["name"]) == _words(field.split(".", 1)[-1]))
        if (dimension["expr"] == field or not groups and matching_alias) and groups != [field]:
            dimensions[0]["expr"] = field
            result["group"] = [field]
            edits.append({"path": "/group", "code": "requested_grain", "evidence": obligations.grain})
        if not obligations.has_order and all(isinstance(item, dict) for item in order):
            kept = [item for item in order if item.get("expr") == field or _top_aggregate(item.get("expr"))]
            if kept != order:
                result["order"] = kept
                edits.append({"path": "/order", "code": "unrequested_order_outside_grain", "evidence": obligations.grain})

    for item in obligations.categories:
        if not any(pred[1] == item["field"] for pred in result.get("where", [])):
            result.setdefault("where", []).append(["eq", item["field"], item["value"]])
            edits.append({"path": "/where", "code": "documented_requested_category", "evidence": item})

    if obligations.coverage and (obligations.count or any(item["expr"][1] == obligations.coverage["field"] for item in aggregates)):
        field = obligations.coverage["field"]
        if field not in complete:
            result.setdefault("complete", []).append(field)
            edits.append({"path": "/complete", "code": "requested_non_null", "evidence": obligations.coverage})
        if obligations.count:
            predicates = result.get("where", [])
            retained = [item for item in predicates if not (item[1] == field and item[0] == "eq" and item[2] == 0
                                                           and not _present(0, request))]
            if retained != predicates:
                result["where"] = retained
                edits.append({"path": "/where", "code": "unsupported_zero_in_nonnull_count", "evidence": obligations.coverage})

    if obligations.count and len(aggregates) == 1:
        metric = aggregates[0]
        operand = metric["expr"][1]
        if metric["expr"][0] != "count" and (operand in result.get("complete", [])
                                               or any(item[1] == operand and item[0] == "eq" for item in result.get("where", []))):
            metric["expr"][0] = "count"
            edits.append({"path": "/project", "code": "requested_count_on_nonnull_operand"})
        if obligations.scalar_count and metric["expr"][0] == "count" and (dimensions or groups):
            result["project"] = aggregates
            result["group"] = []
            edits.append({"path": "/project", "code": "requested_scalar_count"})

    if result.get("limit") == 1 and (
            not result.get("group") and all(_top_aggregate(item["expr"]) for item in result["project"])
            or obligations.grain and result.get("group") == [obligations.grain["field"]] and not obligations.has_cap):
        del result["limit"]
        edits.append({"path": "/limit", "code": "scalar_limit_redundant" if not result.get("group")
                      else "unrequested_cap_on_explicit_grain"})
    return result, edits
