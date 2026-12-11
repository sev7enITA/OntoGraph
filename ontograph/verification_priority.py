# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Advisory ordering for application verification queues."""
import json
from pathlib import Path

from .model import identifier, require

CHANGES = {"initial", "unchanged", "withdrawal", "rule_change", "recheck"}
OUTCOMES = {"verified", "withdrawal_verified", "mismatch", "unproven"}


def compare_verification_priority(plan, limit=5):
    """Compare two stable orders over the same list of checks."""
    require(type(limit) is int and limit > 0, "Verification limit must be a positive integer")
    require(type(plan) is list, "Verification plan must be an array")
    identifiers = set()
    for check in plan:
        require(type(check) is dict, "Each verification must be an object")
        key = identifier(check.get("id"))
        require(key not in identifiers, "Duplicate verification ID")
        identifiers.add(key)
        identifier(check.get("application"))
        require("criticality" in check, "Verification criticality is required")
        criticality = check["criticality"]
        require(criticality is None or (type(criticality) is int and 1 <= criticality <= 5),
                "Verification criticality must be null or an integer from 1 to 5")
        require(isinstance(check.get("change"), str) and check["change"] in CHANGES,
                "Invalid verification change")
        history = check.get("prior_mismatches")
        require(type(history) is int and history >= 0, "Invalid prior mismatch count")
        require("outcome" not in check or (
            isinstance(check["outcome"], str) and check["outcome"] in OUTCOMES),
            "Invalid observed verification outcome")

    def criticality(check):
        value = check["criticality"]
        return value is None, -(value or 0)

    def priority(check):
        change = check["change"]
        return (*criticality(check), change not in {"rule_change", "withdrawal"},
                -check["prior_mismatches"], change != "rule_change")

    def summarize(ordered):
        selected = ordered[:limit]
        return {
            "checks": selected,
            "mismatches": sum(check.get("outcome") == "mismatch" for check in selected),
            "unproven": sum(check.get("outcome") == "unproven" for check in selected),
            "without_outcome": sum("outcome" not in check for check in selected),
            "first_mismatch_rank": next(
                (i for i, check in enumerate(ordered, 1) if check.get("outcome") == "mismatch"), None
            ),
        }

    return {"limit": limit, "eligible_checks": len(plan),
            "total_mismatches": sum(check.get("outcome") == "mismatch" for check in plan),
            "criticality_only": summarize(sorted(plan, key=criticality)),
            "prioritized": summarize(sorted(plan, key=priority))}


def wbs_verification_priority(limit=5):
    fixture = json.loads((Path(__file__).parent / "data" / "wbs-verification-plan.json").read_text(
        encoding="utf-8"
    ))
    return {"evidence": fixture["evidence"], **compare_verification_priority(fixture["checks"], limit)}
