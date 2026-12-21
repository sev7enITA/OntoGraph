# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Loopback-only Studio, backed by the reference model and optional local registry."""

import io
import json
import os
import re
import shutil
import sqlite3
from functools import lru_cache
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

from ._local_files import read_regular
from .aurora import example, run
from .exchange import policywatcher_evidence
from .model import (
    DECISIONS, KINDS, RELATIONS, Rejected, canonical, check_required_assessments, digest, equal, evaluate, impact,
    indexed, jsonld, record, require, timestamp, validate, verify_discrimination, weighted_impact,
)
from .pilot import assess, example_from_report
from .report import render_report
from .sql_context import mapped_terms, project_sql_context, scoped_terms
from .store import Registry

WEB = Path(__file__).resolve().parent / "web"
PROCESS = WEB / "process"
# Wheels carry the same reviewed inputs inside the package.
RESOURCE_ROOT = WEB.parent / "_resources"
if not RESOURCE_ROOT.is_dir():
    RESOURCE_ROOT = WEB.parent.parent
RESEARCH = RESOURCE_ROOT / "site" / "research"
LIBRARY = RESEARCH.parent / "visual-studio/library"
BRAND = RESOURCE_ROOT / "assets" / "brand"
ASSETS = {
    "/governance": (WEB / "index.html", "text/html; charset=utf-8"),
    "/index.html": (WEB / "index.html", "text/html; charset=utf-8"),
    "/processi/": (PROCESS / "index.html", "text/html; charset=utf-8"),
    "/processi/process.css": (PROCESS / "process.css", "text/css; charset=utf-8"),
    "/studio.css": (WEB / "studio.css", "text/css; charset=utf-8"),
    "/studio.js": (WEB / "studio.js", "text/javascript; charset=utf-8"),
    "/assertions.js": (WEB / "assertions.js", "text/javascript; charset=utf-8"),
    "/weights.js": (WEB / "weights.js", "text/javascript; charset=utf-8"),
    "/graph.js": (LIBRARY / "graph.js", "text/javascript; charset=utf-8"),
    "/inspector.js": (WEB / "inspector.js", "text/javascript; charset=utf-8"),
    "/evidence.js": (WEB / "evidence.js", "text/javascript; charset=utf-8"),
    "/pilot.js": (WEB / "pilot.js", "text/javascript; charset=utf-8"),
    "/proof.css": (WEB / "proof.css", "text/css; charset=utf-8"),
    "/brand.png": (BRAND / "ontograph-avatar.png", "image/png"),
    "/brand-wordmark.png": (BRAND / "ontograph-wordmark.png", "image/png"),
}
ASSETS.update({
    "/studio-library/": (LIBRARY / "index.html", "text/html; charset=utf-8"),
    "/studio-library/graph.js": ASSETS["/graph.js"],
    "/guide/personal-library.json": (RESEARCH.parent / "guide/personal-library.json", "application/json"),
})
for filename, media in (("library.css", "text/css"), ("library.js", "text/javascript"),
                        ("model.js", "text/javascript")):
    ASSETS["/studio-library/" + filename] = (LIBRARY / filename, media + "; charset=utf-8")
ASSETS.update({
    "/regression-explorer.js": (RESEARCH.parent / "assets/regression-explorer.js", "text/javascript; charset=utf-8"),
    "/semantic-studio.js": (WEB / "semantic-studio.js", "text/javascript; charset=utf-8"),
    "/sql-studio.js": (WEB / "sql-studio.js", "text/javascript; charset=utf-8"),
    "/examples/studio-orders.release.json": (RESOURCE_ROOT / "examples/sql_benchmark/studio-orders.release.json", "application/json"),
    "/research/discovery-graph.json": (RESEARCH / "methodology/discovery-graph.json", "application/json"),
    "/research/regressions.csv": (RESEARCH / "deepseek-recovery/regressions.csv", "text/csv; charset=utf-8"),
})
ASSETS.update({
    "/processi/" + name: (PROCESS / name, "text/javascript; charset=utf-8")
    for name in ("process-studio.js", "boot.js", "seed.js", "functional-editor.js",
                 "functional-graph.js", "census.js", "evaluator.js", "vendor/xlsx.full.min.js",
                 "vendor/mermaid.min.js", "vendor/jszip.min.js")
})
REGISTRY_ACTIONS = frozenset((
    "status", "propose", "review", "publish", "withdraw", "export", "events",
    "export_policy", "record_ci", "ci_status", "semantic_status", "semantic_review",
))
MAX_REQUEST = 8_000_000
MISSING = object()


