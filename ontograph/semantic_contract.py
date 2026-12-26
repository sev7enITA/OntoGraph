# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Semantic contract checks for candidate answers bound to one release.

A contract declares what an answer must mean inside one release, snapshot and
scope: the exact population (canonical atom IDs), the exact grain of every
required output and, optionally, complete coverage of the scope. A witness is
the evidence an adapter collected for one candidate from a native source.

The module compares declarations with attestations and nothing else. It never
reads a typed query, a gold answer or a result set, and it never rewrites a
candidate. Each dimension is ``verified``, ``contradicted`` or ``unknown``:

* A missing witness, an empty source or any difference in release, snapshot or
  scope leaves every dimension unknown. Evidence from another context neither
  verifies nor contradicts.
* ``population`` and each ``grain`` entry attest a whole set. Adapters leave the
  field as ``None`` (or omit the output) when their evidence is partial. An
  attested set that differs from the declared one contradicts it.
* ``()`` as a grain is the scalar unit and only an explicit ``()`` attests it.
  Outputs are matched by exact name, so different aggregates stay distinct.
* ``complete`` is ``True`` or ``False`` only when an independent source
  measured the scope.
* A contract imposes a dimension only when it declares something for it. An
  empty ``population``, an empty ``grain`` mapping and
  ``requires_complete=False`` impose nothing: a bound witness satisfies that
  dimension whatever it attests, and an unbound one still leaves it unknown.

Structurally invalid declarations or evidence raise ``ValueError``.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

VERIFIED = "verified"
CONTRADICTED = "contradicted"
UNKNOWN = "unknown"
STATES = frozenset({VERIFIED, CONTRADICTED, UNKNOWN})

PRIMARY_VERIFIED = "primary_verified"
PRIMARY_UNVERIFIED = "primary_unverified"
ALTERNATIVE_VERIFIED = "alternative_verified"
NO_VERIFIED_ALTERNATIVE = "no_verified_alternative"
AMBIGUOUS_ALTERNATIVES = "ambiguous_alternatives"
REASONS = frozenset({PRIMARY_VERIFIED, PRIMARY_UNVERIFIED, ALTERNATIVE_VERIFIED,
                     NO_VERIFIED_ALTERNATIVE, AMBIGUOUS_ALTERNATIVES})

__all__ = [
    "Assessment", "Contract", "Selection", "Witness", "choose_candidate", "evaluate_contract",
    "VERIFIED", "CONTRADICTED", "UNKNOWN", "STATES", "REASONS",
    "PRIMARY_VERIFIED", "PRIMARY_UNVERIFIED", "ALTERNATIVE_VERIFIED",
    "NO_VERIFIED_ALTERNATIVE", "AMBIGUOUS_ALTERNATIVES",
]


class _FrozenMap(dict):
    """Read-only, hashable dict that still serializes and copies as a mapping."""

    __slots__ = ()

    def _read_only(self, *args, **kwargs):
        raise TypeError("Semantic contract mappings are immutable")

    __setitem__ = __delitem__ = __ior__ = _read_only
    clear = pop = popitem = setdefault = update = _read_only

    def __hash__(self):
        return hash(frozenset(self.items()))

    def __reduce__(self):
        return type(self), (dict(self),)


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _name(value, label):
    _require(isinstance(value, str) and value and value == value.strip(),
             f"{label} must be a non-empty identifier without surrounding whitespace")
    return value


def _ids(values, label):
    """Return a set of identifiers as a sorted tuple without duplicates."""
    _require(isinstance(values, (tuple, list, set, frozenset)),
             f"{label} must be a tuple of identifiers")
    return tuple(sorted({_name(value, label) for value in values}))


def _outputs(grain, label):
    _require(isinstance(grain, Mapping), f"{label} must map each output to its keys")
    return _FrozenMap(sorted(
        ((_name(output, f"{label} output"), _ids(keys, f"{label} keys")) for output, keys in grain.items()),
        key=lambda item: item[0],
    ))


def _freeze(instance, **values):
    for field, value in values.items():
        object.__setattr__(instance, field, value)


@dataclass(frozen=True)
class Contract:
    """Declared meaning of an answer within one release, snapshot and scope."""

    release: str
    snapshot: str
    scope: str
    population: tuple[str, ...]
    grain: Mapping[str, tuple[str, ...]]
    requires_complete: bool = True

    def __post_init__(self):
        for field in ("release", "snapshot", "scope"):
            value = getattr(self, field)
            _require(isinstance(value, str) and value.strip(),
                     f"Contract {field} must be a non-empty string")
        _require(type(self.requires_complete) is bool, "Contract requires_complete must be a boolean")
        _freeze(self, population=_ids(self.population, "Contract population"),
                grain=_outputs(self.grain, "Contract grain"))


