# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Compile a full-month population contrast from two pinned calendar roles."""

from dataclasses import dataclass
from datetime import date
import re

from sqlglot import exp
from sqlglot.optimizer.scope import traverse_scope

from .bird_native_semantics import _CALENDAR, _MONTH, _conjuncts, _fold, _reference, _unquoted


_TYPES = {"DATE": "DATE", "TIMESTAMP": "TIMESTAMP", "TIMESTAMPNTZ": "TIMESTAMP"}
_REPORT = re.compile(r"\b(?:report|rollup|summary|rapport|bilan|riepilogo|resoconto|informe|resumen|bericht)\b")
_NON_MONTH = re.compile(r"\b(?:fiscal|fiscale|fiscales|partial|partiel|parziale|through|until|jusqu|fino)\b")
_SELECT = re.compile(r"^(?:use|choose|utilisez|utiliser|usa|usare|utilizza|utilice|verwenden sie)\s+", re.I)
_UNCERTAIN_SELECTION = re.compile(r"\b(?:not|never|or|maybe|except|non|oppure|sans|pas|ou|oder|nicht)\b", re.I)


@dataclass(frozen=True)
class MonthContrast:
    period: str
    lower: str
    upper: str
    roles: tuple[tuple[str, str], ...]
    population: str = ""

    def prompt_hints(self):
        # The first role is a neutral seed for compiling and verifying both readings.
        seed, _ = self.roles[0]
        return {"instruction": "Return one SQL skeleton with all requested projections, joins, measures and "
                               "population rules. For the month itself use precisely two top-level WHERE "
                               "conjuncts on seed_field, >= start_inclusive and < end_exclusive, with typed "
                               "literals. Do not add a predicate for either date role elsewhere in WHERE.",
                "seed_field": seed, "start_inclusive": self.lower, "end_exclusive": self.upper}

    def question(self, language):
        template = {
            "it": "Quale data determina quali righe rientrano in {}: {} oppure {}? Indica il campo.",
            "fr": "Quelle date détermine quelles lignes appartiennent à {} : {} ou {} ? Indiquez le champ.",
            "es": "¿Qué fecha determina qué filas pertenecen a {}: {} o {}? Indica el campo.",
            "de": "Welches Datum bestimmt, welche Zeilen zu {} gehören: {} oder {}? Nenne das Feld.",
        }.get(language, "Which date determines membership for {}: {} or {}? Name the field.")
        left, right = (f"{label} ({ref})" for ref, label in self.roles)
        return template.format(self.period, left, right)

    def resolve(self, answer):
        # A reply can select a frozen role. Its prose cannot add a filter or amend the SQL.
        answer = answer.strip()
        selection = _SELECT.match(answer)
        matches = []
        for number, (ref, label) in enumerate(self.roles, 1):
            if answer.casefold() in (ref.casefold(), label.casefold()):
                return str(number)
            match = re.search(rf"(?<![\w.]){re.escape(ref)}(?!\w|\.\w)", answer, re.I)
            if match:
                matches.append((str(number), match))
        if not selection or len(matches) != 1:
            return None
        number, match = matches[0]
        suffix = _fold(answer[match.end():]).strip().removeprefix(")").strip().removesuffix(".")
        ref, label = self.roles[int(number)-1]
        table = _fold(ref.split(".")[0].replace("_", " "))
        period = re.escape(self.period)
        entity = re.escape(table)
        month = re.escape(self.period.split()[0])
        eligible = entity
        if f"completed {table}" in self.population:
            eligible = "(?:completed )?" + entity
        assignment = rf"to (?:determine which {entity} belong|assign {eligible}) to {period}"
        # A restatement must be entailed by the specified date and the declared row population.
        if label == "opening date" and f"month's {table}" in self.population:
            assignment += rf"(?:\. include qualifying open {entity})?"
        if label == "scheduled return date" and "how many returns" in self.population:
            assignment += rf"|and count all {entity} due in {month}, including {entity} without a recorded return"
        if suffix and not re.fullmatch(assignment, suffix):
            return None
        before = answer[selection.end():match.start()]
        description = _fold(before).strip().removeprefix("the ").removesuffix("(").strip().removesuffix(" from")
        if description not in ("", _fold(label), table.removesuffix("s") + " " + _fold(label)):
            return None
        if match.start() < selection.end() or re.search(r"[.!?;]", before) or _UNCERTAIN_SELECTION.search(before):
            return None
        return number


