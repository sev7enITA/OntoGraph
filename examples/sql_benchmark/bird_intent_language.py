# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Match localized phrases to scoped catalog roles while retaining original spans."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
import re
import unicodedata

from ontograph.model import digest


# These are lexical families, never database identifiers or observed category values.
_ROLES = (
    ("region", "residence", ("residence region", "region of residence", "regione di residenza",
                             "région de résidence", "región de residencia", "Wohnregion", "Wohnsitzregion")),
    ("region", "shipping", ("shipping region", "shipment region", "regione di spedizione", "région d’expédition",
                            "región de envío", "región de expedición", "Versandregion")),
    ("region", "delivery", ("delivery region", "destination region", "regione di consegna", "région de livraison")),
    ("region", "billing", ("billing region", "regione di fatturazione", "région de facturation")),
    ("date", "creation", ("created date", "creation date", "date created", "created at", "data di creazione",
                          "date de création")),
    ("date", "delivery", ("delivered date", "delivery date", "date delivered", "delivered at", "data di consegna",
                          "date de livraison")),
    ("date", "shipping", ("shipped date", "shipping date", "shipment date", "shipped at", "data di spedizione",
                          "date d’expédition", "date d’envoi")),
    ("date", "update", ("updated date", "update date", "date updated", "data di aggiornamento",
                        "date de mise à jour")),
    ("revenue", "gross", ("gross revenue", "ricavi lordi", "chiffre d’affaires brut", "revenus bruts")),
    ("revenue", "net", ("net revenue", "ricavi netti", "chiffre d’affaires net", "revenus nets")),
    ("duration", "worked", ("actual minutes", "elapsed working time", "minuti effettivi", "minutes effectives")),
    ("duration", "billed", ("billable minutes", "billed minutes", "minuti fatturabili", "minutes facturables")),
)
_AXES = {
    "region": ("region", "regions", "regione", "regioni", "région", "régions"),
    "date": ("date", "dates", "data"),
    "revenue": ("revenue", "ricavi", "revenus", "chiffre d’affaires"),
    "duration": ("minutes", "minuti"),
}
_WORD = re.compile(r"[^\W_]+(?:[\u0300-\u036f][^\W_]*)*")
_QUOTED = re.compile(r'''(?<!\w)'(?:[^'\n]|'')*'(?!\w)|"[^"\n]*"|«[^»\n]*»|“[^”\n]*”|‘[^’\n]*’''')
_DATE = re.compile(r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/.-]\d{1,2}[/.-]\d{4})\b")
_AMBIGUOUS_DATE = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-]\d{4}\b")
_DESTINATION = re.compile(r"\b(?:destination|to which|delivered to|destinazione|où .* livr\w*)\b", re.I)
_COMMA_NUMBER = re.compile(r"(?<![\d.,])([+-]?\d+),(\d+)(?!\d|[.,]\d)")
_ISO = r"(\d{4}-\d{2}-\d{2})\b"
_DATE_OPERATORS = tuple((op, re.compile(pattern, re.I)) for op, pattern in (
    ("ge", r"\s+(?:(?:a partire )?dal |à partir du )" + _ISO + r"\s+inclus(?:o|a)?\b"),
    ("ge", r"\s+est le " + _ISO + r"\s+ou après\b"),
    ("le", r"\s+est le " + _ISO + r"\s+ou avant\b"),
    ("le", r"\s+(?:fino al |jusqu’au |jusqu'au )" + _ISO + r"\s+inclus(?:o|a)?\b"),
    ("gt", r"\s+(?:dopo il |après le )" + _ISO),
    ("lt", r"\s+(?:prima del |avant le )" + _ISO),
))
_ITALIAN = frozenset("calcola ciascun consegna creazione fatturazione mostra ogni per regione residenza restituisci spedizione".split())
_PHRASE_SEPARATOR = re.compile(r"[\s_'’\-]+\Z")
_NULL_WORDS = frozenset({"null", "nullo", "nulla", "nul", "nulle", "nuls", "nulles"})
_COVERAGE_PREFIXES = frozenset({"not", "non", "ignore", "ignora", "ignorez", "excluding", "escludi", "sans"})
_CONTRAST = frozenset((word,) for word in "avoid except excluding ignore instead neither not rather without versus vs "
                      "non senza tranne eccetto escludi escludendo invece anziché pas sans sauf hors plutôt".split())
