# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Optional local RDF interoperability and release review."""

import json
from collections.abc import MutableMapping
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from importlib.metadata import version
from itertools import islice
from threading import Lock

from .exchange import verify_release
from .model import (
    Rejected, digest, impact, jsonld, record, require, text_digest, timestamp, validate,
)

PROFILES = ("rdfs", "owl-rl")
FORMATS = ("turtle", "json-ld")
MAX_RDF_BYTES = 256_000
MAX_TRIPLES = 5_000
MAX_ROWS = 200
LOCAL_BASE = "https://openontograph.org/local-rdf/"

_SKIP_SHACL_MESSAGE_CACHE = ContextVar("skip_shacl_message_cache", default=False)
_SHACL_MESSAGE_CACHE_LOCK = Lock()


class _SHACLMessageCache(MutableMapping):
    def __init__(self, original):
        self._original = original

    def __getitem__(self, key):
        if _SKIP_SHACL_MESSAGE_CACHE.get():
            raise KeyError(key)
        return self._original[key]

    def __setitem__(self, key, value):
        if not _SKIP_SHACL_MESSAGE_CACHE.get():
            self._original[key] = value

    def __delitem__(self, key):
        if _SKIP_SHACL_MESSAGE_CACHE.get():
            raise KeyError(key)
        del self._original[key]

    def __iter__(self):
        return iter(()) if _SKIP_SHACL_MESSAGE_CACHE.get() else iter(self._original)

    def __len__(self):
        return 0 if _SKIP_SHACL_MESSAGE_CACHE.get() else len(self._original)


@contextmanager
def _uncached_shacl_messages(formatter):
    # pySHACL caches by graph object ID, which can be reused after a graph dies.
    # Install one adapter so concurrent validations never replace one another's cache.
    with _SHACL_MESSAGE_CACHE_LOCK:
        cache = getattr(formatter, "dict_cache", None)
        if isinstance(cache, MutableMapping) and not isinstance(cache, _SHACLMessageCache):
            formatter.dict_cache = _SHACLMessageCache(cache)
    token = _SKIP_SHACL_MESSAGE_CACHE.set(True)
    try:
        yield
    finally:
        _SKIP_SHACL_MESSAGE_CACHE.reset(token)


def rdf_library():
    try:
        import rdflib
    except ImportError as error:
        raise Rejected("Install the optional RDF tools with pip install '.[rdf]'") from error
    return rdflib


def graph_from_text(source, syntax, *, max_bytes=MAX_RDF_BYTES):
    rdf = rdf_library()
    require(syntax in FORMATS, "Expected Turtle or JSON-LD")
    require(isinstance(source, str) and 0 < len(source.encode()) <= max_bytes,
            "Missing or oversized RDF input")
    if syntax == "json-ld":
        def unique(pairs):
            obj = dict(pairs)
            require(len(obj) == len(pairs), "Duplicate JSON-LD field")
            return obj

        try:
            document = json.loads(source, object_pairs_hook=unique)
        except json.JSONDecodeError as error:
            raise Rejected("Invalid JSON-LD input: " + error.msg) from error
        pending = [document]
        while pending:
            item = pending.pop()
            if isinstance(item, dict):
                require("@import" not in item and "@base" not in item,
                        "JSON-LD imports and custom bases are disabled")
                require(not ("@graph" in item and "@id" in item),
                        "Named JSON-LD graphs are outside this adapter's scope")
                for key, value in item.items():
                    if key == "@context":
                        require(isinstance(value, dict), "JSON-LD contexts must be inline objects")
                    pending.append(value)
            elif isinstance(item, list):
                pending.extend(item)
    try:
        graph = rdf.Graph().parse(data=source, format=syntax, publicID=LOCAL_BASE)
    except (ValueError, KeyError, TypeError, SyntaxError) as error:
        raise Rejected("Invalid RDF: " + str(error)[:350]) from error
    require(len(graph) <= MAX_TRIPLES, "RDF graph exceeds the supported triple count")
    return graph


