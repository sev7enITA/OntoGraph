# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Local registry for immutable releases and independent effect observations."""

import hmac
import json
import secrets
import sqlite3
from contextlib import closing, contextmanager

from .model import (
    DECISIONS, assertion_basis, canonical, check_required_assessments, consumer_bundle, digest, equal, identifier, impact, indexed, jsonld,
    nonempty, record, require, text_digest, timestamp, utcnow, validate, verify_discrimination,
)

ROLES = {"admin", "author", "reviewer", "publisher", "consumer", "observer", "supervisor", "auditor"}
SOURCE_REVIEW_ROLES = {"admin", "author", "reviewer", "publisher", "auditor"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS principals (
  id TEXT PRIMARY KEY, token_hash TEXT NOT NULL UNIQUE, role TEXT NOT NULL, application TEXT,
  active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS candidates (
  id TEXT PRIMARY KEY, base INTEGER NOT NULL, author TEXT NOT NULL REFERENCES principals(id),
  manifest TEXT NOT NULL, payload TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reviews (
  seq INTEGER PRIMARY KEY, candidate TEXT NOT NULL REFERENCES candidates(id),
  reviewer TEXT NOT NULL REFERENCES principals(id), choice TEXT NOT NULL, rationale TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS activations (
  seq INTEGER PRIMARY KEY, candidate TEXT NOT NULL UNIQUE REFERENCES candidates(id),
  activated_at TEXT NOT NULL, withdrawn_at TEXT
);
CREATE TABLE IF NOT EXISTS receipts (
  seq INTEGER PRIMARY KEY, activation INTEGER NOT NULL REFERENCES activations(seq),
  application TEXT NOT NULL, consumer TEXT NOT NULL REFERENCES principals(id),
  phase TEXT NOT NULL, actual_digest TEXT, observed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS observations (
  seq INTEGER PRIMARY KEY, activation INTEGER NOT NULL REFERENCES activations(seq),
  application TEXT NOT NULL, observer TEXT NOT NULL REFERENCES principals(id),
  phase TEXT NOT NULL, probe TEXT NOT NULL, actual_digest TEXT, actual_outcome TEXT NOT NULL,
  captured_at TEXT NOT NULL, artifact_ref TEXT NOT NULL, artifact_sha256 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  seq INTEGER PRIMARY KEY, actor TEXT NOT NULL, at TEXT NOT NULL, kind TEXT NOT NULL,
  payload TEXT NOT NULL, previous TEXT, hash TEXT NOT NULL UNIQUE
);
CREATE TRIGGER IF NOT EXISTS candidates_no_update BEFORE UPDATE ON candidates
BEGIN SELECT RAISE(ABORT, 'candidates are immutable'); END;
CREATE TRIGGER IF NOT EXISTS candidates_no_delete BEFORE DELETE ON candidates
BEGIN SELECT RAISE(ABORT, 'candidates are immutable'); END;
CREATE TRIGGER IF NOT EXISTS reviews_no_update BEFORE UPDATE ON reviews
BEGIN SELECT RAISE(ABORT, 'reviews are append-only'); END;
CREATE TRIGGER IF NOT EXISTS reviews_no_delete BEFORE DELETE ON reviews
BEGIN SELECT RAISE(ABORT, 'reviews are append-only'); END;
CREATE TRIGGER IF NOT EXISTS observations_no_update BEFORE UPDATE ON observations
BEGIN SELECT RAISE(ABORT, 'observations are append-only'); END;
CREATE TRIGGER IF NOT EXISTS observations_no_delete BEFORE DELETE ON observations
BEGIN SELECT RAISE(ABORT, 'observations are append-only'); END;
CREATE TRIGGER IF NOT EXISTS receipts_no_update BEFORE UPDATE ON receipts
BEGIN SELECT RAISE(ABORT, 'receipts are append-only'); END;
CREATE TRIGGER IF NOT EXISTS receipts_no_delete BEFORE DELETE ON receipts
BEGIN SELECT RAISE(ABORT, 'receipts are append-only'); END;
CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events
BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events
BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
"""


class Registry:
    def __init__(self, path, clock=utcnow):
        self.path = path
        self.clock = clock

    @contextmanager
    def transaction(self, write=False):
        connection = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self, workspace, admin):
        identifier(workspace)
        identifier(admin)
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(SCHEMA)
        with self.transaction(write=True) as db:
            require(self._one(db, "SELECT value FROM metadata WHERE key='workspace'") is None,
                    "Registry is already initialized")
            db.execute("INSERT INTO metadata VALUES ('workspace', ?)", (workspace,))
            token = self._insert_principal(db, admin, "admin", None)
            self._event(db, admin, "registry.initialized", {"workspace": workspace})
            return token

    @staticmethod
    def _one(db, query, *params):
        return db.execute(query, params).fetchone()

    def _authenticate(self, db, token, allowed=None):
        require(isinstance(token, str) and len(token) <= 128, "Invalid credential")
        actor = self._one(db, "SELECT * FROM principals WHERE token_hash=? AND active=1", text_digest(token))
        require(actor is not None, "Invalid credential")
        require(allowed is None or actor["role"] in allowed, "Role not authorized")
        return actor

    def _insert_principal(self, db, principal, role, application):
        require(self._one(db, "SELECT id FROM principals WHERE id=?", principal) is None,
                "Principal already exists")
        token = secrets.token_urlsafe(32)
        db.execute("INSERT INTO principals(id,token_hash,role,application) VALUES (?,?,?,?)",
                   (principal, text_digest(token), role, application))
        return token

    def add_principal(self, token, principal, role, application=None):
        identifier(principal)
        require(role in ROLES, "Unknown principal role")
        require((role == "consumer") == (application is not None), "Consumers require one application binding")
        if application is not None:
            identifier(application)
        with self.transaction(write=True) as db:
            admin = self._authenticate(db, token, {"admin"})
            secret = self._insert_principal(db, principal, role, application)
            self._event(db, admin["id"], "principal.added",
                        {"id": principal, "role": role, "application": application})
            return secret

    def disable_principal(self, token, principal):
        with self.transaction(write=True) as db:
            actor = self._authenticate(db, token, {"admin"})
            require(actor["id"] != principal, "Administrator cannot disable own credential")
            changed = db.execute("UPDATE principals SET active=0 WHERE id=? AND active=1", (principal,))
            require(changed.rowcount == 1, "Active principal not found")
            self._event(db, actor["id"], "principal.disabled", {"id": principal})

    def _event(self, db, actor, kind, payload):
        prior = self._one(db, "SELECT seq,hash FROM events ORDER BY seq DESC LIMIT 1")
        seq = 1 if prior is None else prior["seq"] + 1
        prev = prior["hash"] if prior else None
        now = self.clock()
        entry = {"seq": seq, "actor": actor, "at": now, "kind": kind, "payload": payload, "previous": prev}
        db.execute("INSERT INTO events VALUES (?,?,?,?,?,?,?)",
                   (seq, actor, now, kind, canonical(payload), prev, digest(entry)))
        return seq

    def _workspace(self, db):
        return self._one(db, "SELECT value FROM metadata WHERE key='workspace'")["value"]

    @staticmethod
    def _head(db):
        return db.execute("SELECT * FROM activations ORDER BY seq DESC LIMIT 1").fetchone()

    def _candidate(self, db, release_id):
        row = self._one(db, "SELECT * FROM candidates WHERE id=?", release_id)
        require(row is not None, "Candidate not found")
        manifest, payload = json.loads(row["manifest"]), json.loads(row["payload"])
        require(hmac.compare_digest(digest(manifest), row["id"])
                and hmac.compare_digest(digest(payload), manifest["payload_sha256"]),
                "Candidate integrity mismatch")
        require(manifest["workspace"] == self._workspace(db) and manifest["base"] == row["base"]
                and manifest["author"] == row["author"] and manifest["created_at"] == row["created_at"],
                "Candidate record does not match manifest")
        return row, manifest, payload

    def propose(self, token, payload, base, reviewers, quorum, reason, observation_max_age_seconds=3600,
                ci_required=False, semantic_shapes=None, semantic_profile="asserted", semantic_axioms=None,
                semantic_migration=None, restores_release=None, source_proposal=None):
        validate(payload)
        require(semantic_shapes is not None or (semantic_profile == "asserted" and semantic_axioms is None
                                               and semantic_migration is None),
                "A SHACL profile, auxiliary axioms or a semantic migration require shapes")
        if semantic_migration is not None:
            record(semantic_migration, ("version", "strategy", "notes"), "semantic migration")
            identifier(semantic_migration["version"])
            require(semantic_migration["strategy"] in ("reversible", "versioned"),
                    "Choose a reversible or versioned migration")
            nonempty(semantic_migration["notes"], "migration notes")
        nonempty(reason, "change rationale")
        require(type(ci_required) is bool, "CI requirement must be a boolean")
        require(type(base) is int and base >= 0, "Invalid base activation")
        require(type(reviewers) is list and 1 <= len(reviewers) <= 20, "Invalid reviewer list")
        require(len({identifier(item) for item in reviewers}) == len(reviewers), "Duplicate reviewer")
        require(type(quorum) is int and 1 <= quorum <= len(reviewers), "Invalid quorum")
        require(type(observation_max_age_seconds) is int and 1 <= observation_max_age_seconds <= 604800,
                "Invalid observation freshness window")
        with self.transaction(write=True) as db:
            actor = self._authenticate(db, token, {"author"})
            head = self._head(db)
            if source_proposal is not None:
                staged = self._source_event(db, "source.staged", source_proposal)
                require(restores_release is None and equal(staged["draft"], payload), "Source proposal payload changed")
                decision = self._source_decision(db, source_proposal)
                if decision is not None:
                    require(decision["status"] == "promoted", "Source proposal has been rejected")
                    return decision["candidate"]
                require(head is not None and head["withdrawn_at"] is None
                        and staged["activation"] == head["seq"] and staged["release"] == head["candidate"],
                        "Source proposal baseline changed")
                _, active_manifest, _ = self._candidate(db, head["candidate"])
                gate = active_manifest.get("shacl")
                require(not active_manifest.get("ci_required") or ci_required, "Source review requires fresh CI evidence")
                require(gate is None or (semantic_shapes, semantic_profile, semantic_axioms) ==
                        (gate["source"], gate["profile"], gate["axioms"]), "Source review must repeat the active SHACL gate")
            require(base == (head["seq"] if head else 0), "Base activation changed")
            require(payload["domain"] == self._workspace(db), "Release domain does not match registry")
            prior = self._candidate(db, head["candidate"])[2] if head else None
            verify_discrimination(prior, payload)
            if restores_release is not None:
                self._reported_digest(restores_release)
                restored = self._one(db, "SELECT seq FROM activations WHERE candidate=?", restores_release)
                require(restored is not None and type(base) is int and restored["seq"] <= base,
                        "Restore target must have been activated")
                _, restored_manifest, _ = self._candidate(db, restores_release)
                require(restored_manifest["payload_sha256"] == digest(payload),
                        "Restore payload must match the historical release")
                original_gate = restored_manifest.get("shacl")
                if original_gate:
                    require((semantic_shapes, semantic_profile, semantic_axioms) ==
                            (original_gate["source"], original_gate["profile"], original_gate["axioms"]),
                            "Restore must repeat the historical SHACL check")
                require(not restored_manifest.get("ci_required") or ci_required,
                        "Restore requires fresh CI evidence")
            for reviewer in reviewers:
                person = self._one(db, "SELECT role,active FROM principals WHERE id=?", reviewer)
                require(person and person["role"] == "reviewer" and person["active"] and reviewer != actor["id"],
                        "Reviewer must be independent and active")
            now = self.clock()
            require(all(timestamp(item["observed_at"]) <= timestamp(now) for item in payload["evidence"]),
                    "Evidence timestamp is in the future")
            for edge in payload["edges"]:
                for assertion in edge.get("assertions", []):
                    require(timestamp(assertion["asserted_at"]) <= timestamp(now), "Assertion timestamp is in the future")
                if "resolution" in edge:
                    require(timestamp(edge["resolution"]["resolved_at"]) <= timestamp(now),
                            "Resolution timestamp is in the future")
            manifest = {"format": "ontograph.manifest/1", "workspace": self._workspace(db),
                        "base": base, "author": actor["id"], "created_at": now, "reason": reason,
                        "reviewers": sorted(reviewers), "quorum": quorum,
                        "observation_max_age_seconds": observation_max_age_seconds,
                        "payload_sha256": digest(payload), "impact": impact(prior, payload),
                        "deliveries": {node["id"]: digest(consumer_bundle(payload, node["id"]))
                                       for node in payload["nodes"] if node["kind"] == "application"}}
            if source_proposal is not None:
                manifest["source_proposal"] = source_proposal
            if ci_required:
                manifest["ci_required"] = True
            if restores_release is not None:
                manifest["restores_release"] = restores_release
            if semantic_shapes is not None:
                from .semantic import typed_field_changes, validate_release_shapes

                typed = typed_field_changes(prior, payload) if prior is not None else None
                if typed is not None and typed["migration_required"]:
                    require(semantic_migration is not None, "A versioned migration note is required for these field changes")
                if semantic_migration is not None:
                    manifest["semantic_migration"] = {"plan": semantic_migration, "typed_changes_sha256": digest(typed)}

                semantic = validate_release_shapes(payload, semantic_shapes, semantic_profile, semantic_axioms)
                require(semantic["evaluated_targets"] > 0, "Required SHACL shapes selected no focus nodes")
                manifest["shacl"] = {
                    "source": semantic_shapes, "shapes_sha256": semantic["shapes_sha256"], "report_contract": 2,
                    "engine": semantic["engine"], "report_sha256": digest(semantic),
                    "conforms": semantic["conforms"], "profile": semantic_profile,
                    "axioms": semantic_axioms, "axioms_sha256": semantic["axioms_sha256"],
                }
            release_id = digest(manifest)
            if self._one(db, "SELECT id FROM candidates WHERE id=?", release_id):
                return release_id
            db.execute("INSERT INTO candidates VALUES (?,?,?,?,?,?)",
                       (release_id, base, actor["id"], canonical(manifest), canonical(payload), now))
            self._event(db, actor["id"], "release.proposed",
                        {"release": release_id, "base": base, "impact": manifest["impact"]})
            if source_proposal is not None:
                self._event(db, actor["id"], "source.decided",
                            {"proposal": source_proposal, "status": "promoted", "candidate": release_id, "reason": reason})
            return release_id

    def review(self, token, release_id, choice, rationale):
        require(choice in {"approve", "object"}, "Unknown review choice")
        nonempty(rationale, "review rationale")
        with self.transaction(write=True) as db:
            actor = self._authenticate(db, token, {"reviewer"})
            _, manifest, payload = self._candidate(db, release_id)
            require(actor["id"] in manifest["reviewers"], "Reviewer is not assigned")
            require(self._one(db, "SELECT seq FROM activations WHERE candidate=?", release_id) is None,
                    "Activated candidates are closed to review")
            if choice == "approve" and "shacl" in manifest:
                require(self._check_shacl(manifest, payload)["conforms"],
                        "Candidate does not conform to its required SHACL shapes")
            seq = self._event(db, actor["id"], "release.reviewed",
                              {"release": release_id, "choice": choice, "rationale": rationale})
            db.execute("INSERT INTO reviews VALUES (?,?,?,?,?)", (seq, release_id, actor["id"], choice, rationale))

    @staticmethod
    def _require_approval(db, release_id, manifest, payload):
        check_required_assessments(payload)
        require(all(item["status"] == "confirmed" for item in payload["evidence"]),
                "Disputed or insufficient evidence blocks publication")
        votes = db.execute("""SELECT r.reviewer,r.choice,p.active FROM reviews r
            JOIN principals p ON p.id=r.reviewer WHERE r.candidate=? AND r.seq IN (
              SELECT MAX(seq) FROM reviews WHERE candidate=? GROUP BY reviewer
            )""", (release_id, release_id)).fetchall()
        assigned = [vote for vote in votes if vote["reviewer"] in manifest["reviewers"]]
        require(not any(vote["choice"] == "object" for vote in assigned), "Unresolved reviewer objection")
        approvals = {vote["reviewer"] for vote in assigned if vote["choice"] == "approve" and vote["active"]}
        require(len(approvals) >= manifest["quorum"], "Approval quorum not met")
        evidence = indexed(payload["evidence"], "evidence")
        for edge in payload["edges"]:
            choice = edge.get("resolution")
            if choice:
                require(choice["basis"] == assertion_basis(edge, evidence), "Stale assertion resolution")
                require(choice["reviewer"] in approvals,
                        f"Resolution requires authenticated approval by its assigned reviewer: {choice['reviewer']}")

    @staticmethod
    def _release_export(release_id, manifest, payload):
        return {"release": release_id, "manifest": manifest, "payload": payload,
                "graph": jsonld(payload, manifest["workspace"], release_id)}

    def export_policy(self, token, release_id):
        """Build a deterministic, scoped OPA package after governance review."""
        from .policy import build_bundle

        with self.transaction() as db:
            self._authenticate(db, token, ROLES - {"consumer"})
            _, manifest, payload = self._candidate(db, release_id)
            if self._one(db, "SELECT seq FROM activations WHERE candidate=?", release_id) is None:
                self._require_approval(db, release_id, manifest, payload)
            return build_bundle(self._release_export(release_id, manifest, payload))

    @staticmethod
    def _ci_evidence(db, release_id):
        events = db.execute("""SELECT seq,actor,payload FROM events
                               WHERE kind='release.ci_recorded' ORDER BY seq DESC""")
        for row in events:
            data = json.loads(row["payload"])
            if data["release"] == release_id:
                yield {"event": row["seq"], "recorded_by": row["actor"], "receipt": data["receipt"]}

    @staticmethod
    def _activated_ci(db, activation):
        event = db.execute("SELECT payload FROM events WHERE seq=? AND kind='release.published'",
                           (activation,)).fetchone()
        return json.loads(event["payload"]).get("ci") if event else None

    def ci_status(self, token, release_id):
        with self.transaction() as db:
            self._authenticate(db, token, ROLES - {"consumer"})
            _, manifest, _ = self._candidate(db, release_id)
            activation = self._one(db, "SELECT seq FROM activations WHERE candidate=?", release_id)
            evidence = (self._activated_ci(db, activation["seq"]) if activation else
                        next(self._ci_evidence(db, release_id), None))
            return {"release": release_id, "required": manifest.get("ci_required", False),
                    "evidence": evidence}

    def record_ci(self, token, release_id, receipt):
        """An auditor records evidence checked against the actual provider run."""
        from .policy import build_bundle, generated_test_names
        from .policy_ci import validate_receipt

        with self.transaction(write=True) as db:
            actor = self._authenticate(db, token, {"auditor"})
            _, manifest, payload = self._candidate(db, release_id)
            bundle = build_bundle(self._release_export(release_id, manifest, payload))
            validate_receipt(receipt, release_id, bundle["bundle_sha256"],
                             expected_test_count=len(generated_test_names(bundle)))
            for evidence in self._ci_evidence(db, release_id):
                prior = evidence["receipt"]
                if prior == receipt:
                    return evidence
                identity = ("provider", "repository", "run_url", "run_attempt")
                require(any(prior[key] != receipt[key] for key in identity),
                        "This run attempt already has different recorded evidence")
            require(self._one(db, "SELECT seq FROM activations WHERE candidate=?", release_id) is None,
                    "CI evidence must be recorded before activation")
            self._require_approval(db, release_id, manifest, payload)
            seq = self._event(db, actor["id"], "release.ci_recorded",
                              {"release": release_id, "receipt": receipt})
            return {"event": seq, "recorded_by": actor["id"], "receipt": receipt}

    def publish(self, token, release_id, expected_head):
        with self.transaction(write=True) as db:
            actor = self._authenticate(db, token, {"publisher"})
            _, manifest, payload = self._candidate(db, release_id)
            head = self._head(db)
            require(type(expected_head) is int and expected_head == manifest["base"]
                    and expected_head == (head["seq"] if head else 0), "Base activation changed")
            if head:
                require(head["withdrawn_at"] is not None, "Withdraw and reconcile the current activation first")
                previous = self._summary(db, head)
                require(all(app["state"] == "withdrawal_verified" for app in previous["applications"]),
                        "Current withdrawal requires independent verification for every application")
            require(timestamp(payload["effective_at"]) <= timestamp(self.clock()), "Release is not yet effective")
            self._require_approval(db, release_id, manifest, payload)
            ci = next(self._ci_evidence(db, release_id), None)
            require(not manifest.get("ci_required") or ci is not None,
                    "Approved CI evidence required before activation")
            publication = {"release": release_id, "base": expected_head}
            if "restores_release" in manifest:
                publication["restores_release"] = manifest["restores_release"]
            if "shacl" in manifest:
                report = self._check_shacl(manifest, payload)
                require(report["conforms"], "Candidate does not conform to its required SHACL shapes")
                publication["shacl_report_sha256"] = digest(report)
            if ci:
                publication["ci"] = ci
            seq = self._event(db, actor["id"], "release.published", publication)
            db.execute("INSERT INTO activations VALUES (?,?,?,NULL)", (seq, release_id, self.clock()))
            return seq

    @staticmethod
    def _check_shacl(manifest, payload):
        from .semantic import validate_release_shapes

        binding = manifest["shacl"]
        report = validate_release_shapes(payload, binding["source"], binding["profile"], binding["axioms"],
                                         report_contract=binding.get("report_contract", 1))
        require(digest(report) == binding["report_sha256"]
                and report["shapes_sha256"] == binding["shapes_sha256"]
                and report["engine"] == binding["engine"] and report["conforms"] == binding["conforms"]
                and report["axioms_sha256"] == binding["axioms_sha256"],
                "SHACL report differs from the frozen review; prepare a new candidate")
        return report

    def set_consumer_columns(self, token, principal, columns):
        """Set the registry-authorized glossary fields for an existing consumer credential."""
        identifier(principal)
        require(type(columns) is list and len(columns) <= 200
                and all(isinstance(item, str) and 0 < len(item) <= 160 for item in columns),
                "Expected a list of up to 200 scoped column labels")
        columns = sorted(set(columns))
        with self.transaction(write=True) as db:
            actor = self._authenticate(db, token, {"admin"})
            consumer = self._one(db, "SELECT role,active,application FROM principals WHERE id=?", principal)
            require(consumer is not None and consumer["role"] == "consumer" and consumer["active"],
                    "Active consumer principal not found")
            db.execute("INSERT OR REPLACE INTO metadata VALUES (?, ?)",
                       ("mcp-columns:" + principal, canonical(columns)))
            self._event(db, actor["id"], "consumer.columns.set",
                        {"principal": principal, "application": consumer["application"], "columns": columns})
            return {"principal": principal, "application": consumer["application"], "columns": columns}

    def semantic_status(self, token, release_id):
        with self.transaction() as db:
            self._authenticate(db, token, ROLES - {"consumer"})
            _, manifest, payload = self._candidate(db, release_id)
            report = self._check_shacl(manifest, payload) if "shacl" in manifest else None
            result = {"release": release_id, "required": report is not None, "shacl": report}
            if "semantic_migration" in manifest:
                result["migration"] = manifest["semantic_migration"]
            return result

    def semantic_review(self, token, draft, profile="rdfs", shapes=None, base_axioms=None, draft_axioms=None):
        from .semantic import semantic_review

        with self.transaction() as db:
            self._authenticate(db, token, ROLES - {"consumer"})
            head = self._head(db)
            require(head is not None and head["withdrawn_at"] is None, "There is no active baseline release")
            release = head["candidate"]
            _, manifest, base = self._candidate(db, release)
            activation = head["seq"]
        require(base_axioms is None, "An active baseline uses only its recorded axioms")
        report = semantic_review(base, draft, profile, shapes, manifest.get("shacl", {}).get("axioms"), draft_axioms)
        return {"baseline_release": release, "baseline_activation": activation, "review": report}

    def _active_source_baseline(self, db):
        head = self._head(db)
        require(head is not None and head["withdrawn_at"] is None, "There is no active baseline release")
        _, manifest, payload = self._candidate(db, head["candidate"])
        return head, manifest, payload

    def _source_event(self, db, kind, proposal, required=True):
        self._reported_digest(proposal)
        row = self._one(db, """SELECT payload FROM events WHERE kind=?
            AND json_extract(payload,'$.proposal')=? ORDER BY seq DESC LIMIT 1""", kind, proposal)
        require(row is not None or not required, "Source proposal not found")
        if row is None:
            return None
        entry = json.loads(row["payload"])
        if kind == "source.staged":
            identity = {key: entry[key] for key in ("activation", "release", "source", "draft_sha256", "amends")}
            require(digest(identity) == proposal and digest(entry["draft"]) == entry["draft_sha256"],
                    "Source proposal integrity mismatch")
        return entry

    def _source_decision(self, db, proposal):
        return self._source_event(db, "source.decided", proposal, required=False)

    def source_compare(self, token, observed):
        from .source_review import source_report

        with self.transaction() as db:
            self._authenticate(db, token, SOURCE_REVIEW_ROLES)
            head, _, base = self._active_source_baseline(db)
            return {"release": head["candidate"], "activation": head["seq"], "review": source_report(base, observed)}

    def source_baseline(self, token):
        with self.transaction() as db:
            self._authenticate(db, token, SOURCE_REVIEW_ROLES)
            _, _, payload = self._active_source_baseline(db)
            return payload

    def source_stage(self, token, observed, source, expected_activation, amends=None):
        from .source_review import source_report

        nonempty(source, "source reference")
        require(len(source) <= 500, "Source reference is too long")
        require(type(expected_activation) is int, "Expected activation is required")
        with self.transaction(write=True) as db:
            actor = self._authenticate(db, token, {"author"})
            head, _, base = self._active_source_baseline(db)
            require(expected_activation == head["seq"], "Source proposal baseline changed")
            report = source_report(base, observed)
            require(report["diff"]["total"], "No source changes to stage")
            if amends is not None:
                original = self._source_event(db, "source.staged", amends)
                require(original["activation"] == expected_activation
                        and original["draft_sha256"] != report["draft_sha256"],
                        "Amendment requires changed content on the same baseline")
            identity = {"activation": head["seq"], "release": head["candidate"], "source": source,
                        "draft_sha256": report["draft_sha256"], "amends": amends}
            proposal = digest(identity)
            if not self._source_event(db, "source.staged", proposal, required=False):
                self._event(db, actor["id"], "source.staged", {**identity, "proposal": proposal, "draft": observed})
            return proposal

    def source_list(self, token, include_candidate_reviews=False):
        with self.transaction() as db:
            actor = self._authenticate(db, token, SOURCE_REVIEW_ROLES)
            head = self._head(db)
            rows = db.execute("""SELECT actor,at,json_remove(payload,'$.draft') AS summary
                FROM events WHERE kind='source.staged' ORDER BY seq DESC LIMIT 50""").fetchall()
            items = []
            for row in rows:
                entry = json.loads(row["summary"])
                decision = self._source_decision(db, entry["proposal"])
                active = head is not None and head["withdrawn_at"] is None and head["seq"] == entry["activation"]
                item = {**entry, "author": row["actor"], "created_at": row["at"],
                        "decision": decision, "current": active}
                if include_candidate_reviews and decision and decision["status"] == "promoted":
                    candidate = decision["candidate"]
                    _, manifest, _ = self._candidate(db, candidate)
                    votes = db.execute("""SELECT reviewer,choice FROM reviews WHERE candidate=? AND seq IN
                        (SELECT MAX(seq) FROM reviews WHERE candidate=? GROUP BY reviewer)""",
                                       (candidate, candidate)).fetchall()
                    item["candidate_review"] = {"reviewers": manifest["reviewers"], "quorum": manifest["quorum"],
                                                "votes": {vote["reviewer"]: vote["choice"] for vote in votes}}
                items.append(item)
            return {"role": actor["role"], "items": items}

    def source_draft(self, token, proposal):
        with self.transaction() as db:
            self._authenticate(db, token, SOURCE_REVIEW_ROLES)
            return self._source_event(db, "source.staged", proposal)["draft"]

    def source_reject(self, token, proposal, reason):
        nonempty(reason, "review rationale")
        require(len(reason) <= 2000, "Review rationale is too long")
        with self.transaction(write=True) as db:
            actor = self._authenticate(db, token, {"reviewer"})
            self._source_event(db, "source.staged", proposal)
            prior = self._source_decision(db, proposal)
            require(prior is None or prior["status"] == "rejected", "Source proposal has already been promoted")
            if prior is None:
                self._event(db, actor["id"], "source.decided", {"proposal": proposal, "status": "rejected", "reason": reason})

    def source_promote(self, token, proposal, reviewers, quorum, reason, migration=None):
        with self.transaction() as db:
            self._authenticate(db, token, {"author"})
            draft = self._source_event(db, "source.staged", proposal)
            decision = self._source_decision(db, proposal)
            if decision is not None:
                require(decision["status"] == "promoted", "Source proposal has been rejected")
                return decision["candidate"]
            head, manifest, _ = self._active_source_baseline(db)
            require(head["seq"] == draft["activation"], "Source proposal baseline changed")
            gate = manifest.get("shacl", {})
        return self.propose(token, draft["draft"], draft["activation"], reviewers, quorum, reason,
                            observation_max_age_seconds=manifest["observation_max_age_seconds"],
                            ci_required=manifest.get("ci_required", False),
                            semantic_shapes=gate.get("source"), semantic_profile=gate.get("profile", "asserted"),
                            semantic_axioms=gate.get("axioms"), semantic_migration=migration,
                            source_proposal=proposal)

    def source_candidate_review(self, token, proposal, choice, reason):
        nonempty(reason, "review rationale")
        require(len(reason) <= 2000, "Review rationale is too long")
        with self.transaction() as db:
            self._authenticate(db, token, {"reviewer"})
            decision = self._source_decision(db, proposal)
            require(decision and decision["status"] == "promoted", "Source proposal has no release candidate")
        self.review(token, decision["candidate"], choice, reason)

    def withdraw(self, token, expected_head, reason):
        nonempty(reason, "withdrawal rationale")
        with self.transaction(write=True) as db:
            actor = self._authenticate(db, token, {"supervisor"})
            head = self._head(db)
            require(type(expected_head) is int and head and head["seq"] == expected_head, "Activation changed")
            require(head["withdrawn_at"] is None, "Activation is already withdrawn")
            at = self.clock()
            db.execute("UPDATE activations SET withdrawn_at=? WHERE seq=?", (at, expected_head))
            self._event(db, actor["id"], "release.withdrawn",
                        {"activation": expected_head, "release": head["candidate"], "reason": reason, "at": at})

    def _target(self, db, activation, application):
        identifier(application)
        require(type(activation) is int and activation > 0, "Invalid activation")
        row = self._head(db)
        require(row and row["seq"] == activation, "Activation changed")
        _, manifest, payload = self._candidate(db, row["candidate"])
        require(indexed(payload["nodes"], "node").get(application, {}).get("kind") == "application",
                "Application is not declared in activation")
        phase = "withdraw" if row["withdrawn_at"] else "activate"
        start = row["withdrawn_at"] or row["activated_at"]
        return row, manifest, payload, phase, start

    @staticmethod
    def _reported_digest(actual_digest):
        require(actual_digest is None or (isinstance(actual_digest, str) and len(actual_digest) == 64
                and all(char in "0123456789abcdef" for char in actual_digest)), "Invalid reported digest")

    def acknowledge(self, token, activation, phase, actual_digest):
        self._reported_digest(actual_digest)
        with self.transaction(write=True) as db:
            actor = self._authenticate(db, token, {"consumer"})
            _, _, _, current_phase, _ = self._target(db, activation, actor["application"])
            require(phase == current_phase, "Receipt phase changed")
            seq = self._event(db, actor["id"], "application.acknowledged",
                              {"activation": activation, "phase": phase, "application": actor["application"],
                               "actual_digest": actual_digest})
            db.execute("INSERT INTO receipts VALUES (?,?,?,?,?,?,?)",
                       (seq, activation, actor["application"], actor["id"], phase, actual_digest, self.clock()))
            return seq

    def observe(self, token, activation, application, phase, probe_id, actual_digest, actual_outcome,
                captured_at, artifact_ref, artifact_sha256):
        self._reported_digest(actual_digest)
        self._reported_digest(artifact_sha256)
        require(artifact_sha256 is not None, "Observation artifact digest required")
        nonempty(artifact_ref, "observation artifact reference")
        require(artifact_ref.startswith(("https://", "urn:")), "Observation reference must use HTTPS or URN")
        with self.transaction(write=True) as db:
            actor = self._authenticate(db, token, {"observer"})
            _, _, payload, current_phase, start = self._target(db, activation, application)
            require(phase == current_phase, "Observation phase changed")
            prior = self._one(db, """SELECT captured_at FROM observations WHERE activation=? AND phase=?
                              AND application=? AND probe=? ORDER BY seq DESC LIMIT 1""",
                              activation, phase, application, probe_id)
            require(timestamp(start) <= timestamp(captured_at) <= timestamp(self.clock())
                    and (prior is None or timestamp(prior["captured_at"]) <= timestamp(captured_at)),
                    "Observation is stale or in the future")
            if phase == "activate":
                test = indexed(payload["probes"], "probe").get(probe_id)
                require(test and test["application"] == application, "Probe is not bound to this application")
                require(actual_outcome in DECISIONS | {"unobservable"}, "Invalid observation result")
            else:
                require(probe_id == "withdrawal" and actual_outcome in {"inactive", "active", "unobservable"},
                        "Withdrawal requires an explicit execution check")
            event = {"activation": activation, "application": application, "phase": phase, "probe": probe_id,
                     "actual_digest": actual_digest, "actual_outcome": actual_outcome, "captured_at": captured_at,
                     "artifact_ref": artifact_ref, "artifact_sha256": artifact_sha256}
            seq = self._event(db, actor["id"], "application.observed", event)
            db.execute("INSERT INTO observations VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       (seq, activation, application, actor["id"], phase, probe_id, actual_digest, actual_outcome,
                        captured_at, artifact_ref, artifact_sha256))
            return seq

    def _summary(self, db, activation, phase=None, application=None):
        _, manifest, payload = self._candidate(db, activation["candidate"])
        phase = phase or ("withdraw" if activation["withdrawn_at"] else "activate")
        require(phase in {"activate", "withdraw"} and (phase != "withdraw" or activation["withdrawn_at"]),
                "Requested phase has not occurred")
        now = timestamp(self.clock())
        max_age = manifest["observation_max_age_seconds"]
        applications = []
        for node in payload["nodes"]:
            if node["kind"] != "application" or (application is not None and node["id"] != application):
                continue
            app = node["id"]
            expected_digest = None if phase == "withdraw" else manifest["deliveries"][app]
            receipt = self._one(db, """SELECT actual_digest,seq,observed_at FROM receipts WHERE
                                activation=? AND phase=? AND application=? ORDER BY seq DESC LIMIT 1""",
                                activation["seq"], phase, app)
            expected = ({"withdrawal": "inactive"} if phase == "withdraw" else
                        {test["id"]: test["expected"] for test in payload["probes"] if test["application"] == app})
            probes = []
            for probe, outcome in sorted(expected.items()):
                observed = self._one(db, """SELECT * FROM observations WHERE activation=? AND phase=? AND
                                     application=? AND probe=? ORDER BY seq DESC LIMIT 1""",
                                     activation["seq"], phase, app, probe)
                if observed is None:
                    result = "missing"
                elif observed["actual_outcome"] == "unobservable":
                    result = "inconclusive"
                elif observed["actual_digest"] != expected_digest or observed["actual_outcome"] != outcome:
                    result = "mismatch"
                elif ((now - timestamp(observed["captured_at"])).total_seconds() > max_age
                      or (receipt and (observed["seq"] <= receipt["seq"]
                                      or timestamp(observed["captured_at"]) < timestamp(receipt["observed_at"])))):
                    result = "stale"
                else:
                    result = "verified"
                probes.append({"probe": probe, "expected": outcome, "result": result,
                               "observation": dict(observed) if observed else None})
            results = {probe["result"] for probe in probes}
            if "mismatch" in results or (receipt and receipt["actual_digest"] != expected_digest):
                state = "mismatch"
            elif (receipt is None or (now - timestamp(receipt["observed_at"])).total_seconds() > max_age
                  or results & {"missing", "inconclusive", "stale"}):
                state = "unproven"
            else:
                state = "withdrawal_verified" if phase == "withdraw" else "verified"
            applications.append({"application": app, "state": state, "phase": phase,
                                 "receipt": dict(receipt) if receipt else None, "probes": probes})
        result = {"activation": activation["seq"], "release": activation["candidate"], "phase": phase,
                  "manifest": manifest, "activation_state": "withdrawn" if phase == "withdraw" else "published",
                  "applications": applications, "as_of": self.clock(), "business_outcome": "not_assessed"}
        ci = self._activated_ci(db, activation["seq"])
        if ci:
            result["ci"] = ci
        if "restores_release" in manifest:
            result["rollback"] = {
                "restored_from": manifest["restores_release"], "execution": "activated",
                "consumer_behavior": ("not_evaluated" if phase != "activate" else
                                      "verified" if applications and all(app["state"] == "verified" for app in applications)
                                      else "mismatch" if any(app["state"] == "mismatch" for app in applications)
                                      else "unproven"),
            }
        return result

    def status(self, token, activation=None, phase=None):
        with self.transaction() as db:
            self._authenticate(db, token, ROLES - {"consumer"})
            row = (self._head(db) if activation is None else
                   self._one(db, "SELECT * FROM activations WHERE seq=?", activation))
            if row is None:
                require(activation is None, "Activation not found")
                return {"activation": 0, "activation_state": "empty", "applications": []}
            return self._summary(db, row, phase)

    def _consumer_state(self, db, actor):
        head = self._head(db)
        if head is None:
            return {"activation": 0, "phase": "empty", "payload": None}, None
        _, manifest, payload = self._candidate(db, head["candidate"])
        app = actor["application"]
        if head["withdrawn_at"] or indexed(payload["nodes"], "node").get(app, {}).get("kind") != "application":
            return {"activation": head["seq"], "phase": "withdraw", "payload": None}, None
        delivery = consumer_bundle(payload, app)
        require(digest(delivery) == manifest["deliveries"][app], "Delivery integrity mismatch")
        result = {"activation": head["seq"], "phase": "activate", "release": head["candidate"],
                  "payload_sha256": manifest["payload_sha256"], "delivery_sha256": manifest["deliveries"][app],
                  "payload": delivery}
        ci = self._activated_ci(db, head["seq"])
        if ci:
            result["policy_artifact_sha256"] = ci["receipt"]["artifact_sha256"]
        return result, payload

    def consumer_release(self, token):
        with self.transaction() as db:
            actor = self._authenticate(db, token, {"consumer"})
            result, _ = self._consumer_state(db, actor)
            return result

    def consumer_context(self, token, release, allowed_columns):
        from .sql_context import scoped_terms

        with self.transaction() as db:
            actor = self._authenticate(db, token, {"consumer"})
            result, model = self._consumer_state(db, actor)
            require(model is not None and result.get("release") == release,
                    "The pinned release is unavailable to this consumer")
            entry = self._one(db, "SELECT value FROM metadata WHERE key=?", "mcp-columns:" + actor["id"])
            authorized = set(json.loads(entry["value"])) if entry is not None else set()
            require(set(allowed_columns) <= authorized, "Requested column is outside the registered consumer scope")
            activation = self._head(db)
            snapshot = self._summary(db, activation, application=actor["application"])
            binding = snapshot["manifest"].get("shacl")
            validation = {"status": "not_evaluated"}
            if binding:
                event = self._one(db, "SELECT payload FROM events WHERE seq=? AND kind='release.published'",
                                  activation["seq"])
                require(event is not None and binding["conforms"]
                        and json.loads(event["payload"]).get("shacl_report_sha256") == binding["report_sha256"],
                        "Activated SHACL evidence mismatch")
                validation = {"status": "conforms", "profile": binding["profile"], "validator": binding["engine"],
                              "report_sha256": binding["report_sha256"]}
            return {**result, "terms": scoped_terms(model, allowed_columns), "semantic_validation": validation,
                    "consumer_behavior": snapshot["applications"][0]["state"],
                    **({"rollback": snapshot["rollback"]} if "rollback" in snapshot else {})}

    def export(self, token, release_id):
        with self.transaction() as db:
            self._authenticate(db, token, ROLES - {"consumer"})
            _, manifest, payload = self._candidate(db, release_id)
            return self._release_export(release_id, manifest, payload)

    def events(self, token):
        with self.transaction() as db:
            self._authenticate(db, token, {"auditor", "admin", "supervisor"})
            events = [{**dict(row), "payload": json.loads(row["payload"])}
                      for row in db.execute("SELECT * FROM events ORDER BY seq")]
            verify_events(events)
            return events


def verify_events(events, expected_tip=None):
    previous = None
    for seq, entry in enumerate(events, 1):
        body = {key: value for key, value in entry.items() if key != "hash"}
        require(entry.get("seq") == seq and entry.get("previous") == previous
                and entry.get("hash") == digest(body), "Event chain integrity mismatch")
        previous = entry["hash"]
    if expected_tip is not None:
        require(previous == expected_tip, "Event chain tip does not match independently retained checkpoint")
    return previous
