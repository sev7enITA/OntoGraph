# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""DataAgentBench SQL answer boundary for a governed, bounded native reader."""

from dataclasses import dataclass
from typing import Callable

from .sql_attestation import Review, SqlAttestor


@dataclass(frozen=True)
class SqlAnswer:
    answer: str | None
    review: Review


def select_sql_answer(
    primary: str,
    candidates: dict[str, str],
    attestor: SqlAttestor,
    render: Callable[[str, int], str],
) -> SqlAnswer:
    """Select a plan before rendering it with the same snapshot and row budget.

    `render` is the consumer's independently guarded SQL reader/formatter. It
    must execute the selected SQL under the attestor's effective row cap and
    snapshot. Existing unbound text answers cannot acquire this attestation.
    """
    cap = attestor.row_cap
    if cap is None:
        raise ValueError("The DataAgentBench SQL reader must declare a row cap")
    review = attestor.select(primary, candidates)
    selected = review.selection.selected
    answer = render(candidates[selected], cap) if selected is not None else None
    return SqlAnswer(answer, review)
