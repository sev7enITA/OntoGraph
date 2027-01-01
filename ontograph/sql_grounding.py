# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Build request-scoped SQL evidence from facts visible to a single caller."""

from collections import Counter
from dataclasses import dataclass
import re

from .sql_context import SqlContext

__all__ = ["SQLDefinition", "SQLField", "ground_sql_request", "ground_scoped_sql_request"]


_ACRONYM = re.compile(r"\(([A-Z][A-Z0-9]{2,9})\)\s*$")
_REGISTERED_ACRONYM = re.compile(r"[A-Z][A-Z0-9]{1,9}\Z")
_COMMON = frozenset("all and are can data each find for from get give how into list many more most only our per return show that the their them these this those use was were what when where which who with would you your".split())
_TYPES = frozenset("bigint boolean double float integer json jsonb numeric real smallint text varchar".split())


def _words(text):
    split = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text)
    return tuple(re.findall(r"[^\W_]+", split.casefold()))


def _stem(word):
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith("s") and not word.endswith(("ss", "us", "is", "ics")):
        return word[:-1]
    return word


def _terms(text):
    return {_stem(word) for word in _words(text) if len(word) > 2 and word not in _COMMON and word not in _TYPES}


@dataclass(frozen=True)
class SQLDefinition:
    title: str
    definition: str
    aliases: tuple[str, ...] = ()
    columns: tuple[str, ...] = ()


@dataclass(frozen=True)
class SQLField:
    relation: str
    column: str
    meaning: str
    path: tuple[str, ...] = ()

    def evidence(self):
        item = {"relation": self.relation, "column": self.column, "meaning": self.meaning[:190]}
        if self.path:
            item["json_path"] = self.path
        return item


def _names(definition):
    title = definition.title
    short = _ACRONYM.search(title)
    phrase = title[:short.start()] if short else title
    words = _words(phrase)
    return (words if len(_terms(phrase)) >= 2 else (), short[1] if short else None)


def _mentions(text, variants):
    phrase, short = variants
    if phrase and f" {' '.join(phrase)} " in f" {' '.join(_words(text))} ":
        return True
    return bool(short and re.search(rf"(?<!\w){re.escape(short)}(?!\w)", text))


def _definition_evidence(request, definitions):
    candidates = [(item, _names(item)) for item in definitions]
    title_counts = Counter(_words(item.title) for item, _ in candidates)
    acronym_counts = Counter(short for _, (_, short) in candidates if short)
    alias_counts = Counter()
    for item, _ in candidates:
        alias_counts.update({_words(alias) for alias in item.aliases})

    def named(text, item, variants):
        phrase, short = variants
        if title_counts[_words(item.title)] != 1:
            return False
        if _mentions(text, (phrase, short if acronym_counts[short] == 1 else None)):
            return True
        return any(alias_counts[_words(alias)] == 1 and _mentions(text, (
            _words(alias) if len(_terms(alias)) >= 2 else (), alias if _REGISTERED_ACRONYM.fullmatch(alias) else None,
        )) for alias in item.aliases)

    anchored = [item for item, variants in candidates if named(request, item, variants)][:4]
    pending = list(anchored)
    dependencies = []
    for source in pending:
        for item, variants in candidates:
            if len(dependencies) == 4:
                break
            if item not in anchored and item not in dependencies and named(source.definition, item, variants):
                dependencies.append(item)
                pending.append(item)
    terms = _terms(request)
    ranked = sorted(candidates, key=lambda pair: (-len(terms & _terms(pair[0].title)), pair[0].title))
    related = [item.title for item, _ in ranked if item not in anchored and item not in dependencies
               and terms & _terms(item.title)]
    return anchored, dependencies, list(dict.fromkeys(related))[:6]


def _field_evidence(request, definitions, fields):
    request_terms = _terms(request)
    formula_terms = set().union(*(_terms(item.definition) for item in definitions)) - request_terms
    ranked = []
    for field in fields:
        label = field.path[-1] if field.path else field.column
        label_terms = _terms(label)
        meaning_terms = _terms(field.meaning)
        if not request_terms & (label_terms | meaning_terms | _terms(field.relation)) and not formula_terms & label_terms:
            continue
        score = (7 * len(request_terms & label_terms) + 3 * len(request_terms & meaning_terms)
                 + len(request_terms & _terms(field.relation)) + 2 * len(formula_terms & label_terms))
        ranked.append((-score, field.relation, field.column, field.path, field.meaning, field))
    ranked.sort(key=lambda result: result[:-1])
    return [result[-1].evidence() for result in ranked[:16]]


def ground_sql_request(request, definitions, fields):
    """Return source references and candidates. Lexical matches authorize no SQL rewrite."""
    fields = tuple(fields)
    anchored, dependencies, related = _definition_evidence(request, definitions)
    available = {f"{field.relation}.{field.column}" for field in fields}
    result = {}
    if anchored or dependencies:
        result["definitions"] = [
            {"title": item.title, "definition": item.definition[:560], "match": evidence,
             **({"mapped_columns": sorted(available.intersection(item.columns))} if item.columns else {})}
            for evidence, group in (("named_in_request", anchored), ("mentioned_in_definition", dependencies))
            for item in group
        ]
    if related:
        result["related_titles"] = related
    matched = _field_evidence(request, anchored + dependencies, fields)
    if matched:
        result["field_candidates"] = matched
    return result


def ground_scoped_sql_request(request, context: SqlContext, fields):
    """Ground a request using an already authorized, pinned SQL glossary and caller-visible fields."""
    definitions = tuple(SQLDefinition(term["term"], term["definition"], tuple(term["aliases"]), tuple(term["columns"]))
                        for term in context["terms"])
    return {"release": context["release"], **ground_sql_request(request, definitions, fields)}
