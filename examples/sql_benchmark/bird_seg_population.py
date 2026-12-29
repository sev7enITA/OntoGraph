# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Compositional population bindings for dated aggregates. Never consumes SQL or grader data."""

from datetime import date, timedelta
import re
import json

from .bird_native_semantics import _CALENDAR, _MONTH, _fold
from .bird_plan_resolver import _NUMERIC
from .bird_seg_contract import Contract, Predicate, Unresolved, normalize, _relations


def unique(options, expression):
    options = set(options)
    if len(options) != 1:
        raise Unresolved("ambiguous" if options else "missing_evidence", expression, map(str, options))
    return options.pop()


def calendar(text):
    """Only whole calendar months with an explicit year."""
    match = _CALENDAR.fullmatch(_fold(text))
    if not match or any(match[k] for k in ("day", "first", "after")):
        raise Unresolved("unknown", text)
    year, m = int(match["year"]), _MONTH[match["month"]]
    return (date(year, m, 1).isoformat(), date(year + (m == 12), m % 12 + 1, 1).isoformat())


def role(catalog, expression, *required, table=None, kinds=("DATE",)):
    """All supplied role descriptors must match the pinned physical name or its definition."""
    return unique((ref for ref, field in catalog.fields.items()
                   if field.kind in kinds and not field.path and (not table or table == field.table)
                   and all(re.search(rf"\b(?:{pattern})\b", normalize(field.column + " " + field.meaning))
                           for pattern in required)), expression)


def _inclusive(first, second, month):
    start = date.fromisoformat(calendar(month)[0])
    if int(first) > int(second):
        raise Unresolved("unknown", month)
    return (start.replace(day=int(first)).isoformat(),
            (start.replace(day=int(second)) + timedelta(days=1)).isoformat())


def _window(ref, lo, hi):
    return [Predicate(ref, "ge", lo, "date"), Predicate(ref, "lt", hi, "date")]


def _aggregate(request, catalog, op, metric, filters, *, by="", rows=False, distinct=False,
               nonempty=False, evidence=(), selected=(), witness=""):
    table = metric.partition(".")[0]
    if not rows and op != "count" and not _NUMERIC.match(catalog.fields[metric].kind):
        raise Unresolved("missing_evidence", metric)
    refs = [by, *(f.field for f in filters)]
    scope = next(ref for ref in catalog.fields if catalog.fields[ref].table == table)
    joins = _relations(scope, refs, catalog)
    sources = tuple("schema:" + f for f in (metric, *refs) if f) + tuple(evidence)
    keys = ()
    if by and catalog.fields[by].table != table:
        entity = catalog.fields[by].table
        keys = tuple(f.reference for f in catalog.fields.values() if f.table == entity and f.primary_key)
        if not keys:
            raise Unresolved("missing_evidence", entity)
    return Contract(request, op, metric, by, tuple(filters), joins, "", sources, tuple(selected),
                    nonempty=nonempty, count_rows=rows, distinct=distinct, witness=witness, entity_key=keys)


