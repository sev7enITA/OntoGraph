# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Compile combinations of catalog concepts and graph edges without inspecting a SQL proposal."""
from collections import defaultdict
from datetime import date
import re

from .bird_native_semantics import _fold, _MONTH, _NULL_STATE
from .bird_plan_resolver import _NUMERIC
from .bird_seg_contract import Contract, Predicate, Unresolved, _relations, _OP, _AGG, _unit, _UNIT

# Closed vocabulary for operators and field labels, not database-specific sentences.
_WORDS = {
    "customer": "cliente client kunde", "product": "prodotto produit producto produkt",
    "start": "inizio debut inicio beginn", "end": "fine fin ende",
    "opening": "apertura ouverture eroeffnung", "closing": "chiusura fermeture cierre",
    "delivery": "consegna livraison entrega lieferung", "arrival": "arrivo arrivee llegada ankunft",
    "departure": "partenza depart salida abfahrt", "payment": "pagamento paiement pago zahlung",
    "address": "indirizzo adresse direccion", "total": "totale", "volume": "volumen",
    "name": "nome nom nombre bezeichnung namen",
    "code": "codice codigo kennung",
    "id": "identifier identificativo identificatore identifiant identificador",
    "date": "data fecha datum", "year": "anno annee ano jahr",
    "month": "mese mois mes monat", "day": "giorno jour dia tag",
    "number": "numero nummer", "time": "ora heure hora zeit",
    "price": "prezzo prix precio preis", "cost": "costo cout coste kosten",
    "amount": "importo montant importe betrag", "quantity": "quantita quantite cantidad menge",
    "weight": "peso poids gewicht", "city": "citta ville ciudad stadt",
    "country": "paese pays pais land", "category": "categoria categorie kategorie",
    "status": "stato statut estado", "type": "tipo typ",
    "duration": "durata duree duracion dauer", "value": "valore valeur valor wert",
    "minutes": "minuti minutos minuten", "hours": "ore heures horas stunden",
    "units": "unita unites unidades einheiten", "cents": "centesimi centimes centimos cent",
    "title": "titolo titre titulo titel", "label": "etichetta libelle etiqueta",
    "region": "regione", "zone": "zona", "capacity": "capacita capacite capacidad kapazitaet",
}
_WORD = {item: concept for concept, choices in _WORDS.items() for item in choices.split()}
_ARTICLES = set("the il lo le gli i la l el los las les der den das die des de du di del della delle dell d of von".split())
_OPERATORS = {**_OP, "on or after": "ge", "on or before": "le",
              "est superieur a": "gt", "es mayor que": "gt", "mayor que": "gt", "uber": "gt",
              "est inferieur a": "lt", "es menor que": "lt", "menor que": "lt", "unter": "lt",
              "maggiore di": "gt", "superiore a": "gt", "plus de": "gt", "mas de": "gt",
              "mehr als": "gt", "au moins": "ge", "almeno": "ge", "mindestens": "ge", "al menos": "ge",
              "meno di": "lt", "moins de": "lt", "menos de": "lt", "weniger als": "lt", "inferiore a": "lt",
              "prima di": "lt", "dopo": "gt", "avant": "lt", "apres": "gt", "nach dem": "gt",
              "uguale a": "eq", "egal a": "eq", "igual a": "eq", "gleich": "eq",
              "al massimo": "le", "como maximo": "le", "non superiore a": "le", "au plus": "le", "hochstens": "le",
              "is null": "is", "is missing": "is", "is not null": "not", "is recorded": "not",
              "est nul": "is", "e nullo": "is", "es nulo": "is", "ist null": "is"}
_AGGREGATES = {**_AGG, "suma": "sum", "totaux": "sum", "gesamtzahl": "count",
               "nombre de": "count", "numero di": "count", "number of": "count",
               "how many": "count", "quanti": "count", "quante": "count", "combien de": "count",
               "cuantas": "count", "cuantos": "count", "wie viele": "count", "anzahl": "count",
               "massimo": "max", "minimo": "min", "highest": "max", "lowest": "min"}
