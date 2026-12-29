# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""One-shot execution capabilities for independently grounded PostgreSQL aggregates."""

from dataclasses import asdict, dataclass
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


def compare(tree, contract):
    """Project the qualified AST into the closed contract algebra, rejecting other operators."""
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

    projection = [item.unalias() for item in tree.expressions]
    grain = tree.args.get("group")
    if grain:
        _only(grain, "expressions")
    metric = projection[-1]
    if not contract.projection and type(metric) not in (exp.Avg, exp.Sum, exp.Count, exp.Min, exp.Max):
        raise ValueError("unproved_aggregate")
    if not contract.projection:
        _only(metric, "this", "big_int")
    if contract.count_rows:
        if not isinstance(metric.this, exp.Star) or any(metric.this.args.values()):
            raise ValueError("unverified_row_count")
    joins = []
    for join in tree.args.get("joins", ()):
        _only(join, "this", "on", "kind")
        on = join.args.get("on")
        if join.kind not in ("", "INNER") or type(on) is not exp.EQ:
            raise ValueError("unsupported_join")
        joins.append(sorted([field(on.this), field(on.expression)]))
    filters = []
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
            if type(predicate) not in ops:
                raise ValueError("unverified_predicate")
            lit = predicate.expression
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
        if not (isinstance(test, exp.GT) and isinstance(test.this, exp.Count)
                and test.expression == exp.Literal.number(0)):
            raise ValueError("unverified_having")
        counted = test.this.this
        if isinstance(counted, exp.Distinct) and len(counted.expressions) == 1:
            counted = counted.expressions[0]
        if field(counted) != contract.metric:
            raise ValueError("unverified_count_binding")

    checks = [
        ("relations", sorted({contract.metric.split(".")[0], *(b.split(".")[0] for _, b in contract.joins)}),
         sorted(tables)),
        ("joins", sorted(sorted(edge) for edge in contract.joins), sorted(joins)),
        ("aggregation", contract.aggregate, "" if contract.projection else metric.key),
        ("projection", list(contract.projection), [field(c) for c in projection] if contract.projection else []),
        ("metric", contract.metric, field(projection[0]) if contract.projection else
         tables[0] + ".*" if contract.count_rows and tables else field(metric.this)),
        ("dimension", [contract.dimension] if contract.dimension else [], [] if contract.projection else [field(c) for c in projection[:-1]]),
        ("grain", [contract.dimension] if contract.dimension else [],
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
        started = perf_counter_ns()
        try:
            reply = await self.__sink("submit_sql", {"sql": sql})
            receipt.update(outcome="returned", reply_sha256=digest(str(reply)))
            return reply
        finally:
            receipt["dispatch_ns"] = perf_counter_ns() - started