def projection(document, release):
    return graph_from_text(json.dumps(jsonld(document, document["domain"], release)), "json-ld",
                           max_bytes=4_000_000)


def expand(graph, profile):
    from rdflib import Graph

    try:
        from owlrl import DeductiveClosure, OWLRL_Semantics, RDFS_Semantics
    except ImportError as error:
        raise Rejected("Install the optional RDF tools with pip install '.[rdf]'") from error

    require(profile in PROFILES, "Unsupported reasoning profile")
    closure = Graph()
    closure += graph
    DeductiveClosure(RDFS_Semantics if profile == "rdfs" else OWLRL_Semantics).expand(closure)
    require(len(closure) <= 50_000, "Reasoning result exceeds the supported triple count")
    return closure


def triple_text(triple):
    return " ".join(term.n3() for term in triple) + " ."


def changes(added, removed):
    return {"added_count": len(added), "removed_count": len(removed),
            "added": sorted(map(triple_text, added))[:MAX_ROWS],
            "removed": sorted(map(triple_text, removed))[:MAX_ROWS]}


def typed_field_changes(base, draft):
    """Compare native field contracts independently of their RDF projection."""
    def fields(document):
        result = {node["id"]: {"label": node["label"], "mappings": [], "rule_facts": {}}
                  for node in document["nodes"] if node["kind"] == "field"}
        for edge in document["edges"]:
            if edge["predicate"] == "mapsTo" and edge["source"] in result:
                result[edge["source"]]["mappings"].append(edge["target"])
        for rule in document["rules"]:
            for section in ("applies", "requires"):
                for key, value in rule[section].items():
                    result[key]["rule_facts"][rule["id"] + "/" + section] = {
                        "type": type(value).__name__, "value": value,
                    }
        for field in result.values():
            field["mappings"].sort()
        return result

    left, right = fields(base), fields(draft)
    rows = []
    for field in sorted(left.keys() | right.keys()):
        old, new = left.get(field), right.get(field)
        if digest(old) == digest(new):
            continue
        reasons = []
        if old is not None and new is None:
            reasons.append("field_removed")
        if old is not None and new is not None:
            if old["label"] != new["label"]:
                reasons.append("field_label_changed")
            if set(old["mappings"]) - set(new["mappings"]):
                reasons.append("mapping_removed")
            old_facts, new_facts = old["rule_facts"], new["rule_facts"]
            if old_facts.keys() - new_facts.keys():
                reasons.append("rule_field_removed")
            if any(old_facts[key]["type"] != new_facts[key]["type"] for key in old_facts.keys() & new_facts.keys()):
                reasons.append("rule_value_type_changed")
        rows.append({"field": field, "before": old, "after": new, "migration_reasons": reasons})
    return {"changes": rows, "migration_required": any(row["migration_reasons"] for row in rows),
            "physical_schema": "not_evaluated"}


