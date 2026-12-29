# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Request-side binding of scoped population, grain and presentation obligations."""
from dataclasses import replace
import re

from .bird_concept_graph import Concepts, _AGGREGATES, _match
from .bird_native_semantics import _fold
from .bird_seg_contract import OrderKey, Relationship, Unresolved


_QUOTED = re.compile(r"""(?<!\w)(?:"[^"]*"|'[^']*')""")
_ORDER = re.compile(r"\b(?:order(?:ed)? by|sort(?:ed)? by|ordina(?:re)? per|triez? par|ordena por|sortiert nach)\s+", re.I)
_CAP = re.compile(r"\s+(?:limit(?: to)?|limita a|limiter à|limitar a|begrenzt auf) ([1-9]\d{0,8})"
                  r"(?: rows?)?( with ties)?$", re.I)
_DIRECTION = re.compile(r" (asc(?:ending)?|desc(?:ending)?|crescente|decrescente|croissant|decroissant|"
                        r"ascendente|descendente|aufsteigend|absteigend)$")


def split_selection(request):
    """Split before predicate analysis, preserving text literals byte-for-byte."""
    body = request.strip().rstrip(".?!").strip()
    visible = _QUOTED.sub(lambda match: "#" * len(match[0]), body)
    cap = _CAP.search(visible)
    if cap:
        body, visible = body[:cap.start()], visible[:cap.start()]
    orders = list(_ORDER.finditer(visible))
    if len(orders) > 1 or cap and not orders:
        raise Unresolved("ambiguous", request)
    if not orders:
        return request, (), None, "none"
    marker, = orders
    tail = _fold(body[marker.end():]).strip()
    terms = tuple(re.split(r"\s*(?:,\s*(?:(?:then|poi|puis|luego|dann) )?|\b(?:then|poi|puis|luego|dann)\b)\s*", tail))
    if not all(terms):
        raise Unresolved("unknown", tail)
    return (body[:marker.start()].rstrip(" ,.;"), terms, int(cap[1]) if cap else None,
            ("include" if cap[2] else "exact") if cap else "none")


def _key(text, graph, contract):
    nulls = re.search(r" nulls (first|last)$", text)
    if nulls:
        text = text[:nulls.start()].strip()
    direction = _DIRECTION.search(text)
    descending = bool(direction and direction[1].startswith(("desc", "decr", "abst")))
    if direction:
        text = text[:direction.start()].strip()
    op, operand = _match(text, _AGGREGATES)
    if op:
        if op != contract.aggregate or graph.resolve(operand) != contract.metric:
            raise Unresolved("unknown", text)
        ref = op + ":" + contract.metric
    else:
        ref = graph.resolve(text)
        if ref not in (contract.dimension, *contract.extra_dimensions, *contract.projection):
            raise Unresolved("unknown", text)
    return OrderKey(ref, descending, nulls[1] == "first" if nulls else descending)


def bind_selection(contract, catalog, glossary, terms, limit, ties):
    """Evidence must come from the scoped schema. No AST or generated text is accepted."""
    population = (contract.outer_edge[1] if contract.outer_edge else contract.metric).split(".")[0]
    grouped = tuple(dict.fromkeys(x for x in (contract.dimension, *contract.extra_dimensions, *contract.entity_key) if x))
    grain = grouped if not contract.projection else tuple(
        ref for ref, field in catalog.fields.items() if field.table == population and field.primary_key)
    edges = {(".".join(link.left), ".".join(link.right)) for link in catalog.joins if not link.check_uniqueness}
    for compound in catalog.composite:
        if set(compound).issubset(contract.joins):
            edges.update(compound)
    relationships = []
    for child, parent in contract.joins:
        if (child, parent) not in edges:
            raise Unresolved("missing_evidence", child, (parent,))
        optional = contract.outer_edge and child.partition(".")[0] == contract.outer_edge[0].partition(".")[0]
        relationships.append(Relationship(child, parent, "one_to_many" if optional else "many_to_one"))
    graph = Concepts(catalog, glossary)
    order = tuple(_key(term, graph, contract) for term in terms)
    ordered = {k.field for k in order}
    if len(ordered) != len(order) or limit and ties == "exact" and (not grain or not set(grain) <= ordered):
        raise Unresolved("ambiguous", "ordering_or_ties", grain)
    sources = list(contract.sources) + graph.sources + [f"fk:{c}={p}" for c, p in contract.joins]
    return replace(contract, order=order, limit=limit, ties=ties, population=population, grain=grain,
                   relationships=tuple(relationships), sources=tuple(dict.fromkeys(sources)))
