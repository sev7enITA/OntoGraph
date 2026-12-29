# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Ground a scalar count of rows with one recorded attribute."""

import re

from .bird_intent_contract import _anchor
from .bird_intent_language import _catalog_phrases, _words


_COUNT_FORMS = tuple(re.compile(pattern, re.I) for pattern in (
    r"how many (?P<population>[^.!?]+?) have (?:a |an )?recorded (?P<measure>[^.!?]+)",
    r"quant[ei] (?P<population>[^.!?]+?) hanno un[ao]? (?P<measure>[^.!?]+?) registrat[ao]",
    r"combien de (?P<population>[^.!?]+?) ont un(?:e)? (?P<measure>[^.!?]+?) enregistr[ée]e?",
))
_INCLUDE = re.compile(r"(?:include|includi|incluez) (?:(?:the|le|les|i|gli) )?(.+?) "
                      r"(?:without|senza|sans) (?:(?:a|an|un|une) )?(.+)", re.I)
_NAMED_CATEGORY = re.compile(r"(?P<entity>[\w-]+) (?:in (?:the )?|dell[ao] |de la )"
                             r"(?P<label>[\w-]+) (?P<value>[\w-]+)\Z", re.I)
_EXACT_CODES = re.compile(r"exact ([\w -]+?) codes? ([\w-]+(?:(?:,\s*| or )[\w-]+)+)\Z", re.I)
_UNITS = re.compile(r"\s+in (?:kg|g|lb|mg|m|cm|mm|seconds?|minutes?|hours?|kwh|db|cents?)\Z", re.I)
_ARTICLES = frozenset({"de", "di", "della", "del", "des", "du", "the", "dei"})
_LOCAL_WORDS = {
    "poids": "weight", "peso": "weight", "frutta": "fruit", "fruits": "fruit",
    "pesate": "weighing", "pesees": "weighing", "stagione": "season", "saison": "season",
    "appezzamento": "plot", "parcelle": "plot",
}


def _noun(text):
    words = _words(text)
    if len(words) == 1:
        word, = words
        return _LOCAL_WORDS.get(word, word.removesuffix("s"))
    return None


def _entity(table):
    words = _words(table)
    return _noun(words[-1]) if words else None


def _metric_words(text):
    return sorted(_LOCAL_WORDS.get(word, word) for word in _words(_UNITS.sub("", text))
                  if word not in _ARTICLES)


def _population(request, count, catalog, offset):
    text = count["population"]
    parts = text.split()
    named = _NAMED_CATEGORY.fullmatch(text)
    if named:
        entity, label, value = named["entity"], _noun(named["label"]), named["value"]
        span = count.start("population") + named.start("value"), count.start("population") + named.end("value")
    elif len(parts) == 2 and text == " ".join(parts):
        value, entity = parts
        span = count.start("population"), count.start("population") + len(value)
        label = None
    elif len(parts) == 1:
        entity, label, value, span = text, None, None, None
    else:
        return None
    if not (entity_name := _noun(entity)) or named and label is None:
        return None
    keys = [field for field in catalog.fields.values() if field.primary_key and _entity(field.table) == entity_name]
    if len(keys) != 1:
        return None
    key, = keys
    if value is None:
        return key, None
    field_matches = []
    for field in catalog.fields.values():
        declaration = _EXACT_CODES.fullmatch(field.meaning.split(".", 1)[0].strip())
        if field.table != key.table or field.path or not declaration or not field.kind.startswith(("TEXT", "VARCHAR", "CHAR")):
            continue
        names = _words(declaration[1])
        values = re.split(r",\s*| or ", declaration[2], flags=re.I)
        if value in values and (label is None or len(names) == 1 and _noun(names[0]) == label):
            field_matches.append(_anchor(request, tuple(offset + pos for pos in span), field=field.reference, op="eq", value=value,
                                         authority=declaration[0]))
    return (key, field_matches[0]) if len(field_matches) == 1 else None


def recorded_count(request, catalog, glossary):
    first = re.match(r"\s*([^.!?]+?)\s*[.!?]\s*", request)
    if not first:
        return None
    match = next((match for pattern in _COUNT_FORMS if (match := pattern.fullmatch(first[1]))), None)
    if not match or not (population := _population(request, match, catalog, first.start(1))):
        return None
    key, category = population
    measure_words = _metric_words(match["measure"])
    if not measure_words:
        return None
    fields = []
    for reference, phrases, _ in _catalog_phrases(catalog, glossary):
        field = catalog.fields[reference]
        if field.table != key.table or field.path or field.reference == key.reference:
            continue
        descriptor = field.meaning.split(".", 1)[0].strip()
        names = [(phrase.text, phrase.origin) for phrase in phrases] + [(descriptor, "column_meaning")]
        if binding := next(((name, origin) for name, origin in names if _metric_words(name) == measure_words), None):
            fields.append((field, binding))
    if len(fields) != 1:
        return None
    (measure, (label, origin)), = fields

    evidence = _anchor(request, (first.start(1), first.end(1)), field=measure.reference, key=key.reference,
                       operator="count", measure_span=[first.start(1) + end for end in match.span("measure")],
                       authority={"label": label, "source": origin, "definition": measure.meaning})
    if category:
        evidence["category"] = category
    remainder = request[first.end():].strip().rstrip(".!?").strip()
    if remainder:
        inclusion = _INCLUDE.fullmatch(remainder)
        if not inclusion or any(len(_words(text)) != 1 for text in inclusion.groups()):
            return None
        entity, relation = map(_noun, inclusion.groups())
        if entity != _entity(key.table):
            return None
        links = [edge for edge in catalog.joins if edge.left[0] == key.table and _entity(edge.right[0]) == relation]
        if len(links) != 1:
            return None
        evidence["include_unlinked"] = _anchor(request, (first.end(), first.end() + len(remainder)),
                                                field=".".join(links[0].left))
    return evidence
