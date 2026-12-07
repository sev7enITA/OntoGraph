"""Run ACS tool calls against an approved OnToGraPh metric release."""

import argparse
import hashlib
import json
from importlib.metadata import version
from pathlib import Path

from ontograph.exchange import verify_release
from ontograph.model import evaluate, require
from ontograph.store import Registry, verify_events

from .scenario import APP, APPROVED_TOTAL, APPROVED_VIEW, CASES, CONTROL_TOTAL, run_cases, sha256, utcnow

PROBE = "sales-total-fixture"
NEGATIVE_CONTROL = "second-fixture-negative-control"


def save(path, data):
    content = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    with path.open("xb") as file:
        file.write(content)
    return hashlib.sha256(content).hexdigest()


def release():
    at = utcnow()
    sql_digest = sha256(APPROVED_VIEW)
    excerpt = f"Approved v2 counts sales only. View: {APPROVED_VIEW}. Fixture total: {APPROVED_TOTAL}."
    return {
        "format": "ontograph.release/1",
        "domain": "sales-metric-replay",
        "purpose": "Verify that a permitted reporting tool uses the approved sales definition",
        "owner": "Fixture reporting steward",
        "scope": "One synthetic sales reporting application",
        "effective_at": at,
        "nodes": [
            {
                "id": node, "kind": kind, "label": label, "definition": definition,
                "owner": "Fixture reporting steward",
            }
            for node, kind, label, definition in (
                ("amount", "field", "Sales total", "Sum amounts for sales only."),
                ("check-total", "control", "Check sales total", "Compare with the approved fixture total."),
                ("metric-delivery", "contract", "Metric delivery", "Deliver the approved metric and probe."),
                (APP, "application", "Sales report", "Synthetic read-only reporting tool."),
            )
        ],
        "edges": [
            {"source": "check-total", "predicate": "dependsOn", "target": "amount"},
            {"source": "check-total", "predicate": "implements", "target": "metric-delivery"},
            {"source": APP, "predicate": "consumes", "target": "metric-delivery"},
        ],
        "evidence": [{
            "id": "approved-view", "uri": f"urn:sha256:{sql_digest}", "excerpt": excerpt,
            "sha256": sha256(excerpt), "observed_at": at, "status": "confirmed",
            "applicability": "Scripted approval for the fixed local fixture.",
        }],
        "rules": [{
            "id": "total-check", "control": "check-total", "evidence": "approved-view",
            "applies": {}, "requires": {"amount": APPROVED_TOTAL},
        }],
        "probes": [
            {"id": PROBE, "application": APP, "rule": "total-check",
             "facts": {"amount": APPROVED_TOTAL}, "expected": "allow"},
            {"id": NEGATIVE_CONTROL, "application": APP, "rule": "total-check",
             "facts": {"amount": CONTROL_TOTAL}, "expected": "hold"},
        ],
    }


def run(output, cases=CASES):
    output.mkdir(parents=True, exist_ok=False)
    registry = Registry(output / "registry.sqlite")
    admin = registry.initialize("sales-metric-replay", "admin")
    roles = {
        role: registry.add_principal(admin, role, role, APP if role == "consumer" else None)
        for role in ("author", "reviewer", "publisher", "consumer", "observer", "auditor")
    }
    model = release()
    release_id = registry.propose(roles["author"], model, 0, ["reviewer"], 1, "Release sales definition v2")
    registry.review(roles["reviewer"], release_id, "approve", "Approve the fixture's sales-only view")
    activation = registry.publish(roles["publisher"], release_id, 0)
    exported = registry.export(roles["auditor"], release_id)
    verify_release(exported, release_id)
    save(output / "release-v2.json", exported)
    delivery = registry.consumer_release(roles["consumer"])
    require(delivery["release"] == release_id and delivery["activation"] == activation, "Unexpected delivery")
    save(output / "delivery-v2.json", delivery)
    delivery_digest = delivery["delivery_sha256"]
    registry.acknowledge(roles["consumer"], activation, "activate", delivery_digest)
    rule, = model["rules"]
    approved_view_uri = model["evidence"][0]["uri"]

    results = []
    for case in run_cases(output / "sales.sqlite", cases):
        observation = case["observation"]
        row = {**case, "release": release_id, "activation": activation, "delivery_sha256": delivery_digest}
        if observation is not None:
            # Bind the delivery digest only after verifying the SQL actually installed.
            observed_uri = f"urn:sha256:{observation.get('definition_sha256')}"
            actual_digest = delivery_digest if observed_uri == approved_view_uri else None
            evidence = {**row, "observed_delivery_sha256": actual_digest}
            artifact = save(output / f"{case['case']}-observation.json", evidence)
            for probe, total in (
                (PROBE, observation.get("total")),
                (NEGATIVE_CONTROL, observation.get("negative_control_total")),
            ):
                outcome = "unobservable" if observation["status"] == "unavailable" else evaluate(
                    rule, {"amount": total},
                )
                registry.observe(
                    roles["observer"], activation, APP, "activate", probe, actual_digest,
                    outcome, observation["captured_at"],
                    f"urn:sha256:{artifact}", artifact,
                )
        status = registry.status(roles["auditor"])
        app, = status["applications"]
        verification = app["state"] if case["tool_executed"] else "not_run"
        if verification == "verified" and case["tool_total"] != observation["total"]:
            verification = "mismatch"
        row.update(
            registry_adoption=app["state"], verification=verification,
            released_total=case["tool_total"] if verification == "verified" else None,
            receipt_seq=app["receipt"]["seq"],
        )
        results.append(row)
        save(output / f"{case['case']}-status.json", status)

    for row in results:
        require(
            row["input_identity"] and row["input_identity"] == row["enforced_identity"],
            f"Missing or different ACS identities for {row['call_id']}",
        )
    events = registry.events(roles["auditor"])
    save(output / "events.json", events)
    summary = {
        "acs_sdk": version("agent-control-specification"),
        "results": results,
        "event_count": len(events),
        "audit_tip": verify_events(events),
    }
    save(output / "summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for replay evidence and local databases")
    args = parser.parse_args()
    print(json.dumps(run(args.output)["results"], indent=2))


if __name__ == "__main__":
    main()
