# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from ontograph.sql_prediction import PredictionScope, PredictionStore


class PredictionStoreTests(unittest.TestCase):
    signature = "a" * 64
    slot = "output.grain"
    controls = ("grain:other", "grain:single", "grain:per-entity")

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "predictions.sqlite3"
        self.store = PredictionStore(self.path)
        self.scope = PredictionScope("research", "b" * 64, "c" * 64, "d" * 64)

    def observed(self, candidate, evidence, *, accepted=True, source="independent_semantic_check", **change):
        params = dict(slot=self.slot, signature=self.signature, candidate=candidate,
                      evidence_id=evidence, source=source, accepted=accepted)
        return self.store.observe(self.scope, **(params | change))

    def approve(self, candidate, evidence):
        return self.store.approve(self.scope, slot=self.slot, signature=self.signature,
                                  candidate=candidate, evidence_id=evidence)

    def revoke(self, evidence):
        return self.store.revoke(self.scope, slot=self.slot, signature=self.signature, evidence_id=evidence)

    def test_evidence_ranks_supplied_candidates_and_never_approves_them(self):
        self.assertTrue(self.observed("grain:per-entity", "1" * 64))
        self.assertTrue(self.observed("grain:single", "2" * 64, accepted=False))
        self.observed("grain:unavailable", "3" * 64)
        view = self.store.view(self.scope)
        self.assertEqual(view.rank(self.slot, self.signature, self.controls),
                         ("grain:per-entity", "grain:other", "grain:single"))
        self.assertEqual(view.rank("other.slot", self.signature.upper(), self.controls), self.controls)
        self.assertIsNone(view.approved(self.slot, self.signature))

    def test_replay_deduplicates_and_conflicting_reuse_keeps_original_event(self):
        evidence = "e" * 64
        self.assertTrue(self.observed("grain:per-entity", evidence))
        self.assertFalse(self.observed("grain:per-entity", evidence.upper(), signature=self.signature.upper()))
        for change in (
            {"accepted": False}, {"source": "authorized_clarification"}, {"slot": "another.slot"},
            {"signature": "f" * 64},
        ):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "Conflicting reuse"):
                params = dict(slot=self.slot, signature=self.signature, candidate="grain:per-entity",
                              evidence_id=evidence, source="independent_semantic_check", accepted=True)
                self.store.observe(self.scope, **(params | change))
        with self.assertRaisesRegex(ValueError, "Conflicting reuse"):
            self.observed("grain:other", evidence)
        self.observed("grain:per-entity", "f" * 64, accepted=False)
        self.assertEqual(self.store.view(self.scope).rank(self.slot, self.signature, self.controls), self.controls)

    def test_approval_is_explicit_scoped_and_sticky_after_revocation(self):
        first, second, rejected = "1" * 64, "2" * 64, "3" * 64
        self.assertFalse(self.approve("grain:single", first))
        self.observed("grain:single", first, source="authorized_clarification")
        self.observed("grain:per-entity", second, source="approved_definition")
        self.observed("grain:other", rejected, accepted=False, source="approved_definition")
        self.assertFalse(self.approve("grain:per-entity", first))
        self.assertFalse(self.approve("grain:other", rejected))
        self.assertIsNone(self.store.view(self.scope).approved(self.slot, self.signature))
        self.assertTrue(self.approve("grain:single", first))
        self.assertFalse(self.approve("grain:single", first))
        self.assertFalse(self.approve("grain:per-entity", second))
        self.assertFalse(self.revoke(second))

        before = self.store.view(self.scope)
        self.assertEqual(before.approved(self.slot, self.signature), ("grain:single", first))
        self.assertTrue(self.revoke(first))
        self.assertFalse(self.revoke(first))
        self.assertFalse(self.approve("grain:single", first))
        self.assertFalse(self.observed("grain:single", first, source="authorized_clarification"))
        after = self.store.view(self.scope)
        self.assertIsNone(after.approved(self.slot, self.signature))
        self.assertEqual(after.rank(self.slot, self.signature, ("grain:other", "grain:single")),
                         ("grain:single", "grain:other"))  # The other candidate retains independent rejection.
        self.assertEqual(after.rank(self.slot, self.signature, ("grain:unseen", "grain:single")),
                         ("grain:unseen", "grain:single"))
        self.assertEqual(before.approved(self.slot, self.signature), ("grain:single", first))
        self.assertTrue(self.approve("grain:per-entity", second))

    def test_request_snapshot_and_store_remain_independent_after_writes(self):
        initial = self.store.view(self.scope)
        evidence = "1" * 64
        self.observed("grain:per-entity", evidence, source="approved_definition")
        self.approve("grain:per-entity", evidence)
        self.assertEqual(initial.rank(self.slot, self.signature, self.controls), self.controls)
        self.assertIsNone(initial.approved(self.slot, self.signature))
        reopened = PredictionStore(self.path)
        current = reopened.view(self.scope)
        self.assertEqual(current.approved(self.slot, self.signature), ("grain:per-entity", evidence))
        self.assertEqual(current.rank(self.slot, self.signature, self.controls)[0], "grain:per-entity")
        self.assertNotEqual(initial.digest, current.digest)
        self.assertEqual(current.scope_digest, self.scope.digest)
        self.assertEqual(reopened.view(self.scope).digest, current.digest)
        with self.assertRaises(TypeError):
            current._counts[(self.slot, self.signature, "grain:per-entity")] = (0, 0)

    def test_every_scope_dimension_including_resolver_version_isolates_evidence(self):
        evidence = "1" * 64
        self.observed("grain:per-entity", evidence, source="approved_definition")
        self.approve("grain:per-entity", evidence)
        with patch("ontograph.sql_prediction.RESOLVER_SCHEMA_VERSION", "next-resolver-schema"):
            newer = replace(self.scope)
        alternatives = (
            replace(self.scope, namespace="another"),
            replace(self.scope, release_sha256="e" * 64),
            replace(self.scope, metadata_sha256="e" * 64),
            replace(self.scope, authority_sha256="e" * 64),
            newer,
        )
        self.assertEqual(len({scope.digest for scope in (self.scope, *alternatives)}), 6)
        for scope in alternatives:
            with self.subTest(scope=scope):
                view = self.store.view(scope)
                self.assertEqual(view.rank(self.slot, self.signature, self.controls), self.controls)
                self.assertIsNone(view.approved(self.slot, self.signature))
                self.assertFalse(self.store.approve(scope, slot=self.slot, signature=self.signature,
                                                    candidate="grain:per-entity", evidence_id=evidence))
        self.assertEqual(replace(self.scope, release_sha256=self.scope.release_sha256.upper()), self.scope)

    def test_input_validation_rejects_sql_free_text_and_result_sources(self):
        for bad in ("", "SELECT id FROM facts", "word with spaces", "'ready'", "first;second",
                    "metrics/see", "Unicode-é", "a" * 129):
            with self.subTest(candidate=bad), self.assertRaisesRegex(ValueError, "canonical symbolic ID"):
                self.observed(bad, "1" * 64)
        with self.assertRaisesRegex(ValueError, "evidence source"):
            self.observed("grain:single", "1" * 64, source="benchmark_verdict")
        with self.assertRaisesRegex(ValueError, "evidence source"):
            self.observed("grain:single", "1" * 64, accepted=1)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.observed("grain:single", "not-a-digest")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.observed("grain:single", "1" * 64, signature="sql-fragment")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            replace(self.scope, authority_sha256="wrong")
        self.assertEqual(self.store.view(self.scope).rank(self.slot, self.signature, self.controls), self.controls)

    def test_concurrent_replays_and_conflicting_authorizations_are_atomic(self):
        first, second = "1" * 64, "2" * 64
        with ThreadPoolExecutor(max_workers=6) as pool:
            writes = list(pool.map(
                lambda _: self.observed("grain:single", first, source="authorized_clarification"), range(12),
            ))
            self.assertEqual(sum(writes), 1)
            self.observed("grain:per-entity", second, source="approved_definition")
            choices = (("grain:single", first), ("grain:per-entity", second))
            approvals = list(pool.map(lambda choice: self.approve(*choice), choices))
        self.assertEqual(sum(approvals), 1)
        self.assertEqual(self.store.view(self.scope).approved(self.slot, self.signature),
                         choices[approvals.index(True)])

    def test_digest_tracks_counters_and_approval_without_promoting_advisory_evidence(self):
        strong = "1" * 64
        self.observed("grain:single", strong, source="approved_definition")
        self.observed("grain:per-entity", "2" * 64)
        self.assertFalse(self.approve("grain:per-entity", "2" * 64))
        observed = self.store.view(self.scope)
        self.assertTrue(self.approve("grain:single", strong))
        active = self.store.view(self.scope)
        self.assertEqual(active.rank(self.slot, self.signature, self.controls),
                         observed.rank(self.slot, self.signature, self.controls))
        self.assertNotEqual(active.digest, observed.digest)
        self.observed("grain:single", "3" * 64)
        self.observed("grain:single", "4" * 64, accepted=False)
        balanced = self.store.view(self.scope)
        self.assertEqual(balanced.rank(self.slot, self.signature, self.controls),
                         active.rank(self.slot, self.signature, self.controls))
        self.assertNotEqual(balanced.digest, active.digest)
