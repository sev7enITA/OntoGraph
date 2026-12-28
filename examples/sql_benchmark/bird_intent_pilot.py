# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Score paired first-SQL receipts against a sealed cohort, locally and without resubmitting SQL."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re

from .bird_zero_shot_score import episode_score


METADATA = ("get_schema", "get_all_column_meanings", "get_all_knowledge_definitions")
ARMS = ("A", "B", "R", "G", "C")


def _sha(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _strict(episode):
    receipt = episode_score(episode)
    if not receipt["zero_shot_correct"]:
        return False
    actions = [item["tool"] for item in episode["tool_trajectory"]]
    return tuple(actions[:4]) == (*METADATA, "submit_sql")


def _items(records, name):
    result = {record["id"]: record for record in records}
    if len(result) != len(records) or any(not isinstance(key, str) or not key for key in result):
        raise ValueError(f"Invalid or duplicate {name} identifiers")
    return result


def _paired(cases, results, control, candidate):
    milestones = {"control": control, "candidate": candidate, "gains": [], "losses": []}
    by_family = Counter()
    for ident, case in cases.items():
        a = _strict(results[ident][control])
        b = _strict(results[ident][candidate])
        by_family[case["family"]] += b - a
        if a != b:
            milestones["gains" if b else "losses"].append(ident)
    return {**milestones, "net": len(milestones["gains"]) - len(milestones["losses"]),
            "family_deltas": dict(sorted(by_family.items())),
            "families_with_net_gain": sum(value > 0 for value in by_family.values())}


def _paired_receipt(arms, envelope):
    if set(arms) != set(ARMS):
        return False
    evidence = arms["A"]["initial_metadata_sha256"]
    if not _sha(evidence) or any(arm["initial_metadata_sha256"] != evidence or arm["envelope_sha256"] != envelope
                                 for arm in arms.values()):
        return False
    typed = [arms[arm] for arm in ARMS[1:]]
    for key in ("first_prompt_sha256", "first_response_sha256"):
        shared = typed[0][key]
        if not _sha(shared) or any(arm[key] != shared for arm in typed):
            return False
    primary_sql = arms["B"]["first_sql_sha256"]
    if (primary_sql is not None and not _sha(primary_sql)
            or any(arms[arm]["first_sql_sha256"] != primary_sql for arm in ("R", "G"))):
        return False
    return all(tuple(item["tool"] for item in arm["tool_trajectory"][:3]) == METADATA and
               arm["initial_model_turns"] == 1 and
               (_sha(arm["first_sql_sha256"]) == episode_score(arm)["submitted"]) for arm in typed)


def evaluate(cohort, receipts):
    cases = _items(cohort["cases"], "holdout case")
    received = _items(receipts["cases"], "receipt")
    certificates = cohort["family_certificates"]
    required = cohort["envelope_sha256"]
    by_family = Counter((item["family"], item["stratum"]) for item in cases.values())
    certified = (cohort["scope"] == "database_holdout" and len(certificates) == 8
                 and len(set(certificates.values())) == 8 and all(map(_sha, certificates.values())) and
                 by_family == Counter({(family, stratum): count for family in certificates
                                       for stratum, count in (("tabular", 6), ("scalar", 3))}))
    if not _sha(required) or set(received) - set(cases):
        raise ValueError("Invalid envelope or receipt outside the frozen cohort")
    results = {ident: row["arms"] for ident, row in received.items()}
    paired = {ident: cases[ident] for ident, row in results.items() if _paired_receipt(row, required)}
    comparisons = {f"{b}-{a}": _paired(paired, results, a, b) for a, b in (("A", "B"), ("A", "C"), ("B", "C"))}
    protected = _items(receipts["protected"], "protected result")
    adversarial = _items(receipts["equivalence_checks"], "equivalence check")
    anchor_ids = set(cohort["protected_ids"])
    adversarial_ids = set(cohort["adversarial_ids"])
    anchors = bool(anchor_ids) and anchor_ids == protected.keys()
    challenge = bool(adversarial_ids) and adversarial_ids == adversarial.keys()
    false_equivalences = sorted(ident for ident, row in adversarial.items()
                                if row["expected_equivalent"] is False and row["reported_equivalent"] is True)
    results_by_arm = {}
    for arm in ARMS:
        observations = [results[ident][arm] for ident in paired]
        results_by_arm[arm] = {"strict_correct": sum(_strict(item) for item in observations),
                               "abstentions": sum(not episode_score(item)["submitted"] for item in observations)}
    b, c, delta = (comparisons[key] for key in ("B-A", "C-A", "C-B"))
    complete = certified and len(paired) == 72 and anchors and challenge and not false_equivalences

    def meets(comparison, arm):
        return bool(complete and comparison["net"] >= 6 and comparison["families_with_net_gain"] >= 4
                    and not comparison["losses"] and all(item[arm] is True for item in protected.values()))

    return {"scope": cohort["scope"], "certified_holdout": certified, "planned": len(cases), "paired": len(paired),
            "missing_or_incomparable": sorted(cases.keys() - paired.keys()), "arms": results_by_arm,
            "comparisons": comparisons, "false_equivalences": false_equivalences,
            "protected_losses": {arm: sorted(ident for ident, item in protected.items() if item[arm] is not True)
                                 for arm in ("B", "C")},
            "B_pilot_gate": meets(b, "B"), "C_pilot_gate": meets(c, "C") and delta["net"] > 0 and not delta["losses"],
            "promotion_target_first_sql": "350/410; independent confirmation required"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cohort", type=Path, help="Sealed evaluator-side cohort and evidence manifest")
    parser.add_argument("receipts", type=Path, help="Recorded results from the frozen arms")
    args = parser.parse_args()
    print(json.dumps(evaluate(json.loads(args.cohort.read_bytes()), json.loads(args.receipts.read_bytes())), indent=2))


if __name__ == "__main__":
    main()
