"""Regression checks for policy executable provenance and scoped artifact reads."""

import contextlib
import hashlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ontograph._local_files import read_regular
from ontograph import policy_ci
from ontograph.model import Rejected
from ontograph.exchange import PW_SCHEMA, policywatcher_evidence


class PolicyInputTests(unittest.TestCase):
    def test_operator_reads_regular_files_and_rejects_devices(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "review.json"
            path.write_bytes(b"{}")
            self.assertEqual(read_regular(path), b"{}")
            with self.assertRaisesRegex(ValueError, "regular input file"):
                read_regular(os.devnull)

    def test_select_operator_installation_or_verify_pinned_binary(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "opa"
            binary.write_bytes(b"synthetic distribution")
            binary.chmod(0o700)
            with patch.object(policy_ci.shutil, "which", return_value=str(binary)):
                self.assertEqual(policy_ci.trusted_opa("opa"), str(binary.resolve()))
            with patch.object(policy_ci.shutil, "which", return_value=None):
                with self.assertRaises(Rejected):
                    policy_ci.trusted_opa(binary)
                with patch.object(policy_ci, "CI_OPA_SHA256", hashlib.sha256(binary.read_bytes()).hexdigest()):
                    self.assertEqual(policy_ci.trusted_opa(binary), str(binary.resolve()))
                with self.assertRaises(Rejected):
                    policy_ci.trusted_opa(Path(tmp))

    def test_tracked_input_matches_git_and_is_inside_the_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            bundle = root / "release.json"
            bundle.write_bytes(b"reviewed")
            with patch.object(policy_ci, "_run", side_effect=[str(root).encode(), b"reviewed"]):
                self.assertEqual(policy_ci._committed_bundle(bundle), b"reviewed")
            with patch.object(policy_ci, "_run", side_effect=[str(root).encode(), b"earlier"]):
                with self.assertRaises(Rejected):
                    policy_ci._committed_bundle(bundle)
            with patch.object(policy_ci, "_run", return_value=str(root).encode()):
                with self.assertRaises(Rejected):
                    policy_ci._committed_bundle(root.parent / "outside.json")

    def test_receipt_rechecks_the_tracked_input_after_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = ["policy_ci", "fixture.json", tmp, "--tracked", "--receipt", "--expected-release", "fixture"]
            with (patch.object(policy_ci.sys, "argv", args),
                  patch.object(policy_ci, "_committed_bundle", side_effect=[b"{}", b'{"revision":2}']),
                  patch.object(policy_ci, "run_checks", return_value={}),
                  contextlib.redirect_stderr(io.StringIO()) as errors):
                self.assertEqual(policy_ci.main(), 1)
            self.assertIn("changed during validation", errors.getvalue())
            self.assertFalse((Path(tmp) / "receipt.json").exists())

    def test_evidence_without_a_current_snapshot_has_a_domain_error(self):
        packet = {"schema": PW_SCHEMA, "schemaVersion": "1.1.0", "publicationGate": "published",
                  "sourceConfidence": {"state": "verified-retrieval", "publicSnapshotEvidence": True}}
        with self.assertRaisesRegex(Rejected, "current snapshot is missing"):
            policywatcher_evidence(packet, "synthetic excerpt")