_COMMAND = re.compile(r"^(?:show|display|return|give(?: me)?|list|provide|calculate|what is|what are|"
                      r"elenca|indica|mostra|restituisci|calcola|qual e|donnez?|affichez?|listez?|quel est|"
                      r"muestra|muestre|devuelve|indica|calcula|cual es|zeige|gib mir|berechne|liste)\s+")
_EACH = r"(?:for (?:each|every)|per (?:ogni|ciascun)|pour chaque|para cada|fuer jede[nsm]?)"
_BY = r"(?:by|per|par|por|nach|grouped by|raggruppat[io] per|groupes par|agrupados por|gruppiert nach)"
_SPLIT = r"\s*(?:,|\band\b|\be\b|\bet\b|\by\b|\bund\b)\s*"


def _key(text):
    words = re.findall(r"\w+", text.replace("_", " "))
    return tuple(_WORD.get(word, word) for word in words if word not in _ARTICLES)


def _forms(text):
    key = _key(text)
    if key:
        yield key
        if key[-1].endswith("s") and not key[-1].endswith(("ss", "us")):
            yield (*key[:-1], key[-1][:-1])


class Concepts:
    def __init__(self, catalog, glossary):
        self.catalog = catalog
        self.labels, self.entities = defaultdict(set), defaultdict(set)
        self.sources = []
        self.descriptions = defaultdict(set)
        self.alias_sources = defaultdict(set)
        for ref, field in catalog.fields.items():
            if field.path:
                continue
            table = _fold(field.table)
            for entity in _forms(table):
                self.entities[entity].add(field.table)
                for label in _forms(_fold(field.column)):
                    self.labels[label].add(ref)
                    self.labels[entity + label].add(ref)
                    if len(label) == 1:
                        self.labels[label + entity].add(ref)
            # Definitions only contribute whole descriptive labels, never substrings or formulas.
            if re.fullmatch(r"[\w ]{1,60}", field.meaning) and not re.search(
                    r"\b(?:not|except|minus|plus|adjusted|computed|excluding|including|before|after)\b",
                    _fold(field.meaning)):
                label = _key(_fold(field.meaning))
                if label:
                    self.descriptions[_fold(field.meaning).strip()].add(ref)
        for term in glossary.get("terms", ()):
            columns = term.get("columns", ())
            for alias in (term["term"], *term.get("aliases", ())):
                label = _key(_fold(alias))
                for ref in columns:
                    self.labels[label].add(ref)
                    if (len(columns) != 1 or ref not in catalog.fields or not term.get("definition")
                            or term.get("formula") or term.get("value_binding")
                            or term.get("domain", glossary.get("domain")) != glossary.get("domain")
                            or term.get("metric_definition", {"field": ref}) != {"field": ref}):
                        self.labels[label].add("unverified")
                    self.alias_sources[label, ref].add(term["id"])

    def resolve(self, text, *, entity=False):
        if not re.fullmatch(r"[\w '’]+", text.strip()):
            raise Unresolved("unknown", text)
        key = _key(text)
        refs = (self.entities if entity else self.labels).get(key, set())
        description = self.descriptions.get(_fold(text).strip(), set()) if not entity else set()
        refs = refs | description
        if len(refs) != 1 or "unverified" in refs:
            raise Unresolved("ambiguous" if refs else "unknown", text, refs)
        ref, = refs
        sources = self.alias_sources[key, ref]
        if len(sources) > 1:
            raise Unresolved("ambiguous", text, sources)
        if description:
            self.sources.append("meaning:" + ref)
        self.sources.append(next(iter(sources), "schema:" + ref))
        return ref


def _match(text, terms):
    for name in sorted(terms, key=len, reverse=True):
        if text.startswith(name + " "):
            return terms[name], text[len(name):].strip()
    return None, text


