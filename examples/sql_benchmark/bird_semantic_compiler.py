# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""SQL-independent compilation of the request, evidence and confirmed alternatives."""
from dataclasses import asdict, dataclass, replace
import re
from time import perf_counter_ns

from ontograph.model import digest
from .bird_seg_contract import Contract, Unresolved, compile_contract, normalize, _ALIASES, _AGG, _OP
from .bird_native_semantics import required_authority, documented_population, _fold, _unquoted
from .bird_concept_graph import compose
from .bird_selection import bind_selection, split_selection


def _spans(contract, request, glossary, catalog):
    """Report lexical alignments separately from verified bindings and inferred fields."""
    refs = {contract.metric, contract.dimension, *contract.projection, *(p.field for p in contract.predicates)}
    labels = {}
    for ref in sorted(refs - {""}):
        name = ref.split(".")[-1]
        variants = [name, name.replace("_", " "), *_ALIASES.get(name, ())]
        if "meaning:" + ref in contract.sources:
            variants.append(catalog.fields[ref].meaning)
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


# A reference to an external decision is material even without a named document.
_EXTERNAL = re.compile(
    r"\b(?:agreements?|contracts?|polic(?:y|ies)|protocols?|riders?|handbook|annex|sla|"
    r"accord[io]|contratt[io]|regolamento|disciplinare|capitolato|convention|accord|contrat|"
    r"reglement|protocole|contrato|acuerdo|politica|reglamento|vertrag|vereinbarung|richtlinie|"
    r"vorschrift|[a-z]+vertrag|[a-z]+richtlinie|memorandum|addendum|circular|ordinance|"
    r"charter|directive|manuale|normativa|norma|circolare|linee guida|avenant|bareme|"
    r"regle interne|directiva|anexo|protocolo|ordnung|[a-z]+ordnung|regelwerk|"
    r"(?:internal|approved|official|signed|published|external) (?:rule|threshold|standard|guideline|limit)s?)\b")


@dataclass(frozen=True)
class Compilation:
    status: str
    contract: Contract | None
    expression: str
    candidates: tuple
    spans: tuple
    elapsed_ns: int
    method: str

    def require(self):
        if self.contract is None or self.status != "grounded":
            raise Unresolved(self.status, self.expression, self.candidates)
        return self.contract

    def receipt(self, phase, scope):
        payload = asdict(self.contract) if self.contract else None
        return {"stage": phase, "status": self.status, "method": self.method, "duration_ns": self.elapsed_ns,
                "expression": self.expression, "candidates": self.candidates, "spans": self.spans,
                "scope_sha256": scope, "contract": payload, "contract_sha256": digest(payload) if payload else None}


class SemanticContractCompiler:
    """Compile from scoped metadata alone. No SQL, model output or grading data in the interface."""

    def __init__(self, request, catalog, glossary, definitions, month=None):
        self.request, self.catalog, self.glossary, self.month = request, catalog, glossary, month
        self.blocker, self.predicates = required_authority(request, definitions)
        if not self.predicates and _EXTERNAL.search(_fold(_unquoted(request))):
            self.blocker = self.blocker or "missing_authority"
        self.population = ()
        if month:
            table = catalog.fields[month.roles[0][0]].table
            self.population = documented_population(request, catalog, table)

    def compile(self, selected=()):
        start = perf_counter_ns()
        method = "scoped"
        try:
            if self.blocker:
                raise Unresolved(self.blocker, self.request)
            body, terms, limit, ties = split_selection(self.request)
            try:
                contract = compile_contract(body, self.catalog, self.glossary, selected=selected,
                                            predicates=self.predicates + self.population, month=self.month)
            except Unresolved as error:
                # A new reading must never overwrite a conflict, confirmed role or governing rule.
                if error.status != "unknown" or self.predicates or self.month or selected:
                    raise
                method = "concept_graph"
                contract = compose(body, self.catalog, self.glossary)
            if self.predicates and not any(s.startswith("authority:") for s in contract.sources):
                raise Unresolved("missing_authority", self.request)
            contract = bind_selection(contract, self.catalog, self.glossary, terms, limit, ties)
            contract = replace(contract, request=self.request)
            spans = tuple(_spans(contract, self.request, self.glossary, self.catalog))
            return Compilation("grounded", contract, self.request, (), spans, perf_counter_ns() - start, method)
        except Unresolved as error:
            status, expression, candidates = error.status, error.expression, error.candidates
        except (ValueError, KeyError, TypeError, IndexError, OverflowError):
            status, expression, candidates = "invalid_evidence", self.request, ()
        return Compilation(status, None, expression, candidates, (), perf_counter_ns() - start, method)