def parse_json(data):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, f"Duplicate JSON key: {key}")
            result[key] = value
        return result

    return json.loads(data, object_pairs_hook=unique)


def changes(before, after, limit=150):
    """Deterministic JSON leaf changes. Domain collections align by stable ID."""
    rows = []
    total = 0

    def walk(left, right, path):
        nonlocal total
        if left is MISSING or right is MISSING:
            total += 1
            if len(rows) < limit:
                rows.append({
                    "path": path, "op": "add" if left is MISSING else "remove",
                    **({"before": left} if left is not MISSING else {}),
                    **({"after": right} if right is not MISSING else {}),
                })
        elif type(left) is dict and type(right) is dict:
            for key in sorted(left.keys() | right.keys()):
                walk(left.get(key, MISSING), right.get(key, MISSING), [*path, key])
        elif type(left) is list and type(right) is list:
            if len(path) == 1 and path[0] in {"nodes", "evidence", "rules", "probes", "edges"}:
                def by_key(items):
                    if path[0] == "edges":
                        return {f"{item['source']} {item['predicate']} {item['target']}": item for item in items}
                    return indexed(items, path[0])

                old, new = by_key(left), by_key(right)
                for key in sorted(old.keys() | new.keys()):
                    walk(old.get(key, MISSING), new.get(key, MISSING), [*path, key])
            else:
                for i in range(max(len(left), len(right))):
                    walk(left[i] if i < len(left) else MISSING,
                         right[i] if i < len(right) else MISSING, [*path, i])
        elif not equal(left, right):
            total += 1
            if len(rows) < limit:
                rows.append({"path": path, "op": "replace", "before": left, "after": right})

    walk(before, after, [])
    return {"items": rows, "total": total}


def inspect(payload):
    require(type(payload) is dict and set(payload) <= {"model", "base"} and "model" in payload,
            "Expected a model and optional comparison base")
    draft = validate(payload["model"])
    base = payload.get("base")
    if base is not None:
        validate(base)
    rules = indexed(draft["rules"], "rule")
    probes = [{"id": probe["id"], "rule": probe["rule"], "application": probe["application"],
               "expected": probe["expected"], "result": evaluate(rules[probe["rule"]], probe["facts"])}
              for probe in draft["probes"]]
    blockers = []
    if any(item["status"] != "confirmed" for item in draft["evidence"]):
        blockers.append("Evidence contains disputed or insufficient records")
    try:
        check_required_assessments(draft)
    except Rejected as error:
        blockers.append(str(error))
    if base is not None:
        try:
            verify_discrimination(base, draft)
        except Rejected as error:
            blockers.append(str(error))
    return {"digest": digest(draft), "probes": probes, "blockers": blockers,
            "impact": impact(base, draft), "diff": changes(base, draft) if base else {"items": [], "total": 0}}


def basis_for_request(payload):
    from .model import edge_assessment

    record(payload, ("model", "edge_index"), "assertion basis request")
    model = validate(payload["model"])
    index = payload["edge_index"]
    require(type(index) is int and 0 <= index < len(model["edges"]), "Invalid relationship index")
    edge = model["edges"][index]
    require(bool(edge.get("assertions")), "Add an assertion before resolution")
    return edge_assessment(edge, indexed(model["evidence"], "evidence"))["metadata"]


def sql_preview(request):
    """Author-side diagnostics accompany, but never enter, the agent glossary."""
    pinned = "bundle" in request
    keys = ("bundle", "expected_release", "allowed_columns") if pinned else ("model", "allowed_columns")
    record(request, keys, "SQL preview")
    columns = request["allowed_columns"]
    require(isinstance(columns, list) and all(isinstance(c, str) and c.strip() for c in columns),
            "Expected a list of non-empty column labels")
    allowed = set(columns)
    if pinned:
        context = project_sql_context(request["bundle"], request["expected_release"], allowed)
        model = request["bundle"]["payload"]
    else:
        model = validate(request["model"])
        context = {"effective_at": model["effective_at"], "terms": scoped_terms(model, allowed)}
    by_id = {term["id"]: term for term in mapped_terms(model)}
    included = {term["id"] for term in context["terms"]}
    excluded = []
    for node in model["nodes"]:
        if node["kind"] == "concept" and node["id"] not in included:
            term = by_id.get(node["id"])
            excluded.append({"id": node["id"], "mapped": term is not None,
                             "missing": sorted(set(term["columns"]) - allowed) if term else []})
    return {"mode": "release" if pinned else "draft", "context": context, "excluded": excluded}