_CONTRAST |= frozenset({("au", "lieu"), ("a", "l", "exclusion"), ("al", "posto"), ("plutot",)})


def _fold(word):
    return "".join(char for char in unicodedata.normalize("NFKD", word.casefold())
                   if not unicodedata.combining(char))


def _words(text):
    return tuple(_fold(match[0]) for match in _WORD.finditer(text))


_FORMS = {(axis, role): {form: _words(form) for form in forms} for axis, role, forms in _ROLES}
_CONTRAST = frozenset(tuple(_fold(word) for word in form) for form in _CONTRAST)


@dataclass(frozen=True)
class Phrase:
    text: str
    origin: str
    concept: str | None = None


@dataclass(frozen=True)
class LanguageEvidence:
    bindings: dict
    axes: dict
    date_ambiguous: bool
    contrastive_wording: bool
    quoted: tuple
    partial_numbers: frozenset
    date_comparison: dict | None

    def prompt_hints(self, limit=12):
        localized = [binding for binding in self.bindings.values()
                     if binding["source"] in ("role_lexicon", "pinned_glossary")]
        return [{"field": item["reference"], "request_text": item["text"], "status": item["status"]}
                for item in localized[:limit]]


def _scoped_aliases(catalog, glossary):
    declarations = defaultdict(list)
    for term in (glossary or {}).get("terms", ()):
        columns = term["columns"]
        if not columns or any(column not in catalog.fields for column in columns):
            continue
        for column in columns:
            declarations[column].extend(Phrase(value, "pinned_glossary", term["id"])
                                        for value in (term["term"], *term.get("aliases", ())) if value.strip())
    return declarations


def _catalog_phrases(catalog, glossary):
    governed = _scoped_aliases(catalog, glossary)
    for field in catalog.fields.values():
        physical = Phrase(field.path[-1] if field.path else field.column, "physical_label")
        phrases = [physical, *governed.get(field.reference, ())]
        normalized = {_words(item.text) for item in phrases}
        roles = [key for key, forms in _FORMS.items() if normalized.intersection(forms.values())]
        # A conflicting concept label cannot authorize a translated substitution.
        if len(roles) == 1:
            axis, role = roles[0]
            phrases.extend(Phrase(form, "role_lexicon", f"{axis}:{role}") for form in _FORMS[roles[0]])
            if roles[0] == ("region", "shipping") and _DESTINATION.search(field.meaning):
                phrases.extend(Phrase(form, "role_lexicon", "region:shipping")
                               for form in _FORMS[("region", "delivery")])
        axes = {axis for axis, _ in roles}
        for axis, forms in _AXES.items():
            if any(set(_words(form)) <= set(_words(physical.text)) for form in forms):
                axes.add(axis)
        yield field.reference, phrases, axes


def _request_tokens(request):
    quotes = tuple(match.span() for match in _QUOTED.finditer(request))
    tokens = tuple((_fold(match[0]), match.start(), match.end()) for match in _WORD.finditer(request))
    blocked = {index for index, (_, start, end) in enumerate(tokens)
               if any(left <= start and end <= right for left, right in quotes)}
    return tokens, blocked, quotes


def _matches(request, tokens, blocked, forms):
    lookup = defaultdict(list)
    for form in forms:
        if form:
            lookup[form[0]].append(form)
    words = tuple(token[0] for token in tokens)
    for start, word in enumerate(words):
        for form in lookup[word]:
            end = start + len(form)
            if (words[start:end] == form and not any(index in blocked for index in range(start, end))
                    and all(_PHRASE_SEPARATOR.fullmatch(request[tokens[index - 1][2]:tokens[index][1]])
                            for index in range(start + 1, end))):
                yield form, (tokens[start][1], tokens[end - 1][2])


