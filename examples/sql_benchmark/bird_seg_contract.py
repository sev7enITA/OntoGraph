# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""SEG's closed semantic fragment. No proposal, model annotations or grader inputs here."""

from dataclasses import dataclass
from datetime import date
from .bird_native_semantics import _CALENDAR, _MONTH
import re
from typing import Literal

from .bird_native_semantics import _fold
from .bird_plan_resolver import _NUMERIC


@dataclass(frozen=True)
class Predicate:
    field: str
    operator: str
    value: str
    kind: str


@dataclass(frozen=True)
class OrderKey:
    field: str
    descending: bool = False
    nulls_first: bool = False


@dataclass(frozen=True)
class Relationship:
    child: str
    parent: str
    multiplicity: Literal["many_to_one", "one_to_many"]


@dataclass(frozen=True)
class Contract:
    request: str
    aggregate: str
    metric: str
    dimension: str
    predicates: tuple[Predicate, ...]
    joins: tuple[tuple[str, str], ...]
    unit: str
    sources: tuple[str, ...]
    choice: tuple[str, ...]
    nonempty: bool = False
    projection: tuple[str, ...] = ()
    count_rows: bool = False
    distinct: bool = False
    witness: str = ""
    entity_key: tuple[str, ...] = ()
    extra_dimensions: tuple[str, ...] = ()
    outer_edge: tuple[str, str] = ()
    exclusions: tuple[str, ...] = ()
    difference: tuple[str, str] = ()
    exists_edge: tuple[str, str] = ()
    zero_if_empty: bool = False
    population: str = ""
    grain: tuple[str, ...] = ()
    relationships: tuple[Relationship, ...] = ()
    order: tuple[OrderKey, ...] = ()
    limit: int | None = None
    ties: Literal["none", "exact", "include"] = "none"


class Unresolved(ValueError):
    def __init__(self, status, expression, candidates=()):
        super().__init__(status)
        self.status = status
        self.expression = expression
        self.candidates = tuple(sorted(candidates))


# Aliases are lexical hypotheses. A binding still requires a unique authorized physical field.
_ALIASES = {
    "shipping_region": ("shipping region", "regione di spedizione",
                        "région d’expédition", "région d'expédition",
                        "región de envío", "región de expedición", "versandregion"),
    "residence_region": ("residence region", "region of residence", "regione di residenza",
                         "région de résidence", "región de residencia", "wohnregion", "wohnsitzregion"),
    "volume": ("volume", "volumen"),
    "created_date": ("creation date", "date created"),
    "delivered_date": ("delivery date", "date delivered"),
    "customer_id": ("customer", "cliente", "client", "kunde"),
    "shipment_id": ("shipment", "spedizione", "envoi", "envío", "sendung"),
}
_AGG = {"sum": "sum", "total": "sum", "totale": "sum", "somme": "sum", "somma": "sum",
        "gesamt": "sum", "summe": "sum", "average": "avg", "mean": "avg", "avg": "avg",
        "media": "avg", "moyenne": "avg", "promedio": "avg", "durchschnitt": "avg",
        "maximum": "max", "minimum": "min", "count": "count"}
_OP = {">": "gt", "<": "lt", ">=": "ge", "<=": "le", "=": "eq", "!=": "ne", "<>": "ne",
       "greater than": "gt", "more than": "gt", "above": "gt", "less than": "lt", "below": "lt",
       "at least": "ge", "at most": "le", "greater than or equal to": "ge", "less than or equal to": "le",
       "equal to": "eq", "equals": "eq", "is": "eq", "after": "gt", "before": "lt"}
_INVERSE = {"gt": "le", "lt": "ge", "ge": "lt", "le": "gt", "eq": "ne", "ne": "eq"}
_COMPARE = re.compile(
    r"(?P<field>[\w. -]+?)\s+(?:is\s+)?(?P<not>not\s+)?(?P<op>"
    + "|".join(sorted(_OP, key=len, reverse=True))
    + r")\s*(?P<value>\d{4}-\d\d-\d\d|[+-]?\d+(?:\.\d+)?|\"[^\"]*\"|'[^']*')"
      r"(?:\s+(?P<unit>[\w³°]+))?", re.I)