def diagram(document, style):
    nodes = {node["id"]: (f"n{i}", re.sub(r'[^\w .,:()/+-]', " ", node["label"]).strip()[:96])
             for i, node in enumerate(document["nodes"])}
    def edge_label(edge):
        if edge.get("assertions"):
            from .model import edge_assessment
            decision = edge_assessment(edge, indexed(document["evidence"], "evidence"))
            confidence = decision["confidence"] if decision["confidence"] is not None else "unknown"
            return f"{edge['predicate']} · criticality {decision['criticality']}/5 · confidence {confidence} · {decision['metadata']['resolution_state']}"
        rating = edge.get("assessment")
        if rating is None:
            return edge["predicate"]
        return f"{edge['predicate']} · criticality {rating['criticality']}/5 · confidence {rating['confidence']}"

    if style == "mermaid":
        lines = ["flowchart LR"]
        lines.extend(f'  {index}["{label}"]' for index, label in nodes.values())
        lines.extend(f"  {nodes[e['source']][0]} -->|{edge_label(e)}| {nodes[e['target']][0]}"
                     for e in document["edges"])
    else:
        lines = ["@startuml", "left to right direction"]
        lines.extend(f'rectangle "{label}" as {index}' for index, label in nodes.values())
        lines.extend(f"{nodes[e['source']][0]} --> {nodes[e['target']][0]} : {edge_label(e)}"
                     for e in document["edges"])
        lines.append("@enduml")
    return "\n".join(lines) + "\n"


def _json_response_bytes(value):
    """Preserve JSON string values while escaping HTML delimiters on the wire."""
    return canonical(value).translate({60: r"\u003c", 62: r"\u003e", 38: r"\u0026"}).encode("utf-8")


def create_export(payload):
    require(type(payload) is dict and set(payload) == {"model", "format"}, "Expected export model and format")
    model, format_name = validate(payload["model"]), payload["format"]
    require(format_name in {"json", "jsonld", "xlsx", "zip", "mermaid", "plantuml"}, "Unsupported export format")
    if format_name == "json":
        return _json_response_bytes(model) + b"\n", "application/json", "model.json"
    if format_name == "jsonld":
        graph = jsonld(model, model["domain"], digest(model))
        return _json_response_bytes(graph) + b"\n", "application/ld+json", "graph.jsonld"
    if format_name in {"mermaid", "plantuml"}:
        return diagram(model, format_name).encode(), "text/plain; charset=utf-8", (
            "graph.mmd" if format_name == "mermaid" else "graph.puml"
        )

    from .workbook import write_xlsx

    workbook = write_xlsx(model)
    if format_name == "xlsx":
        return workbook, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "model.xlsx"
    output = io.BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr("model.json", canonical(model) + "\n")
        archive.writestr("graph.jsonld", canonical(jsonld(model, model["domain"], digest(model))) + "\n")
        archive.writestr("graph.mmd", diagram(model, "mermaid"))
        archive.writestr("graph.puml", diagram(model, "plantuml"))
        archive.writestr("model.xlsx", workbook)
    return output.getvalue(), "application/zip", "ontograph-model.zip"


@lru_cache(maxsize=1)
def demo_data():
    return run()


class StudioServer(ThreadingHTTPServer):
    def __init__(self, port=8765, document=None, registry=None):
        super().__init__(("127.0.0.1", port), StudioHandler)
        self.document = validate(document) if document is not None else example()
        self.start_page = "/governance" if document is not None else "/processi/"
        self.registry = Registry(registry) if registry is not None else None
        self.host = f"127.0.0.1:{self.server_port}"

    @property
    def url(self):
        return "http://" + self.host