def _dated_population(request, catalog, bindings):
    if len(_DATE.findall(request)) != 1:
        return None
    for reference, binding in bindings.items():
        if binding["status"] != "explicit" or catalog.fields[reference].kind != "DATE":
            continue
        for operator, pattern in _DATE_OPERATORS:
            if not (match := pattern.match(request, binding["span"][1])):
                continue
            try:
                day = date.fromisoformat(match[1])
            except ValueError:
                return None
            return {"field": reference, "operator": operator, "value": day.isoformat(),
                    "span": [binding["span"][0], match.end()]}
    return None


def _partial_numbers(request):
    standalone = _COMMA_NUMBER.sub(" ", request)
    return frozenset(part for pieces in _COMMA_NUMBER.findall(request) for part in pieces
                     if re.search(r"(?<![\w.+-])" + re.escape(part) + r"(?!\w|\.\d)", standalone) is None)


def _coverage_modifier(words, index):
    tail = words[index + 1:index + 4]
    tail = tuple(word for word in tail if word not in ("i", "il", "le", "les", "the", "valori", "values", "valeurs"))
    return words[index] in _COVERAGE_PREFIXES and bool(tail) and tail[0] in _NULL_WORDS


def ground_language(request, catalog, glossary=None):
    """Use phrase evidence across languages, with no request translation or locale inference."""
    entries = defaultdict(dict)
    field_axes = {}
    generic = {axis: {form: _words(form) for form in forms} for axis, forms in _AXES.items()}
    generic_lookup = {form: axis for axis, forms in generic.items() for form in forms.values()}
    for reference, phrases, axes in _catalog_phrases(catalog, glossary):
        field_axes[reference] = axes
        for phrase in phrases:
            form = _words(phrase.text)
            if form and form not in generic_lookup and (len(form) > 1 or phrase.origin in ("pinned_glossary", "role_lexicon")):
                bound = entries[form]
                if reference not in bound or phrase.origin == "pinned_glossary":
                    bound[reference] = phrase

    tokens, blocked, quotes = _request_tokens(request)
    plain = tuple(token[0] for token in tokens)
    contrast = any(plain[start:start + size] in _CONTRAST
                   and not _coverage_modifier(plain, start) and start not in blocked
                   for start in range(len(plain)) for size in (1, 2, 3))
    spans = {}
    for form, span in _matches(request, tokens, blocked, set(entries) | set(generic_lookup)):
        spans.setdefault(form, span)
    meaning = {generic_lookup[form]: span for form, span in spans.items() if form in generic_lookup
               and (form != ("data",) or _ITALIAN.intersection(plain))}
    if match := _DATE.search(request):
        meaning.setdefault("date", match.span())

    hits = defaultdict(list)
    for form, span in spans.items():
        aliases = entries.get(form, {})
        for reference, phrase in aliases.items():
            hits[reference].append((len(form), span, len(aliases) > 1, phrase))
            for axis in field_axes[reference]:
                meaning.setdefault(axis, span)

    bindings = {}
    for reference, axes in field_axes.items():
        if hits[reference]:
            _, span, shared, phrase = max(hits[reference], key=lambda item: (item[0], not item[2], -item[1][0]))
            bindings[reference] = {"reference": reference, "span": list(span), "text": request[slice(*span)],
                                   "source": phrase.origin, "concept": phrase.concept,
                                   "shared": shared,
                                   "status": "related" if shared or contrast else "explicit",
                                   "source_sha256": digest((phrase.text, phrase.origin, phrase.concept,
                                                             (glossary or {}).get("release")))}
        elif axis := next((axis for axis in sorted(axes) if axis in meaning), None):
            span = meaning[axis]
            bindings[reference] = {"reference": reference, "span": list(span), "text": request[slice(*span)],
                                   "source": "shared_axis", "concept": axis, "status": "related"}

    return LanguageEvidence(bindings, {reference: axes & meaning.keys() for reference, axes in field_axes.items()},
                            any(1 <= int(left) <= 12 and 1 <= int(right) <= 12 and int(left) != int(right)
                                for left, right in _AMBIGUOUS_DATE.findall(request)), contrast, quotes,
                            _partial_numbers(request), _dated_population(request, catalog, bindings))
