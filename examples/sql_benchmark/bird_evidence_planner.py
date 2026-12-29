# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Compile fully bound single-relation aggregates and verify material clarification choices."""

from dataclasses import dataclass
from datetime import date
import re

from .bird_intent_language import _words
from .bird_plan_resolver import _NUMERIC
from .bird_plan_sql import PlanError, compile_plan


_OPERATORS = {
    "total": "sum", "totale": "sum", "sum": "sum", "somma": "sum", "somme": "sum", "average": "avg",
    "mean": "avg", "media": "avg", "moyenne": "avg", "minimum": "min", "maximum": "max",
    "minimo": "min", "massimo": "max",
}
_PHRASE = r"[^\W\d_][\w.'’-]*(?:\s+[^\W\d_][\w.'’-]*)*?"
_DATE = r"\d{4}-\d\d-\d\d|\d{1,2}[/.-]\d{1,2}[/.-]\d{4}"
_VALUE = rf"{_DATE}|\"[^\"\n]*\"|'(?:[^'\n]|'')*'|-?\d+(?:\.\d+)?"
_REQUEST = re.compile(
    rf"(?:return|show|calculate|give me|what is|mostra|calcola|donnez|affichez|calculez)\s+"
    rf"(?:(?:the|il|la|le)\s+)?(?:(?P<agg>{'|'.join(_OPERATORS)})\s+(?:(?:of|di|delle|dei|de|des|du)\s+)?)?"
    rf"(?P<measure>{_PHRASE})(?:\s+(?:by|per|par)\s+(?P<grain>{_PHRASE}))?"
    rf"(?:\s+where\s+(?P<field>{_PHRASE})\s+(?P<op>is after|is before|is|equals|=|<=|>=|<|>)\s+(?P<value>{_VALUE})"
    rf"|\s+(?P<time>after|before)\s+(?P<date>{_DATE}))?", re.I,
)
_SHOW_RESULTS = re.compile(
    r",\s*(?:then (?:show|display) the results|danach zeige die Ergebnisse|puis affichez les résultats)$", re.I
)
_COMPARISONS = {"is after": "gt", "after": "gt", "is before": "lt", "before": "lt",
                "is": "eq", "equals": "eq", "=": "eq", "<=": "le", ">=": "ge", "<": "lt", ">": "gt"}
_RECORDED_VOLUME = re.compile(r"recorded (?:\w+[ -])?volume\b", re.I)


@dataclass(frozen=True)
class VerifiedPlan:
    plan: dict
    sql: str


def _fields(text, span, catalog, language):
    tokens = _words(text)
    direct = {ref for ref, field in catalog.fields.items()
              if tokens in (_words(ref.replace(".", " ")), _words(field.path[-1] if field.path else field.column))}
    # Identifiers or pinned phrases must bind the entire syntactic slot.
    grounded = {ref: item for ref, item in language.bindings.items() if tuple(item["span"]) == span}
    explicit = {ref for ref, item in grounded.items() if item["status"] == "explicit"}
    if explicit:
        return direct | explicit
    return direct | set(grounded)


def _date_literal(text):
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        pass
    if not re.fullmatch(r"\d{1,2}[/.-]\d{1,2}[/.-]\d{4}", text):
        return None
    left, right, year = map(int, re.split(r"[/.-]", text))
    dates = set()
    for month, day in ((left, right), (right, left)):
        try:
            dates.add(date(year, month, day).isoformat())
        except ValueError:
            continue
    return next(iter(dates)) if len(dates) == 1 else None


def _literal(text, field):
    if field.kind == "DATE":
        return _date_literal(text)
    if text.startswith(('"', "'")):
        return text[1:-1].replace("''", "'") if text[0] == "'" else text[1:-1]
    if _NUMERIC.match(field.kind) and re.fullmatch(r"-?\d+(?:\.\d+)?", text):
        return float(text) if "." in text else int(text)
    return None