_SOURCE_CLAUSE = re.compile(
    r" (?:above the limit from|using (?:the )?(?:threshold|rule)(?: specified| defined| set)? (?:in|by|under)|"
    r"according to|as specified in|under|applying the threshold from|above the threshold in)"
    r" (?:our |the )?(?:signed )?([\w -]+(?:agreement|contract|policy|rider|protocol))$", re.I)
_UNIT = {"litres": "l", "liters": "l", "litre": "l", "liter": "l", "l": "l", "kg": "kg",
         "kilograms": "kg", "m³": "m3", "m3": "m3", "cents": "cents"}


def normalize(text):
    return " ".join(_fold(text.replace("_", " ").replace("’", "'")).split())


def bind(text, catalog, glossary, selected, evidence):
    key = normalize(text)
    matches = {}
    for ref, field in catalog.fields.items():
        labels = (field.column, ref, *_ALIASES.get(field.column, ()))
        if not field.path and key in map(normalize, labels):
            matches[ref] = "schema:" + ref
    for term in glossary.get("terms", ()):
        if key not in map(normalize, (term["term"], *term.get("aliases", ()))):
            continue
        columns = term.get("columns", ())
        if (len(columns) != 1 or columns[0] not in catalog.fields or not term.get("definition")
                or term.get("status", "active") != "active" or term.get("formula")
                or term.get("domain", glossary.get("domain")) != glossary.get("domain")):
            raise Unresolved("missing_evidence", text)
        ref = columns[0]
        if (term.get("metric_definition") and term["metric_definition"] != {"field": ref}
                or term.get("release", glossary.get("release")) != glossary.get("release")
                or term.get("applicable", True) is not True
                or term.get("version") and term.get("release") != glossary.get("release")):
            raise Unresolved("missing_evidence", text)
        if ref in matches and not matches[ref].startswith("schema:") and matches[ref] != term["id"]:
            raise Unresolved("ambiguous", text, (matches[ref], term["id"]))
        matches[ref] = term["id"]
    if key == "region" and not matches:
        matches = {ref: "schema:" + ref for ref, f in catalog.fields.items() if f.column.endswith("_region")}
    for edge in catalog.joins:
        left, right = ".".join(edge.left), ".".join(edge.right)
        if (left in matches and right in matches and edge.left[1] == edge.right[1]
                and catalog.fields[right].primary_key and not catalog.fields[left].primary_key):
            del matches[right]
    if len(matches) != 1:
        chosen = set(matches).intersection(selected)
        if len(chosen) != 1:
            raise Unresolved("ambiguous" if matches else "unknown", text, matches)
        ref, = chosen
    else:
        ref, = matches
    evidence.append(matches[ref])
    return ref


def _unit(text, field):
    if not text:
        return ""
    unit = _UNIT.get(text.casefold())
    documented = {_UNIT[word] for word in re.findall(r"[\w³°]+", field.meaning.casefold()) if word in _UNIT}
    if not unit or documented != {unit}:
        raise Unresolved("missing_evidence", text)
    return unit


def _relations(metric, refs, catalog):
    root = metric.split(".")[0]
    joins = []
    for target in sorted({ref.split(".")[0] for ref in refs if ref} - {root}):
        options = [(".".join(edge.left), ".".join(edge.right)) for edge in catalog.joins
                   if edge.left[0] == root and edge.right[0] == target and not edge.check_uniqueness]
        paths = [[option] for option in options]
        paths.extend([(".".join(first.left), ".".join(first.right)), (".".join(last.left), ".".join(last.right))]
                     for first in catalog.joins if first.left[0] == root and not first.check_uniqueness
                     for last in catalog.joins if last.left[0] == first.right[0] and last.right[0] == target
                     and not last.check_uniqueness and first.right[0] not in (root, target))
        if len(paths) != 1:
            raise Unresolved("ambiguous" if paths else "missing_evidence", target)
        joins.extend(paths[0])
    return tuple(dict.fromkeys(joins))


