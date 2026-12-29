# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Verify narrow first-response obligations against scoped metadata and one PostgreSQL query."""

from copy import deepcopy
from dataclasses import dataclass, replace
import re

from sqlglot import exp
from sqlglot.errors import SqlglotError

from .bird_intent_contract import RequestObligations, _COUNT, _ROW_CAP, _anchor, request_obligations
from .bird_intent_language import _catalog_phrases, _words
from .bird_plan_sql import _present
from .bird_recorded_count import recorded_count
from .bird_zero_shot import _WIDTH, _LOCAL_WIDTH, _conjuncts, _nonnull_values, _parsed_select, compile_contract


_LIST_SEPARATOR = re.compile(r"\s*(?:,\s*(?:(?:then|puis|poi)\b\s*)?|\b(?:then|puis|poi)\b\s+)\s*", re.I)
_ORDER = re.compile(
    r"\b(?:order by|sort by|ordina(?:re)? per|triez? par)\s+([^.;?!,\n]+?)\s+"
    r"(asc(?:ending)?|desc(?:ending)?|croissant|décroissant|crescente|decrescente)(?=$|\s|[.;?!,])",
    re.I,
)
_TAIL = re.compile(r"^\s*[.!?]?\s*$|^\s*[.,;]?\s*(?:keep|retain|includ|excluding|ignor|garde|conserv|"
                   r"mantien|order|sort|tri|ordina|where|for|pour|per)\b", re.I)
_SCALAR = re.compile(r"^\s*(?:return|show|give(?: me)?|calculate|restituisci|mostra|calcola|donnez|calculez)\s+"
                     r"(?:(?:the|la|le|il)\s+|l[’'])?"
                     r"(?:(?P<sum>sum|somme|somma)|(?P<avg>average|mean|media|moyenne))\b", re.I)
_COMPOUND = re.compile(r"\b(?:and|or|et|ou|oppure|also|besides|respectively|rispettivamente|respectivement|"
                       r"group|grouped|breakdown|by|join|versus|vs)\b|[,;]", re.I)
_UNBOUND_GRAIN = re.compile(r"\b(?:per|par)\s+(?!i\b|gli\b|le\b|la\b|les\b|il\b|lo\b|l[’'])", re.I)
_COMMON_ROWS = re.compile(
    r"\b(?:only\s+(?:(?![.!?]).){0,45}\b(?:both\b(?:(?![.!?]).){0,40}\b(?:recorded|present|non[- ]null))|"
    r"uniquement\s+(?:(?![.!?]).){0,45}\b(?:les deux\b(?:(?![.!?]).){0,40}\b(?:renseignées?|présentes?|enregistrées?))|"
    r"solo\s+(?:(?![.!?]).){0,45}\b(?:entrambe\b(?:(?![.!?]).){0,40}\b(?:registrate?|presenti|non null[ei])))\b",
    re.I,
)
_NULL_ONLY = re.compile(r"\b(?:ignore(?:z)?|ignora)\s+(?:les\s+|i\s+|the\s+)?null\b", re.I)
_ZERO_AND_NULL = re.compile(
    r"\b(?:keep(?: recorded)? zero(?: values|s)?\s+and\s+ignore(?: the)? NULL|"
    r"gardez les zéros(?: enregistrés)?\s+et\s+ignorez(?: les)? NULL|"
    r"mantieni gli zeri(?: registrati)?\s+e\s+ignora(?: i)? NULL)\b", re.I,
)
_SPECIAL = re.compile(r"\b(?:distinct|unique|deduplicat\w*|different|distint\w*|différent\w*)\b", re.I)
_ENTITY_END = re.compile(r"\b(?:with|having|for|per|par|by|where|whose|con|che|dont|qui|avec|"
                         r"containing|including|excluding|non|sans|seulement)\b|[.;?!,]", re.I)
_ROW_COUNT = re.compile(r"\b\d+\s+(?:rows?|righe|lignes?|results?|résultats?)\b", re.I)
_COVERAGE_SCOPE = re.compile(r"\b(?:with|having|whose|only|excluding|including|recorded|"
                             r"avec|ayant|dont|hors|sans|renseigné\w*|con|aventi|solo|senza|registrat\w*)\b", re.I)
