# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Conservative bindings for request-local P1 clarification evidence."""

import re
from dataclasses import dataclass

from .bird_clarification_grounding import _declared_values, _mentioned


@dataclass(frozen=True)
class Binding:
    status: str
    kind: str
    quote: str
    fields: tuple[str, ...] = ()
    values: tuple[str, ...] = ()
    residual: tuple[str, ...] = ()


def _words(text):
    return re.findall(r"[^\W_]+", text.casefold())


def _key(text):
    return " ".join(word for word in _words(text) if word not in {"and", "the"})


def _clauses(text):
    return [part.strip() for part in re.split(r"\n+|(?<=[.!?])\s+", text) if part.strip()]


def _mentions_name(label, text):
    name = _key(label)
    return bool(name and _mentioned(name, _key(text)))


def _explicit_field(reference, text):
    return _mentioned(reference, text)


def _domain_field(field, gap, clause):
    if _explicit_field(field.reference, clause) or field.reference in gap["candidates"]:
        return True
    leaf = field.path[-1] if field.path else field.column
    tokens = _words(leaf)
    words = _words(clause)
    return len(tokens) >= 2 and all(any(
        word == token or len(token) >= 5 and word.startswith(token) for word in words
    ) for token in tokens)


def _explicit_categories(field, clause, labels):
    if not _explicit_field(field.reference, clause) or re.search(
        r"\b(?:not|except|unless|maybe|could|may|either|or|if)\b", clause, re.I
    ):
        return False
    reference = re.escape(field.reference) + r"[`]?"
    listed = re.search(reference + r"\s+in\s*\(([^()]*)\)(?=\s*[.,;]|\s*$)", clause, re.I)
    if listed:
        supplied = tuple(value.strip().strip("'\x22`").casefold() for value in listed[1].split(","))
        return len(supplied) == len(labels) and set(supplied) == {label.casefold() for label in labels}
    if len(labels) != 1:
        return False
    literal = r"[\s'\x22`]*" + re.escape(labels[0]) + r"[\s'\x22`]*(?=[.,;]|$)"
    return any(re.search(pattern + literal, clause, re.I) for pattern in (
        r"\b(?:use|include|keep)\s+only\s+", reference + r"\s*(?:=|must be)\s*",
    ))


def _enum_binding(gap, reply, fields):
    matches = []
    for clause in _clauses(reply):
        for field in fields.values():
            domain = _declared_values(field.meaning)
            if not domain or not _domain_field(field, gap, clause):
                continue
            labels = tuple(value for value in domain if _mentioned(value, clause))
            if not labels:
                continue
            exact = _explicit_categories(field, clause, labels)
            alternatives = labels if len(labels) > 1 else domain
            matches.append(Binding("resolved" if exact else "partial", "category", clause,
                                   (field.reference,), labels, () if exact else alternatives))
    if len({binding.fields for binding in matches}) != 1:
        return None
    exact = [binding for binding in matches if binding.status == "resolved"]
    if exact and len({binding.values for binding in matches}) == 1:
        return exact[0]
    return Binding("partial", "category", matches[0].quote, matches[0].fields,
                   residual=tuple(dict.fromkeys(value for binding in matches
                                               for value in (binding.residual or binding.values))))


def _measure_binding(gap, reply, fields):
    addition = next((clause for clause in _clauses(reply) if re.search(
        r"\b(?:sum of|added together|combine (?:both|these two|the two))\b", clause, re.I
    ) and not re.search(r"\b(?:not|unless|maybe|or|could|versus)\b", clause, re.I)), None)
    if not addition:
        return None
    # Explicit qualifiers are safe on the same clause as the operation. For a numbered
    # definition, also accept a unique verbatim catalogue description of its component.
    references = tuple(reference for reference in fields if _explicit_field(reference, addition))
    components = tuple(re.findall(r"(?m)^\s*[12]\.\s+\*\*([^*\n]{2,100})\*\*", reply))
    missing, bound = [], list(references)
    for component in components:
        matching = [reference for reference, field in fields.items()
                    if _mentions_name(component, field.meaning)]
        if len(matching) == 1:
            bound.append(matching[0])
        else:
            missing.append(component)
    bound = tuple(dict.fromkeys(bound))
    if len(bound) == 2 and not missing and not components and (
        not gap["candidates"] or set(bound).intersection(gap["candidates"])
    ):
        return Binding("resolved", "addition", addition, bound, ("add",))
    return Binding("partial", "addition", addition, bound, ("add",),
                   tuple(missing or ("the remaining operands and their physical fields",)))


def _definition_dependencies(reply, definitions):
    formulas = {}
    for entry in definitions:
        name, definition = entry.get("knowledge"), entry.get("definition")
        if not isinstance(name, str) or not isinstance(definition, str):
            continue
        title = re.sub(r"\s+\([A-Z][A-Z0-9 -]*\)$", "", name)
        formulas.setdefault(_key(title), set()).add((title, definition))
    matches = []
    clauses = _clauses(reply)
    for key, entries in formulas.items():
        if len(entries) != 1:
            continue
        title, definition = next(iter(entries))
        clause = next((clause for clause in clauses
                       if _mentioned(key, _key(clause)) or _mentioned(
                           re.sub(r"\bscore$", "metrics", key), _key(clause))), None)
        if not clause:
            continue
        dependencies = tuple(re.findall(r"(?:\\text|\text)\{([^{}]+)\}", definition))
        missing = tuple(dict.fromkeys(term for term in dependencies if
            re.fullmatch(r"(?:[A-Z][a-z]+\s+){1,6}(?:Score|Rate|Index|Ratio|Differential)", term)
            and _key(term) not in formulas))
        if missing:
            matches.append(Binding("partial", "formula_inputs", clause, values=(title,), residual=missing))
    return matches[0] if len(matches) == 1 else None


def bind_clarification(gap, reply, catalog, definitions):
    """A delivered reply becomes a binding only when we can cite a scoped fact."""
    if catalog is None:
        return None
    if gap["slot"] == "population":
        return _enum_binding(gap, reply, catalog.fields)
    if gap["slot"] == "measure":
        return _measure_binding(gap, reply, catalog.fields)
    if gap["slot"] == "intent":
        return _definition_dependencies(reply, definitions)
    return None


def residual_question(fact):
    if not fact["residual"]:
        return None
    labels = " or ".join(fact["residual"])
    if fact["kind"] == "category":
        return f"Which exact stored values qualify for {fact['fields'][0]}: {labels}?"
    components = " and ".join(fact["residual"])
    if fact["kind"] == "formula_inputs":
        return f"How are {components} calculated? Give the exact numeric rules or physical fields."
    return f"Which physical fields and units should I use for {components}?"
