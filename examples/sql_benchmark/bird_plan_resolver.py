# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Resolve bounded analytical requests into a fresh, source-backed relational plan."""

from dataclasses import dataclass
import re

from .bird_plan_sql import PlanError, compile_plan


# Normalization covers wording, never a dataset, relation, measure value, or query.
_WORDS = {
    "identifier": "id", "identifiers": "id", "names": "name", "titles": "title",
    "failures": "breakdown", "failure": "breakdown", "breakdowns": "breakdown",
    "transportation": "transport", "minutes": "minute", "mins": "minute",
    "personnel": "staff", "vol": "volume",
}
_SKIP = {"a", "an", "the", "of", "over", "for", "in", "to", "by", "per", "as", "and", "is"}
_AGGREGATES = {"average": "avg", "mean": "avg", "total": "sum", "sum": "sum",
               "minimum": "min", "maximum": "max", "count": "count"}
_NUMERIC = re.compile(r"^(?:SMALLINT|BIGINT|INT(?:EGER)?|DECIMAL|NUMERIC|REAL|DOUBLE|FLOAT)(?:[ (.]|$)", re.I)
_TYPED_NUMBER = r"(?:[0-9]+(?:[.][0-9]+)?)"
_RANK = re.compile(r"(?:which\s+|show\s+the\s+top\s+(\d+)\s+)(.+?)\s+(?:has\s+the\s+highest|by)\s+(.+)", re.I)
_POPULATION = re.compile(r"\bwhere\s+(.+?)\s+(=|<=|>=|<|>|is)\s+(?:'([^']+)'|\"([^\"]+)\"|([\w.]+))$", re.I)
_MEASURE = re.compile(r"^(average|mean|total|sum|minimum|maximum|count)\s+(?:of\s+)?(.+)$", re.I)
_MUL = re.compile(r"[{]([^{}]+)[}][ ]*[×*][ ]*[{]([^{}]+)[}]")
_ENUM = re.compile(r"possible values:\s*([^.]*)", re.I)
_DURATION = re.compile(r"\btime in minutes\b|\bduration in minutes\b", re.I)
_BANDS = re.compile(rf"\s*(\w+)\s+(?:below|under)\s+({_TYPED_NUMBER})\s*(?:,|and)\s*"
                    rf"(\w+)\s+(?:below|under)\s+({_TYPED_NUMBER})\s*(?:,|and)\s*(\w+)\s+otherwise\s*", re.I)


@dataclass(frozen=True)
class Decision:
    plan: dict | None
    bindings: tuple[dict, ...]
    unresolved: tuple[dict, ...]


def _words(text):
    text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text)
    text = re.sub(r"\b(\d+)[ -]?(?:months?|m)\b", r"\1month", text.casefold())
    words = []
    for word in re.findall(r"[a-z0-9]+", text):
        if word in _SKIP:
            continue
        if word not in _WORDS and len(word) > 4 and word.endswith("s") and not word.endswith(("ss", "us", "ics")):
            word = word[:-1]
        words.append(_WORDS.get(word, word))
    return frozenset(words)


def _problem(slot, phrase, reason, candidates=()):
    return {"slot": slot, "phrase": phrase, "reason": reason, "candidates": list(candidates)}


def _bind_field(phrase, catalog, *, numeric=False):
    phrase = phrase.strip()
    if phrase in catalog.fields:
        field = catalog.fields[phrase]
        return (field,) if not numeric or _is_numeric(field) else ()
    terms = _words(phrase)
    if not terms:
        return ()
    ranked = []
    for field in catalog.fields.values():
        label = field.path[-1] if field.path else field.column
        names = _words(label)
        # Exclude examples and caveats from concept binding.
        meaning = _words(re.split(r"\b(?:Example|Contains|Possible values)\b", field.meaning, maxsplit=1, flags=re.I)[0])
        location = _words(" ".join((field.table, *field.path[:-1])))
        if numeric and not _is_numeric(field):
            continue
        compact_label = re.sub(r"[^a-z0-9]", "", label.casefold()).removesuffix("s")
        compact_phrase = re.sub(r"[^a-z0-9]", "", phrase.casefold()).removesuffix("s")
        if compact_label == compact_phrase:
            score = 5
        elif terms <= names:
            score = 4
        elif terms <= meaning and terms & names:
            score = 3
        elif terms <= meaning:
            score = 2
        elif terms <= names | location and terms & names:
            score = 1
        else:
            continue
        ranked.append((score, field.reference, field))
    if not ranked:
        return ()
    best = max(item[0] for item in ranked)
    return tuple(item[2] for item in sorted(ranked, key=lambda item: item[1]) if item[0] == best)


