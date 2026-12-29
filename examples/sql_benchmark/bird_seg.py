# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""One-shot execution capabilities for independently grounded PostgreSQL aggregates."""

from dataclasses import asdict, dataclass
import json
from time import perf_counter_ns

from sqlglot import exp, parse
from sqlglot.errors import SqlglotError

from ontograph.model import digest, text_digest
from .bird_native_semantics import validate_native
from .bird_intent import scoped_catalog
from .bird_intent_language import ground_language
from .bird_interact_grounded import compact_schema
from .bird_language_observer import observe_request_language
from .bird_month_clarification import infer_month_contrast
from .bird_plan_sql import build_plan_catalog
from .bird_response_contract import build_response_contract
from .bird_seg_contract import Unresolved
from .bird_seg_validator import compare
from .bird_semantic_compiler import SemanticContractCompiler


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
        self.__previews = {}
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
        self.__compiled = self.__compile(self.__choice, "confirmed")

    def __compile(self, selected, phase):
        result = self.__compiler.compile(selected)
        self.state.setdefault("scc", []).append(result.receipt(phase, self.__initial))
        return result

    @property
    def source_blocker(self):
        return self.__compiler.blocker

    def _plan(self, preview):
        if preview is None:
            return self.__compiled
        key = tuple(preview)
        if key not in self.__previews:
            self.__previews[key] = self.__compile(key, "preview")
        return self.__previews[key]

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
        self.__compiler = SemanticContractCompiler(request, self.__catalog, glossary,
                                                   definitions if policy_pin else (), self.__month)
        predicates = self.__compiler.predicates
        self.__closed |= any(term.get("applicable", True) is not True or
                            term.get("release", glossary.get("release")) != glossary.get("release") or
                            term.get("status", "active") != "active"
                            for term in glossary.get("terms", ()))
        self.__closed |= not grants or not grants.issubset(self.__catalog.fields)
        self.__closed |= self.state.get("authorization_valid", True) is not True
        self.__closed |= ("authorization" in self.state and self.state["authorization"] is not True)
        self.__closed |= any(
            term.get("columns") and any(ref not in grants for ref in term["columns"])
            for term in glossary.get("terms", ()) if term.get("status", "active") == "active"
        )
        population = self.__compiler.population
        if self.__closed or not glossary.get("release"):
            self.__compiler.blocker = "invalid_evidence"
        self.__compiled = self.__compile((), "initial")
        self.__closed |= bool(self.__compiler.blocker)

        def check(sql, choice):
            return validate_native(sql, request=request, catalog=self.__catalog, grants=grants,
                                   glossary=glossary, contract=response, predicates=predicates,
                                   population=population, clarification=choice)
        self.__check = check
        self.__bound = True

    def proposal_evidence(self, choice):
        """Read-only contract for optional normalization. Never issues a permit."""
        if self.__closed or not self.__bound or self.scope() != self.__initial:
            raise ValueError("unavailable_scope")
        return self._plan((choice,) if choice else None).require()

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
            compilation = self._plan(preview)
            receipt["compiler_status"] = compilation.status
            receipt["compiler_ns"] = compilation.elapsed_ns
            contract = compilation.require()
            receipt["contract"] = asdict(contract)
            receipt["expression"] = {"original": request, "span": [0, len(request)]}
            receipt["grounding"] = [{"concept": source, "rank": 1, "status": "grounded"}
                                    for source in contract.sources]
            receipt["lexical_spans"] = compilation.spans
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