@dataclass(frozen=True)
class Witness:
    """Evidence about one candidate, collected by an adapter from ``source``."""

    release: str
    snapshot: str
    scope: str
    source: str
    population: tuple[str, ...] | None = None
    grain: Mapping[str, tuple[str, ...]] | None = None
    complete: bool | None = None

    def __post_init__(self):
        for field in ("release", "snapshot", "scope", "source"):
            _require(isinstance(getattr(self, field), str), f"Witness {field} must be a string")
        _require(self.complete is None or type(self.complete) is bool,
                 "Witness complete must be a boolean or None")
        _freeze(self,
                population=None if self.population is None else _ids(self.population, "Witness population"),
                grain=None if self.grain is None else _outputs(self.grain, "Witness grain"))


@dataclass(frozen=True)
class Assessment:
    """State of each contract dimension for one candidate."""

    population: str
    grain: str
    coverage: str

    def __post_init__(self):
        for field in ("population", "grain", "coverage"):
            value = getattr(self, field)
            _require(isinstance(value, str) and value in STATES, f"Invalid assessment {field}")

    @property
    def verified(self):
        """True when every dimension is verified."""
        return self.population == self.grain == self.coverage == VERIFIED

    @property
    def contradicted(self):
        """True when at least one dimension is contradicted."""
        return CONTRADICTED in (self.population, self.grain, self.coverage)


@dataclass(frozen=True)
class Selection:
    """Candidate kept by the decision, its stable reason and all assessments."""

    selected: str | None
    reason: str
    assessments: Mapping[str, Assessment]

    def __post_init__(self):
        _require(self.selected is None or isinstance(self.selected, str), "Invalid selected candidate")
        _require(isinstance(self.reason, str) and self.reason, "Selection reason is required")
        _require(isinstance(self.assessments, Mapping)
                 and all(isinstance(name, str) and isinstance(value, Assessment)
                         for name, value in self.assessments.items()),
                 "Selection assessments must map candidate names to assessments")
        _freeze(self, assessments=_FrozenMap(sorted(self.assessments.items(), key=lambda item: item[0])))


_UNBOUND = Assessment(UNKNOWN, UNKNOWN, UNKNOWN)


def _bound(contract, witness):
    return bool(witness.source.strip()) and (
        (witness.release, witness.snapshot, witness.scope)
        == (contract.release, contract.snapshot, contract.scope))


def _population(contract, witness):
    if not contract.population:
        return VERIFIED
    if witness.population is None:
        return UNKNOWN
    return VERIFIED if witness.population == contract.population else CONTRADICTED


def _grain(contract, witness):
    if not contract.grain:
        return VERIFIED
    if witness.grain is None:
        return UNKNOWN
    state = VERIFIED
    for output, keys in contract.grain.items():
        if output not in witness.grain:
            state = UNKNOWN
        elif witness.grain[output] != keys:
            return CONTRADICTED
    return state


def _coverage(contract, witness):
    if not contract.requires_complete:
        return VERIFIED
    if witness.complete is None:
        return UNKNOWN
    return VERIFIED if witness.complete else CONTRADICTED


def evaluate_contract(contract: Contract, witness: Witness | None) -> Assessment:
    """Assess one witness against the contract, dimension by dimension."""
    _require(isinstance(contract, Contract), "A semantic contract is required")
    _require(witness is None or isinstance(witness, Witness), "Evidence must be a witness or None")
    if witness is None or not _bound(contract, witness):
        return _UNBOUND
    return Assessment(_population(contract, witness), _grain(contract, witness),
                      _coverage(contract, witness))


def choose_candidate(primary: str, candidates: Mapping[str, Witness | None],
                     contract: Contract) -> Selection:
    """Keep the primary unless it is contradicted and one alternative is fully verified.

    A verified or merely unverified primary is kept. A contradicted primary is
    replaced only by the single alternative verified in every dimension. With
    no such alternative, or with several that this evidence cannot rank, no
    candidate is selected. Mapping order never breaks a tie. The primary must
    be a key of ``candidates``; its witness may be ``None``.
    """
    _name(primary, "Primary candidate")
    _require(isinstance(contract, Contract), "A semantic contract is required")
    _require(isinstance(candidates, Mapping), "Candidates must map each name to its witness")
    assessments = {_name(name, "Candidate name"): evaluate_contract(contract, witness)
                   for name, witness in candidates.items()}
    _require(primary in assessments, "Primary candidate must be one of the candidates")
    own = assessments[primary]
    if own.verified:
        return Selection(primary, PRIMARY_VERIFIED, assessments)
    if not own.contradicted:
        return Selection(primary, PRIMARY_UNVERIFIED, assessments)
    verified = [name for name, assessment in assessments.items() if name != primary and assessment.verified]
    if len(verified) == 1:
        return Selection(verified[0], ALTERNATIVE_VERIFIED, assessments)
    reason = AMBIGUOUS_ALTERNATIVES if verified else NO_VERIFIED_ALTERNATIVE
    return Selection(None, reason, assessments)