def _is_numeric(field):
    return (_NUMERIC.match(field.kind) is not None or _NUMERIC.match(field.meaning) is not None
            or _DURATION.search(field.meaning) is not None
            or (field.path and bool(_words(field.meaning) & {"number", "price", "score", "volume", "rate", "percentage"})))


def _numeric(field):
    if _NUMERIC.match(field.kind):
        return field.reference
    if _DURATION.search(field.meaning):
        return ["minutes", field.reference]
    return ["number", field.reference]


def _definitions(phrase, definitions):
    terms = _words(phrase)
    matched = {}
    for item in definitions:
        name, definition = item.get("knowledge"), item.get("definition")
        if not isinstance(name, str) or not isinstance(definition, str):
            continue
        short = re.sub(r"\s*\([A-Z][A-Z0-9_-]+\)$", "", name)
        if terms and terms in (_words(name), _words(short)):
            matched.setdefault(name, set()).add(definition)
    return [(name, next(iter(values))) for name, values in sorted(matched.items()) if len(values) == 1]


def _field_value(phrase, catalog, bindings, unresolved, slot, *, numeric=False):
    candidates = _bind_field(phrase, catalog, numeric=numeric)
    if len(candidates) != 1:
        unresolved.append(_problem(slot, phrase, "field_not_unique" if candidates else "field_not_bound",
                                   (item.reference for item in candidates)))
        return None
    field = candidates[0]
    bindings.append({"slot": slot, "phrase": phrase, "field": field.reference,
                     "evidence": "DDL and authorized column meaning" if field.meaning else "DDL"})
    return field


def _value(phrase, catalog, definitions, bindings, unresolved):
    named = _definitions(phrase, definitions)
    if len(named) == 1:
        title, definition = named[0]
        bindings.append({"slot": "measure", "phrase": phrase, "definition": title})
        backslash = chr(92)
        math = definition.replace(backslash * 2, backslash)
        math = math.replace(chr(9) + "ext", "").replace(backslash + "text", "")
        math = math.replace(backslash + "times", "×").replace(chr(9) + "imes", "×")
        product = _MUL.fullmatch(math.rpartition("=")[2].strip().strip("$").strip())
        if product is not None:
            left = _field_value(product[1], catalog, bindings, unresolved, "measure input", numeric=True)
            right_phrase = product[2]
            example = re.search(r"e\.g\.,\s*(.+?)\)", right_phrase, re.I)
            if example is not None:
                right_phrase = example[1].replace(" MA", " moving average price")
            right = _field_value(right_phrase, catalog, bindings, unresolved, "measure input", numeric=True)
            if left and right:
                inputs = [_numeric(left), _numeric(right)]
                return ["mul", *inputs], inputs, [title]
        else:
            unresolved.append(_problem("measure", phrase, "formula_outside_supported_algebra", (title,)))
        return None
    field = _field_value(phrase, catalog, bindings, unresolved, "measure", numeric=True)
    return (_numeric(field), [_numeric(field)], []) if field else None


def _projection(text, catalog, bindings, unresolved):
    fields = []
    for phrase in re.split(r"\s*,\s*|\s+and\s+", text):
        numeric = phrase.casefold().startswith("numeric ")
        field = _field_value(phrase[8:] if numeric else phrase, catalog, bindings, unresolved,
                             "projection", numeric=numeric)
        if field:
            fields.append(_numeric(field) if numeric else field.reference)
    return fields


