# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Local evidence for SQL semantic candidate ranking and explicit approvals."""

import hashlib
import json
import re
import sqlite3
from collections.abc import Iterable, Mapping
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from os import PathLike, fspath
from pathlib import Path
from types import MappingProxyType


RESOLVER_SCHEMA_VERSION = "sql-prediction-resolver-v1"
EVIDENCE_SOURCES = frozenset({"authorized_clarification", "independent_semantic_check", "approved_definition"})
_SYMBOL = re.compile(r"[a-z][a-z0-9]*(?:[_.:-][a-z0-9]+)*")
_SHA256 = re.compile(r"[0-9a-fA-F]{64}")
_SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS prediction_evidence (
    scope TEXT NOT NULL,
    evidence_id TEXT NOT NULL,
    slot TEXT NOT NULL,
    signature TEXT NOT NULL,
    candidate TEXT NOT NULL,
    source TEXT NOT NULL,
    accepted INTEGER NOT NULL CHECK (accepted IN (0, 1)),
    approval TEXT NOT NULL DEFAULT 'unapproved'
        CHECK (approval IN ('unapproved', 'active', 'revoked')),
    PRIMARY KEY (scope, evidence_id)
) WITHOUT ROWID;
CREATE UNIQUE INDEX IF NOT EXISTS prediction_active_approval
    ON prediction_evidence (scope, slot, signature) WHERE approval = 'active';