_AVERAGE_PREFIX = re.compile(r"\b(?:average|mean|moyenne|media)\s+(?:(?:of|de|du|des|dei|"
                             r"del|delle|della|dell|di|the|la|le)\s+|l[’']|d[’']|dell[’'])*\Z", re.I)
_MULTI_METRIC = re.compile(r"\b(?:sum|total|average|mean|minimum|maximum|median|count|number of|sum of|"
                           r"somma|media|mediana|moyenne|somme|nombre de|minimum|maximum)\b", re.I)
_AGG = {"sum": exp.Sum, "avg": exp.Avg}


def _named_field(text, vocabulary):
    refs = vocabulary.get(_words(text.strip().strip('`"')), ())
    return next(iter(refs)) if len(refs) == 1 else None


def _from_and_joins(query):
    from_ = query.args.get("from_")
    return ((from_.this,) if from_ else ()) + tuple(join.this for join in query.args.get("joins", ()))


def _closed_average_population(request, grain, bindings, catalog):
    """Recognize a fully accounted-for list of projections and one cohort clause."""
    if not grain or len(bindings) != 2:
        return False
    names = [_words(request[slice(*span)]) for span, _ in bindings]
    fields = [catalog.fields[ref] for _, ref in bindings]
    table = fields[0].table
    entity_words = _words(table)
    if (not entity_words or any(not name for name in names) or any(field.table != table for field in fields)
            or catalog.fields[grain["field"]].table != table):
        return False
    dimension = _words(grain["text"])
    topic = names[0][-1]
    plural = topic[:-1] + "ies" if topic.endswith("y") else topic + "s"
    entity = entity_words[-1]
    words = _words(request)
    return any(words == ("for", "each", *dimension, verb, *dimension, "average", *names[0], "and", "average",
                         *names[1], "in", "that", "order", "use", "only", entity, "where", "both", descriptor,
                         "are", "recorded") for verb in ("return", "show", "give")
               for descriptor in (plural, "values", "measurements"))


