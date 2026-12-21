# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Command line for the offline registry and demonstration."""

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

from . import __version__
from .aurora import example, run, summary
from .exchange import policywatcher_evidence, verify_release
from .model import Rejected, digest, require, validate, weighted_impact
from .report import render_report
from .store import Registry, verify_events

OPERATIONS = {
    "add-principal": "add_principal", "disable-principal": "disable_principal", "propose": "propose",
    "review": "review", "publish": "publish", "withdraw": "withdraw", "acknowledge": "acknowledge",
    "observe": "observe", "status": "status", "consumer-release": "consumer_release",
    "export": "export", "events": "events",
    "export-policy": "export_policy", "record-ci": "record_ci", "ci-status": "ci_status",
    "semantic-status": "semantic_status", "semantic-review": "semantic_review",
    "set-consumer-columns": "set_consumer_columns",
}


def load(stream):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "Duplicate JSON field")
            result[key] = value
        return result

    return json.load(stream, object_pairs_hook=unique)


def display(data, stream=sys.stdout):
    json.dump(data, stream, ensure_ascii=False, allow_nan=False, indent=2)
    stream.write("\n")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m ontograph")
    parser.add_argument("--version", action="version", version=__version__)
    subs = parser.add_subparsers(dest="command", required=True)
    demo = subs.add_parser("demo", help="run the isolated synthetic scenario")
    demo.add_argument("--semantic", action="store_true", help="include the RDF and SHACL synthetic comparison")
    demo.add_argument("--report", type=Path, help="write the full machine-readable evidence report")
    demo.add_argument("--html", type=Path, help="write a self-contained HTML report")
    demo.add_argument("--language", choices=("en", "zh-Hans"), default="en", help="set the HTML report language")
    studio = subs.add_parser("studio", help="launch the local visual workspace")
    studio.add_argument("--port", type=int, default=8765)
    studio.add_argument("--model", type=Path, help="use a valid release JSON as the initial draft")
    studio.add_argument("--registry", type=Path, help="connect an initialized local governance registry")
    specimen = subs.add_parser("example", help="print a validated synthetic release document")
    specimen.add_argument("--variant", type=int, choices=(1, 2), default=2)
    intake = subs.add_parser("policywatcher-draft", help="prepare a local evidence record requiring human review")
    intake.add_argument("packet", type=Path)
    intake.add_argument("excerpt", type=Path)
    for command in ("validate", "verify-ledger", "verify-release"):
        sub = subs.add_parser(command)
        sub.add_argument("file", type=Path)
        if command == "verify-ledger":
            sub.add_argument("--tip", help="expected hash from an independently retained checkpoint")
        if command == "verify-release":
            sub.add_argument("--release", help="expected release digest from an independent source")
    sem = subs.add_parser("semantic-review", help="compare two local release payloads")
    sem.add_argument("base", type=Path)
    sem.add_argument("draft", type=Path)
    sem.add_argument("--profile", choices=("rdfs", "owl-rl"), default="rdfs")
    sem.add_argument("--shapes", type=Path)
    sem.add_argument("--base-axioms", type=Path)
    sem.add_argument("--draft-axioms", type=Path)
    intake_rdf = subs.add_parser("rdf-draft", help="stage named RDF vocabulary against a release draft")
    intake_rdf.add_argument("draft", type=Path)
    intake_rdf.add_argument("source", type=Path)
    intake_rdf.add_argument("--format", choices=("turtle", "json-ld"), required=True)
    intake_rdf.add_argument("--observed-at", required=True)
    sparql = subs.add_parser("sparql", help="query a local RDF projection of a pinned release bundle")
    sparql.add_argument("bundle", type=Path)
    sparql.add_argument("query", type=Path)
    sparql.add_argument("--release", required=True)
    verifier = subs.add_parser("check-ontology-certificate", help="check optional external Open Ontologies evidence")
    verifier.add_argument("checker", type=Path)
    verifier.add_argument("asserted", type=Path)
    verifier.add_argument("derivations", type=Path)
    mcp = subs.add_parser("mcp", help="serve the active pinned release via read-only MCP stdio")
    mcp.add_argument("database", type=Path)
    mcp.add_argument("--release", required=True)
    mcp.add_argument("--column", action="append", default=[], help="allow one SQL column label")
    weighted = subs.add_parser("weighted-impact", help="trace assessed change paths from a model node")
    weighted.add_argument("file", type=Path)
    weighted.add_argument("node_id", help="stable ID of the changed node")
    priority = subs.add_parser("verification-priority",
                               help="compare verification queues or replay the bundled WBS case")
    priority.add_argument("file", type=Path, nargs="?", help="JSON array of pending checks (default: WBS replay)")
    priority.add_argument("--limit", type=int, default=5, help="number of checks to show per order")
    policy = subs.add_parser("verify-policy", help="verify a generated OPA policy package")
    policy.add_argument("file", type=Path)
    policy.add_argument("--release", help="expected release digest from an independent source")
    init = subs.add_parser("init")
    init.add_argument("database", type=Path)
    init.add_argument("workspace")
    init.add_argument("admin")
    call = subs.add_parser("call", help="invoke a registry operation with a JSON object on stdin")
    call.add_argument("database", type=Path)
    call.add_argument("operation", choices=OPERATIONS)
    github = subs.add_parser("record-github-ci", help="record an actual successful GitHub policy artifact as auditor")
    github.add_argument("database", type=Path)
    github.add_argument("release", help="candidate digest")
    github.add_argument("--repository", required=True, help="trusted GitHub owner/repository")
    github.add_argument("--run", required=True, type=int, help="Actions run ID")
    github.add_argument("--attempt", type=int, default=1)
    github.add_argument("--branch", default="main", help="trusted source branch for the policy workflow")
    args = parser.parse_args(argv)
    try:
        if args.command == "demo":
            if args.semantic:
                from .semantic import aurora_review

                report = run()
                report["semantic_review"] = aurora_review()
            else:
                report = run()
            if args.report:
                with args.report.open("x", encoding="utf-8") as file:
                    display(report, file)
            if args.html:
                with args.html.open("x", encoding="utf-8") as file:
                    file.write(render_report(report, args.language))
            display({**summary(report), **({"semantic_review": report["semantic_review"]} if args.semantic else {})})
        elif args.command == "studio":
            from .studio import serve

            serve(args.port, args.model, args.registry)
        elif args.command == "example":
            display(validate(example(args.variant)))
        elif args.command == "validate":
            with args.file.open(encoding="utf-8") as file:
                document = validate(load(file))
            display({"valid": True, "payload_sha256": digest(document)})
        elif args.command in {"semantic-review", "rdf-draft", "sparql", "check-ontology-certificate"}:
            from io import StringIO

            from ._local_files import read_regular
            from .semantic import check_certificate, import_rdf, query_release, semantic_review

            def read(path):
                return read_regular(path).decode("utf-8") if path else None

            def read_json(path):
                return load(StringIO(read(path)))

            if args.command == "semantic-review":
                display(semantic_review(read_json(args.base), read_json(args.draft), args.profile,
                                        read(args.shapes), read(args.base_axioms), read(args.draft_axioms)))
            elif args.command == "rdf-draft":
                display(import_rdf(read_json(args.draft), read(args.source), args.format, args.observed_at))
            elif args.command == "sparql":
                display(query_release(read_json(args.bundle), args.release, read(args.query)))
            else:
                display(check_certificate(args.checker, args.asserted, args.derivations))
        elif args.command == "mcp":
            from .semantic_mcp import create_server

            token = os.environ.get("ONTOGRAPH_TOKEN")
            require(token, "Set ONTOGRAPH_TOKEN to an application consumer credential")
            create_server(args.database, token, args.release, args.column).run(transport="stdio")
        elif args.command == "weighted-impact":
            with args.file.open(encoding="utf-8") as file:
                display(weighted_impact(load(file), args.node_id))
        elif args.command == "verification-priority":
            from .verification_priority import compare_verification_priority, wbs_verification_priority

            if args.file is None:
                display(wbs_verification_priority(args.limit))
            else:
                with args.file.open(encoding="utf-8") as file:
                    display(compare_verification_priority(load(file), args.limit))
        elif args.command == "policywatcher-draft":
            with args.packet.open(encoding="utf-8") as file:
                packet = load(file)
            display(policywatcher_evidence(packet, args.excerpt.read_text(encoding="utf-8")))
        elif args.command == "verify-release":
            with args.file.open(encoding="utf-8") as file:
                display({"release": verify_release(load(file), args.release)})
        elif args.command == "verify-ledger":
            with args.file.open(encoding="utf-8") as file:
                ledger = load(file)
            display({"tip": verify_events(ledger, args.tip)})
        elif args.command == "verify-policy":
            from .policy import verify_bundle

            with args.file.open(encoding="utf-8") as file:
                display({"bundle_sha256": verify_bundle(load(file), args.release)})
        elif args.command == "init":
            os.umask(0o077)
            display({"credential": Registry(args.database).initialize(args.workspace, args.admin)})
        elif args.command == "record-github-ci":
            from .github_policy import fetch_receipt

            require(args.database.is_file(), "Registry does not exist")
            token = os.environ.get("ONTOGRAPH_TOKEN")
            require(token, "Set ONTOGRAPH_TOKEN to the auditor credential")
            registry = Registry(args.database)
            bundle = registry.export_policy(token, args.release)
            receipt = fetch_receipt(bundle, args.repository, args.run, args.attempt, args.branch)
            display(registry.record_ci(token, args.release, receipt))
        else:
            require(args.database.is_file(), "Registry does not exist")
            token = os.environ.get("ONTOGRAPH_TOKEN")
            require(token, "Set ONTOGRAPH_TOKEN for this operation")
            data = load(sys.stdin)
            require(type(data) is dict, "Command input must be a JSON object")
            result = getattr(Registry(args.database), OPERATIONS[args.operation])(token, **data)
            display(result)
    except (Rejected, OSError, ValueError, TypeError, KeyError, sqlite3.Error) as error:
        print(f"OntoGraph: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