def semantic_review(base, draft, profile="rdfs", shapes=None, base_axioms=None, draft_axioms=None):
    """Compare asserted graphs and closure with one profile on both sides."""
    rdf = rdf_library()
    from rdflib.compare import to_canonical_graph

    validate(base)
    validate(draft)
    require(base["domain"] == draft["domain"], "Semantic review requires one workspace")
    require(profile in PROFILES, "Unsupported reasoning profile")
    before = projection(base, "comparison")
    after = projection(draft, "comparison")
    for graph, source in ((before, base_axioms), (after, draft_axioms)):
        if source is not None:
            graph += graph_from_text(source, "turtle")
        require(len(graph) <= MAX_TRIPLES, "Combined graph exceeds the supported triple count")
        require(sum(1 for node in graph.all_nodes() if isinstance(node, rdf.BNode)) <= 32,
                "Semantic comparison supports at most 32 blank nodes per input")
    # Canonicalize asserted inputs once, then retain those term identities throughout closure.
    left, right = to_canonical_graph(before), to_canonical_graph(after)
    before_set, after_set = set(left), set(right)
    right_expanded = expand(right, profile)
    left_closure, right_closure = set(expand(left, profile)), set(right_expanded)
    added, removed = after_set - before_set, before_set - after_set
    inferred_added = right_closure - left_closure - after_set
    inferred_removed = left_closure - right_closure - before_set
    touched = {term for triple in added | removed | inferred_added | inferred_removed
               for term in triple if isinstance(term, rdf.URIRef)}
    prefix = f"urn:ontograph:{draft['domain']}:node:"
    seeds = sorted({node["id"] for node in base["nodes"] + draft["nodes"]
                    if rdf.URIRef(prefix + node["id"]) in touched})
    affected = impact(base, draft, seeds)
    report = {
        "format": "ontograph.semantic-review/1", "profile": profile, "engine": version("owlrl"),
        "rdf_engine": version("rdflib"), "typed_fields": typed_field_changes(base, draft),
        "base_payload_sha256": digest(base), "draft_payload_sha256": digest(draft),
        "base_axioms_sha256": text_digest(base_axioms) if base_axioms is not None else None,
        "draft_axioms_sha256": text_digest(draft_axioms) if draft_axioms is not None else None,
        "asserted": changes(added, removed), "inferred": changes(inferred_added, inferred_removed),
        "assertion_transitions": {
            "still_entailed_count": len(removed & right_closure),
            "still_entailed": sorted(map(triple_text, removed & right_closure))[:MAX_ROWS],
            "now_asserted_count": len(added & left_closure),
            "now_asserted": sorted(map(triple_text, added & left_closure))[:MAX_ROWS],
        },
        "semantic_seeds": seeds, "affected": affected,
        "affected_applications": sorted(node["id"] for node in draft["nodes"]
                                        if node["kind"] == "application" and node["id"] in affected),
        "probes_to_rerun": sorted(probe["id"] for probe in draft["probes"]
                                  if probe["application"] in affected),
    }
    if shapes is not None:
        report["shacl"] = {"profile": profile, **shacl_result(right_expanded, shapes, draft)}
    return {**report, "report_sha256": digest(report)}


