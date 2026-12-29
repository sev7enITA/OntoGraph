# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""One-shot execution capabilities for independently grounded PostgreSQL aggregates."""

from dataclasses import asdict, dataclass
from datetime import date, timedelta
import json
import re
from time import perf_counter_ns

from sqlglot import exp, parse
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.scope import traverse_scope

from ontograph.model import digest, text_digest
from .bird_native_semantics import (_conjuncts, _reference, _redundant_nonnull, required_authority,
                                    validate_native, documented_population)
from .bird_intent import scoped_catalog
from .bird_intent_language import ground_language
from .bird_interact_grounded import compact_schema
from .bird_language_observer import observe_request_language
from .bird_month_clarification import infer_month_contrast
from .bird_plan_sql import build_plan_catalog
from .bird_response_contract import build_response_contract
from .bird_seg_contract import Predicate, Unresolved, compile_contract, normalize, _ALIASES, _AGG, _OP


def _spans(contract, request, glossary):
    """Report lexical alignments separately from verified bindings and inferred fields."""
    refs = {contract.metric, contract.dimension, *contract.projection, *(p.field for p in contract.predicates)}
    labels = {}
    for ref in sorted(refs - {""}):
        name = ref.split(".")[-1]
        variants = [name, name.replace("_", " "), *_ALIASES.get(name, ())]
        for term in glossary.get("terms", ()):
            if term["id"] in contract.sources and ref in term.get("columns", ()):
                variants.extend((term["term"], *term.get("aliases", ())))
        for text in variants:
            labels.setdefault(normalize(text), set()).add(ref)
    for text, aggregate in _AGG.items():
        if aggregate == contract.aggregate:
            labels.setdefault(text, set()).add("aggregation:" + aggregate)
    for text, op in _OP.items():
        if any(f.operator == op for f in contract.predicates):
            labels.setdefault(text, set()).add("comparison:" + op)
    for f in contract.predicates:
        labels.setdefault(normalize(f.value), set()).add("literal:" + f.field)
    rows = []
    for label, mapped in sorted(labels.items()):
        if not label:
            continue
        pattern = r"(?<!\w)" + re.escape(label).replace(r"\ ", "[_ ]") + r"(?!\w)"
        for hit in re.finditer(pattern, normalize_preserving_offsets(request)):
            rows.append({"span": list(hit.span()), "expression": request[hit.start():hit.end()],
                         "candidates": sorted(mapped)})
    return rows


def normalize_preserving_offsets(text):
    return "".join(norm if len(norm := normalize(char)) == 1 else char for char in text)


def _only(node, *keys):
    if any(value and key not in keys for key, value in node.args.items()):
        raise ValueError("unverified_clause")