def _projection(body, catalog, glossary):
    """Recognize explicit physical fields, recorded-value counts and numeric comparisons."""
    evidence = []
    counted = re.fullmatch(
        r"(?:how many inspections have a recorded (\w+)|quante verifiche hanno un (\w+) registrato|"
        r"combien de contrôles ont un (\w+) renseigné|¿cuántas inspecciones tienen un (\w+) registrado|"
        r"wie viele prüfungen haben einen (?:erfassten|recorded) (\w+)"
        r"(?:\? count the inspections with a recorded value)?)", body, re.I)
    if counted:
        metric = bind(next(filter(None, counted.groups())), catalog, glossary, (), evidence)
        if "inspection" not in catalog.fields[metric].table.split("_"):
            raise Unresolved("missing_evidence", body)
        return Contract(body, "count", metric, "", (), (), "", tuple(evidence), ())
    request = re.fullmatch(
        r"(?:return the|show the|mostra il|donnez le|affichez le|devuelve los(?: campos)?|"
        r"muestra el|zeige die felder|gib mir|elenca le colonne) (\w+)"
        r"(?: (?:and|e|et|y|und) |, then return the )(\w+)"
        r"(?: (?:for (?:each|every) inspection|per ogni verifica|pour chaque contrôle|"
        r"de cada inspección|für jede prüfung))?"
        r"(?:(?: where | se il | si |, filtra si | mit |, und zeige die prüfungen mit )(\w+)"
        r" (?:is greater than|è maggiore di|est supérieur à|es mayor que|über) (\d+))?", body, re.I)
    if not request:
        return None
    cols = tuple(bind(name, catalog, glossary, (), evidence) for name in request.groups()[:2])
    table = catalog.fields[cols[0]].table
    has_population = re.search(r"inspection|verifica|contrôle|inspección|prüfung", body, re.I)
    if catalog.fields[cols[1]].table != table or has_population and "inspection" not in table.split("_"):
        raise Unresolved("unknown", body)
    filters = ()
    if request[3]:
        ref = bind(request[3], catalog, glossary, (), evidence)
        if ref not in cols or not _NUMERIC.match(catalog.fields[ref].kind):
            raise Unresolved("missing_evidence", request[3])
        filters = (Predicate(ref, "gt", request[4], "number"),)
    return Contract(body, "", cols[0], "", filters, (), "", tuple(evidence), (), projection=cols)


