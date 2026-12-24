# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Choose between P1 submissions using declared, local result witnesses."""

from dataclasses import dataclass
from decimal import Decimal


Scalar = bool | int | Decimal | str | None


@dataclass(frozen=True)
class RetryWitness:
    name: str
    expected: tuple[Scalar, ...]


@dataclass(frozen=True)
class RetrySelection:
    selected: str
    reason: str
    checked: int = 0


def _comparable(value):
    return value is None or isinstance(value, (bool, int, str)) or (
        isinstance(value, Decimal) and value.is_finite())


def _cell_matches(observed, expected):
    if isinstance(observed, bool) or isinstance(expected, bool):
        return type(observed) is type(expected) and observed == expected
    return observed == expected


def _result_matches(rows, expected):
    if rows is None or any(not _comparable(value) for row in rows for value in row):
        return None
    if len(rows) != 1 or len(rows[0]) != len(expected):
        return False
    return all(_cell_matches(observed, required) for observed, required in zip(rows[0], expected, strict=True))


def select_verified_retry(standard, per_aggregate, *, witnesses, read):
    """Prefer the standard retry unless complete paired evidence warrants a switch.

    The caller owns the witness inputs and a local read-only executor. A failed
    read returns None. Expected rows and witness results stay out of the model prompt.
    """
    if standard == per_aggregate:
        return RetrySelection("standard", "same_submission")
    witnesses = tuple(witnesses)
    if not witnesses or len({w.name for w in witnesses}) != len(witnesses) or any(
            not w.name or not w.expected or any(not _comparable(value) for value in w.expected)
            for w in witnesses):
        return RetrySelection("standard", "missing_or_invalid_witness")
    standard_all_match = True
    candidate_all_match = True
    for checked, witness in enumerate(witnesses, 1):
        standard_match = _result_matches(read(witness.name, standard), witness.expected)
        candidate_match = _result_matches(read(witness.name, per_aggregate), witness.expected)
        if standard_match is None or candidate_match is None:
            return RetrySelection("standard", "incomplete_witness", checked - 1)
        standard_all_match &= standard_match
        candidate_all_match &= candidate_match
    if candidate_all_match and not standard_all_match:
        return RetrySelection("per_aggregate", "only_per_aggregate_verified", checked)
    if standard_all_match:
        return RetrySelection("standard", "standard_verified", checked)
    return RetrySelection("standard", "neither_verified", checked)