def _witness(tree, contract):
    """Precisely one correlated semi-join. All temporal terms stay inside LEFT JOIN ON."""
    scopes = traverse_scope(tree)
    if len(scopes) != 2 or tree.args.get("where") or len(tree.args.get("joins", ())) != 1:
        raise ValueError("unverified_zero_population")
    inner, scope = scopes
    join, = tree.args["joins"]
    exists, = tree.find_all(exp.Exists)
    sub = exists.this
    _only(sub, "expressions", "from_", "where")
    if sub is not inner.expression or [item.unalias() for item in sub.expressions] != [exp.Literal.number(1)] or len(inner.selected_sources) != 1:
        raise ValueError("unverified_existence")
    if set(inner.selected_sources) & set(scope.selected_sources):
        raise ValueError("shadowed_source")
    terms = list(_conjuncts(join.args["on"]))
    if exists not in terms:
        raise ValueError("unbound_existence")
    terms.remove(exists)
    outer_link, = [term for term in terms if type(term) is exp.EQ]
    terms.remove(outer_link)
    checks = list(_conjuncts(sub.args["where"].this))
    correlation, = [term for term in checks if type(term) is exp.EQ]
    checks.remove(correlation)
    if (len(terms) != 2 or len(checks) != 1
            or not all(type(c) is exp.Column for c in (correlation.this, correlation.expression))):
        raise ValueError("invalid_semijoin")
    left, right = correlation.this, correlation.expression
    if not _reference(inner, left):
        left, right = right, left
    edge = (_reference(inner, left), _reference(scope, right))
    if edge != contract.exists_edge:
        raise ValueError("wrong_correlation")
    operators = {exp.GT: "gt", exp.GTE: "ge", exp.LT: "lt", exp.LTE: "le"}
    observed = []
    for query_scope, term in [(scope, t) for t in terms] + [(inner, checks[0])]:
        if type(term) not in operators or type(term.this) is not exp.Column:
            raise ValueError("unverified_witness_predicate")
        ref = _reference(query_scope, term.this)
        val = term.expression
        if query_scope is scope:
            if not (type(val) is exp.Cast and val.to.sql(dialect="postgres") == "DATE"
                    and isinstance(val.this, exp.Literal) and val.this.is_string):
                raise ValueError("unverified_witness_date")
            observed.append(Predicate(ref, operators[type(term)], val.this.this, "date"))
        else:
            if type(val) is not exp.Literal or val.is_string:
                raise ValueError("unverified_witness_limit")
            observed.append(Predicate(ref, operators[type(term)], val.this, "number"))
    _only(next(sub.find_all(exp.Table)), "this", "alias", "db")
    join.set("on", outer_link)
    return observed, edge