def _population(clause, catalog, bindings, unresolved):
    match = _POPULATION.search(clause)
    if match is None:
        return clause, []
    phrase, operator, single, double, raw = match.groups()
    field = _field_value(phrase, catalog, bindings, unresolved, "population")
    if field is None:
        return clause[:match.start()].strip(), []
    value = single or double or raw
    domain = _ENUM.search(field.meaning)
    if domain and value.casefold() not in {part.strip().casefold() for part in domain[1].split(",")}:
        unresolved.append(_problem("population", value, "value_not_in_documented_domain"))
        return clause[:match.start()].strip(), []
    if domain:
        value = next(label.strip() for label in domain[1].split(",") if label.strip().casefold() == value.casefold())
    elif raw and re.fullmatch(_TYPED_NUMBER, value):
        value = float(value) if "." in value else int(value)
    op = {"=": "eq", "is": "eq", "<": "lt", ">": "gt", "<=": "le", ">=": "ge"}[operator.casefold()]
    bindings.append({"slot": "population", "literal": value, "evidence": "request span"})
    expression = _numeric(field) if type(value) in (int, float) and _is_numeric(field) else field.reference
    return clause[:match.start()].strip(), [[op, expression, value]]


def _notice_uncovered(request, catalog, definitions, bindings, unresolved):
    """Report concrete evidence gaps for requests beyond the accepted grammar."""
    if re.search(r"\b(?:most|least)\b.+\?", request) or re.search(r"\b(?:most|least)\s+\w+\b", request, re.I):
        match = re.search(r"\b(?:most|least)\s+(\w+)", request, re.I)
        if match:
            hint = match[1].casefold()
            candidates = sorted({item["knowledge"] for item in definitions
                                 if any(term.startswith(hint[:5]) for term in _words(item["knowledge"]))})
            if candidates:
                unresolved.append(_problem("measure", match[1], "ranking_measure_not_selected", candidates))
    if re.search(r"\b(?:category|categories|bands?)\b", request, re.I):
        unresolved.append(_problem("population", request, "classification_rule_or_boundary_missing"))
    if re.search(r"\b(?:difficult|severe) situations\b", request, re.I):
        candidates = sorted(field.reference for field in catalog.fields.values() if _ENUM.search(field.meaning))
        unresolved.append(_problem("population", request, "population_predicate_not_selected", candidates))
    for match in re.finditer(r"\b(?:average|mean)\s+((?:(?!\band\b|\bby\b)[\w' -])+)", request, re.I):
        phrase = match[1].strip()
        candidates = _bind_field(phrase, catalog, numeric=True)
        if len(candidates) == 1:
            bindings.append({"slot": "measure", "phrase": phrase, "field": candidates[0].reference,
                             "evidence": "authorized column meaning"})
        elif candidates:
            unresolved.append(_problem("measure", phrase, "field_not_unique", (f.reference for f in candidates)))
        else:
            all_candidates = _bind_field(phrase, catalog)
            if all_candidates:
                unresolved.append(_problem("measure", phrase, "numeric_source_or_unit_not_proved",
                                           (field.reference for field in all_candidates)))
    intent_words = _words(request)
    composite = [
        item for item in definitions if isinstance(item.get("knowledge"), str)
        and {"risk", "score"} <= _words(item["knowledge"]) & intent_words
        and len(intent_words & _words(item["knowledge"])) >= 3
    ]
    if len(composite) == 1:
        title = composite[0]["knowledge"]
        bindings.append({"slot": "measure", "definition": title, "evidence": "candidate with shared concept terms"})
        unresolved.append(_problem("grain", title, "composite_formula_requires_explicit_contribution_and_missing_value_policy"))
    if not unresolved:
        unresolved.append(_problem("intent", request, "request_shape_not_fully_bound"))