def _predicate(clause, concepts, literals):
    # A predicate is always anchored to a named, typed field.
    state = _NULL_STATE.fullmatch(clause)
    if state:
        ref = concepts.resolve(state["field"])
        field = concepts.catalog.fields[ref]
        if state["state"] != "null" and any(_fold(x) == state["state"] for x in field.labels):
            raise Unresolved("ambiguous", clause)
        absent = (state["state"] in ("missing", "null", "absent")) != bool(state["neg"])
        return Predicate(ref, "is" if absent else "not", "null", "null"), ""
    for op in sorted(_OPERATORS, key=len, reverse=True):
        key = " " + op
        if key not in clause:
            continue
        name, _, value = clause.partition(key)
        if value and not value.startswith(" "):
            continue
        ref = concepts.resolve(name.removesuffix(" is"))
        field = concepts.catalog.fields[ref]
        value, code = value.strip(), _OPERATORS[op]
        if code in ("is", "not") and not value:
            return Predicate(ref, code, "null", "null"), ""
        if field.kind in ("TEXT", "VARCHAR", "CHAR") and code in ("eq", "ne"):
            if value not in literals and value in field.labels and sum(_fold(k) == value for k in field.labels) == 1:
                return Predicate(ref, code, value, "text"), ""
            if value not in literals:
                raise Unresolved("missing_evidence", value)
            return Predicate(ref, code, literals[value], "text"), ""
        if field.kind == "DATE":
            value = literals.get(value, value)
            if date.fromisoformat(value).isoformat() != value:
                raise Unresolved("unknown", value)
            return Predicate(ref, code, value, "date"), ""
        numeric = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)(?: ([\w³°]+))?", value)
        if numeric and _NUMERIC.match(field.kind) and op not in ("after", "before", "avant", "apres"):
            return Predicate(ref, code, numeric[1], "number"), _unit(numeric[2], field)
        raise Unresolved("missing_evidence", clause)
    period = re.fullmatch(r"(.+?) (?:in|nel|en|im) (\w+) (\d{4})", clause)
    if period and period[2] in _MONTH:
        ref = concepts.resolve(period[1])
        if concepts.catalog.fields[ref].kind != "DATE":
            raise Unresolved("missing_evidence", clause)
        y, m = int(period[3]), _MONTH[period[2]]
        return (Predicate(ref, "ge", date(y, m, 1).isoformat(), "date"),
                Predicate(ref, "lt", date(y + (m == 12), m % 12 + 1, 1).isoformat(), "date")), ""
    raise Unresolved("unknown", clause)