def shacl_result(graph, shapes, document=None):
    rdf = rdf_library()
    from rdflib.compare import to_canonical_graph
    from rdflib.namespace import OWL, RDF, SH

    try:
        from pyshacl import validate as check
        from pyshacl.errors import ShapeLoadError, ReportableRuntimeError, ValidationFailure
        from pyshacl.rdfutil.stringify import stringify_blank_node
        from pyshacl.shapes_graph import ShapesGraph
    except ImportError as error:
        raise Rejected("Install the optional RDF tools with pip install '.[rdf]'") from error

    shape_graph = graph_from_text(shapes, "turtle")
    if document is not None:
        unknown = sorted({str(predicate) for predicate in shape_graph.predicates()
                          if str(predicate).startswith(str(SH)) and predicate not in SH})
        require(not unknown, "Unknown SHACL predicate: " + ", ".join(unknown[:3]))
    require(any(shape_graph.subjects(RDF.type, SH.NodeShape))
            or any(shape_graph.subjects(RDF.type, SH.PropertyShape)),
            "Declare at least one SHACL NodeShape or PropertyShape")
    require(not any((None, predicate, None) in shape_graph for predicate in
                    (OWL.imports, SH.sparql, SH.select, SH.ask, SH.js, SH.rule)),
            "Only local SHACL Core shapes are supported")
    require(sum(1 for node in shape_graph.all_nodes() if isinstance(node, rdf.BNode)) <= 32,
            "SHACL supports at most 32 blank nodes in its shapes graph")
    data = rdf.Graph()
    data += to_canonical_graph(graph)
    canonical_shapes = rdf.Graph()
    canonical_shapes += to_canonical_graph(shape_graph)
    try:
        with _uncached_shacl_messages(stringify_blank_node):
            targets = {focus for shape in ShapesGraph(canonical_shapes).shapes if not shape.deactivated
                       for focus in shape.focus_nodes(data)}
            conforms, results, _ = check(data, shacl_graph=canonical_shapes, inference="none",
                                         advanced=False, js=False, do_owl_imports=False,
                                         max_validation_depth=12)
    except (ShapeLoadError, ReportableRuntimeError, RuntimeError) as error:
        raise Rejected("SHACL check could not complete: " + str(error)[:280]) from error
    require(not isinstance(results, ValidationFailure), "SHACL check could not complete")
    results = to_canonical_graph(results)
    violations = sorted(({
        "focus": str(results.value(item, SH.focusNode) or ""),
        "path": str(results.value(item, SH.resultPath) or ""),
        "severity": str(results.value(item, SH.resultSeverity) or ""),
        "component": str(results.value(item, SH.sourceConstraintComponent) or ""),
        "messages": sorted(map(str, results.objects(item, SH.resultMessage))),
    } for item in results.subjects(RDF.type, SH.ValidationResult)),
        key=lambda item: (item["focus"], item["path"], item["severity"], item["component"], item["messages"]))
    report = {"conforms": bool(conforms), "evaluated_targets": len(targets), "shapes_sha256": text_digest(shapes),
              "engine": version("pyshacl"), "rdf_engine": version("rdflib"),
              "result_count": len(violations), "results": violations[:MAX_ROWS]}
    if document is not None:
        named_targets = {str(focus) for focus in targets if isinstance(focus, rdf.URIRef)}
        failed = {item["focus"] for item in violations}
        prefix = f"urn:ontograph:{document['domain']}:node:"
        coverage = {}
        for node in sorted(document["nodes"], key=lambda item: item["id"]):
            resource = prefix + node["id"]
            coverage[node["id"]] = ("violation" if resource in failed else
                                     "conforms" if resource in named_targets else "not_evaluated")
        report.update(status=("not_evaluated" if not targets else "conforms" if conforms else "violation"),
                      conforms=bool(conforms) if targets else None,
                      model_node_coverage=coverage)
    return report


def validate_release_shapes(document, shapes, profile="asserted", axioms=None, report_contract=2):
    """Validate the exact portable payload and any explicitly bound auxiliary axioms."""
    require(profile == "asserted" or profile in PROFILES, "Unsupported SHACL reasoning profile")
    require(report_contract in (1, 2), "Unknown SHACL report contract")
    # Use the payload identifier to avoid a circular dependency between manifest and report.
    payload_id = digest(document)
    graph = projection(document, payload_id)
    if axioms is not None:
        graph += graph_from_text(axioms, "turtle")
        require(len(graph) <= MAX_TRIPLES, "Combined graph exceeds the supported triple count")
    if profile != "asserted":
        graph = expand(graph, profile)
    return {"payload_sha256": payload_id, "profile": profile,
            "axioms_sha256": text_digest(axioms) if axioms is not None else None,
            "reasoning_engine": version("owlrl") if profile != "asserted" else None,
            **shacl_result(graph, shapes, document if report_contract == 2 else None)}


