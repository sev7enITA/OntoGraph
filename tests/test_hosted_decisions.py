# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Verify the revision and account boundaries of hosted semantic drafts."""
import json
import sqlite3
from contextlib import closing
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = spec_from_file_location("hosted_service", ROOT / "deploy/hosted-decisions/service.py")
service = module_from_spec(spec)
spec.loader.exec_module(service)


class HostedDrafts(unittest.TestCase):
    def test_draft_isolated_by_user_and_workspace_and_stale_saves_conflict(self):
        with TemporaryDirectory() as directory:
            def request(user, workspace, operation="bootstrap", data=None):
                return service.handle(operation, user, workspace, data or {},
                                      Path(directory) / "drafts.sqlite", ROOT / "examples/weighted/finance-close.json")

            original = request("first", "wbs")
            model = original["model"]
            model["scope"] = "Private Finance exercise"
            self.assertEqual(request("first", "wbs", "save", dict(revision=0, model=model)), {"revision": 1})
            self.assertEqual(request("first", "wbs")["model"], model)
            for user, workspace in (("second", "wbs"), ("first", "alternate")):
                boot = request(user, workspace)
                self.assertEqual(boot["revision"], 0)
                self.assertNotEqual(boot["model"]["scope"], model["scope"])
            with self.assertRaises(service.Conflict):
                request("first", "wbs", "save", dict(revision=0, model=model))
            self.assertEqual(request("first", "wbs", "save", dict(revision=1, model=model)), {"revision": 2})


    def test_backup_restores_account_scopes_and_draft_revisions(self):
        with TemporaryDirectory() as directory:
            database = Path(directory) / "live.sqlite"
            snapshot = Path(directory) / "backup.sqlite"
            restored = Path(directory) / "restored.sqlite"
            seed = ROOT / "examples/weighted/finance-close.json"

            def request(db, user, operation="bootstrap", data=None):
                return service.handle(operation, user, "finance", data or {}, db, seed)

            original = request(database, "author")["model"]
            saved = dict(original, scope="Synthetic recovery rehearsal")
            request(database, "author", "save", {"revision": 0, "model": saved})
            with closing(sqlite3.connect(database)) as live, closing(sqlite3.connect(snapshot)) as backup:
                live.backup(backup)
            request(database, "author", "save", {"revision": 1, "model": original})
            with closing(sqlite3.connect(snapshot)) as backup, closing(sqlite3.connect(restored)) as target:
                backup.backup(target)
                self.assertEqual(target.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            self.assertEqual(request(restored, "author"), {"revision": 1, "model": saved})
            self.assertEqual(request(restored, "second-account")["revision"], 0)
            self.assertEqual(request(database, "author")["revision"], 2)

    def test_guided_cases_seed_once_and_reopen_the_saved_draft(self):
        sources = {
            "journey-personal-library": "guide/personal-library.json",
            "journey-department-wbs": "wbs/unresolved.json",
            "journey-copilot-glossary": "guide/department-wbs.json",
            "journey-policy-change": "journey/models/policy-change.json",
        }
        with TemporaryDirectory() as directory:
            root = Path(directory)
            database = root / "drafts.sqlite"
            seed = ROOT / "examples/weighted/finance-close.json"

            def request(user, workspace, operation="bootstrap", data=None):
                return service.handle(operation, user, workspace, data or {}, database, seed, root)

            self.assertEqual(set(sources), service.JOURNEY_WORKSPACES)
            for workspace, path in sources.items():
                blob = (ROOT / "site" / path).read_text()
                (root / (workspace + ".json")).write_text(blob)
                expected = service.validate(json.loads(blob))
                preview = request("editor", workspace)
                self.assertEqual(preview, {"revision": 0, "model": expected, "starter": True})
                prepared = request("editor", workspace, "prepare")
                self.assertEqual(prepared, {"revision": 1, "model": expected})
                self.assertEqual(request("editor", workspace, "prepare"), prepared)
                edited = dict(prepared["model"], scope="Private edits retained")
                request("editor", workspace, "save", {"revision": 1, "model": edited})
                self.assertEqual(request("editor", workspace, "prepare"), {"revision": 2, "model": edited})
                self.assertEqual(request("editor", workspace), {"revision": 2, "model": edited})
                self.assertEqual(request("viewer", workspace), preview)
            with self.assertRaises(service.Rejected):
                request("editor", "ordinary-project", "prepare")


    def test_checklist_records_breakouts_on_saved_revision_and_checks_fixed_reference_cases(self):
        from copy import deepcopy
        with TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = "journey-personal-library"
            model = ROOT / "site/guide/personal-library.json"
            (root / (workspace + ".json")).write_bytes(model.read_bytes())

            def request(operation, payload=None, user="editor"):
                return service.handle(operation, user, workspace, payload or {},
                                      root / "drafts.sqlite", model, root)

            draft = request("prepare")["model"]
            self.assertEqual(request("checklist")["draft_revision"], 1)
            run = request("checklist-run", {"draft_revision": 1})
            self.assertEqual(len(run["checks"]), 3)
            self.assertTrue(all(check["match"] for check in run["checks"]))
            observation = {"draft_revision": 1, "version": 0, "completed": ["draft", "inspect"],
                           "outcome": "different", "note": "The fixture used a different copy."}
            with self.assertRaises(service.Rejected):
                request("checklist-save", dict(observation, note=" "))
            stored = request("checklist-save", observation)
            self.assertEqual(stored, request("checklist"))
            self.assertEqual(stored["outcome"], "different")
            self.assertEqual(request("checklist", user="viewer")["outcome"], "unrecorded")
            with self.assertRaises(service.Conflict):
                request("checklist-save", observation)
            modified = deepcopy(draft)
            modified["rules"][0]["id"] = "lend-copy-revised"
            for probe in modified["probes"]:
                probe["rule"] = "lend-copy-revised"
            request("save", {"revision": 1, "model": modified})
            self.assertEqual(request("checklist")["outcome"], "unrecorded")
            with self.assertRaises(service.Conflict):
                request("checklist-save", dict(observation, version=1))
            new_run = request("checklist-run", {"draft_revision": 2})
            self.assertTrue(all(not check["match"] and check["result"] is None for check in new_run["checks"]))


class HostedSourcePilots(unittest.TestCase):
    def test_pilot_membership_workbook_evidence_and_independent_review(self):
        import base64
        from copy import deepcopy

        from ontograph.model import text_digest
        from ontograph.workbook import write_xlsx
        from provision_source_pilot import provision

        with TemporaryDirectory() as directory:
            root = Path(directory)
            users = {
                "11": {"principal": "pilot-author", "role": "author"},
                "22": {"principal": "pilot-reviewer", "role": "reviewer"},
                "33": {"principal": "pilot-viewer", "role": "auditor"},
                "44": {"principal": "unassigned-reviewer", "role": "reviewer"},
            }
            aurora_key, library_key = "source-aurora-21", "journey-personal-library"
            aurora = json.loads((ROOT / "examples/aurora-21.json").read_text())
            library = json.loads((ROOT / "site/guide/personal-library.json").read_text())
            first = provision(root, aurora_key, aurora, users)
            second = provision(root, library_key, library, {"33": users["33"]})
            operator_file = root / ".registry-operators" / (aurora_key + ".json")
            self.assertEqual(operator_file.stat().st_mode & 0o777, 0o600)
            from ontograph.store import Registry
            office_token = json.loads(operator_file.read_text())["token"]
            registry = Registry(root / (aurora_key + ".sqlite"))
            registry.add_principal(office_token, "future-reviewer", "reviewer")

            def request(user, role, action, workspace=aurora_key, **arguments):
                return service.handle("source-review", user, workspace, {"action": action, "arguments": arguments},
                                      root / "drafts.sqlite", ROOT / "examples/weighted/finance-close.json",
                                      portal_role=role, source_dir=root)

            self.assertEqual(service.source_pilots.bootstrap(root, "11", "editor", aurora_key),
                             {"workspaces": [aurora_key], "role": "author"})
            self.assertEqual(service.source_pilots.baseline(root, "11", "editor", aurora_key), aurora)
            self.assertIsNone(service.source_pilots.baseline(root, "11", "viewer", aurora_key))
            for user, role, workspace in [("11", "viewer", aurora_key), ("other", "admin", aurora_key),
                                          ("11", "editor", library_key), ("11", "editor", "ordinary")]:
                with self.assertRaises(service.source_pilots.Forbidden):
                    request(user, role, "source_list", workspace=workspace)
            observed = deepcopy(aurora)
            observed["nodes"][1]["definition"] = "An observed workbook definition for the same building."
            draft = request("11", "editor", "import_workbook", workbook=base64.b64encode(write_xlsx(observed)).decode())
            comparison = request("33", "viewer", "source_compare", observed=draft)
            self.assertEqual(comparison["release"], first["release"])
            self.assertIn("definition", str(comparison["review"]["diff"]))
            for action, principal, role in [("source_stage", "33", "viewer"), ("source_stage", "22", "reviewer"),
                                            ("source_reject", "11", "editor"), ("source_promote", "22", "reviewer"),
                                            ("source_candidate_review", "11", "editor")]:
                with self.assertRaises(service.source_pilots.Forbidden):
                    request(principal, role, action)
            with self.assertRaises(service.Rejected):
                request("11", "editor", "publish")
            proposal = request("11", "editor", "source_stage", observed=draft, source="Synthetic workbook",
                               expected_activation=first["activation"])
            with self.assertRaisesRegex(service.Rejected, "no release candidate"):
                request("22", "reviewer", "source_candidate_review", proposal=proposal, choice="approve", reason="Too early")
            self.assertEqual(request("22", "reviewer", "source_draft", proposal=proposal), draft)
            self.assertFalse(request("33", "viewer", "source_list", workspace=library_key)["items"])
            corrected = deepcopy(draft)
            corrected["nodes"][1]["definition"] += " Reviewed against the inspection dossier."
            amendment = request("11", "editor", "source_stage", observed=corrected, source="Synthetic workbook",
                                expected_activation=first["activation"], amends=proposal)
            request("22", "reviewer", "source_reject", proposal=proposal, reason="Replaced with more specific evidence")
            candidate = request("11", "editor", "source_promote", proposal=amendment, reviewers=["pilot-reviewer"],
                                quorum=1, reason="Ready for independent review")
            with self.assertRaisesRegex(service.Rejected, "not assigned"):
                request("44", "reviewer", "source_candidate_review", proposal=amendment, choice="approve", reason="Unassigned")
            request("22", "reviewer", "source_candidate_review", proposal=amendment, choice="approve", reason="Evidence checked")
            queue = request("11", "editor", "source_list")
            self.assertEqual(queue["items"][0]["decision"]["candidate"], candidate)
            self.assertEqual(queue["items"][0]["candidate_review"]["votes"], {"pilot-reviewer": "approve"})
            self.assertEqual(queue["items"][1]["decision"]["status"], "rejected")
            self.assertEqual(request("33", "viewer", "source_compare", observed=aurora)["release"], first["release"])
            evidence = deepcopy(library)
            evidence["evidence"][0]["excerpt"] += " A member of staff checked the handover."
            evidence["evidence"][0]["sha256"] = text_digest(evidence["evidence"][0]["excerpt"])
            report = request("33", "viewer", "source_compare", workspace=library_key, observed=evidence)
            self.assertEqual(report["release"], second["release"])
            self.assertTrue(report["review"]["evidence"])
            self.assertTrue(all(item["path"][0] == "evidence" for item in report["review"]["diff"]["items"]))
