# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Project a PolicyWatcher staging signal into a frozen OnToGraPh review candidate."""

import argparse
import hashlib
import json
import re
from copy import deepcopy
from pathlib import Path

from ontograph.exchange import verify_release
from ontograph.model import Rejected, digest, evaluate, impact, record, require, text_digest, timestamp, validate
from ontograph.store import Registry

WORKSPACE = "agent-memory-staging"
APP = "palo-case"
RULE = "memory-policy-review"
AUTHORITY = "non-authoritative-monitoring-signal"
SCOPE_FIELDS = ("product", "plan", "region")


def retention_clause(signal, side):
    comparison = signal["comparison"]
    version = signal["sources"][side]
    prefix = "old" if side == "before" else "new"
    record(version, ("policyId", "publicEvidence", "version", "text"), "fixture snapshot")
    require(version["policyId"] == signal["policyId"] and version["publicEvidence"] is True
            and type(version["version"]) is int and version["version"] == comparison[prefix + "Version"]
            and isinstance(version["text"], str) and 0 < len(version["text"]) <= 4096
            and text_digest(version["text"]) == comparison[prefix + "Hash"], "Snapshot identity mismatch")
    matches = [item for item in comparison["findings"] if item.get("side") == side]
    require(len(matches) == 1, "The synthetic fixture requires exactly one clause per side")
    clause = record(matches[0], ("side", "facets", "text", "start", "end"), "retention excerpt")
    start, end = clause["start"], clause["end"]
    require(type(start) is int and type(end) is int and 0 <= start < end <= len(version["text"])
            and clause["text"] == version["text"][start:end] and clause["facets"] == ["retention"],
            "Retention excerpt is unbound or mislabeled")
    match = re.fullmatch(r"Archived assistant conversations are retained for ([1-9][0-9]{0,2}) days\.", clause["text"])
    require(match is not None, "Unsupported synthetic retention wording")
    return int(match.group(1)), clause["text"]


def parse_signal(raw):
    require(len(raw) <= 32_000, "Oversized staging signal")
    signal = json.loads(raw)
    record(signal, ("format", "environment", "authority", "policyId", "scope", "effectiveAt",
                    "observedAt", "retroactivity", "sources", "comparison"), "memory-policy signal")
    require(signal["format"] == "policywatcher.memory-change/1"
            and signal["environment"] == "synthetic-staging" and signal["authority"] == AUTHORITY
            and signal["retroactivity"] == "unknown" and signal["policyId"] == "synthetic-assistant-memory",
            "The intake accepts only non-authoritative staging evidence")
    scope = record(signal["scope"], SCOPE_FIELDS, "product scope")
    require(scope == {"product": "assistant-workspace", "plan": "pro", "region": "EEA"}, "Unexpected fixture scope")
    require(timestamp(signal["observedAt"]) < timestamp(signal["effectiveAt"]), "Invalid policy chronology")
    comparison = record(signal["comparison"], ("version", "status", "oldVersion", "newVersion", "oldHash",
                                               "newHash", "findings"), "comparison")
    record(signal["sources"], ("before", "after"), "source pair")
    require(comparison["version"] == "1.0.0" and comparison["status"] == "candidate"
            and type(comparison["findings"]) is list and len(comparison["findings"]) == 2
            and all(type(item) is dict for item in comparison["findings"]), "Unsupported retention comparison")
    before, before_text = retention_clause(signal, "before")
    after, after_text = retention_clause(signal, "after")
    heading = "Assistant Workspace Pro in the EEA.\n"
    require((before, after) == (30, 90) and (comparison["oldVersion"], comparison["newVersion"]) == (1, 2)
            and all(signal["sources"][side]["text"] == heading + text + "\n"
                    for side, text in (("before", before_text), ("after", after_text))),
            "Unexpected synthetic source pair")
    return signal, {"before": before, "after": after}, {"before": before_text, "after": after_text}