def compare(tree, contract):
    """Project the qualified AST into the closed contract algebra, rejecting other operators."""
    tree = tree.copy()
    filters, correlation = _witness(tree, contract) if contract.exists_edge else ([], ())
    scopes = traverse_scope(tree)
    if len(scopes) != 1 or not isinstance(tree, exp.Select):
        raise ValueError("unsupported_scope")
    scope, = scopes
    _only(tree, "expressions", "from_", "joins", "where", "group", "having")
    tables = []
    for table in tree.find_all(exp.Table):
        _only(table, "this", "alias", "db")
        tables.append(table.name)
    if len(set(tables)) != len(tables):
        raise ValueError("duplicate_relation")

    def field(column):
        if not isinstance(column, exp.Column) or not (ref := _reference(scope, column)):
            raise ValueError("unproved_field")
        return ref

    projection = [item.unalias().unnest() for item in tree.expressions]
    grain = tree.args.get("group")
    if grain:
        _only(grain, "expressions")
    difference = ()
    if len(projection) > 1 and type(projection[-1]) is exp.Sub:
        expr = projection.pop()
        difference = (field(expr.this), field(expr.expression))
    metric = projection[-1]
    zero_if_empty = type(metric) is exp.Coalesce
    if zero_if_empty:
        _only(metric, "this", "expressions")
        if metric.expressions != [exp.Literal.number(0)]:
            raise ValueError("unapproved_default")
        metric = metric.this
    if not contract.projection and type(metric) not in (exp.Avg, exp.Sum, exp.Count, exp.Min, exp.Max):
        raise ValueError("unproved_aggregate")
    if not contract.projection:
        _only(metric, "this", "big_int")
    if contract.count_rows:
        if not isinstance(metric.this, exp.Star) or any(metric.this.args.values()):
            raise ValueError("unverified_row_count")
    measure = metric.this
    distinct = isinstance(measure, exp.Distinct)
    if distinct:
        _only(measure, "expressions")
        if len(measure.expressions) != 1:
            raise ValueError("unverified_distinct")
        measure = measure.expressions[0]
    joins, outer = [], []
    for join in tree.args.get("joins", ()):
        _only(join, "this", "on", "kind", "side")
        on = join.args.get("on")
        if not on or join.kind not in ("", "INNER") or not all(type(t) is exp.EQ for t in _conjuncts(on)):
            raise ValueError("unsupported_join")
        edges = [sorted([field(t.this), field(t.expression)]) for t in _conjuncts(on)]
        if len(edges) > 1 and not join.side:
            raise ValueError("unverified_join")
        if join.side:
            if join.side != "LEFT" or join.kind or join is not tree.args["joins"][-1]:
                raise ValueError("unapproved_join_direction")
            if not contract.outer_edge or join.this.name != contract.outer_edge[0].split(".")[0]:
                raise ValueError("unapproved_nullable_side")
            outer = sorted(edges)
        joins.extend(edges)
    where = tree.args.get("where")
    ops = {exp.EQ: "eq", exp.NEQ: "ne", exp.GT: "gt", exp.GTE: "ge", exp.LT: "lt", exp.LTE: "le"}
    if where:
        for predicate in _conjuncts(where.this):
            if isinstance(predicate, exp.Is) and isinstance(predicate.expression, exp.Null) and _redundant_nonnull(predicate, where):
                continue
            if (isinstance(predicate, exp.Not) and isinstance(predicate.this, exp.Is)
                    and isinstance(predicate.this.expression, exp.Null)
                    and _redundant_nonnull(predicate.this, where)):
                continue
            if isinstance(predicate, exp.Is) and isinstance(predicate.expression, exp.Null):
                filters.append(Predicate(field(predicate.this), "not" if predicate.args.get("negate") else "is",
                                         "null", "null"))
                continue
            if isinstance(predicate, exp.Not) and isinstance(predicate.this, exp.Is) and isinstance(predicate.this.expression, exp.Null):
                filters.append(Predicate(field(predicate.this.this), "not", "null", "null"))
                continue
            if type(predicate) is exp.In:
                _only(predicate, "this", "expressions")
                if not all(isinstance(item, exp.Literal) and item.is_string for item in predicate.expressions):
                    raise ValueError("unverified_categories")
                values = sorted(item.this for item in predicate.expressions)
                filters.append(Predicate(field(predicate.this), "in", json.dumps(values), "text_set"))
                continue
            if type(predicate) is exp.Between:
                _only(predicate, "this", "low", "high")
                bounds = []
                for key in ("low", "high"):
                    lit = predicate.args[key]
                    if not (type(lit) is exp.Cast and lit.to.sql(dialect="postgres") == "DATE"
                            and isinstance(lit.this, exp.Literal) and lit.this.is_string):
                        raise ValueError("unverified_range")
                    bounds.append(date.fromisoformat(lit.this.this))
                ref = field(predicate.this)
                filters.append(Predicate(ref, "ge", bounds[0].isoformat(), "date"))
                filters.append(Predicate(ref, "lt", (bounds[1] + timedelta(days=1)).isoformat(), "date"))
                continue
            if type(predicate) not in ops:
                raise ValueError("unverified_predicate")
            lit = predicate.expression
            if type(predicate.this) is exp.Extract:
                part = predicate.this.this.name.lower()
                if not (part in ("year", "month") and type(lit) is exp.Literal and not lit.is_string
                        and lit.this.isdigit()):
                    raise ValueError("unapproved_calendar_part")
                filters.append(Predicate(field(predicate.this.expression), ops[type(predicate)], lit.this, part))
                continue
            if type(lit) is exp.Column:
                filters.append(Predicate(field(predicate.this), ops[type(predicate)], field(lit), "field"))
                continue
            if type(lit) is exp.Interval:
                _only(lit, "this", "unit")
                delta = predicate.this.unnest()
                if not (type(delta) is exp.Sub and type(lit.this) is exp.Literal
                        and lit.this.this.isdigit() and lit.unit.name.lower() in ("minute", "minutes")):
                    raise ValueError("unverified_duration")
                filters.append(Predicate(field(delta.this), ops[type(predicate)], lit.this.this,
                                         "minutes_from:" + field(delta.expression)))
                continue
            kind = "number"
            if isinstance(lit, exp.Cast) and lit.to.sql(dialect="postgres") in ("DATE", "TIMESTAMP"):
                kind, lit = "date", lit.this
            if isinstance(lit, exp.Neg) and isinstance(lit.this, exp.Literal) and not lit.this.is_string:
                value = "-" + lit.this.this
            elif isinstance(lit, exp.Literal):
                value = lit.this
                if lit.is_string and kind != "date":
                    kind = "text"
            else:
                raise ValueError("unverified_value")
            ref = field(predicate.this)
            if kind == "text" and any(item.field == ref and item.kind == "date" and item.value == value
                                      for item in contract.predicates):
                kind = "date"
            filters.append(Predicate(ref, ops[type(predicate)], value, kind))
    having = tree.args.get("having")
    if having:
        test = having.this
        if not (isinstance(test.this, exp.Count) and (
                type(test) is exp.GT and test.expression == exp.Literal.number(0) or
                type(test) is exp.GTE and test.expression == exp.Literal.number(1))):
            raise ValueError("unverified_having")
        counted = test.this.this
        if isinstance(counted, exp.Distinct) and len(counted.expressions) == 1:
            counted = counted.expressions[0]
        if isinstance(counted, exp.Star):
            if not contract.count_rows or any(counted.args.values()):
                raise ValueError("unverified_count_binding")
        elif field(counted) != (contract.witness or contract.metric):
            raise ValueError("unverified_count_binding")

    dimensions = [contract.dimension, *contract.extra_dimensions] if contract.dimension else []
    checks = [
        ("correlation", contract.exists_edge, correlation),
        ("projected_difference", contract.difference, difference),
        ("empty_set", contract.zero_if_empty, zero_if_empty),
        ("nullable_join", sorted(sorted(edge) for edge in contract.joins if contract.outer_edge and
                                 edge[0].partition(".")[0] == contract.outer_edge[0].partition(".")[0]), outer),
        ("relations", sorted({contract.metric.split(".")[0], *(v.split(".")[0] for edge in contract.joins for v in edge)}),
         sorted(tables)),
        ("joins", sorted(sorted(edge) for edge in contract.joins), sorted(joins)),
        ("aggregation", contract.aggregate, "" if contract.projection else metric.key),
        ("projection", list(contract.projection), [field(c) for c in projection] if contract.projection else []),
        ("metric", contract.metric, field(projection[0]) if contract.projection else
         tables[0] + ".*" if contract.count_rows and tables else field(measure)),
        ("distinct", contract.distinct, distinct),
        ("dimension", dimensions, [] if contract.projection else [field(c) for c in projection[:-1]]),
        ("grain", list(dict.fromkeys([*dimensions, *contract.entity_key])),
         [field(c) for c in grain.expressions] if grain else []),
        ("predicates", sorted(map(asdict, contract.predicates), key=str), sorted(map(asdict, filters), key=str)),
        ("nonempty", contract.nonempty, having is not None),
    ]
    return [{"obligation": name, "expected": expected, "observed": actual, "verified": actual == expected,
             "reason": "exact" if actual == expected else "mismatch"} for name, expected, actual in checks]


