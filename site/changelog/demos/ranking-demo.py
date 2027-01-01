# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Synthetic example of advisory evidence ranking, not an SQL executor."""

from ontograph.sql_prediction import PredictionStore, PredictionScope
from hashlib import sha256
from pathlib import Path
import tempfile
import json


def digest(s):
    return sha256(s.encode()).hexdigest()


with tempfile.TemporaryDirectory() as d:
    scope = PredictionScope(
        "finance-demo", digest("release-demo"), digest("metadata-demo"), digest("authority-demo")
    )
    store = PredictionStore(Path(d) / "evidence.db")
    slot, sig = "cash", digest("jan")
    candidates = ("invoice", "cash")
    initial = store.view(scope).rank(slot, sig, candidates)
    # Caller supplies a synthetic, already accepted signal; it is not independently verified by the store.
    store.observe(
        scope,
        slot=slot,
        signature=sig,
        candidate="cash",
        evidence_id=digest("synth-observation"),
        source="independent_semantic_check",
        accepted=True,
    )
    view = store.view(scope)
    print(
        json.dumps(
            {
                "classification": "synthetic teaching example, caller-supplied evidence",
                "before": initial,
                "after": view.rank(slot, sig, candidates),
                "approved": view.approved(slot, sig),
                "note": "Ranking is advisory. No query was executed or authorized.",
            },
            indent=2,
        )
    )