class StudioHandler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def _headers(self, size, media, status=HTTPStatus.OK, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", media)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if filename:
            self.send_header("Content-Security-Policy", "sandbox; default-src 'none'")
        else:
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; "
                         "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; "
                         "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()

    def _json(self, result, status=HTTPStatus.OK):
        content = _json_response_bytes(result)
        self._headers(len(content), "application/json; charset=utf-8", status)
        self.wfile.write(content)

    def _host_ok(self):
        if self.headers.get("Host") != self.server.host:
            self._json({"error": "Open Studio on its loopback URL"}, HTTPStatus.FORBIDDEN)
            return False
        return True

    def do_GET(self):
        if not self._host_ok():
            return
        path = urlsplit(self.path).path
        if path in {"/", "/processi"}:
            self.send_response(HTTPStatus.SEE_OTHER)
            self.send_header("Location", self.server.start_page if path == "/" else "/processi/")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif path in ASSETS:
            asset, media = ASSETS[path]
            try:
                source = asset.open("rb")
            except FileNotFoundError:
                self._json({"error": "Asset not found"}, HTTPStatus.NOT_FOUND)
                return
            with source:
                self._headers(os.fstat(source.fileno()).st_size, media)
                shutil.copyfileobj(source, self.wfile)
        elif path == "/api/bootstrap":
            model = self.server.document
            base = example(1) if equal(model, example()) else model
            self._json({"model": model, "base": base, "kinds": sorted(KINDS), "relations": sorted(RELATIONS),
                        "decisions": sorted(DECISIONS), "registry": self.server.registry is not None})
        elif path == "/api/demo":
            self._json(demo_data())
        elif path == "/api/pilot-example":
            self._json(example_from_report(demo_data()))
        elif path == "/evidence-report":
            html = render_report(demo_data()).encode()
            self._headers(len(html), "text/html; charset=utf-8")
            self.wfile.write(html)
        else:
            self._json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def do_POST(self):
        if not self._host_ok():
            return
        origin = self.headers.get("Origin")
        if ((origin is not None and origin != self.server.url)
                or self.headers.get("Sec-Fetch-Site") == "cross-site"):
            self._json({"error": "Cross-origin request rejected"}, HTTPStatus.FORBIDDEN)
            return
        self.connection.settimeout(10)
        path = urlsplit(self.path).path
        try:
            length = int(self.headers.get("Content-Length", "0"))
            require(0 < length <= MAX_REQUEST, "Missing or oversized request body")
            data = self.rfile.read(length)
            require(len(data) == length, "Incomplete request body")
            mime = self.headers.get_content_type()
            if path == "/api/import-workbook":
                require(mime == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        "Expected an OntoGraph XLSX workbook")
                from .workbook import read_xlsx

                self._json({"model": validate(read_xlsx(data))})
                return
            require(mime == "application/json", "Expected application/json")
            payload = parse_json(data)
            if path == "/api/validate":
                self._json(inspect(payload))
            elif path == "/api/semantic-review":
                from .semantic import review_request

                self._json(review_request(payload))
            elif path == "/api/semantic-demo":
                from .semantic import aurora_review

                record(payload, (), "Aurora semantic demo")
                self._json(aurora_review())
            elif path == "/api/rdf-draft":
                from .semantic import import_rdf

                record(payload, ("draft", "source", "syntax", "observed_at"), "RDF draft request")
                self._json(import_rdf(**payload))
            elif path == "/api/semantic-query":
                from .semantic import query_release

                record(payload, ("bundle", "release", "query"), "RDF query request")
                self._json(query_release(**payload))
            elif path == "/api/sql-preview":
                self._json(sql_preview(payload))
            elif path == "/api/assertion-basis":
                self._json(basis_for_request(payload))
            elif path == "/api/weighted-impact":
                record(payload, ("model", "node_id"), "weighted impact request")
                self._json(weighted_impact(payload["model"], payload["node_id"]))
            elif path == "/api/pilot/assess":
                self._json(assess(payload))
            elif path == "/api/policywatcher-draft":
                record(payload, ("packet", "excerpt"), "PolicyWatcher intake", ("effective_at",))
                packet = payload["packet"]
                if isinstance(packet, str):
                    packet = parse_json(packet)
                evidence = policywatcher_evidence(packet, payload["excerpt"])
                if "effective_at" in payload:
                    require(timestamp(evidence["observed_at"]) <= timestamp(payload["effective_at"]),
                            "Set the draft effective time on or after " + evidence["observed_at"])
                self._json({"evidence": evidence})
            elif path == "/api/export":
                content, media, filename = create_export(payload)
                self._headers(len(content), media, filename=filename)
                self.wfile.write(content)
            elif path == "/api/registry":
                self._registry(payload)
            else:
                self._json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError, OSError, sqlite3.Error) as error:
            self._json({"error": str(error)[:800]}, HTTPStatus.BAD_REQUEST)

    def _registry(self, payload):
        require(self.server.registry is not None, "Start Studio with --registry to connect a local registry")
        require(type(payload) is dict and set(payload) == {"action", "arguments"}
                and type(payload["arguments"]) is dict
                and payload["action"] in REGISTRY_ACTIONS, "Unsupported registry action")
        scheme, _, credential = self.headers.get("Authorization", "").partition(" ")
        require(scheme == "Bearer" and credential, "Enter the token for your registry role")
        result = getattr(self.server.registry, payload["action"])(credential, **payload["arguments"])
        self._json({"result": result})


def serve(port=8765, model=None, registry=None):
    document = parse_json(read_regular(model)) if model else None
    require(registry is None or registry.is_file(), "Registry file does not exist. Initialize it with the CLI.")
    with StudioServer(port, document, registry) as server:
        print(f"OntoGraph Studio · {server.url}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