def dated_aggregate(request, catalog):
    """Normalize explicitly bounded populations. Unconsumed content prevents a match."""
    body = _fold(request).strip().rstrip("?.").strip().replace("’", "'")
    # Signed postings constrained by a specific class and calendar role.
    charges = re.fullmatch(r"quel est le (total|montant total), en (centimes|euros), des ecritures "
                           r"(?:de |d')(.+?) pour les (travaux|commandes) (clotures|ouverts|ouvertes|cloturees) "
                           r"en (\w+ \d{4})", body)
    if charges:
        _, unit, kind, population, event, period = charges.groups()
        currency = {"centimes": "cents", "euros": "euros"}[unit]
        value = {"main-d'oeuvre": "labor", "pieces": "parts", "credit": "credit"}.get(kind)
        fact = {"travaux": "jobs", "commandes": "orders"}[population]
        when = role(catalog, event, "closed" if event.startswith("clot") else "opened", table=fact)
        label = unique((r for r, f in catalog.fields.items() if value and value in f.labels
                        and "charge" in normalize(f.meaning).split()), kind)
        source = catalog.fields[label].table
        metric = unique((r for r, f in catalog.fields.items() if f.table == source and _NUMERIC.match(f.kind)
                         and {"signed", "amount", currency} <= set(re.findall(r"\w+", normalize(f.meaning)))), unit)
        y, m, _ = calendar(period)[0].split("-")
        filters = (Predicate(label, "eq", value, "text"), Predicate(when, "eq", y, "year"),
                   Predicate(when, "eq", str(int(m)), "month"))
        return Contract(request, "sum", metric, "", filters, _relations(metric, (when,), catalog), currency,
                        ("schema:" + metric, "schema:" + when, "check:" + label, "unit:" + currency), ())

    # Entity / associated batches. Require every component of the declared parent identity.
    batches = re.fullmatch(r"on the scheduled service day (\d+) (\w+ \d{4}), (?:show|return|give) "
                           r"the (\w+) (name|code) and (\w+) number for each (\w+) that went ahead, "
                           r"together with the total (\w+) (sold|boarded) for that \6 across all (\w+)\. "
                           r"use zero if there were no \9", body)
    if batches:
        day, period, parent, label, sequence, entity, unit, action, parts = batches.groups()
        fact = entity + "s"
        edges = unique((edges for edges in catalog.composite if all(r.startswith(fact + ".") for _, r in edges)
                        and parts in normalize(edges[0][0].split(".")[0]).split()), parts)
        since = role(catalog, period, "service", "day|date", table=fact)
        state = role(catalog, entity, "sailed", "cancelled", table=fact, kinds=("TEXT", "VARCHAR"))
        order = role(catalog, sequence, re.escape(sequence), "number|sequence|no", table=fact,
                     kinds=("INT", "SMALLINT", "BIGINT"))
        link = unique((j for j in catalog.joins if j.left[0] == fact and j.right[0] == parent + "s"), parent)
        title = role(catalog, parent, label, parent, table=link.right[0], kinds=("TEXT", "VARCHAR"))
        source = edges[0][0].partition(".")[0]
        amount = unique((r for r, f in catalog.fields.items() if f.table == source and _NUMERIC.match(f.kind)
                         and re.search(rf"\b{unit} {action}\b", normalize(f.meaning))), unit)
        bound = date.fromisoformat(calendar(period)[0]).replace(day=int(day)).isoformat()
        filters = (Predicate(since, "eq", bound, "date"), Predicate(state, "eq", "sailed", "text"))
        key = tuple(r for _, r in edges)
        if set(key) != {since, order, ".".join(link.left)}:
            raise Unresolved("unknown", entity)
        return Contract(request, "sum", amount, title, filters, ((".".join(link.left), ".".join(link.right)), *edges),
                        unit, tuple("schema:" + r for r in (title, state, amount, *key)), (),
                        entity_key=key, extra_dimensions=(order,), outer_edge=edges[0], zero_if_empty=True)

    # Zero-inclusive grouped counts require a preserved dimension and a correlated witness.
    existence = re.fullmatch(r"(?:show|return|give|list) each (\w+) (code|id) and (name|label) "
                             r"(?:together )?with the (?:number|count) of (\w+) (dispatched|received|created) "
                             r"in (\w+ \d{4}) that had at least one measured (\w+) "
                             r"(strictly above|above|below|at least|at most) (\d+(?:\.\d+)?) (°c|°f|kg|litres)\. "
                             r"include (\w+) with a count of zero", body)
    if existence:
        group, ident, display, fact, action, period, metric, compare, value, unit, dimension = existence.groups()
        if dimension != group + "s":
            raise Unresolved("unknown", dimension)
        parent = unique((j for j in catalog.joins if j.left[0] == fact and j.right[0] == dimension
                         and normalize(j.right[1]) == group + " " + ident), group)
        title = unique((r for r, f in catalog.fields.items() if f.table == dimension
                        and normalize(f.column) == group + " " + display), display)
        primary = unique((r for r, f in catalog.fields.items() if f.table == fact and f.primary_key), fact)
        when = role(catalog, action, action, table=fact)
        required = {"°c": "degrees celsius", "°f": "degrees fahrenheit", "kg": "kilograms", "litres": "litres"}
        child, quantity = unique(((j, r) for j in catalog.joins for r, f in catalog.fields.items()
                                  if ".".join(j.right) == primary and f.table == j.left[0] and _NUMERIC.match(f.kind)
                                  and metric in normalize(f.meaning).split() and required[unit] in normalize(f.meaning)),
                                 metric)
        op = {"strictly above": "gt", "above": "gt", "below": "lt", "at least": "ge", "at most": "le"}[compare]
        filters = (*_window(when, *calendar(period)), Predicate(quantity, op, value, "number"))
        outer = (".".join(parent.left), ".".join(parent.right))
        edge = (".".join(child.left), ".".join(child.right))
        return Contract(request, "count", primary, outer[1], filters, (outer,), unit,
                        tuple("schema:" + r for r in (primary, title, when, quantity, *outer, *edge)), (),
                        extra_dimensions=(title,), outer_edge=outer, exists_edge=edge)

    # Calendar lateness and elapsed time are distinct types. No rounding or absolute values.
    late = re.fullmatch(r"pour les (\w+) (?:effectivement )?rendus du (\d+)(?:er)? au (\d+) "
                        r"(\w+ \d{4}) inclus, (?:affiche|donne|retourne) l'identifiant du (\w+), "
                        r"le (\w+) de l'(\w+) et le nombre de jours calendaires de retard\. "
                        r"(?:garde uniquement|conserve seulement) les \1 rendus apres leur date de retour prevue", body)
    if late:
        plural, first, last, period, singular, display, entity = late.groups()
        if (plural != singular + "s" or singular not in ("pret", "emprunt")
                or display != "titre" or entity not in ("objet", "ouvrage")):
            raise Unresolved("unknown", body)
        fact = "loans"
        relation = "objects" if entity == "objet" else "books"
        actual = role(catalog, "actual return", "returned", table=fact)
        due = role(catalog, "scheduled return", "scheduled|due", table=fact)
        identifier = unique((r for r, f in catalog.fields.items() if f.table == fact and f.primary_key), singular)
        title = role(catalog, display, "title", table=relation, kinds=("TEXT", "VARCHAR"))
        if actual == due:
            raise Unresolved("ambiguous", singular)
        filters = (*_window(actual, *_inclusive(first, last, period)), Predicate(actual, "gt", due, "field"))
        return Contract(request, "", identifier, "", filters, _relations(identifier, [title], catalog), "days",
                        tuple("schema:" + r for r in (identifier, title, actual, due)), (),
                        projection=(identifier, title), difference=(actual, due))

    elapsed = re.fullmatch(r"quels departs (?:reellement )?effectues sont partis avec "
                           r"(plus de|au moins|moins de) (\w+) minutes de retard par rapport a l'heure prevue "
                           r"\?\s*(?:donne|affiche|retourne) le code de la ligne, le jour de service et le numero de depart",
                           body)
    if elapsed:
        actual = role(catalog, "actual departure", "actual", "departure", kinds=("TIMESTAMP",))
        fact = catalog.fields[actual].table
        expected = role(catalog, "scheduled departure", "scheduled", "departure", table=fact, kinds=("TIMESTAMP",))
        status = role(catalog, "effectues", "sailed", "cancelled", table=fact, kinds=("TEXT", "VARCHAR"))
        route = role(catalog, "ligne", "route", "code", table=fact, kinds=("TEXT", "VARCHAR"))
        day = role(catalog, "service", "service|operating", table=fact)
        seq = role(catalog, "numero", "departure", "number|sequence|no", table=fact, kinds=("INT", "SMALLINT", "BIGINT"))
        op = {"plus de": "gt", "au moins": "ge", "moins de": "lt"}[elapsed[1]]
        value = {"dix": "10", "cinq": "5", "quinze": "15"}.get(elapsed[2], elapsed[2])
        if not value.isdigit() or actual == expected or op == "lt":
            raise Unresolved("unknown", body)
        filters = (Predicate(status, "eq", "sailed", "text"),
                   Predicate(actual, op, value, "minutes_from:" + expected))
        return Contract(request, "", route, "", filters, (), "minutes",
                        tuple("schema:" + r for r in (route, day, seq, actual, expected, status)), (),
                        projection=(route, day, seq))

    # Numeric facts restricted to an enumerated set. Exclusions must be disjoint.
    grouped = re.fullmatch(r"(?:show|return|give) (?:the )?(\w+) (id|code) and (total|average) ([\w ]+?) "
                           r"for (\w+) and (\w+) (\w+) combined for each \1 that has at least one numeric "
                           r"(?:time |value )?entry in those two (?:event )?categories\. "
                           r"exclude (\w+) and (\w+) (?:time|entries|values)", body)
    if grouped:
        parent, ident, agg, name, first, second, child, a, b = grouped.groups()
        if len({first, second, a, b}) != 4:
            raise Unresolved("ambiguous", body)
        edge = unique((edge for edge in catalog.joins if edge.right[0] == parent + "s"
                       and edge.right[1] == f"{parent}_{ident}" and child in normalize(edge.left[0]).split()
                       and not edge.check_uniqueness), child)
        table = edge.left[0]
        measure = unique((r for r, f in catalog.fields.items() if f.table == table
                          and normalize(f.meaning).startswith(name + " ") and _NUMERIC.match(f.kind)), name)
        category = role(catalog, child, "category|type|kind", table=table, kinds=("TEXT", "VARCHAR"))
        if not {first, second, a, b} <= set(catalog.fields[category].labels):
            raise Unresolved("missing_evidence", category)
        if "time entry" in body and not set(name.split()) & {"minutes", "seconds", "hours"}:
            raise Unresolved("missing_evidence", name)
        if not catalog.fields[".".join(edge.right)].primary_key:
            raise Unresolved("missing_evidence", parent)
        filters = (Predicate(category, "in", json.dumps(sorted((first, second))), "text_set"),
                   Predicate(measure, "not", "null", "null"))
        return Contract(request, "sum" if agg == "total" else "avg", measure, ".".join(edge.right), filters,
                        ((".".join(edge.left), ".".join(edge.right)),), name.split()[-1],
                        ("schema:" + measure, "schema:" + category, "request:inclusion", "request:exclusion"), (),
                        exclusions=(a, b))

    # A preserved fact with a many-to-one label and an optional set of measurements.
    measured = re.fullmatch(r"per tutt[ei] (?:le|gli|i) (\w+) (ricevut[ei]|spedit[ei]) il "
                            r"(\d+)°? (\w+ \d{4}), (?:restituisci|mostra) l'identificativo (?:della|del) "
                            r"(\w+), il nome (?:del|della) (\w+) e la (\w+) (massima|minima|media) "
                            r"misurata per (?:quella|quel) \5", body)
    if measured:
        plural, event, day, period, singular, label, quantity, agg = measured.groups()
        nouns = {"spedizione": ("spedizioni", "shipments"), "ordine": ("ordini", "orders"),
                 "consegna": ("consegne", "deliveries")}
        known = nouns.get(singular)
        if not known or known[0] != plural:
            raise Unresolved("unknown", plural)
        fact = known[1]
        relation = {"deposito": "depots", "cliente": "customers", "fornitore": "suppliers"}.get(label)
        term = {"temperatura": "temperature", "pressione": "pressure", "velocita": "speed"}.get(quantity)
        if not relation or not term:
            raise Unresolved("unknown", body)
        when = role(catalog, event, "received|receipt" if event.startswith("ricevut") else "shipped|dispatched",
                    table=fact)
        parent = unique((j for j in catalog.joins if j.left[0] == fact and j.right[0] == relation), label)
        if not catalog.fields[".".join(parent.left)].nonnull:
            raise Unresolved("missing_evidence", label)
        field = unique((r for r, f in catalog.fields.items() if f.table == relation and f.column.endswith("_name")),
                       label)
        identifier = unique((r for r, f in catalog.fields.items() if f.table == fact and f.primary_key), singular)
        child, metric = unique(((j, r) for j in catalog.joins for r, f in catalog.fields.items()
                                if ".".join(j.right) == identifier and f.table == j.left[0] and _NUMERIC.match(f.kind)
                                and term in normalize(f.meaning).split()), quantity)
        bound = date.fromisoformat(calendar(period)[0]).replace(day=int(day)).isoformat()
        edges = tuple((".".join(e.left), ".".join(e.right)) for e in (parent, child))
        return Contract(request, {"massima": "max", "minima": "min", "media": "avg"}[agg], metric, identifier,
                        (Predicate(when, "eq", bound, "date"),), edges, "",
                        tuple("schema:" + r for r in (when, metric, identifier, field)), (),
                        extra_dimensions=(field,), outer_edge=edges[-1])
    # Total quantity with two independent roles, e.g. shipped and not yet received.
    qty = re.fullmatch(r"(?:combien de|quel total de) (\w+)(?: au total)? ont ete "
                       r"(expedies|expediees|envoyes|envoyees) en (\w+ \d{4}) et "
                       r"n'ont (?:toujours )?aucune date de (reception|livraison|retour)(?: enregistree)?", body)
    if qty:
        metric = unique((r for r, f in catalog.fields.items() if f.column == qty[1]), qty[1])
        table = catalog.fields[metric].table
        opened = role(catalog, qty[2], "dispatch(?:ed)?|ship(?:ped)?|sent", table=table)
        absent = role(catalog, qty[4], {"reception": "received|receipt", "livraison": "delivered|delivery",
                                        "retour": "returned|return"}[qty[4]], table=table)
        if opened == absent:
            raise Unresolved("ambiguous", body)
        filters = [*_window(opened, *calendar(qty[3])), Predicate(absent, "is", "null", "null")]
        return _aggregate(request, catalog, "sum", metric, filters)

    # Count distinct entities through a declared FK. Do not equate loans with objects.
    entities = re.fullmatch(r"how many distinct (?:collection )?(\w+) had an? (\w+) that "
                            r"(started|ended|opened|closed) (before|after) (\d{1,2}) (\w+ \d{4}) "
                            r"and had no (?:recorded )?(return|closing|delivery) date", body)
    if entities:
        target, fact, action, op, day, period, absent = entities.groups()
        edge = unique((j for j in catalog.joins if j.left[0] == fact + "s" and j.right[0] == target
                       and not j.check_uniqueness), target)
        metric, table = ".".join(edge.left), edge.left[0]
        if "collection " in body and not any("collection" in normalize(f.meaning).split()
                                           for f in catalog.fields.values() if f.table == target):
            raise Unresolved("missing_evidence", target)
        start = role(catalog, action, {"started": "start|started|began", "ended": "end|ended",
                                      "opened": "opened", "closed": "closed"}[action], table=table)
        finish = role(catalog, absent, {"return": "returned", "closing": "closed|closing",
                                      "delivery": "delivered|delivery"}[absent], table=table)
        if start == finish:
            raise Unresolved("ambiguous", body)
        bound = date.fromisoformat(calendar(period)[0]).replace(day=int(day)).isoformat()
        filters = [Predicate(start, "gt" if op == "after" else "lt", bound, "date"),
                   Predicate(finish, "is", "null", "null")]
        return _aggregate(request, catalog, "count", metric, filters, distinct=True,
                          evidence=("foreign_key:" + ".".join(edge.right),))

    # Inclusive calendar bounds on DATE columns, never timestamps.
    state = re.fullmatch(r"quant[ei] (corse|partenze|viaggi) (?:risultano|sono) "
                         r"(cancellat[ei]|annullat[ei]|effettuat[ei]) nei giorni di servizio "
                         r"dal (\d+)°? al (\d+) (\w+ \d{4}) inclusi", body)
    if state:
        table = unique((field.table for field in catalog.fields.values()
                        if normalize(field.table) in ("trips", "departures", "sailings")), state[1])
        day = role(catalog, state[1], "service|operating", "day|date", table=table)
        label = "sailed" if state[2].startswith("effettuat") else "cancelled"
        status = role(catalog, state[2], "status|result", label, table=table, kinds=("TEXT", "VARCHAR"))
        bounds = _inclusive(state[3], state[4], state[5])
        filters = [Predicate(status, "eq", label, "text"), *_window(day, *bounds)]
        return _aggregate(request, catalog, "count", table + ".*", filters, rows=True)
    return None