def payload_for(signal, excerpts, signal_hash):
    owner = "Synthetic memory policy reviewer"
    mapping = [
        ("source-retention", "concept", "Retention claim", excerpts["after"]),
        ("retention-review", "control", "Policy review", "Compare signed-off scope and observation before a review"),
        ("palo-review", "contract", "PALO review intake", "Admit evidence for review only"),
        (APP, "application", "PALO case", "Pending human review of the affected synthetic case"),
        ("checkpoint-path", "process", "Checkpoint", "Re-evaluate stored checkpoint under current policy"),
        ("cache-path", "process", "Cache", "Re-evaluate cache reads under current policy"),
        ("index-path", "process", "Index", "Re-evaluate index reads and writes under current policy"),
        ("backup-path", "process", "Backup restore", "Re-evaluate restored records under current policy"),
    ]
    fields = (*SCOPE_FIELDS, "source-digest", "document-version")
    nodes = [{"id": key, "kind": kind, "label": label, "definition": definition, "owner": owner}
             for key, kind, label, definition in mapping]
    nodes.extend({"id": key, "kind": "field", "label": key, "definition": "Review-intake input", "owner": owner}
                 for key in fields)
    triples = [
        ("retention-review", "dependsOn", "source-retention"),
        ("retention-review", "implements", "palo-review"),
        (APP, "consumes", "palo-review"),
        *((key, "dependsOn", "source-retention") for key in
          ("checkpoint-path", "cache-path", "index-path", "backup-path")),
    ]
    comparison = signal["comparison"]
    expected = {"source-digest": signal_hash, "document-version": comparison["newVersion"]}
    exact = {**signal["scope"], **expected}
    specimens = (
        ("in-scope", exact, "allow"),
        ("sibling-scope", {**exact, "region": "US"}, "out_of_scope"),
        ("missing-scope", {key: value for key, value in exact.items() if key != "region"}, "hold"),
        ("superseded-version", {**exact, "document-version": comparison["oldVersion"]}, "hold"),
        ("wrong-source", {**exact, "source-digest": "0" * 64}, "hold"),
    )
    rule = {"id": RULE, "control": "retention-review", "evidence": "snapshot-after",
            "applies": signal["scope"], "requires": expected}
    evidence = [
        {"id": f"snapshot-{side}", "uri": f"urn:policywatcher:{signal['policyId']}:{side}",
         "excerpt": excerpts[side], "sha256": text_digest(excerpts[side]),
         "observed_at": signal["observedAt"], "status": "insufficient",
         "applicability": "Captured source. The institutional decision is pending.",
         "upstream": {"provider": "PolicyWatcher staging", "id": signal["policyId"],
                      "reported_sha256": signal_hash, "reported_snapshot_sha256": comparison[hash_key]}}
        for side, hash_key in (("before", "oldHash"), ("after", "newHash"))
    ]
    return validate({
        "format": "ontograph.release/1", "domain": WORKSPACE, "owner": owner,
        "purpose": "Bind source versions to the memory policy review",
        "scope": "Synthetic staging, no authority to activate",
        "effective_at": signal["effectiveAt"], "evidence": evidence, "nodes": nodes,
        "edges": [{"source": left, "predicate": edge, "target": right} for left, edge, right in triples],
        "rules": [rule],
        "probes": [{"id": key, "application": APP, "rule": RULE, "facts": facts, "expected": expected_decision}
                   for key, facts, expected_decision in specimens],
    })


def ingest(raw, db_path):
    signal, days, excerpts = parse_signal(raw)
    signal_hash = hashlib.sha256(raw).hexdigest()
    payload = payload_for(signal, excerpts, signal_hash)
    staging_clock = {"now": signal["observedAt"]}
    db = Registry(db_path, clock=lambda: staging_clock["now"])
    admin = db.initialize(WORKSPACE, "staging-admin")
    author = db.add_principal(admin, "staging-author", "author")
    db.add_principal(admin, "staging-reviewer", "reviewer")
    publisher = db.add_principal(admin, "staging-publisher", "publisher")
    candidate = db.propose(author, payload, 0, ["staging-reviewer"], 1, "Review the synthetic PolicyWatcher signal")
    release = db.export(admin, candidate)
    verify_release(release, candidate)

    staging_clock["now"] = signal["effectiveAt"]
    try:
        db.publish(publisher, candidate, 0)
    except Rejected as error:
        require("insufficient evidence" in str(error).lower(), "Unexpected refusal to activate")
    else:
        raise Rejected("Unauthorised activation in the staging fixture")

    probes = {specimen["id"]: evaluate(payload["rules"][0], specimen["facts"]) for specimen in payload["probes"]}
    previous = deepcopy(payload)
    next(node for node in previous["nodes"] if node["id"] == "source-retention")["definition"] = excerpts["before"]
    previous["evidence"] = [previous["evidence"][0]]
    previous["rules"][0]["evidence"] = "snapshot-before"
    previous["rules"][0]["requires"]["document-version"] = signal["comparison"]["oldVersion"]
    affected = impact(previous, payload)
    events = db.events(admin)
    require(events[-1]["kind"] == "release.proposed", "Unexpected registry state")
    return {
        "format": "ontograph.memory-review/1", "environment": "synthetic-staging",
        "state": "pending-human-review", "signalSha256": signal_hash,
        "effectiveAt": signal["effectiveAt"], "scope": signal["scope"], "retentionDays": days,
        "retroactivity": signal["retroactivity"], "activation": None,
        "affected": affected, "scopeProbes": probes, "candidate": release, "ledgerHash": digest(events),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--signal", type=Path, required=True)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    require(not args.registry.exists() and not args.out.exists(), "Use a fresh staging directory")
    result = ingest(args.signal.read_bytes(), args.registry)
    with args.out.open("x", encoding="utf-8") as file:
        json.dump(result, file, ensure_ascii=False, indent=2)
        file.write("\n")


if __name__ == "__main__":
    main()