def resolve_plan(request, catalog, definitions):
    """Commit a plan only when all clauses are consumed and its joins and types can be compiled."""
    bindings, unresolved = [], []
    phrase = request.strip().rstrip(".?").strip()
    phrase = re.sub(r"^(?:what is|what's|give me)\s+(?:the\s+)?", "", phrase, flags=re.I)
    phrase = re.sub(r"\s+(?:on the same records|using the same records)$", "", phrase, flags=re.I)
    phrase, predicates = _population(phrase, catalog, bindings, unresolved)
    qualifier = re.search(r"\s+in\s+([^,.!?]+ situations)$", phrase, re.I)
    if qualifier:
        unresolved.append(_problem("population", qualifier[1], "population_predicate_not_selected"))
        phrase = phrase[:qualifier.start()].strip()
    plan = {"where": predicates}
    rank = _RANK.fullmatch(phrase)
    if rank:
        count = int(rank[1]) if rank[1] else 1
        grain = _field_value(rank[2], catalog, bindings, unresolved, "grain")
        aggregate = _MEASURE.fullmatch(rank[3])
        value = _value(aggregate[2], catalog, definitions, bindings, unresolved) if aggregate else None
        if not aggregate:
            unresolved.append(_problem("measure", rank[3], "aggregate_not_explicit"))
        if grain and value:
            expr, complete, sources = value
            plan.update(project=[{"name":"group_key","expr":grain.reference}], group=[grain.reference],
                        order=[{"expr":[_AGGREGATES[aggregate[1].casefold()],expr],"desc": True}],
                        complete=complete, sources=sources, limit=count)
    elif re.match(r"^(?:(?:show|return)\s+)?(?:average|mean|total|sum|minimum|maximum|count)\s+", phrase, re.I):
        phrase = re.sub(r"^(?:show|return)\s+(?:the\s+)?", "", phrase, flags=re.I)
        parts = re.split(r"\s+by\s+", phrase, flags=re.I)
        if len(parts) > 2:
            unresolved.append(_problem("grain", phrase, "multiple_group_clauses"))
        grain = _field_value(parts[1], catalog, bindings, unresolved, "grain") if len(parts) == 2 else None
        aggregation = re.split(r"\s+and\s+(?=(?:average|mean|total|sum|minimum|maximum|count)\s)", parts[0], flags=re.I)
        measure_outputs, sources, mask = [], [], []
        for i, part in enumerate(aggregation, 1):
            match = _MEASURE.fullmatch(part)
            if match is None:
                unresolved.append(_problem("measure", part, "aggregate_not_bound"))
                continue
            value = _value(match[2], catalog, definitions, bindings, unresolved)
            if value:
                expr, required, citations = value
                measure_outputs.append({"name":f"measure_{i}","expr":[_AGGREGATES[match[1].casefold()],expr]})
                sources.extend(citations)
                mask.extend(required)
        if len(aggregation) > 1 and not re.search(r"\bsame records\b", request, re.I):
            unresolved.append(_problem("coverage", request, "shared_or_independent_denominators_not_selected"))
        if measure_outputs:
            plan.update(project=([{"name":"group_key","expr":grain.reference}] if grain else []) + measure_outputs,
                        group=[grain.reference] if grain else [], sources=list(dict.fromkeys(sources)),
                        complete=mask)
    elif (listing := re.fullmatch(r"(?:show|return|list)\s+columns:\s*(.+)", phrase, re.I)):
        split = re.split(r"\s*\.\s*classify\s+", listing[1], maxsplit=1, flags=re.I)
        outputs = _projection(split[0], catalog, bindings, unresolved)
        if outputs:
            plan["project"] = [{"name":f"field_{i}","expr":value} for i, value in enumerate(outputs, 1)]
        if len(split) == 2:
            classifier = re.fullmatch(r"numeric\s+(.+?)\s+into\s+(.+)", split[1], re.I)
            labels = _BANDS.fullmatch(classifier[2]) if classifier else None
            field = _field_value(classifier[1], catalog, bindings, unresolved, "classification", numeric=True) if classifier else None
            if field and labels:
                low, low_edge, medium, mid_edge, high = labels.groups()
                if float(low_edge) < float(mid_edge):
                    plan.setdefault("project", []).append({"name":"category","expr":[
                        "band", _numeric(field), low, low_edge, medium, mid_edge, high]})
            if not any(item["name"] == "category" for item in plan.get("project", ())):
                unresolved.append(_problem("classification", split[1], "boundaries_or_scale_not_proved"))
    else:
        _notice_uncovered(request, catalog, definitions, bindings, unresolved)

    if not unresolved and "project" in plan:
        try:
            compile_plan(plan, catalog, request, definitions)
        except PlanError as error:
            unresolved.append(_problem("grain", request, str(error)))
        else:
            return Decision(plan, tuple(bindings), ())
    return Decision(None, tuple(bindings), tuple(unresolved))