def _request_shape(request):
    clean = request.rstrip().removesuffix(".").removesuffix("?").rstrip()
    clean = _SHOW_RESULTS.sub("", clean)
    stripped = clean.lstrip()
    return _REQUEST.fullmatch(stripped), len(clean) - len(stripped)


def covers_request_shape(request):
    return _request_shape(request)[0] is not None


def build_evidence_plan(request, catalog, definitions, language, *, clarification=None):
    """Cover only requests whose measure, grain and complete population can be consumed."""
    match, offset = _request_shape(request)
    if not match:
        return None

    finding, choice = clarification if clarification else ({}, None)
    witnessed = False

    def span(name):
        start, end = match.span(name)
        return start + offset, end + offset

    def bind(name, candidates=None):
        nonlocal witnessed
        slot = span(name)
        if candidates is None:
            candidates = _fields(match[name], slot, catalog, language)
        if (finding.get("kind") in ("shared_alias", "unresolved_role") and tuple(finding["span"]) == slot
                and choice in candidates):
            witnessed = True
            return catalog.fields[choice]
        return catalog.fields[next(iter(candidates))] if len(candidates) == 1 else None

    measure = bind("measure")
    if not measure or not _NUMERIC.match(measure.kind):
        return None
    if any(isinstance(item.get("knowledge"), str) and _words(item["knowledge"]) == _words(match["measure"])
           for item in definitions):
        return None
    grain = bind("grain") if match["grain"] else None
    if match["grain"] and grain is None:
        return None
    operator = _OPERATORS.get((match["agg"] or "").casefold())
    if operator is None:
        if not grain or not (_RECORDED_VOLUME.fullmatch(measure.meaning.rstrip(".")) or
                             measure.meaning.casefold().startswith("additive ")):
            return None
        operator = "sum"
    plan = {"project": [{"name": "total" if operator == "sum" else operator,
                          "expr": [operator, measure.reference]}]}
    references = [measure]
    normalized_date = ()
    if grain:
        plan["project"].insert(0, {"name": "group_key", "expr": grain.reference})
        plan["group"] = [grain.reference]
        references.append(grain)

    literal_slot = "value" if match["value"] else "date"
    if match[literal_slot]:
        if match["field"]:
            field = bind("field")
        else:
            date_fields = {ref for ref, field in catalog.fields.items()
                           if field.kind == "DATE" and field.table == measure.table}
            field = bind("date", date_fields)
        if field is None:
            return None
        if (finding.get("kind") == "date_format" and tuple(finding["span"]) == span(literal_slot)
                and field.reference in finding["fields"] and choice in finding["dates"]):
            value = choice
            witnessed = True
        else:
            value = _literal(match[literal_slot], field)
        if value is None:
            return None
        if field.kind == "DATE" and value != match[literal_slot]:
            # The compiler must see the normalized literal as well as the unmodified user text.
            normalized_date = (value,)
        comparator = (match["op"] or match["time"]).casefold()
        op = _COMPARISONS[comparator]
        if (("after" in comparator or "before" in comparator) and field.kind != "DATE"
                or op != "eq" and field.kind != "DATE" and not _NUMERIC.match(field.kind)):
            return None
        plan["where"] = [[op, field.reference, value]]
        references.append(field)

    if (clarification is not None and not witnessed) or any(field.table != measure.table for field in references):
        return None
    try:
        return VerifiedPlan(plan, compile_plan(plan, catalog, request, definitions, clarifications=normalized_date))
    except PlanError:
        return None


def verified_alternatives(request, catalog, definitions, language, finding):
    """Require two or more fully compiled, pairwise distinct interpretations of the same slot."""
    values = finding.get("dates") or finding.get("fields", ())
    plans = {value: build_evidence_plan(request, catalog, definitions, language, clarification=(finding, value))
             for value in values}
    if len(plans) < 2 or any(plan is None for plan in plans.values()):
        return {}
    if len({plan.sql for plan in plans.values()}) != len(plans):
        return {}
    if "dates" not in finding and len({catalog.fields[value].column.casefold() for value in plans}) != len(plans):
        return {}
    return plans
