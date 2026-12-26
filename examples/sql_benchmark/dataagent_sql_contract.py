# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""DataAgentBench SQL answer boundary for a governed, bounded native reader."""

from dataclasses import dataclass
from typing import Callable

from ontograph.semantic_contract import choose_candidate

from .sql_attestation import Attestation, Review, SqlAttestor


@dataclass(frozen=True)
class SqlAnswer:
    answer: str | None  # Always the rendered primary plan.
    review: Review  # Hypothetical decision; it never changes the answer.
    error: str | None = None  # Exception type name when the review itself failed.


def select_sql_answer(
    primary: str,
    candidates: dict[str, str],
    attestor: SqlAttestor,
    render: Callable[[str, int], str],
) -> SqlAnswer:
    """Render the primary plan and record what the semantic contract would have chosen.

    `render` is the consumer's independently guarded SQL reader/formatter. It
    executes only the primary SQL, under the attestor's effective row cap and
    snapshot, before any probe, and its errors propagate. The review is a shadow
    observation: a failure inside it is recorded by type, leaves every candidate
    unknown and cannot withdraw the answer already rendered.
    Use `attestor.select` for a counterfactual replay of the selection alone.
    Existing unbound text answers cannot acquire this attestation.
    """
    cap = attestor.row_cap
    if cap is None:
        raise ValueError("The DataAgentBench SQL reader must declare a row cap")
    if primary not in candidates:
        raise ValueError("The primary plan must be one of the candidates")
    answer = render(candidates[primary], cap)
    error = None
    try:
        review = attestor.select(primary, candidates)
    except Exception as failure:  # The observation must not decide whether the primary is answered.
        error = type(failure).__name__
        unknown = Attestation(None, 0, ("attestation_error",))
        review = Review(choose_candidate(primary, dict.fromkeys(candidates), attestor.contract),
                        dict.fromkeys(candidates, unknown))
    return SqlAnswer(answer, review, error)
