"""Regression checks for policy executable provenance and scoped artifact reads."""

import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ontograph import policy_ci
from ontograph.model import Rejected


class PolicyInputTests(unittest.TestCase):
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
