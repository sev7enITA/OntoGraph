# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Observe material ambiguity before the planner receives its first request."""

from collections import defaultdict
from datetime import date
import re

from .bird_intent_language import _AMBIGUOUS_DATE, _FORMS, _matches, _request_tokens


_DATE_FORMAT = re.compile(
    r"\b(?:date format|format de date|formato(?: di data)?|datumsformat)\s*[:=]?\s*"
    r"((?:DD[/.-]MM|MM[/.-]DD)[/.-]YYYY)\b", re.I
)


def _field_findings(catalog, language):
    groups = defaultdict(list)
    explicit_axes = set().union(*(language.axes[ref] for ref, binding in language.bindings.items()
                                 if binding["status"] == "explicit"))
    for ref, binding in language.bindings.items():
        field = catalog.fields[ref]
        shape = (field.table, field.kind, field.path[:-1], bool(field.path))
        span = tuple(binding["span"])
        if binding["source"] == "shared_axis" and binding["concept"] not in explicit_axes:
            groups["unresolved_role", binding["concept"], span, shape].append(ref)
        elif binding["source"] == "pinned_glossary" and binding["shared"]:
            groups["shared_alias", "alias", span, shape].append(ref)
    return [{"kind": kind, "axis": axis, "span": list(span), "fields": sorted(fields)}
            for (kind, axis, span, _), fields in sorted(groups.items()) if len(fields) >= 2]


def _date_findings(request, catalog, language):
    attached = sorted(ref for ref in language.bindings if catalog.fields[ref].kind == "DATE")
    formats = {match[1].upper().replace(".", "/").replace("-", "/")
               for match in _DATE_FORMAT.finditer(request)
               if not any(start < match.end() and match.start() < end for start, end in language.quoted)}
    if not attached or (len(formats) == 1 and not language.contrastive_wording):
        return []
    findings = []
    for match in _AMBIGUOUS_DATE.finditer(request):
        if any(start < match.end() and match.start() < end for start, end in language.quoted):
            continue
        first, second = map(int, match.groups())
        if not (1 <= first <= 12 and 1 <= second <= 12 and first != second):
            continue
        year = int(request[match.end() - 4:match.end()])
        if not year:
            continue
        dates = sorted((date(year, first, second).isoformat(), date(year, second, first).isoformat()))
        findings.append({"kind": "date_format", "axis": "date", "span": list(match.span()),
                         "fields": attached, "dates": dates})
    return findings


def _unbound_roles(request, language):
    catalog_spans = {tuple(binding["span"]) for binding in language.bindings.values()
                     if binding["source"] != "shared_axis"}
    forms = defaultdict(set)
    for (axis, role), aliases in _FORMS.items():
        for form in aliases.values():
            forms[form].add((axis, role))
    tokens, blocked, _ = _request_tokens(request)
    unresolved = set()
    for form, span in _matches(request, tokens, blocked, forms):
        if any(start <= span[0] and span[1] <= end for start, end in catalog_spans):
            continue
        unresolved.update((axis, role, span) for axis, role in forms[form])
    return [{"kind": "role_without_binding", "axis": axis, "role": role, "span": list(span)}
            for axis, role, span in sorted(unresolved)]


def observe_pre_sql_ambiguity(request, catalog, language, *, language_tag, wallet, ask_cost, submit_cost):
    """Report hypothetical choices from authorized metadata. Call no tools."""
    rivals = [] if language.contrastive_wording else _field_findings(catalog, language)
    dates = _date_findings(request, catalog, language)
    unbound = [] if language.contrastive_wording else _unbound_roles(request, language)
    findings = sorted(rivals + dates + unbound, key=lambda finding: (finding["span"], finding["kind"]))
    if wallet < submit_cost:
        recommendation = "insufficient_submit_budget"
    elif unbound:
        recommendation = "review_metadata"
    elif len(findings) > 1:
        recommendation = "review_multiple_findings"
    elif findings:
        recommendation = "clarify_candidate" if wallet - ask_cost >= submit_cost else "preserve_submit_budget"
    else:
        recommendation = "continue"
    return {"mode": "shadow", "source": "authorized_initial_metadata", "language": language_tag,
            "recommendation": recommendation, "findings": findings,
            "budget": {"remaining": wallet, "clarification": ask_cost, "submit_reserve": submit_cost}}


def clarification_options(request, audit, catalog):
    """Offer a single closed choice, backed exclusively by the original evidence."""
    finding, = audit["findings"]
    dates = finding.get("dates")
    values = dates or finding["fields"]
    labels = dates or [catalog.fields[ref].column.replace("_", " ") for ref in values]
    start, end = finding["span"]
    span = request[start:end]
    template = {
        "it": "Quale opzione intendi per «{}»? Rispondi con il numero.",
        "fr": "Quelle option désigne « {} » ? Répondez par son numéro.",
    }.get(audit["language"], 'Which option do you mean by "{}"? Reply with its number.')
    numbered = {str(index): value for index, value in enumerate(values, 1)}
    menu = "; ".join(f"{index}) {label}" for index, label in enumerate(labels, 1))
    return f"{template.format(span)} {menu}", numbered


def apply_clarification(request, finding, choice, catalog):
    """Derive a planning request while retaining the original separately for audit."""
    start, end = finding["span"]
    if finding["kind"] == "date_format":
        replacement = choice
    else:
        replacement = catalog.fields[choice].column.replace("_", " ")
        if finding["axis"] == "date" and _ambiguous_role_over_literal(request[start:end]):
            replacement = f"{request[start:end]} based on {replacement}"
    return request[:start] + replacement + request[end:]


def _ambiguous_role_over_literal(text):
    return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}|\d{1,2}[/.-]\d{1,2}[/.-]\d{4}", text))