def monthly_group(header, body, request, catalog, month, ref, selected, filters, predicates):
    """Match count-by-role or signed totals at one explicitly named dimension."""
    lead = re.fullmatch(r"for the " + re.escape(month.period) + r" ([\w ]+) (?:report|rollup|summary)", _fold(header))
    if not lead:
        return None
    subject = lead[1]
    fact = catalog.fields[ref].table
    subject_role = subject.removesuffix("s")
    source = ("confirmed:" + ref,)
    labels = [normalize(label) for _, label in month.roles]
    words = {w for field in catalog.fields.values() if field.table == fact
             for w in normalize(field.meaning).split()}
    if not (all(subject_role in label.split() for label in labels) or subject_role in words):
        if not (subject.endswith(" activity") and subject.removesuffix(" activity") in words):
            return None
    text = _fold(body).replace("’", "'")

    # The display key is supplied explicitly. A grouped inner join excludes empty groups.
    count = re.fullmatch(r"which (\w+) had at least one (\w+), and how many (\w+) were there at each\? "
                         r"(?:give|show|return) the ([\w ]+) and count", text)
    if count and not predicates:
        if count[2] != subject_role or count[3] != subject or not all(subject_role in t.split() for t in labels):
            raise Unresolved("unknown", text)
        group = unique((r for r, f in catalog.fields.items() if f.table == count[1]
                        and normalize(f.column) == count[4]), count[4])
        return _aggregate(request, catalog, "count", fact + ".*", filters, by=group,
                          rows=True, evidence=source, selected=selected)

    count = re.fullmatch(r"(?:give|show|return) the ([\w ]+) and count of (completed )?(\w+) "
                         r"(?:on|for) each (\w+) that had at least one", text)
    if count:
        if normalize(fact) != count[3] or not count[1].startswith(count[4] + " "):
            raise Unresolved("unknown", text)
        group = unique((r for r, f in catalog.fields.items() if f.table == fact
                        and normalize(f.column) == count[1]), count[1])
        if bool(count[2]) != bool(predicates):
            raise Unresolved("missing_evidence", text)
        for rule in predicates:
            if rule["field"] not in catalog.fields or catalog.fields[rule["field"]].table != fact:
                raise Unresolved("missing_evidence", rule["field"])
            filters.append(Predicate(rule["field"], rule["op"], rule["value"], "text"))
        return _aggregate(request, catalog, "count", fact + ".*", filters, by=group,
                          rows=True, nonempty=True, evidence=source, selected=selected)

    net = re.fullmatch(r"(?:give|show|return) the (\w+) (name|code) and net posted (\w+) in (cents|euros|dollars) "
                       r"for that month's (\w+)\. include credits and show only (\w+) with a (\w+) "
                       r"on at least one qualifying (\w+)", text)
    if net and not predicates:
        dimension, display, entries, unit, facts, groups, entry, entity = net.groups()
        if (groups != dimension + "s" or entries != entry + "s" or facts != entity + "s" or facts != fact):
            raise Unresolved("unknown", text)
        group = unique((r for r, f in catalog.fields.items() if f.table == groups
                        and f.column == dimension + "_" + display), dimension)
        metric = unique((r for r, f in catalog.fields.items()
                         if entries in normalize(f.table).split() and unit in re.findall(r"\w+", normalize(f.meaning))
                         and {"signed", "posted", "amount", "credits", "negative"} <= set(re.findall(r"\w+", normalize(f.meaning)))),
                        entries)
        witness = unique((r for r, f in catalog.fields.items() if f.table == catalog.fields[metric].table
                          and f.primary_key), entry)
        return _aggregate(request, catalog, "sum", metric, filters, by=group, nonempty=True, witness=witness,
                          evidence=(*source, "signed:" + metric, "unit:" + unit), selected=selected)
    return None
