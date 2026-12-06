# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Regression checks for policy executable provenance and scoped artifact reads."""

import contextlib
import hashlib
import io
import json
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
    def test_exported_ci_artifacts_are_exclusive_and_match_the_validated_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "bundle.tar.gz"
            source.write_bytes(b"synthetic bundle")
            output = Path(tmp) / "output"
            receipt = {"artifact_sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
            policy_ci._write_artifacts(source, output, receipt)
            self.assertEqual((output / source.name).read_bytes(), source.read_bytes())
            self.assertEqual(json.loads((output / "validation.json").read_bytes()), receipt)
            source.write_bytes(b"second bundle")
            with self.assertRaises(FileExistsError):
                policy_ci._write_artifacts(source, output, receipt)
            self.assertEqual((output / source.name).read_bytes(), b"synthetic bundle")

    def test_palo_assets_are_resolved_inside_the_operator_checkout(self):
        from examples.hub_pilot.run import _checkout_asset
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "palo"
            root.mkdir()
            asset = root / "asset.js"
            asset.write_bytes(b"synthetic module")
            self.assertEqual(_checkout_asset(root, "asset.js"), asset.read_bytes())
            external = root.parent / "other.js"
            external.write_bytes(b"unrelated module")
            (root / "link.js").symlink_to(external)
            with self.assertRaises(Rejected):
                _checkout_asset(root, "link.js")

    def test_artifact_failure_preserves_an_existing_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            artifact = root / "bundle.tar.gz"
            artifact.write_bytes(b"synthetic bundle")
            output = root / "output"
            receipt = output / "validation.json"

            def concurrent_writer(source, target):
                receipt.write_bytes(b"owned by another writer")
                target.write(source.read())

            with patch.object(policy_ci.shutil, "copyfileobj", side_effect=concurrent_writer):
                with self.assertRaises(FileExistsError):
                    policy_ci._write_artifacts(artifact, output, {})
            self.assertEqual(list(output.iterdir()), [receipt])
            self.assertEqual(receipt.read_bytes(), b"owned by another writer")

    def test_catalog_snapshots_stay_within_the_selected_dataset(self):
        from examples.sql_benchmark.bird import snapshot_path
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "dataset"
            db = root / "databases" / "example" / "example.sqlite"
            db.parent.mkdir(parents=True)
            db.touch()
            self.assertEqual(snapshot_path(root, "example", directory="databases"), db.resolve())
            for value in ("", "..", "first/second", r"first\second", "C:example"):
                with self.subTest(value=value), self.assertRaises(Rejected):
                    snapshot_path(root, value)
            outside = Path(tmp) / "outside.sqlite"
            outside.touch()
            db.unlink()
            db.symlink_to(outside)
            with self.assertRaises(Rejected):
                snapshot_path(root, "example", directory="databases")

    def test_interact_catalog_resolves_release_files_within_its_directory(self):
        from examples.sql_benchmark.bird_interact import load_catalog
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "dataset"
            root.mkdir()
            catalog = root / "catalog.json"
            record = {"file": "release.json", "release": "fixture", "physical_columns": []}
            catalog.write_text(json.dumps({"databases": {"example": record}}), encoding="utf-8")
            release = root / record["file"]
            release.write_text("{}", encoding="utf-8")
            with patch("examples.sql_benchmark.bird_interact.project_sql_context", return_value=[]):
                self.assertEqual(load_catalog(catalog)["example"]["glossary"], [])
            external = Path(tmp) / "external.json"
            release.rename(external)
            release.symlink_to(external)
            with self.assertRaises(Rejected):
                load_catalog(catalog)

    def test_projection_accepts_only_inline_contexts(self):
        from examples.verify_projection import offline_graph
        graph = {"@context": {"label": "https://example.org/label"}, "@graph": []}
        self.assertIs(offline_graph(graph), graph)
        remote = "https://example.invalid/context"
        for context in (remote, [remote], {"@import": remote}, {"term": {"@context": remote}}):
            with self.subTest(context=context), self.assertRaises(ValueError):
                offline_graph({**graph, "@context": context})
        with self.assertRaises(ValueError):
            offline_graph({**graph, "@graph": [{"node": {"@context": remote}}]})

    def test_embedding_adapter_uses_one_loopback_connection(self):
        from examples.sql_benchmark import nvidia_local_embeddings as adapter
        with patch.object(adapter, "HTTPConnection") as make:
            client = make.return_value
            response = client.getresponse.return_value.__enter__.return_value
            response.status = 302
            with self.assertRaisesRegex(ValueError, "302"):
                adapter.embed(["synthetic"], "query")
            make.assert_called_once_with("127.0.0.1", 1234, timeout=100)
            self.assertEqual(client.request.call_args.args[:2], ("POST", "/v1/embeddings"))
            client.close.assert_called_once()
            response.status = 200
            response.read.return_value = json.dumps({"data": [{"index": 0, "embedding": [0.0] * 768}]})
            self.assertEqual(adapter.embed(["synthetic"], "query"), [[0.0] * 768])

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

    def test_receipt_preserves_an_existing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "input.json"
            bundle.write_text("{}", encoding="utf-8")
            receipt = root / "receipt.json"
            receipt.write_bytes(b"existing")
            args = ["policy_ci", str(bundle), tmp, "--receipt", "--expected-release", "fixture"]
            with (patch.object(policy_ci.sys, "argv", args),
                  patch.object(policy_ci, "run_checks", return_value={}),
                  patch.object(policy_ci, "ci_receipt", return_value={}),
                  contextlib.redirect_stderr(io.StringIO()) as errors):
                self.assertEqual(policy_ci.main(), 1)
                self.assertIn("exist", errors.getvalue().lower())
                self.assertEqual(receipt.read_bytes(), b"existing")
                receipt.unlink()
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(policy_ci.main(), 0)
                self.assertEqual(json.loads(receipt.read_bytes()), {})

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
