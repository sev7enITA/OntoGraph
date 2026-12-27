# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError

from ontograph.aurora import NOW, example, prepare
from ontograph.model import Rejected, assertion_basis, digest, text_digest
from ontograph.source_review import source_report
from ontograph.store import Registry
from ontograph.workbook import write_xlsx
from test_semantic_release import SHAPE
from test_studio import request, studio


class SourceReviewTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "registry.sqlite"
        self.registry = Registry(self.path, clock=lambda: NOW)
        self.roles = prepare(self.registry)
        self.author, self.reviewer = self.roles["author"], self.roles["owner"]
        self.baseline = example()

    def activate(self, base=0, **options):
        candidate = self.registry.propose(self.author, self.baseline, base, ["owner"], 1, "Fixture baseline", **options)
        self.registry.review(self.reviewer, candidate, "approve", "Synthetic review")
        return self.registry.publish(self.roles["publisher"], candidate, base), candidate

    def reconcile(self, activation):
        self.registry.withdraw(self.roles["supervisor"], activation, "Reconcile the previous version")
        for app in ("crm", "pms"):
            self.registry.acknowledge(self.roles[app], activation, "withdraw", None)
            self.registry.observe(self.roles["observer"], activation, app, "withdraw", "withdrawal", None,
                                  "inactive", NOW, "urn:test:withdrawal", text_digest(app))

    def changed(self):
        draft = deepcopy(self.baseline)
        draft["nodes"][1]["definition"] = "One complete building with an independently identified dossier."
        return draft

    def test_compare_workbook_and_stable_id_paths(self):
        activation, baseline = self.activate()
        with studio(registry=self.path) as server:
            with request(server, "/source-review.js") as asset:
                self.assertIn(b"source_compare", asset.read())
            with request(server, "/api/import-workbook", binary=write_xlsx(self.changed()),
                         headers={"Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}) as res:
                observed = json.load(res)["model"]
            body = {"action": "source_compare", "arguments": {"observed": observed}}
            with request(server, "/api/registry", body, {"Authorization": f"Bearer {self.reviewer}"}) as res:
                report = json.load(res)["result"]
            with self.assertRaises(HTTPError):
                request(server, "/api/registry", body, {"Authorization": f"Bearer {self.roles['crm']}"})
        self.assertEqual((report["activation"], report["release"]), (activation, baseline))
        self.assertEqual(report["review"]["diff"]["items"][0]["path"], ["nodes", "building", "definition"])
        self.assertIn("diligence", report["review"]["affected"]["process"])
        self.assertIn("pms", report["review"]["affected"]["application"])
        self.assertEqual(report["review"]["evidence"], [])

    def test_evidence_revision_without_definition_and_observation_only(self):
        draft = deepcopy(self.baseline)
        entry = draft["evidence"][0]
        entry["excerpt"] += " The inspection file also carries a source identifier."
        entry["sha256"] = text_digest(entry["excerpt"])
        report = source_report(self.baseline, draft)
        self.assertEqual(draft["nodes"], self.baseline["nodes"])
        alert, = report["evidence"]
        self.assertEqual(alert["changed"], ["excerpt", "sha256"])
        self.assertEqual(alert["references_before"]["rules"], ["evidence-present"])
        self.assertFalse(alert["observation_only"])
        draft = deepcopy(self.baseline)
        draft["evidence"][0]["observed_at"] = "2026-11-25T13:00:00Z"
        self.assertTrue(source_report(self.baseline, draft)["evidence"][0]["observation_only"])

    def test_append_only_amendment_quorum_and_retry(self):
        activation, _ = self.activate()
        original = self.registry.source_stage(self.author, self.changed(), "Workbook revision 2", activation)
        self.assertEqual(self.registry.source_stage(self.author, self.changed(), "Workbook revision 2", activation), original)
        updated = self.changed()
        updated["nodes"][1]["aliases"] = ["Building dossier subject"]
        amended = self.registry.source_stage(self.author, updated, "Author correction", activation, amends=original)
        with self.assertRaisesRegex(Rejected, "same baseline"):
            self.registry.source_stage(self.author, self.changed(), "Duplicate amendment", activation, amends=original)
        with self.assertRaisesRegex(Rejected, "independent"):
            self.registry.source_promote(self.author, amended, ["author"], 1, "Try incorrect reviewer")
        self.registry.source_reject(self.reviewer, original, "Use the corrected draft")
        self.registry.source_reject(self.reviewer, original, "Retry original disposition")
        with self.assertRaisesRegex(Rejected, "rejected"):
            self.registry.source_promote(self.author, original, ["owner"], 1, "Cannot use original")
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(lambda _: self.registry.source_promote(
                self.author, amended, ["owner"], 1, "Submit corrected observation"), range(2)))
        self.assertEqual(outcomes[0], outcomes[1])
        candidate = outcomes[0]
        with self.assertRaisesRegex(Rejected, "Withdraw"):
            self.registry.publish(self.roles["publisher"], candidate, activation)
        self.reconcile(activation)
        with self.assertRaisesRegex(Rejected, "quorum"):
            self.registry.publish(self.roles["publisher"], candidate, activation)
        self.registry.review(self.reviewer, candidate, "approve", "Checked actual source")
        release = self.registry.export(self.roles["auditor"], candidate)
        self.assertEqual(release["manifest"]["source_proposal"], amended)
        self.assertEqual(self.registry.source_draft(self.author, amended), updated)
        listed = self.registry.source_list(self.reviewer)
        self.assertEqual([p["decision"]["status"] for p in listed["items"]], ["promoted", "rejected"])
        self.assertEqual(listed["items"][0]["amends"], original)
        with self.assertRaisesRegex(Rejected, "already been promoted"):
            self.registry.source_reject(self.reviewer, amended, "Too late")
        self.registry.publish(self.roles["publisher"], candidate, activation)
        self.assertFalse(self.registry.source_list(self.author)["items"][0]["current"])

    def test_legacy_registry_reopens_and_stale_or_invalid_actions_are_rejected(self):
        with self.assertRaisesRegex(Rejected, "no active baseline"):
            self.registry.source_compare(self.author, self.changed())
        activation, _ = self.activate()
        reordered = deepcopy(self.baseline)
        for group in ("nodes", "edges", "rules", "evidence", "probes"):
            reordered[group].reverse()
        reordered["effective_at"] = NOW
        self.assertEqual(source_report(self.baseline, reordered)["diff"]["total"], 0)
        invalid_domain = self.changed()
        invalid_domain["domain"] = "another-pilot"
        with self.assertRaisesRegex(Rejected, "domain"):
            self.registry.source_compare(self.author, invalid_domain)
        for document, source, expected, message in (
            (self.baseline, "No changes", activation, "No source changes"),
            (self.changed(), "x" * 501, activation, "too long"),
            (self.changed(), "Invalid activation", True, "activation is required"),
            (self.changed(), "Old activation", 0, "baseline changed"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(Rejected, message):
                self.registry.source_stage(self.author, document, source, expected)
        with self.assertRaisesRegex(Rejected, "Role not authorized"):
            self.registry.source_stage(self.reviewer, self.changed(), "Only author", activation)
        with self.assertRaisesRegex(Rejected, "not found"):
            self.registry.source_draft(self.reviewer, "0" * 64)
        proposal = self.registry.source_stage(self.author, self.changed(), "Source manifest", activation)
        self.registry = Registry(self.path, clock=lambda: NOW)
        self.assertEqual(self.registry.source_draft(self.author, proposal), self.changed())
        with self.assertRaisesRegex(Rejected, "payload changed"):
            self.registry.propose(self.author, self.baseline, activation, ["owner"], 1, "Wrong payload",
                                  source_proposal=proposal)
        self.reconcile(activation)
        later, _ = self.activate(activation)
        with self.assertRaisesRegex(Rejected, "baseline changed"):
            self.registry.source_promote(self.author, proposal, ["owner"], 1, "Obsolete")
        with self.assertRaisesRegex(Rejected, "baseline changed"):
            self.registry.propose(self.author, self.changed(), activation, ["owner"], 1, "Obsolete",
                                  source_proposal=proposal)
        with self.assertRaisesRegex(Rejected, "same baseline"):
            self.registry.source_stage(self.author, self.changed(), "Amend obsolete", later, amends=proposal)

    @unittest.skipUnless(find_spec("pyshacl"), "requires RDF extra")
    def test_source_promotion_inherits_shacl_and_validates_direct_calls(self):
        activation, _ = self.activate(semantic_shapes=SHAPE)
        proposal = self.registry.source_stage(self.author, self.changed(), "Workbook", activation)
        with self.assertRaisesRegex(Rejected, "repeat the active SHACL gate"):
            self.registry.propose(self.author, self.changed(), activation, ["owner"], 1, "No shapes",
                                  source_proposal=proposal)
        candidate = self.registry.source_promote(self.author, proposal, ["owner"], 1, "Review under same gate")
        self.assertTrue(self.registry.semantic_status(self.author, candidate)["required"])

    def test_existing_resolution_becomes_stale(self):
        model = deepcopy(self.baseline)
        evidence = model["evidence"][0]
        edge = model["edges"][0]
        edge["assertions"] = [
            {"id": key, "confidence": confidence, "criticality": 3, "evidence": evidence["id"],
             "rationale": "Synthetic assertion", "assessor": key, "asserted_at": evidence["observed_at"]}
            for key, confidence in (("assessment-a", 0.6), ("assessment-b", 0.9))
        ]
        edge["resolution"] = {"selected": "assessment-a", "reviewer": "owner",
                              "rationale": "Synthetic selection", "resolved_at": model["effective_at"],
                              "basis": assertion_basis(edge, {evidence["id"]: evidence})}
        observed = deepcopy(model)
        new_evidence = observed["evidence"][0]
        new_evidence["excerpt"] += " The current procedure changed."
        new_evidence["sha256"] = text_digest(new_evidence["excerpt"])
        report = source_report(model, observed)
        self.assertEqual(report["stale_resolutions"], [{"source": "building", "predicate": "broader", "target": "asset"}])
        self.assertEqual(report["evidence"][0]["references_after"]["edges"], report["stale_resolutions"])
        self.assertEqual(report["draft_sha256"], digest(observed))