@dataclass(frozen=True)
class ResponseContract:
    obligations: RequestObligations
    fields: dict
    width: int | None
    projection: tuple
    order: dict | None
    scalar: dict | None
    count: dict | None
    common_rows: dict | None
    null_policy: dict | None
    has_row_cap: bool

    def prompt(self):
        return {key: value for key, value in {
            **self.obligations.prompt(), "width": self.width, "projection": self.projection, "order": self.order,
            "scalar": self.scalar, "count": self.count, "common_rows": self.common_rows,
            "null_policy": self.null_policy,
        }.items() if value}

    def field_references(self):
        anchors = (*self.projection, *self.obligations.categories, self.obligations.grain,
                   self.obligations.coverage, self.order, self.null_policy)
        fields = {item["field"] for item in anchors if item is not None}
        if self.common_rows:
            fields.update(self.common_rows["fields"])
        if self.count and "key" in self.count:
            fields.add(self.count["key"])
            fields.update(self.count[key]["field"] for key in ("category", "include_unlinked") if key in self.count)
            if "field" in self.count:
                fields.add(self.count["field"])
        return tuple(sorted(fields))

    def reconcile(self, plan):
        """Repair only operations with an explicit request witness. Never select a table or define a join."""
        projections = plan.get("project")
        if not isinstance(projections, list) or not projections or not all(
                isinstance(item, dict) and set(item) == {"name", "expr"} and isinstance(item["name"], str)
                for item in projections) or not all(isinstance(plan.get(key, []), list)
                                                    for key in ("group", "order", "joins", "complete")):
            return plan, []
        revised, edits = deepcopy(plan), []

        def update(key, value, code, evidence):
            if revised.get(key) != value:
                revised[key] = value
                edits.append({"path": f"/{key}", "code": code, "evidence": evidence})

        if self.projection and not revised.get("joins") and not self.obligations.grain:
            fields = tuple(item["field"] for item in self.projection)
            table = self.fields[fields[0]].table
            if revised.get("from", table) == table:
                update("project", [{"name": self.fields[field].column, "expr": field} for field in fields],
                       "explicit_projection", self.projection)
                if revised.get("group"):
                    update("group", [], "explicit_row_projection", self.projection)
                if not self.has_row_cap and revised.get("limit") == len(fields):
                    del revised["limit"]
                    edits.append({"path": "/limit", "code": "projection_width_is_not_row_cap", "evidence": self.projection})

        if self.order and (not revised.get("order") or isinstance(revised["order"], list) and len(revised["order"]) == 1):
            update("order", [{"expr": self.order["field"], "desc": self.order["descending"]}],
                   "explicit_order", self.order)

        if self.obligations.grain and isinstance(old_grain := revised.get("group"), list) and len(old_grain) == 1:
            grain = self.obligations.grain
            field = grain["field"]
            matching_outputs = [item for item in revised["project"] if item["expr"] == old_grain[0] and
                                _words(item["name"]) == _words(self.fields[field].column)]
            other_outputs = [item for item in revised["project"] if item not in matching_outputs]
            if (old_grain != [field] and len(matching_outputs) == 1 and other_outputs and
                    isinstance(old_grain[0], str) and not revised.get("order") and
                    all(isinstance(item["expr"], list) and len(item["expr"]) == 2 and
                        item["expr"][0] in ("sum", "avg", "count", "min", "max") for item in other_outputs)):
                new_projection = [{**item, "expr": field} if item is matching_outputs[0] else item
                                  for item in revised["project"]]
                update("project", new_projection, "explicit_grain_output_binding", grain)
                update("group", [field], "explicit_grain_binding", grain)

        if self.scalar:
            measures = [item for item in revised["project"] if isinstance(item["expr"], list)]
            if (len(measures) == 1 and len(measures[0]["expr"]) == 2 and
                    measures[0]["expr"][0] == self.scalar["operator"] and not revised.get("joins") and
                    not revised.get("order") and not self.has_row_cap and
                    all(item is measures[0] or item["expr"] in revised.get("group", [])
                        for item in revised["project"])):
                update("project", measures, "scalar_projection", self.scalar)
                if revised.get("group"):
                    update("group", [], "scalar_grain", self.scalar)
                operand = measures[0]["expr"][1]
                if self.null_policy and revised.get("complete") and operand == self.null_policy["field"]:
                    update("complete", [], "aggregate_operand_handles_null", self.null_policy)

        if self.count and "field" in self.count:
            self._reconcile_recorded_count(revised, update)
        elif self.count and (key := self.count.get("key")) and not revised.get("joins") and not revised.get("order"):
            aggregates = [item for item in revised["project"] if isinstance(item["expr"], list)]
            if len(aggregates) == 1 and aggregates[0]["expr"] == ["sum", key]:
                update("project", [{**item, "expr": ["count", key]} if item is aggregates[0] else item
                                   for item in revised["project"]], "count_declared_entity_key", self.count)

        if self.common_rows:
            operands = [item["expr"][1] for item in revised["project"] if isinstance(item["expr"], list)
                        and len(item["expr"]) == 2 and item["expr"][0] == "avg"]
            fields = self.common_rows["fields"]
            if len(operands) == len(fields) and all(field in operands for field in fields):
                complete = revised.get("complete", [])
                update("complete", [*complete, *(field for field in fields if field not in complete)],
                       "shared_complete_rows", self.common_rows)
                self._remove_unsupported_category(revised, update)

        return revised, edits

    def _reconcile_recorded_count(self, plan, update):
        evidence = self.count
        measure = evidence["field"]
        table = self.fields[measure].table
        if (plan.get("from", table) != table or any(plan.get(slot) for slot in ("joins", "order", "sources"))
                or "limit" in plan):
            return
        category = evidence.get("category")
        allowed_auxiliary = [category["field"]] if category else []
        allowed_where = [["eq", category["field"], category["value"]]] if category else []
        expected_references = [measure, evidence["key"]]
        aggregates = [item for item in plan["project"] if isinstance(item["expr"], list)]
        if (len(aggregates) != 1 or any(item["expr"] not in allowed_auxiliary for item in plan["project"]
                                       if item is not aggregates[0])
                or any(item not in allowed_auxiliary for item in plan.get("group", []))
                or any(item not in [*allowed_auxiliary, measure] for item in plan.get("complete", []))
                or not isinstance(plan.get("where", []), list)
                or any(item not in allowed_where for item in plan.get("where", []))):
            return
        metric = aggregates[0]
        op, *operands = metric["expr"] or [None]
        if (op not in ("sum", "count", "add") or not operands
                or any(operand not in expected_references for operand in operands)):
            return
        update("project", [{**metric, "expr": ["count", measure]}], "count_recorded_attribute", evidence)
        for slot in ("group", "complete"):
            if plan.get(slot):
                update(slot, [], "count_recorded_scalar_scope", evidence)
        if category:
            update("where", allowed_where, "count_documented_category", category)

    def _remove_unsupported_category(self, plan, update):
        where = plan.get("where")
        fields = self.common_rows["fields"]
        population = self.common_rows.get("closed_population")
        if (not population or not isinstance(where, list) or len(where) != 1
                or not isinstance(where[0], list) or len(where[0]) != 3 or plan.get("sources") or plan.get("joins")
                or "limit" in plan or any(ref not in fields for ref in plan.get("complete", []))
                or [item["expr"] for item in plan["project"]] != [self.obligations.grain["field"],
                                                                 *(["avg", ref] for ref in fields)]):
            return
        op, reference, value = where[0]
        field = self.fields.get(reference) if isinstance(reference, str) else None
        root = self.fields[self.common_rows["fields"][0]].table
        if (op == "eq" and field and field.table == root and not field.path and field.kind.startswith(("TEXT", "VARCHAR", "CHAR"))
                and isinstance(value, str) and value and not _present(value, population["text"])
                and reference not in self.field_references()):
            update("where", [], "remove_unattested_category_from_closed_cohort",
                   {**self.common_rows, "rejected_predicate": where[0]})

    def review(self, sql):
        """Report covered checks and mismatches. Parsing outside this scope supplies no authority."""
        try:
            return self._review(_parsed_select(sql))
        except (SqlglotError, ValueError, RecursionError):
            return {"coverage": [], "findings": []}

    def _review(self, query):
        if not isinstance(query, exp.Select):
            return {"coverage": [], "findings": []}
        scope = _from_and_joins(query)
        simple = bool(scope) and all(isinstance(item, exp.Table) and not item.catalog and
                                     item.db in ("", "public") for item in scope) and not query.args.get("with_")
        qualifiers = {source.alias_or_name: source.name for source in scope} if simple else {}

        def resolve(node):
            if not isinstance(node, exp.Column) or not qualifiers or node.db or node.catalog:
                return None
            if node.table:
                ref = f"{qualifiers.get(node.table)}.{node.name}"
                return ref if ref in self.fields else None
            found = {f"{table}.{node.name}" for table in qualifiers.values() if f"{table}.{node.name}" in self.fields}
            return next(iter(found)) if len(found) == 1 else None

        output = [item.unalias() for item in query.selects]
        findings, coverage = [], []

        def check(actual, code, path, evidence):
            coverage.append(code)
            if not actual:
                findings.append({"code": code, "path": path, "evidence": evidence})

        if self.width and not any(item.is_star for item in output):
            check(len(output) == self.width, "projection_width", "/project", self.width)
        if self.projection and qualifiers and not any(item.is_star for item in output):
            check(tuple(map(resolve, output)) == tuple(item["field"] for item in self.projection),
                  "projection_columns", "/project", self.projection)
            if (not self.has_row_cap and (limit := query.args.get("limit")) is not None
                    and isinstance(limit.expression, exp.Literal) and limit.expression.this == str(self.width)):
                check(False, "column_count_used_as_row_limit", "/limit", self.width)
        if self.order and qualifiers:
            order = query.args.get("order")
            first = order.expressions[0] if order and order.expressions else None
            first_ref = resolve(first.this) if first is not None else None
            if first is not None and isinstance(first.this, exp.Column) and not first.this.table:
                # PostgreSQL gives a unique projected name precedence in ORDER BY.
                named = [item.unalias() for item in query.selects if item.alias_or_name == first.this.name]
                if len(named) == 1:
                    first_ref = resolve(named[0])
            if first is not None and isinstance(first.this, exp.Literal) and first.this.is_int:
                position = int(first.this.this)
                if 1 <= position <= len(output):
                    first_ref = resolve(output[position - 1])
            check(first is not None and first_ref == self.order["field"] and
                  bool(first.args.get("desc")) == self.order["descending"], "requested_order", "/order", self.order)
        if self.obligations.grain and qualifiers and any(item.find(exp.AggFunc) for item in output):
            group = query.args.get("group")
            group_fields = {resolve(item) for item in group.expressions} if group else set()
            if None not in group_fields:
                check(group_fields == {self.obligations.grain["field"]}, "output_grain",
                      "/group", self.obligations.grain)
        if self.obligations.categories and qualifiers and not query.args.get("joins"):
            where = query.args.get("where")
            predicates = tuple(_conjuncts(where.this if where else None))
            if not any(item.find(exp.Or, exp.Subquery) for item in predicates):
                category_values = {(resolve(item.this), item.expression.this) for item in predicates
                                   if isinstance(item, exp.EQ) and isinstance(item.expression, exp.Literal)
                                   and item.expression.is_string}
                for category in self.obligations.categories:
                    check((category["field"], category["value"]) in category_values, "requested_population",
                          "/where", category)
        if self.scalar and self.scalar["operator"] in _AGG:
            check(len(output) == 1 and isinstance(output[0], _AGG[self.scalar["operator"]])
                  and not query.args.get("group"),
                  "scalar_aggregate", "/project", self.scalar)
        if self.count and "field" in self.count and qualifiers:
            measure = self.count["field"]
            where = query.args.get("where")
            masks = set(map(resolve, _nonnull_values(where.this if where else None)))
            operand = output[0].this if len(output) == 1 and isinstance(output[0], exp.Count) else None
            check(operand is not None and (resolve(operand) == measure or (isinstance(operand, exp.Star) and measure in masks))
                  and not query.args.get("group"), "count_recorded_attribute", "/project", self.count)
            link = self.count.get("include_unlinked")
            if link and (len(scope) == 1 or link["field"] in masks):
                check(link["field"] not in masks, "retain_unlinked_rows", "/complete", link)
            if (category := self.count.get("category")) and len(scope) == 1:
                predicates = tuple(_conjuncts(where.this if where else None))
                check(any(isinstance(item, exp.EQ) and resolve(item.this) == category["field"] and
                          isinstance(item.expression, exp.Literal) and item.expression.is_string and
                          item.expression.this == category["value"] for item in predicates),
                      "recorded_count_population", "/where", category)
        elif self.count and output and all(not item.find(exp.Subquery) for item in output):
            check(any(item.find(exp.Count) for item in output), "requested_count", "/project", self.count)
        if self.common_rows and qualifiers:
            where = query.args.get("where")
            masks = set(map(resolve, _nonnull_values(where.this if where else None)))
            average_fields = {resolve(item.this) for item in output if isinstance(item, exp.Avg)}
            if average_fields and None not in average_fields:
                fields = set(self.common_rows["fields"])
                check(fields <= average_fields and fields <= masks, "common_cohort", "/complete", self.common_rows)
        return {"coverage": coverage, "findings": findings}