def import_rdf(draft, source, syntax, observed_at):
    """Stage selected classes and concepts with evidence; retain the supplied source."""
    rdf = rdf_library()
    from rdflib.compare import to_canonical_graph
    from rdflib.namespace import OWL, RDF, RDFS, SKOS

    validate(draft)
    require(timestamp(observed_at) <= timestamp(draft["effective_at"]),
            "Set the draft effective time on or after the RDF observation")
    graph = graph_from_text(source, syntax)
    require(sum(1 for node in graph.all_nodes() if isinstance(node, rdf.BNode)) <= 32,
            "RDF staging supports at most 32 blank nodes per input")
    graph = to_canonical_graph(graph)
    source_id = text_digest(source)
    model = deepcopy(draft)
    evidence_id = "rdf-" + source_id[:32]
    require(not any(item["id"] == evidence_id for item in model["evidence"]), "This RDF source is already staged")
    owner = model["owner"]
    source_record = {"id": evidence_id, "uri": "urn:ontograph:rdf:" + source_id, "excerpt": source,
                     "sha256": source_id, "observed_at": observed_at, "status": "insufficient",
                     "applicability": "Pending source confirmation and semantic mapping review"}
    model["evidence"].append(source_record)
    mapping = {}
    consumed = set()

    def values(resource, *predicates):
        return [str(value) for predicate in predicates for value in sorted(graph.objects(resource, predicate))
                if isinstance(value, rdf.Literal) and str(value).strip()]

    for rdf_type, kind in ((OWL.Class, "class"), (RDFS.Class, "class"), (SKOS.Concept, "concept")):
        for subject in sorted(graph.subjects(RDF.type, rdf_type)):
            if not isinstance(subject, rdf.URIRef):
                continue
            consumed.add((subject, RDF.type, rdf_type))
            node_id = "rdf-" + text_digest(str(subject) + "|" + kind)[:32]
            if (subject, kind) in mapping:
                continue
            require(not any(node["id"] == node_id for node in model["nodes"]),
                    "A staged resource already uses this identifier")
            preferred = {}
            for value in graph.objects(subject, SKOS.prefLabel):
                if isinstance(value, rdf.Literal) and str(value).strip():
                    preferred.setdefault((value.language or "").lower(), set()).add(str(value))
            require(all(len(labels) == 1 for labels in preferred.values()),
                    f"Conflicting SKOS preferred labels for {subject}")
            label = values(subject, SKOS.prefLabel, RDFS.label)
            definition = values(subject, SKOS.definition, RDFS.comment)
            mapping[subject, kind] = node_id
            aliases = sorted(set(values(subject, SKOS.altLabel) + label[1:]) - set(label[:1]))
            model["nodes"].append({"id": node_id, "kind": kind, "label": label[0] if label else str(subject),
                                   "definition": definition[0] if definition else "Pending source definition review.",
                                   "owner": owner, "aliases": aliases,
                                   "rdf_source": {"evidence": evidence_id, "iri": str(subject)}})
    require(mapping, "RDF contains no named SKOS concepts or OWL/RDFS classes")
    require(len(mapping) <= 200, "RDF staging supports at most 200 named terms")
    for predicate, edge, kind in ((SKOS.broader, "broader", "concept"),
                                  (RDFS.subClassOf, "subClassOf", "class")):
        for subject, target in sorted(graph.subject_objects(predicate)):
            left, right = mapping.get((subject, kind)), mapping.get((target, kind))
            if left and right and left != right:
                model["edges"].append({"source": left, "predicate": edge, "target": right,
                                       "assessment": {"confidence": 0.0, "criticality": 1,
                                                      "evidence": evidence_id, "assessor": "RDF import",
                                                      "rationale": "Imported from source; review before reliance."}})
                consumed.add((subject, predicate, target))
    for subject, _ in mapping:
        for predicate in (SKOS.prefLabel, RDFS.label, SKOS.altLabel):
            consumed.update(triple for triple in graph.triples((subject, predicate, None))
                            if isinstance(triple[2], rdf.Literal) and not triple[2].language
                            and not triple[2].datatype and str(triple[2]).strip())
        # Only the highest-priority definition was mapped. Keep any alternatives visible.
        selected = next((triple for predicate in (SKOS.definition, RDFS.comment)
                         for triple in sorted(graph.triples((subject, predicate, None)))
                         if isinstance(triple[2], rdf.Literal) and str(triple[2]).strip()), None)
        if selected and not selected[2].language and not selected[2].datatype:
            consumed.add(selected)
    entries = [{"iri": str(iri), "kind": kind, "id": node_id, "source_evidence": evidence_id}
               for (iri, kind), node_id in sorted(mapping.items())]
    ignored = set(graph) - consumed
    return {"model": validate(model), "evidence_id": evidence_id, "source_sha256": source_id,
            "mapping": entries,
            "unmapped_triple_count": len(ignored), "unmapped_triples": sorted(map(triple_text, ignored))[:MAX_ROWS]}