def compose(request, catalog, glossary):
    """Combine declared fields, predicates, measures and FK paths. Reject residual clauses."""
    graph = Concepts(catalog, glossary)
    literals = {}
    if "__literal" in request.casefold():
        raise Unresolved("unknown", request)

    def mask(match):
        placeholder = f"__literal{len(literals)}"
        literals[placeholder] = match[0][1:-1]
        return placeholder

    body = _fold(re.sub(r"""(?<!\w)(?:"[^"]*"|'[^']*')""", mask, request)).strip().strip("¿?").rstrip(".").strip()
    body = " ".join(body.split())
    if " où " in request.casefold():
        body = body.replace(" ou ", " where ", 1) if " ou " not in request.casefold() else body
    # Each source restriction is checked against the metric / projection, never treated as filler.
    front = re.fullmatch(_EACH + r" ([\w ]+), (.+)", body)
    entity = ""
    if front:
        entity, body = front.groups()
    parts = re.split(r" (?:where|quando|dove|con filtro|pour lesquels|donde|wo|bei denen) ", body)
    if len(parts) > 2:
        raise Unresolved("unknown", request)
    filters, units = [], set()
    if len(parts) == 2:
        if re.search(r"\d,\d", parts[1]):
            raise Unresolved("unknown", parts[1])
        for clause in re.split(_SPLIT, parts[1]):
            test, unit = _predicate(clause, graph, literals)
            filters.extend(test if isinstance(test, tuple) else (test,))
            if unit:
                units.add(unit)
    if len(units) > 1:
        raise Unresolved("ambiguous", request)
    body = _COMMAND.sub("", parts[0]).strip()
    tail = re.fullmatch(r"(.+?) " + _EACH + r" ([\w ]+)", body)
    if tail:
        if entity:
            raise Unresolved("ambiguous", entity)
        body, entity = tail.groups()
    scoped = re.fullmatch(r"(.+?) (?:from|dans|dalla tabella|de la tabla|aus) ([\w ]+)", body)
    relation = ""
    if scoped:
        body, entity_name = scoped.groups()
        relation = graph.resolve(entity_name, entity=True)
    chunks = re.split(r" " + _BY + " ", body)
    if len(chunks) > 2:
        raise Unresolved("unknown", request)
    outputs = re.split(_SPLIT, chunks[0])
    head = re.sub(r"^(?:the|il|la|le|el|die|der|das) ", "", outputs[-1])
    op, operand = _match(head, _AGGREGATES)
    if not op:
        for suffix, agg in _AGGREGATES.items():
            if head.endswith(" " + suffix):
                op, operand = agg, head[:-len(suffix)].strip()
                break
    dims = tuple(graph.resolve(part) for part in re.split(_SPLIT, chunks[1])) if len(chunks) == 2 else ()
    entity_table = ""
    if entity:
        if dims:
            raise Unresolved("ambiguous", entity)
        if _key(entity) in graph.entities:
            entity_table = graph.resolve(entity, entity=True)
        else:
            dims = (graph.resolve(entity),)
    projection, rows, distinct = (), False, False
    if op:
        leading = tuple(graph.resolve(part) for part in outputs[:-1])
        if entity_table:
            if not leading or any(catalog.fields[v].table != entity_table for v in leading):
                raise Unresolved("missing_evidence", entity)
            dims = leading
        if leading and leading != dims:
            raise Unresolved("unknown", chunks[0])
        if op == "count" and _key(operand) in graph.entities:
            table = graph.resolve(operand, entity=True)
            metric = table + ".*"
            rows = True
        else:
            distinct = operand.startswith("distinct ")
            metric = graph.resolve(operand.removeprefix("distinct "))
            field = catalog.fields[metric]
            if "meaning:" + metric in graph.sources and _fold(operand).strip() == _fold(field.meaning).strip():
                for word in _fold(operand).split():
                    if word in _UNIT:
                        units.add(_unit(word, field))
                if len(units) > 1:
                    raise Unresolved("ambiguous", operand)
            if op != "count" and not _NUMERIC.match(field.kind):
                raise Unresolved("missing_evidence", operand)
            if (op != "count" and _key(operand) != _key(_fold(field.column))
                    and _fold(operand).strip() != _fold(field.meaning).strip() and not any(
                    term.get("metric_definition") == {"field": metric} and
                    _key(operand) in [_key(_fold(label)) for label in (term["term"], *term.get("aliases", ()))]
                    for term in glossary.get("terms", ()))):
                raise Unresolved("missing_evidence", operand)
    elif not dims and _COMMAND.match(parts[0]):
        projection = tuple(graph.resolve(part) for part in outputs)
        metric = projection[0]
    else:
        raise Unresolved("unknown", request)
    source = metric.split(".")[0]
    if relation and relation != source or entity_table and entity_table != source:
        raise Unresolved("missing_evidence", source)
    entity_key = ()
    if entity_table and op:
        entity_key = tuple(ref for ref, field in catalog.fields.items() if field.table == entity_table and field.primary_key)
        if not entity_key:
            raise Unresolved("missing_evidence", entity)
    refs = [*dims, *projection, *(item.field for item in filters)]
    paths = _relations(metric, refs, catalog)
    if any(not catalog.fields[left].nonnull for left, right in paths):
        raise Unresolved("missing_evidence", "nullable relationship")
    sources = graph.sources + [f"fk:{left}={right}" for left, right in paths]
    return Contract(request, op or "", metric, dims[0] if dims else "", tuple(filters), paths,
                    next(iter(units), ""), tuple(sources), (), projection=projection,
                    count_rows=rows, distinct=distinct, entity_key=entity_key, extra_dimensions=dims[1:])