COMMIT;
"""

_Key = tuple[str, str]
_CandidateKey = tuple[str, str, str]
_Approval = tuple[str, str]
_Counts = tuple[int, int]


def _symbol(value: str, label: str) -> str:
    if not isinstance(value, str) or len(value) > 128 or not _SYMBOL.fullmatch(value):
        raise ValueError(f"{label} must be a canonical symbolic ID of at most 128 characters")
    return value


def _sha256(value: str, label: str) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise ValueError(f"{label} must be a SHA-256 hexadecimal digest")
    return value.lower()


def _key(slot: str, signature: str) -> _Key:
    return _symbol(slot, "slot"), _sha256(signature, "signature")


def _digest(parts) -> str:
    encoded = json.dumps(parts, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class PredictionScope:
    namespace: str
    release_sha256: str
    metadata_sha256: str
    authority_sha256: str
    digest: str = field(init=False)

    def __post_init__(self):
        _symbol(self.namespace, "namespace")
        for label in ("release_sha256", "metadata_sha256", "authority_sha256"):
            object.__setattr__(self, label, _sha256(getattr(self, label), label))
        parts = (RESOLVER_SCHEMA_VERSION, self.namespace, self.release_sha256, self.metadata_sha256,
                 self.authority_sha256)
        object.__setattr__(self, "digest", _digest(parts))


@dataclass(frozen=True)
class PredictionView:
    """A detached request snapshot. Writes affect only subsequently opened views."""

    scope_digest: str
    _counts: Mapping[_CandidateKey, _Counts]
    _approvals: Mapping[_Key, _Approval]
    digest: str = field(init=False)

    def __post_init__(self):
        object.__setattr__(self, "_counts", MappingProxyType(dict(self._counts)))
        object.__setattr__(self, "_approvals", MappingProxyType(dict(self._approvals)))
        content = (self.scope_digest, sorted(self._counts.items()), sorted(self._approvals.items()))
        object.__setattr__(self, "digest", _digest(content))

    def rank(self, slot: str, signature: str, candidates: Iterable[str]) -> tuple[str, ...]:
        """Order allowed candidates by net evidence, preserving input order on ties."""
        key = _key(slot, signature)
        if isinstance(candidates, (str, bytes)):
            raise ValueError("candidates must be an iterable of symbolic IDs")
        values = tuple(_symbol(candidate, "candidate") for candidate in candidates)

        def net(candidate: str) -> int:
            accepted, rejected = self._counts.get((*key, candidate), (0, 0))
            return accepted - rejected

        return tuple(sorted(values, key=net, reverse=True))

    def approved(self, slot: str, signature: str) -> _Approval | None:
        """Return the active rule and its evidence ID, if explicitly approved."""
        return self._approvals.get(_key(slot, signature))


class PredictionStore:
    """SQLite persistence on a caller-owned path.

    Callers verify evidence provenance and authorize writes before calling this
    store. A source label alone cannot verify the evidence or confer authority.
    """

    def __init__(self, path: str | PathLike[str]):
        raw_path = fspath(path)
        if not raw_path or raw_path == ":memory:":
            raise ValueError("A local persistence file path is required")
        self.path = Path(raw_path).absolute()
        with closing(self._connect()) as db:
            db.executescript(_SCHEMA)

    def _connect(self):
        return sqlite3.connect(self.path, timeout=10)

    @contextmanager
    def _write(self):
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def view(self, scope: PredictionScope) -> PredictionView:
        uri = f"{self.path.as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=0.1)) as db:
            rows = db.execute(
                """SELECT slot, signature, candidate, SUM(accepted), COUNT(*) - SUM(accepted),
                          MAX(CASE WHEN approval = 'active' THEN evidence_id END)
                   FROM prediction_evidence
                   WHERE scope = ? AND approval != 'revoked'
                   GROUP BY slot, signature, candidate""",
                (scope.digest,),
            ).fetchall()
        return PredictionView(
            scope.digest,
            {(slot, signature, candidate): (accepted, rejected)
             for slot, signature, candidate, accepted, rejected, _ in rows},
            {(slot, signature): (candidate, evidence) for slot, signature, candidate, _, _, evidence in rows
             if evidence is not None},
        )

    def observe(self, scope: PredictionScope, *, slot: str, signature: str, candidate: str,
                evidence_id: str, source: str, accepted: bool) -> bool:
        """Insert one observation, returning False for exact replay."""
        key = (scope.digest, _sha256(evidence_id, "evidence_id"))
        if not isinstance(source, str) or source not in EVIDENCE_SOURCES or type(accepted) is not bool:
            raise ValueError("An allowed evidence source and boolean acceptance are required")
        observation = (*_key(slot, signature), _symbol(candidate, "candidate"), source, int(accepted))
        with self._write() as db:
            old = db.execute(
                """SELECT slot, signature, candidate, source, accepted FROM prediction_evidence
                   WHERE scope = ? AND evidence_id = ?""",
                key,
            ).fetchone()
            if old is not None:
                if old != observation:
                    raise ValueError("Conflicting reuse of prediction evidence ID")
                return False
            db.execute(
                """INSERT INTO prediction_evidence (scope, evidence_id, slot, signature, candidate, source, accepted)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (*key, *observation),
            )
        return True

    def approve(self, scope: PredictionScope, *, slot: str, signature: str, candidate: str,
                evidence_id: str) -> bool:
        """Authorize an accepted definition or clarification for a slot with no active rule."""
        key = (scope.digest, *_key(slot, signature))
        evidence = _sha256(evidence_id, "evidence_id")
        candidate = _symbol(candidate, "candidate")
        with self._write() as db:
            updated = db.execute(
                """UPDATE prediction_evidence SET approval = 'active'
                   WHERE scope = ? AND slot = ? AND signature = ? AND candidate = ? AND evidence_id = ?
                     AND accepted = 1 AND approval = 'unapproved'
                     AND source IN ('approved_definition', 'authorized_clarification')
                     AND NOT EXISTS (
                         SELECT 1 FROM prediction_evidence
                         WHERE scope = ? AND slot = ? AND signature = ? AND approval = 'active'
                     )""",
                (*key, candidate, evidence, *key),
            )
            return updated.rowcount == 1

    def revoke(self, scope: PredictionScope, *, slot: str, signature: str, evidence_id: str) -> bool:
        """Retract this active approval and its evidence from future views."""
        key = (scope.digest, *_key(slot, signature), _sha256(evidence_id, "evidence_id"))
        with self._write() as db:
            updated = db.execute(
                """UPDATE prediction_evidence SET approval = 'revoked'
                   WHERE scope = ? AND slot = ? AND signature = ? AND evidence_id = ? AND approval = 'active'""",
                key,
            )
            return updated.rowcount == 1
