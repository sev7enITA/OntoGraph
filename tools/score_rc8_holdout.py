# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Score adjudicated RC8 holdout outcomes against the preregistered gate."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re


RULES = Path(__file__).resolve().parents[1] / "docs/releases/1.0.0rc8/acceptance.json"
CLEAR = {"correct_first_sql", "wrong_first_sql", "no_first_sql"}
AMBIGUOUS = {"justified_abstention", "other_no_first_sql", "emitted_sql"}


def _seal_ready(provenance):
    people = [provenance.get("author"), provenance.get("custodian"), *provenance.get("developers", [])]
    return (len(people) >= 3 and all(isinstance(person, str) and person.strip() for person in people)
            and len(set(people)) == len(people)
            and all(provenance.get(key) is True for key in (
                "independence_and_novelty_reviewed", "sealed_before_candidate_access", "candidate_frozen_before_unseal"))
            and re.fullmatch(r"[0-9a-f]{64}", provenance.get("sealed_bundle_sha256", "")) is not None
            and re.fullmatch(r"[0-9a-f]{40}", provenance.get("rc8_commit", "")) is not None)


def score(packet, rules):
    if not _seal_ready(packet.get("provenance", {})):
        return {"status": "HOLD", "reason": "independent sealed holdout required"}

    langs, arms = rules["languages"], rules["arms"]
    cases = packet["cases"]
    keys, strata = set(), {}
    locales = defaultdict(set)
    for row in cases:
        intent, family, language, kind = (row[key] for key in ("intent", "family", "language", "kind"))
        key = (intent, language)
        if key in keys or language not in langs or kind not in ("clear", "ambiguous"):
            raise ValueError(f"Invalid or duplicate case: {key}")
        keys.add(key)
        if strata.setdefault(intent, (family, kind)) != (family, kind):
            raise ValueError(f"Inconsistent family or ambiguity label: {intent}")
        locales[intent].add(language)

    counts = Counter(strata.values())
    families = {family for family, _ in counts}
    schemas = packet.get("schema_sha256", {})
    if (set(schemas) != families or len(set(schemas.values())) != len(families)
            or any(not re.fullmatch(r"[0-9a-f]{64}", value) for value in schemas.values())):
        return {"status": "HOLD", "reason": "distinct sealed schemas required"}
    if (len(families) != rules["families"] or any(items != set(langs) for items in locales.values())
            or any(counts[family, kind] != rules[field] for family in families for kind, field in (
                ("clear", "clear_intents_per_family"), ("ambiguous", "ambiguous_intents_per_family")))):
        return {"status": "HOLD", "reason": "holdout strata are incomplete"}

    by_language = {lang: {arm: Counter() for arm in arms} for lang in langs}
    losses, gains, incomplete = [], [], []
    for row in cases:
        key = f'{row["intent"]}@{row["language"]}'
        verdicts = row.get("outcomes", {})
        if set(verdicts) != set(arms) or "infra_missing" in verdicts.values():
            incomplete.append(key)
            continue
        allowed = CLEAR if row["kind"] == "clear" else AMBIGUOUS
        for arm, outcome in verdicts.items():
            if outcome not in allowed:
                raise ValueError(f"Invalid adjudication for {key} in {arm}: {outcome}")
            by_language[row["language"]][arm][outcome] += 1
        if row["kind"] == "clear":
            a, b = (verdicts[arm] == "correct_first_sql" for arm in ("0.3.0", "RC8"))
            if a != b:
                (gains if b else losses).append(key)

    out = {"by_language": by_language, "paired_gains_vs_0.3.0": gains, "paired_losses_vs_0.3.0": losses}
    if incomplete:
        return {**out, "status": "HOLD", "incomplete_pairs": incomplete}
    gate = rules["success"]
    candidate = [by_language[lang]["RC8"] for lang in langs]
    correctness = [counts["correct_first_sql"] for counts in candidate]
    missed = [counts["no_first_sql"] for counts in candidate]
    ambiguities = [counts["justified_abstention"] for counts in candidate]
    checks = {
        "clear_correctness": sum(correctness) >= gate["min_clear_first_sql_correct"],
        "clear_correctness_per_language": min(correctness) >= gate["min_clear_first_sql_correct_per_language"],
        "clear_no_sql": sum(missed) <= gate["max_clear_no_sql"],
        "clear_no_sql_per_language": max(missed) <= gate["max_clear_no_sql_per_language"],
        "justified_abstentions": sum(ambiguities) >= gate["min_ambiguous_justified_abstentions"],
        "justified_abstentions_per_language": min(ambiguities) >= gate["min_ambiguous_justified_abstentions_per_language"],
        "zero_lost_passes": len(losses) <= gate["max_clear_passes_lost_vs_0.3.0"],
    }
    return {**out, "checks": checks, "status": "PASS" if all(checks.values()) else "FAIL"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("adjudications", type=Path)
    args = parser.parse_args()
    frozen = RULES.read_bytes()
    verdict = score(json.loads(args.adjudications.read_bytes()), json.loads(frozen))
    print(json.dumps({"acceptance_sha256": sha256(frozen).hexdigest(), **verdict}, indent=2))