def infer_month_contrast(request, catalog, glossary, language):
    """Recognize only a full, unbound reporting month on one governed relation."""
    if language.contrastive_wording or language.date_ambiguous or any(
        catalog.fields[ref].kind.startswith(("DATE", "TIMESTAMP")) and binding["status"] == "explicit"
        for ref, binding in language.bindings.items()
    ):
        return None
    plain = _unquoted(request)
    folded = _fold(plain)
    matches = list(_CALENDAR.finditer(folded))
    if len(matches) != 1 or _NON_MONTH.search(folded):
        return None
    match, = matches
    lead = re.split(r"[,;]", folded, maxsplit=1)[0]
    if (match.end() > len(lead) or not _REPORT.search(lead)
            or any(match[key] for key in ("first", "day", "after"))
            or re.search(r"\b\d{4}-\d{2}|\b\d{1,2}[/.-]\d{1,2}[/.-]\d{4}\b", folded)):
        return None
    roles = {}
    for term in glossary.get("terms", ()):
        label = term.get("term")
        refs = term.get("columns", ())
        if (isinstance(label, str) and label.strip() and not re.search(r"[;()\n]", label)
                and isinstance(term.get("definition"), str) and term["definition"].strip()
                and isinstance(refs, (list, tuple)) and len(refs) == 1):
            field = catalog.fields.get(refs[0])
            if field and not field.path and field.kind in _TYPES:
                roles.setdefault(field.reference, set()).add(label.strip())
    if (len(roles) != 2 or any(len(labels) != 1 for labels in roles.values())
            or len({catalog.fields[ref].table for ref in roles}) != 1):
        return None
    bindings = tuple((ref, next(iter(labels))) for ref, labels in sorted(roles.items()))
    if bindings[0][1].casefold() == bindings[1][1].casefold():
        return None
    year, month = int(match["year"]), _MONTH[match["month"]]
    return MonthContrast(f"{match['month']} {year}", date(year, month, 1).isoformat(),
                         date(year + (month == 12), month % 12 + 1, 1).isoformat(), bindings, _fold(request).replace("’", "'"))


def compile_month_contrast(tree, contrast, catalog):
    """Change only the operands of the two ANDed population boundary comparisons."""
    scopes = traverse_scope(tree)
    where = tree.args.get("where")
    if len(scopes) != 1 or where is None:
        return ()
    scope, = scopes
    seed = contrast.roles[0][0]
    bounds = {}
    for term in _conjuncts(where.this):
        dated = [column for column in term.find_all(exp.Column)
                 if (field := catalog.fields.get(_reference(scope, column)))
                 and field.kind.startswith(("DATE", "TIMESTAMP"))]
        if not dated:
            continue
        if type(term) not in (exp.GTE, exp.LT) or len(dated) != 1 or term.this is not dated[0]:
            return ()
        if _reference(scope, term.this) != seed or type(term) in bounds:
            return ()
        expected = contrast.lower if isinstance(term, exp.GTE) else contrast.upper
        cast = term.expression
        if (not isinstance(cast, exp.Cast) or not isinstance(cast.this, exp.Literal)
                or not cast.this.is_string or cast.this.this not in (expected, f"{expected} 00:00:00")
                or cast.to.sql(dialect="postgres") not in _TYPES.values()):
            return ()
        bounds[type(term)] = term
    if len(bounds) != 2:
        return ()

    alternatives = []
    for ref, _ in contrast.roles:
        candidate = tree.copy()
        for original, copied in zip(_conjuncts(where.this), _conjuncts(candidate.args["where"].this), strict=True):
            if any(original is boundary for boundary in bounds.values()):
                field = catalog.fields[ref]
                copied.this.set("this", exp.to_identifier(field.column, quoted=True))
                value = contrast.lower if isinstance(copied, exp.GTE) else contrast.upper
                copied.set("expression", exp.cast(exp.Literal.string(value), _TYPES[field.kind]))
        alternatives.append(candidate.sql(dialect="postgres"))
    return tuple(alternatives)