def build_response_contract(request, catalog, glossary, language):
    vocabulary = {}
    for ref, phrases, _ in _catalog_phrases(catalog, glossary):
        if catalog.fields[ref].path:
            continue
        for phrase in phrases:
            vocabulary.setdefault(_words(phrase.text), set()).add(ref)
    obligations = request_obligations(request, catalog, glossary)
    shape = compile_contract(request, multilingual=True)
    width, projection, order = shape.expected_width, (), None
    if width and not _SPECIAL.search(request):
        marker = next((match for pattern in (_WIDTH, _LOCAL_WIDTH) if (match := pattern.search(request))), None)
        if marker:
            text = request[marker.end():]
            head = re.match(r"[\s,:]+", text)
            if head:
                start = marker.end() + head.end()
                clause = re.match(r"[^.;?!\n]+", request[start:])
                if clause:
                    parts = _LIST_SEPARATOR.split(clause[0])
                    matches = [_named_field(item, vocabulary) for item in parts]
                    if len(matches) == width and all(matches) and len(set(matches)) == width and len({
                            catalog.fields[ref].table for ref in matches}) == 1:
                        offset, found = 0, []
                        for field, part in zip(matches, parts, strict=True):
                            left = clause[0].index(part, offset)
                            offset = left + len(part)
                            found.append(_anchor(request, (start + left, start + offset), field=field))
                        projection = tuple(found)
    if (marker := _ORDER.search(request)) and _TAIL.match(request[marker.end():]):
        if field := _named_field(marker[1], vocabulary):
            order = _anchor(request, marker.span(), field=field,
                            descending=_words(marker[2])[0] in ("desc", "descending", "decroissant", "decrescente"))
            if obligations.grain and marker.start() <= obligations.grain["span"][0] < marker.end():
                obligations = replace(obligations, grain=None)

    scalar = count = common = null_policy = None
    scalar_text = _ZERO_AND_NULL.sub("", request)
    if (marker := _SCALAR.match(request)) and not (shape.grain or obligations.grain or projection or width or order) and (
            not _SPECIAL.search(request) and
            not _COMPOUND.search(scalar_text) and not _UNBOUND_GRAIN.search(scalar_text)
            and not _MULTI_METRIC.search(scalar_text[marker.end():])):
        scalar = _anchor(request, marker.span(marker.lastgroup), operator=marker.lastgroup)
        zero_policy = _ZERO_AND_NULL.search(request)
        if (coverage := _NULL_ONLY.search(request)) and not language.contrastive_wording and zero_policy and (
                zero_policy.end() >= len(request.rstrip(". "))) and not _COVERAGE_SCOPE.search(
                    request[marker.end():zero_policy.start()]):
            fields = [ref for ref, item in language.bindings.items()
                      if item["status"] == "explicit" and marker.end() <= item["span"][0] < coverage.start()
                      and catalog.fields[ref].kind.startswith(("INT", "BIGINT", "SMALLINT", "NUMERIC", "DECIMAL", "FLOAT",
                                                               "DOUBLE", "REAL"))]
            if len(fields) == 1:
                null_policy = _anchor(request, coverage.span(), field=fields[0])
    if obligations.count and (marker := _COUNT.search(request)) and not _SPECIAL.search(request):
        count = recorded_count(request, catalog, glossary) or _anchor(request, marker.span(), operator="count")
        tail = request[marker.end():]
        end = _ENTITY_END.search(tail)
        entity_words = _words(tail[:end.start()] if end else tail)
        if entity_words and "field" not in count:
            noun = entity_words[-1].removesuffix("s")
            keys = [field.reference for field in catalog.fields.values() if field.primary_key and
                    noun == _words(field.table)[-1].removesuffix("s")]
            if len(keys) == 1:
                count = _anchor(request, (marker.start(), marker.end() + (end.start() if end else len(tail))),
                                operator="count", key=keys[0])
    if shape.paired_averages and (marker := _COMMON_ROWS.search(request)):
        matched = sorted((item["span"], ref) for ref, item in language.bindings.items()
                         if item["status"] == "explicit" and item["span"][1] <= marker.start() and
                         _AVERAGE_PREFIX.search(request[:item["span"][0]]) and
                         catalog.fields[ref].kind.startswith(("INT", "BIGINT", "SMALLINT", "NUMERIC", "DECIMAL", "FLOAT",
                                                              "DOUBLE", "REAL")))
        if len(matched) == 2:
            common = _anchor(request, marker.span(), fields=[ref for _, ref in matched])
            if not language.quoted and _closed_average_population(request, obligations.grain, matched, catalog):
                common["closed_population"] = _anchor(request, (0, len(request)))
    return ResponseContract(obligations, catalog.fields, width, projection, order, scalar, count, common, null_policy,
                            bool(_ROW_CAP.search(request) or _ROW_COUNT.search(request)))