@dataclass(frozen=True)
class Permit:
    query: str
    context: str
    contract: str


class ExecutionGate:
    """Only this adapter owns the raw SQL sink. A decision or a receipt is never a capability."""

    def __init__(self, tool, state, record, costs):
        self.__sink = tool
        self.state, self.record, self.costs = state, record, costs
        self.__pending = None
        self.__closed = False
        self.__choice = ()
        self.__evidence = {}
        self.__raw = {}
        self.__initial = self.scope()
        self.__expected_wallet = state["budget_remaining"]
        self.__bound = False
        self.__language = None
        self.__month = None
        self.receipts = state.setdefault("seg_receipts", [])

    def scope(self):
        return digest((self.record, self.costs, {k: self.state.get(k) for k in (
            "user_query", "task_id", "db_name", "current_phase", "principal", "authorization",
            "schema_version", "grants_version", "context_version", "authorization_valid", "glossary_version", "tenant_id")}))

    def snapshot(self):
        return digest((self.scope(), self.__evidence, self.__choice, self.state.get("budget_remaining"),
                       self.state.get("task_done")))

    async def __call__(self, name, args):
        if name not in ("get_schema", "get_all_column_meanings", "get_all_knowledge_definitions", "ask_user"):
            raise PermissionError("SEG permit required")
        if self.__closed or name in self.__evidence or self.scope() != self.__initial:
            raise PermissionError("SEG stale or repeated action")
        self.__pending = None
        if self.state["budget_remaining"] != self.__expected_wallet or self.__expected_wallet < self.costs[name]:
            raise PermissionError("Invalid budget")
        self.__expected_wallet -= self.costs[name]
        result = await self.__sink(name, args)
        if self.state["budget_remaining"] != self.__expected_wallet:
            self.__closed = True
        if getattr(result, "evidence_status", "complete") != "complete":
            self.__closed = True
        if name == "ask_user":
            self.__question = args["question"]
        self.__raw[name] = str(result)
        self.__evidence[name] = digest(str(result))
        return result

    def confirm(self, reply, choices):
        if self.__closed or self.__choice or digest(str(reply)) != self.__evidence.get("ask_user"):
            raise PermissionError("Unwitnessed clarification")
        answer = str(reply).strip()
        if self.__month:
            option = self.__month.resolve(answer)
            if not option or choices != (self.__month.roles[int(option) - 1][0],):
                raise PermissionError("Unconfirmed calendar role")
        elif len(choices) > 1:
            if tuple(part.strip() for part in answer.split(",")) != choices:
                raise PermissionError("Incomplete compound confirmation")
        elif (len(choices) != 1 or answer not in ("1", "2")
              or f"{answer}) {choices[0].split('.')[-1].replace('_', ' ')}" not in self.__question):
            raise PermissionError("Unconfirmed field")
        self.__choice = tuple(choices)

    def bind(self):
        if self.__bound or set(self.__evidence) != {
                "get_schema", "get_all_column_meanings", "get_all_knowledge_definitions"}:
            raise PermissionError("Invalid evidence lifecycle")
        request = self.state["user_query"]
        schema = self.__raw["get_schema"]
        meanings = json.loads(self.__raw["get_all_column_meanings"])
        definitions = json.loads(self.__raw["get_all_knowledge_definitions"])
        record = self.record
        glossary = record["glossary"]
        grants = frozenset(record["physical_columns"])
        policy_pin = record.get("knowledge_definitions_sha256")
        if (digest(meanings) != record["column_meanings_sha256"]
                or record.get("schema_sha256", text_digest(schema)) != text_digest(schema)
                or policy_pin and policy_pin != digest(definitions)
                or record.get("authorization_valid", True) is not True
                or record.get("db_name", self.state.get("db_name")) != self.state.get("db_name")):
            self.__closed = True
        self.__catalog = scoped_catalog(build_plan_catalog(compact_schema(schema), meanings), grants)
        language = ground_language(request, self.__catalog, glossary)
        response = build_response_contract(request, self.__catalog, glossary, language)
        self.__language = observe_request_language(request)
        self.__month = infer_month_contrast(request, self.__catalog, glossary, language)
        blocker, predicates = required_authority(request, definitions if policy_pin else ())
        self.__closed |= any(term.get("applicable", True) is not True or
                            term.get("release", glossary.get("release")) != glossary.get("release") or
                            term.get("status", "active") != "active"
                            for term in glossary.get("terms", ()))
        self.__closed |= bool(blocker) or not grants or not grants.issubset(self.__catalog.fields)
        self.__closed |= self.state.get("authorization_valid", True) is not True
        self.__closed |= ("authorization" in self.state and self.state["authorization"] is not True)
        self.__closed |= any(
            term.get("columns") and any(ref not in grants for ref in term["columns"])
            for term in glossary.get("terms", ()) if term.get("status", "active") == "active"
        )
        population = ()
        if self.__month:
            relation = self.__catalog.fields[self.__month.roles[0][0]].table
            population = documented_population(request, self.__catalog, relation)
        self.__predicates = predicates + population

        def check(sql, choice):
            return validate_native(sql, request=request, catalog=self.__catalog, grants=grants,
                                   glossary=glossary, contract=response, predicates=predicates,
                                   population=population, clarification=choice)
        self.__check = check
        self.__bound = True

    def repair_proposal(self, sql, choice):
        """Remove a spurious default or restore a missing group key before a new verification."""
        if self.__closed or not self.__bound or self.scope() != self.__initial:
            return sql
        try:
            contract = compile_contract(self.state["user_query"], self.__catalog, self.record["glossary"],
                                        selected=(choice,) if choice else (), predicates=self.__predicates, month=self.__month)
            if not contract.entity_key and not (contract.unit and contract.aggregate == "sum" and not contract.dimension):
                return sql
            checked = self.__check(sql, None)
            if not checked.sql or checked.sql != sql:
                return sql
            tree = checked.tree.copy()
            checks = compare(tree, contract)
            changes = [v for v in checks if not v["verified"]]
            if (len(changes) == 1 and changes[0]["obligation"] == "empty_set"
                    and not contract.zero_if_empty and not contract.dimension and contract.aggregate == "sum"):
                # No authority for a zero default. Only the bare aggregate can be reviewed.
                default = tree.expressions[0].unalias()
                default.replace(default.this.copy())
                revised = tree.sql(dialect="postgres")
                self.state["p1_atomic_native"]["repairs"].append({"reason": "remove_unrequested_zero",
                    "before": digest(sql), "after": digest(revised)})
                return revised
            if len(changes) != 1 or changes[0]["obligation"] != "grain" or changes[0]["observed"] != [contract.dimension, *contract.extra_dimensions]:
                return sql
            group = tree.args["group"]
            aliases = {t.name: t.alias_or_name for t in tree.find_all(exp.Table)}
            for key in contract.entity_key:
                if key not in changes[0]["observed"]:
                    table, column = key.split(".")
                    group.append("expressions", exp.column(column, table=aliases[table], quoted=True))
            revised = tree.sql(dialect="postgres")
            self.state["p1_atomic_native"]["repairs"].append({"reason": "unprojected_entity_key",
                "before": digest(sql), "after": digest(revised), "key": contract.entity_key})
            return revised
        except (ValueError, SqlglotError, RecursionError, KeyError, TypeError):
            return sql

    def review(self, sql, *, preview=None):
        started = perf_counter_ns()
        self.__pending = None
        request = self.state["user_query"]
        record = self.record
        receipt = {"request_sha256": digest(request), "sql_sha256": digest(sql),
                   "scope_sha256": self.scope(), "context_sha256": self.snapshot(),
                   "schema": self.__evidence.get("get_schema"), "ontology": record["glossary"].get("release"),
                   "definitions": record.get("knowledge_definitions_sha256"),
                   "evidence": dict(self.__evidence), "language": self.__language,
                   "decision": "HOLD", "outcome": "not_dispatched", "verdicts": []}
        self.receipts.append(receipt)
        try:
            if (not self.__bound or self.__closed or self.scope() != self.__initial or self.state.get("task_done")
                    or self.state["budget_remaining"] != self.__expected_wallet
                    or self.state["budget_remaining"] < self.costs["submit_sql"]
                    or not receipt["ontology"] or len(self.__evidence) < 3):
                raise ValueError("stale_or_incomplete_context")
            selected = self.__choice if preview is None else preview
            if preview is None and "ask_user" in self.__evidence and not selected:
                raise ValueError("unconfirmed")
            contract = compile_contract(request, self.__catalog, record["glossary"], selected=selected,
                                        predicates=self.__predicates, month=self.__month)
            receipt["grounding_ns"] = perf_counter_ns() - started
            receipt["contract"] = asdict(contract)
            receipt["expression"] = {"original": request, "span": [0, len(request)]}
            receipt["grounding"] = [{"concept": source, "rank": 1, "status": "grounded"}
                                    for source in contract.sources]
            receipt["lexical_spans"] = _spans(contract, request, record["glossary"])
            receipt["bindings"] = [{"kind": "metric", "field": contract.metric},
                                   {"kind": "dimension", "field": contract.dimension},
                                   *[{"kind": "predicate", **asdict(item)} for item in contract.predicates]]
            receipt["contract_sha256"] = digest(receipt["contract"])
            statements = parse(sql, read="postgres")
            if len(statements) != 1 or not isinstance(statements[0], exp.Select):
                raise ValueError("single_select_required")
            original = statements[0]
            if any(alias.columns for alias in original.find_all(exp.TableAlias)):
                raise ValueError("unapproved_column_remapping")
            if any(table.args.get("only") or table.args.get("sample") for table in original.find_all(exp.Table)):
                raise ValueError("modified_population")
            checked = self.__check(sql, next((c for c in selected if c[:1].isdigit()), None))
            if not checked.sql or checked.sql != sql:
                raise ValueError(checked.reason or "sql_changed")
            receipt["query_utf8_sha256"] = text_digest(sql)
            receipt["qualified_ast"] = checked.tree.sql(dialect="postgres")
            if checked.tree.find(exp.Between) and any(
                    self.__catalog.fields[p.field].kind != "DATE" for p in contract.predicates if p.kind == "date"):
                raise ValueError("timestamp_inclusive_range")
            receipt["verdicts"] = compare(checked.tree, contract)
            if not all(item["verified"] for item in receipt["verdicts"]):
                raise ValueError("contract_mismatch")
        except Unresolved as error:
            receipt.update(reason=error.status, expression=error.expression, candidates=error.candidates,
                           verdicts=[{"obligation": error.expression, "reason": error.status, "verified": False}])
            return None
        except (ValueError, SqlglotError, RecursionError, KeyError, TypeError) as error:
            receipt["reason"] = str(error) or "indeterminate"
            if not receipt["verdicts"]:
                receipt["verdicts"] = [{"obligation": "complete_query", "verified": False, "reason": receipt["reason"]}]
            return None
        finally:
            receipt["verification_ns"] = perf_counter_ns() - started
        receipt.update(decision="PREVIEW" if preview is not None else "ALLOW", reason="verified")
        if preview is not None:
            return True
        permit = Permit(text_digest(sql), self.snapshot(), receipt["contract_sha256"])
        self.__pending = (permit, receipt)
        return permit

    async def execute(self, sql, permit):
        pending, self.__pending = self.__pending, None
        if (self.__closed or not pending or pending[0] is not permit or permit.query != text_digest(sql)
                or permit.context != self.snapshot() or permit.contract != digest(pending[1]["contract"])):
            if pending:
                pending[1].update(decision="HOLD", reason="invalid_permit")
            raise PermissionError("Invalid or consumed SEG permit")
        self.__closed = True
        receipt = pending[1]
        receipt["outcome"] = "unknown"
        trace = self.state.get("p1_atomic_native", {})
        receipt["actions"] = [step["action"] for step in trace.get("decisions", ())]
        receipt["retrieved"] = dict(self.__evidence)
        receipt["cited"] = trace.get("citations", [])
        receipt["used"] = receipt["contract"]["sources"]
        receipt["delivered"] = [step["prompt_sha256"] for step in trace.get("generations", ())]
        started = perf_counter_ns()
        try:
            reply = await self.__sink("submit_sql", {"sql": sql})
            receipt.update(outcome="returned", reply_sha256=digest(str(reply)))
            return reply
        finally:
            receipt["dispatch_ns"] = perf_counter_ns() - started