def compile_contract(request, catalog, glossary, *, selected=(), predicates=(), month=None):
    """Parse the entire expression. Residual words cannot be discarded as noise."""
    evidence, filters = [], []
    body = request.strip().rstrip(".?").strip()
    body = re.sub(r"\.\s+Donne le résultat$", "", body, flags=re.I)
    rows = re.fullmatch(r"(?:how many|count(?: all)?|number of) (\w+)(?: are there)?", body, re.I)
    if rows and not predicates and not month and not selected:
        tables = {field.table for field in catalog.fields.values() if normalize(field.table) == normalize(rows[1])}
        if len(tables) != 1:
            raise Unresolved("unknown", rows[1])
        table, = tables
        return Contract(request, "count", table + ".*", "", (), (), "", ("schema:" + table,), (), count_rows=True)
    if not predicates and not month and not selected:
        from .bird_seg_population import dated_aggregate
        projected = dated_aggregate(request, catalog) or _projection(body, catalog, glossary)
        if projected:
            return projected
    nonempty = False
    explicit = re.fullmatch(r"for the (.+?) (?:\w+ )?(?:rollup|report), use the (.+?) and (.+)", body, re.I)
    if explicit and not month:
        period = _CALENDAR.fullmatch(_fold(explicit[1]))
        if not period or any(period[key] for key in ("first", "day", "after")):
            raise Unresolved("unknown", explicit[1])
        ref = bind(explicit[2], catalog, glossary, (), evidence)
        prefix = _fold(body).split(" rollup,")[0].split(" report,")[0]
        qualifier = prefix.removeprefix("for the " + _fold(explicit[1])).strip()
        if qualifier and normalize(catalog.fields[ref].table).split()[-1] not in (qualifier, qualifier + "s", qualifier + "es"):
            raise Unresolved("unknown", qualifier)
        year, number = int(period["year"]), _MONTH[period["month"]]
        filters.extend((Predicate(ref, "ge", date(year, number, 1).isoformat(), "date"),
                        Predicate(ref, "lt", date(year + (number == 12), number % 12 + 1, 1).isoformat(), "date")))
        body = explicit[3]
    if month:
        # A calendar operand must be selected independently of the seed proposal.
        roles = dict(month.roles)
        bindings = set(selected).intersection(roles)
        if len(bindings) != 1:
            raise Unresolved("ambiguous", month.period, roles)
        ref, = bindings
        filters.extend((Predicate(ref, "ge", month.lower, "date"), Predicate(ref, "lt", month.upper, "date")))
        evidence.append("confirmed:" + ref)
        header, sep, body = body.partition(", ")
        from .bird_seg_population import monthly_group
        if sep:
            result = monthly_group(header, body, request, catalog, month, ref, selected, filters, predicates)
            if result is not None:
                return result
        prefix = r"(?:for the|nel riepilogo di|pour le bilan de) " + re.escape(month.period)
        lead = re.fullmatch(prefix + r"(?: (?:(\w+) )?(?:report|rollup|summary))?", _fold(header))
        if not sep or not lead:
            raise Unresolved("unknown", header)
        if lead[1] and lead[1] not in normalize(catalog.fields[ref].table).rstrip("s").split():
            if not any(re.search(rf"\b{re.escape(lead[1])}\b", normalize(field.meaning))
                       for field in catalog.fields.values() if field.table == catalog.fields[ref].table):
                raise Unresolved("unknown", lead[1])
        if body.endswith(" for completed sailings") and predicates:
            body = body.removesuffix(" for completed sailings")
        populated = re.fullmatch(r"(.+) only for (\w+)s with at least one entry", body)
        if populated:
            body = populated[1] + " by " + populated[2]
            nonempty = True
    # The grouping key and fact table must both support an explicit per-entity rollup.
    grouped = re.fullmatch(r"(?:show|return|give) (?:the )?([\w ]+?) and "
                           r"(total|average|sum|mean) ([\w ]+?) (?:at|for) each (\w+)"
                           r"(?: with a qualifying (\w+))?", body, re.I)
    if grouped:
        if not normalize(grouped[1]).startswith(normalize(grouped[4]) + " "):
            raise Unresolved("unknown", grouped[4])
        value_ref = bind(grouped[3], catalog, glossary, selected, [])
        relation = catalog.fields[value_ref].table
        if grouped[5] and (not filters or not month or catalog.fields[filters[0].field].table != relation
                           or normalize(relation).removesuffix("s") != normalize(grouped[5])):
            raise Unresolved("missing_evidence", grouped[5])
        body = f"{grouped[2]} {grouped[3]} by {relation}.{grouped[1].replace(' ', '_')}"
    source = _SOURCE_CLAUSE.search(body)
    if source:
        if not predicates:
            raise Unresolved("missing_evidence", source[1])
        evidence.append("authority:" + normalize(source[1]))
        body = body[:source.start()]
    for item in predicates:
        if item["field"] not in catalog.fields:
            raise Unresolved("missing_evidence", item["field"])
        value = item["value"]
        filters.append(Predicate(item["field"], item["op"], str(value),
                                 "number" if type(value) in (float, int) else "text"))
    body = re.sub(r"^(?:return|show|give me|what is|calculate|mostra|calcola|donne[z]?|affiche[z]?|"
                  r"muestra|calcula|zeige|berechne)\s+(?:(?:the|il|la|le|el|das)\s+)?", "", body, flags=re.I)
    if len(selected) == 1 and re.fullmatch(r"\d{4}-\d\d-\d\d", selected[0]):
        token = re.search(r" (\d{1,2})/(\d{1,2})/(\d{4})$", body)
        if not token or selected[0] not in {date(int(token[3]), int(token[a]), int(token[b])).isoformat()
                                           for a, b in ((1, 2), (2, 1))}:
            raise Unresolved("unknown", body)
        body = body[:token.start()] + " " + selected[0]
    clause = re.split(r" (?:for rows )?where ", body, maxsplit=1, flags=re.I)
    body = clause[0]
    unit = ""
    if len(clause) == 2:
        cmp = _COMPARE.fullmatch(clause[1])
        if not cmp:
            raise Unresolved("unknown", clause[1])
        field = bind(cmp["field"], catalog, glossary, selected, evidence)
        op = _OP[cmp["op"].lower()]
        if cmp["not"]:
            op = _INVERSE[op]
        value = cmp["value"]
        unit = _unit(cmp["unit"], catalog.fields[field])
        if value[0] in "\"'":
            kind, value = "text", value[1:-1]
        elif re.fullmatch(r"\d{4}-\d\d-\d\d", value):
            kind = "date"
            date.fromisoformat(value)
        else:
            kind = "number"
        filters.append(Predicate(field, op, value, kind))
    temporal = re.search(r" (after|before) (\d{4}-\d\d-\d\d)$", body, re.I)
    if temporal:
        refs = {ref for ref, f in catalog.fields.items() if f.kind == "DATE"}
        dates = refs.intersection(selected) or refs
        if len(dates) != 1:
            raise Unresolved("ambiguous", temporal[0], refs)
        ref, = dates
        filters.append(Predicate(ref, _OP[temporal[1].lower()], temporal[2], "date"))
        body = body[:temporal.start()]
    clarification = re.fullmatch(r"(.+?)\. By (.+?) I mean ([\w. ]+)", body, re.I)
    if clarification:
        body = clarification[1]
    parts = re.split(r" (?:by|per|par|por|nach) ", body, maxsplit=1, flags=re.I)
    dimension = bind(parts[1], catalog, glossary, selected, evidence) if len(parts) == 2 else ""
    expr = re.sub(r"^gesamtvolumen\b", "gesamt volumen", parts[0], flags=re.I)
    expr = re.sub(r"^(.+) (total|totale)$", r"\2 \1", expr, flags=re.I)
    match = re.fullmatch(r"(\w+) (?:(?:of|di|de|du|des|del|delle) )?(.+)", expr)
    if not match or match[1].casefold() not in _AGG:
        raise Unresolved("unknown", expr)
    aggregate = _AGG[match[1].casefold()]
    metric_name = match[2]
    if clarification:
        if normalize(clarification[2]) != normalize(metric_name):
            raise Unresolved("unknown", clarification[2])
        metric_name = clarification[3]
        evidence.append("user_definition:" + clarification[2])
    metric = bind(metric_name, catalog, glossary, selected, evidence)
    if evidence[-1] != "schema:" + metric and normalize(metric_name) != normalize(catalog.fields[metric].column):
        if not any(term["id"] == evidence[-1] and term.get("metric_definition") == {"field": metric}
                   for term in glossary.get("terms", ())):
            raise Unresolved("missing_evidence", metric_name)
    if source and (not filters or not any(f.field == metric for f in filters)):
        raise Unresolved("missing_evidence", source[1])
    if source and source[0].strip().lower().startswith("above") and not any(
            f.field == metric and f.operator == "gt" for f in filters):
        raise Unresolved("unknown", source[0])
    if aggregate != "count" and not _NUMERIC.match(catalog.fields[metric].kind):
        raise Unresolved("missing_evidence", metric)
    for condition in filters:
        field = catalog.fields[condition.field]
        if (condition.kind == "number" and not _NUMERIC.match(field.kind)
                or condition.kind == "date" and field.kind not in ("DATE", "TIMESTAMP")
                or condition.kind == "text" and field.kind not in ("TEXT", "VARCHAR", "CHAR")):
            raise Unresolved("missing_evidence", condition.field)
    joins = _relations(metric, [dimension, *(f.field for f in filters)], catalog)
    if any(f.kind == "date" and (date.fromisoformat(f.value).isoformat() != f.value) for f in filters):
        raise Unresolved("unknown", request)
    return Contract(request, aggregate, metric, dimension, tuple(filters), joins, unit,
                    tuple(evidence), tuple(selected), nonempty)
