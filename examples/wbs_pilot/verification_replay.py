# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Extract a point-in-time verification plan from the WBS evidence archive."""
import argparse
import json
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

from ontograph.exchange import verify_release
from ontograph.model import edge_assessment
from ontograph.verification_priority import compare_verification_priority
from .evidence import verify

HERE = Path(__file__).parent
OBSERVED_TIP = "fcca37d9398ddc451708e6d98f2843244c83259e3cff5cba1ee751e9ca6e9424"


def verification_plan(archive_path, expected_tip=None):
    summary = verify(archive_path, expected_tip)
    with ZipFile(archive_path) as archive:
        def read(name):
            return json.loads(archive.read(name))

        audit = read("audit.json")
        captures = {entry["artifact_sha256"]: entry for entry in read("readbacks.json")}
        releases = {}
        for entry in audit:
            if entry["kind"] == "release.published":
                release_id = entry["payload"]["release"]
                bundle = read(release_id + ".json")
                verify_release(bundle, release_id)
                releases[entry["seq"]] = bundle

    observations = defaultdict(list)
    for entry in audit:
        if entry["kind"] == "application.observed":
            observations[entry["payload"]["artifact_sha256"]].append(entry)
    history = Counter()
    seen = set()
    checks = []
    for artifact in sorted(captures, key=lambda digest: observations[digest][0]["seq"]):
        capture = captures[artifact]
        app, activation, phase = (capture[k] for k in ("application", "activation", "phase"))
        readback = observations[artifact]
        first, last = readback[0]["seq"], readback[-1]["seq"]
        bundle = releases[activation]
        manifest, payload = bundle["manifest"], bundle["payload"]
        criticality = edge_assessment(next(edge for edge in payload["edges"]
                                          if edge["source"] == app and edge["predicate"] == "consumes"),
                                     {item["id"]: item for item in payload["evidence"]})["criticality"]
        key = (activation, phase, app)
        if key in seen:
            change = "recheck"
        elif phase == "withdraw":
            change = "withdrawal"
        elif not manifest["base"]:
            change = "initial"
        else:
            previous = releases[manifest["base"]]["payload"]
            change = "rule_change" if previous["rules"] != payload["rules"] else "unchanged"

        expected = ({"withdrawal": "inactive"} if phase == "withdraw" else
                    {probe["id"]: probe["expected"] for probe in payload["probes"]
                     if probe["application"] == app})
        expected_digest = None if phase == "withdraw" else manifest["deliveries"][app]
        observed = {entry["payload"]["probe"]: entry["payload"] for entry in readback}
        if set(observed) != set(expected):
            raise ValueError("Incomplete WBS readback")
        if any(event["actual_outcome"] != "unobservable" and (
                event["actual_outcome"] != expected[probe] or event["actual_digest"] != expected_digest
        ) for probe, event in observed.items()):
            outcome = "mismatch"
        elif any(event["actual_outcome"] == "unobservable" for event in observed.values()):
            outcome = "unproven"
        else:
            outcome = "withdrawal_verified" if phase == "withdraw" else "verified"

        if checks and first <= checks[-1]["last_observation_seq"]:
            raise ValueError("WBS readbacks interleave")
        checks.append({
            "id": capture["step"].replace("_", "-") + "-" + app,
            "application": app, "activation": activation, "phase": phase, "criticality": criticality,
            "change": change, "prior_mismatches": history[app], "outcome": outcome,
            "first_observation_seq": first, "last_observation_seq": last, "artifact_sha256": artifact,
        })
        seen.add(key)
        history[app] += outcome == "mismatch"

    reported = {(step["step"], app, entry["artifact_sha256"]): entry["state"]
                for step in summary["steps"] for app, entry in step["applications"].items()
                if captures[entry["artifact_sha256"]]["step"] == step["step"]}
    outcomes = {(captures[row["artifact_sha256"]]["step"], row["application"], row["artifact_sha256"]):
                row["outcome"] for row in checks}
    if outcomes != reported or len(checks) != summary["readbacks"]:
        raise ValueError("Replay does not match the WBS checkpoints")

    return {"evidence": {"scope": "synthetic_wbs_retrospective", "ledger_tip": summary["ledger_tip"],
                         "archive_sha256": sha256(Path(archive_path).read_bytes()).hexdigest()},
            "checks": checks}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=HERE / "observed-evidence.zip")
    parser.add_argument("--expected-tip", default=OBSERVED_TIP)
    parser.add_argument("--fixture", action="store_true", help="emit the bundled replay input")
    args = parser.parse_args()
    plan = verification_plan(args.archive, args.expected_tip)
    result = plan if args.fixture else {"evidence": plan["evidence"],
                                       **compare_verification_priority(plan["checks"])}
    print(json.dumps(result, indent=2))