def query_release(bundle, release, query):
    """Run read-only SPARQL on an exported graph whose release is independently pinned."""
    verify_release(bundle, release)
    return query_graph(projection(bundle["payload"], release), query)


def query_graph(graph, query):
    from pyparsing import ParseResults
    from rdflib.plugins.sparql.parser import parseQuery
    from rdflib.plugins.sparql.parserutils import CompValue

    require(isinstance(query, str) and 0 < len(query.encode()) <= 8_000, "Missing or oversized SPARQL query")
    try:
        parsed = parseQuery(query)
    except Exception as error:
        raise Rejected("Invalid SPARQL query: " + str(error)[:240]) from error
    require(parsed[1].name in {"SelectQuery", "AskQuery"}, "Only SELECT and ASK queries are supported")
    pending = [parsed]
    while pending:
        item = pending.pop()
        if isinstance(item, CompValue):
            require(item.name not in {"ServiceGraphPattern", "DatasetClause"},
                    "SPARQL external services and datasets are disabled")
            pending.extend(item.values())
        elif isinstance(item, (list, tuple, ParseResults)):
            pending.extend(item)
    result = graph.query(query)
    if result.type == "ASK":
        return {"type": "ASK", "answer": bool(result.askAnswer)}
    rows = list(islice(result, MAX_ROWS + 1))
    return {"type": "SELECT", "variables": list(map(str, result.vars)), "truncated": len(rows) > MAX_ROWS,
            "rows": [[term.n3() if term is not None else None for term in row] for row in rows[:MAX_ROWS]]}


def review_request(payload):
    record(payload, ("base", "draft"), "semantic review",
           ("profile", "shapes", "base_axioms", "draft_axioms"))
    return semantic_review(**payload)


def check_certificate(checker, asserted, derivations):
    """Run an operator-selected oo-cert executable on explicit local evidence."""
    import subprocess
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from ._local_files import open_regular

    checker = Path(checker).resolve(strict=True)
    require(checker.is_file(), "Expected an explicit oo-cert executable")
    with TemporaryDirectory() as folder:
        paths, hashes = [], []
        for name, source in (("asserted.tsv", asserted), ("derivations.tsv", derivations)):
            with open_regular(source) as stream:
                content = stream.read(8_000_001)
            require(len(content) <= 8_000_000, "Oversized certificate input")
            snapshot = Path(folder) / name
            snapshot.write_bytes(content)
            paths.append(str(snapshot))
            hashes.append(text_digest(content.decode("utf-8")))
        try:
            outcome = subprocess.run([str(checker), *paths], stdin=subprocess.DEVNULL,
                                     capture_output=True, text=True, timeout=30, check=False)
        except subprocess.TimeoutExpired as error:
            raise Rejected("Ontology certificate checker timed out") from error
    require(outcome.returncode == 0, "Ontology certificate rejected or unreadable")
    verdict = json.loads(outcome.stdout)
    require(verdict.get("ok") is True and verdict.get("theorem") == "OOCert.certificate_sound",
            "Unexpected Open Ontologies checker result")
    return {"format": "ontograph.external-certificate/1", "asserted_sha256": hashes[0],
            "derivations_sha256": hashes[1], "theorem": verdict["theorem"],
            "asserted": verdict["asserted"], "derivations": verdict["derivations"],
            "scope": "Operator-selected checker and supplied TSV inputs only"}
