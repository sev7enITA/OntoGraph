# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Integration checks for local Studio and the reused process workbench."""

import json
import shutil
import subprocess
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile
from io import BytesIO

from ontograph.aurora import NOW, example, prepare
from ontograph.exchange import PW_SCHEMA
from ontograph.model import digest, validate
from ontograph.store import Registry
from ontograph.studio import StudioServer, changes, inspect
from ontograph.workbook import write_xlsx


@contextmanager
def studio(registry=None, document=None):
    with StudioServer(0, registry=registry, document=document) as server, ThreadPoolExecutor(max_workers=1) as worker:
        worker.submit(server.serve_forever, 0.02)
        try:
            yield server
        finally:
            server.shutdown()


def request(server, path, value=None, headers=None, binary=None):
    headers = headers or {}
    if value is not None:
        data = json.dumps(value).encode()
        headers = {"Content-Type": "application/json", **headers}
    else:
        data = binary
    try:
        return urlopen(Request(server.url + path, data=data, headers=headers), timeout=3)
    except HTTPError as error:
        error.close()
        raise


class StudioTests(unittest.TestCase):
    def test_library_workspace_serves_the_studio_graph_and_portable_seed(self):
        public = Path(__file__).resolve().parents[1] / "site/visual-studio/library"
        with studio() as server:
            for name in ("index.html", "graph.js", "library.css", "library.js", "model.js"):
                route = "/studio-library/" + ("" if name == "index.html" else name)
                with request(server, route) as response:
                    self.assertEqual(response.read(), (public / name).read_bytes())
            with request(server, "/guide/personal-library.json") as response:
                self.assertEqual(json.load(response)["rules"][0]["id"], "lend-copy")

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime required for catalogue exercise")
    def test_library_copy_preserves_loan_and_only_increases_available_inventory(self):
        root = Path(__file__).resolve().parents[1]
        script = """
          import fs from 'node:fs';
          const source = fs.readFileSync('site/visual-studio/library/model.js').toString('base64');
          const {buildLibrary} = await import('data:text/javascript;base64,' + source);
          const seed = JSON.parse(fs.readFileSync('site/guide/personal-library.json'));
          const cases = [];
          for (const returned of [false,true]) {
            for (const third of [false,true]) {
              cases.push(buildLibrary(seed,{lang:'en',returned,third}).model);
            }
          }
          console.log(JSON.stringify(cases));
        """
        raw = subprocess.check_output(["node", "--input-type=module", "-e", script], cwd=root)
        for i, model in enumerate(json.loads(raw)):
            returned, third = bool(i // 2), bool(i % 2)
            validate(model)
            copies = {p["id"]: p["expected"] for p in model["probes"] if p["id"].startswith("lend-copy-")}
            expected = {"lend-copy-a": "allow" if returned else "hold", "lend-copy-b": "allow"}
            if third:
                expected["lend-copy-c"] = "allow"
            self.assertEqual(copies, expected)
            self.assertEqual([e["target"] for e in model["edges"] if e["source"] == "loan-17"], ["copy-a"])
            self.assertEqual([e["target"] for e in model["edges"] if e["source"] == "copy-c"],
                             ["secret-garden"] if third else [])

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime required for catalogue exercise")
    def test_copy_c_circulation_and_duplicate_refusal(self):
        root = Path(__file__).resolve().parents[1]
        script = """
          import fs from 'node:fs';
          import assert from 'node:assert/strict';
          const source = fs.readFileSync('site/visual-studio/library/model.js').toString('base64');
          const {libraryOptions, buildLibrary, changeCopyCLoan} = await import('data:text/javascript;base64,' + source);
          const seed = JSON.parse(fs.readFileSync('site/guide/personal-library.json'));
          const state = libraryOptions('?copies=3');
          const snapshot = () => buildLibrary(seed, state).model;
          const states = [snapshot()];
          assert.deepEqual(changeCopyCLoan(state, 'lend'), {outcome:'lent', number:18});
          states.push(snapshot());
          assert.deepEqual(changeCopyCLoan(state, 'lend'), {outcome:'alreadyOpen', number:18});
          assert.deepEqual(snapshot(), states[1]);
          assert.deepEqual(changeCopyCLoan(state, 'return'), {outcome:'returned', number:18});
          states.push(snapshot());
          assert.deepEqual(changeCopyCLoan(state, 'lend'), {outcome:'lent', number:19});
          states.push(snapshot());
          assert.deepEqual(libraryOptions('?copies=3&cLoan=closed&cLoan=open'), state);
          assert.deepEqual(libraryOptions('?copies=2&cLoan=open').cLoans, []);
          assert.deepEqual(libraryOptions('?copies=3&cLoan=open&cLoan=open').cLoans, []);
          console.log(JSON.stringify(states));
        """
        raw = subprocess.check_output(["node", "--input-type=module", "-e", script], cwd=root)
        for model, loans, decision in zip(json.loads(raw), [[], [18], [18], [18, 19]],
                                          ["allow", "hold", "allow", "hold"]):
            validate(model)
            linked = [e["source"] for e in model["edges"] if e["target"] == "copy-c"]
            self.assertEqual(linked, [f"loan-{n}" for n in loans])
            probes = {p["id"]: p["expected"] for p in model["probes"]}
            self.assertEqual(probes["lend-copy-c"], decision)
            self.assertEqual(probes["lend-copy-a"], "hold")

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime required for catalogue exercise")
    def test_reader_is_bound_to_each_loan_and_survives_a_handoff(self):
        script = """
          import fs from 'node:fs';
          import assert from 'node:assert/strict';
          const source = fs.readFileSync('site/visual-studio/library/model.js').toString('base64');
          const {libraryOptions, buildLibrary, changeCopyCLoan} =
            await import('data:text/javascript;base64,' + source);
          const seed = JSON.parse(fs.readFileSync('site/guide/personal-library.json'));
          const state = libraryOptions('?copies=3');
          const graph = () => buildLibrary(seed, state);
          changeCopyCLoan(state, 'lend', 'anna');
          const active = graph();
          assert.equal(changeCopyCLoan(state, 'lend', 'luca').outcome, 'alreadyOpen');
          assert.deepEqual(graph(), active);
          changeCopyCLoan(state, 'return', 'luca');
          changeCopyCLoan(state, 'lend', 'luca');
          const url = new URLSearchParams({copies:'3'});
          for (const loan of state.cLoans) url.append('cLoan', loan);
          assert.deepEqual(libraryOptions(url), state);
          assert.deepEqual(graph().history, [
            {number:18,reader:'anna',status:'closed'}, {number:19,reader:'luca',status:'open'}]);
          const old = libraryOptions('?copies=3&cLoan=open');
          assert.equal(buildLibrary(seed,old).history[0].reader,null);
          changeCopyCLoan(state, 'return');
          changeCopyCLoan(state, 'lend', 'anna');
          console.log(JSON.stringify(graph().model));
        """
        raw = subprocess.check_output(["node", "--input-type=module", "-e", script],
                                      cwd=Path(__file__).resolve().parents[1])
        model = validate(json.loads(raw))
        self.assertEqual([n["id"] for n in model["nodes"] if n["id"].startswith("reader-")],
                         ["reader-anna", "reader-luca"])
        self.assertEqual([(e["source"], e["target"]) for e in model["edges"]
                          if e["source"].startswith("reader-")],
                         [("reader-anna", "loan-18"), ("reader-luca", "loan-19"), ("reader-anna", "loan-20")])

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime required for catalogue exercise")
    def test_library_reservation_grants_exclusive_pickup_and_preserves_history(self):
        script = """
          import fs from 'node:fs';
          import assert from 'node:assert/strict';
          const source = fs.readFileSync('site/visual-studio/library/model.js').toString('base64');
          const {libraryOptions, buildLibrary, changeCopyCLoan, reserveCopyC, reservationTokens} =
            await import('data:text/javascript;base64,' + source);
          const seed = JSON.parse(fs.readFileSync('site/guide/personal-library.json'));
          const state = libraryOptions('?copies=3&cLoan=open.anna');
          const graph = () => buildLibrary(seed, state);
          assert.equal(reserveCopyC(state,'anna').outcome,'ownLoan');
          assert.equal(reserveCopyC(state,'luca').outcome,'reserved');
          const waiting = graph();
          assert.equal(reserveCopyC(state,'sara').outcome,'alreadyReserved');
          assert.deepEqual(graph(),waiting);
          assert.equal(changeCopyCLoan(state,'lend','luca').outcome,'alreadyOpen');
          changeCopyCLoan(state,'return');
          const ready = graph();
          assert.equal(ready.ready.reader,'luca');
          assert.equal(changeCopyCLoan(state,'lend','sara').outcome,'priority');
          assert.deepEqual(graph(),ready);
          assert.deepEqual(state,libraryOptions('?copies=3&cLoan=closed.anna&hold=18.luca'));
          assert.equal(changeCopyCLoan(state,'lend','luca').outcome,'lent');
          const collected = graph();
          assert.deepEqual(collected.holds,[{number:18,reader:'luca',status:'fulfilled'}]);
          assert.equal(reserveCopyC(state,'sara').outcome,'reserved');
          assert.deepEqual(reservationTokens(state),['18.luca','19.sara']);
          changeCopyCLoan(state,'return');
          assert.equal(changeCopyCLoan(state,'lend','luca').outcome,'priority');
          assert.equal(changeCopyCLoan(state,'lend','sara').outcome,'lent');
          assert.deepEqual(graph().holds.map(h=>h.status),['fulfilled','fulfilled']);
          console.log(JSON.stringify([waiting.model,ready.model,collected.model,graph().model]));
        """
        raw = subprocess.check_output(["node", "--input-type=module", "-e", script],
                                      cwd=Path(__file__).resolve().parents[1])
        waiting, ready, collected, second = [validate(doc) for doc in json.loads(raw)]
        for doc, decision in ((waiting, "hold"), (ready, "allow")):
            probes = {p["id"]: p for p in doc["probes"]}
            self.assertEqual(probes["pickup-c-luca"]["expected"], decision)
            self.assertEqual(probes["pickup-c-sara"]["expected"], "hold")
            self.assertEqual(probes["lend-copy-c"]["expected"], "hold")
        for doc in (collected, second):
            edges = {(e["source"], e["target"]) for e in doc["edges"]}
            self.assertTrue({("reader-luca", "reservation-18"), ("reservation-18", "loan-18"),
                             ("reservation-18", "copy-c"), ("loan-19", "reservation-18")} <= edges)

    def test_sql_context_matches_adapter_and_rejects_stale_or_tampered_bundles(self):
        from examples.sql_benchmark.pilot import release_pair
        from ontograph.sql_context import project_sql_context

        with TemporaryDirectory() as work, studio() as server:
            pair = release_pair(Path(work) / "registry.sqlite")
            bundle = pair["current"]
            with request(server, "/examples/studio-orders.release.json") as response:
                self.assertEqual(json.load(response), bundle)
            columns = {n["label"] for n in bundle["payload"]["nodes"] if n["kind"] == "field"}
            for scope in (columns, columns - {"invoices.tax_cents"}, set()):
                body = {"bundle": bundle, "expected_release": bundle["release"], "allowed_columns": sorted(scope)}
                with request(server, "/api/sql-preview", body) as response:
                    preview = json.load(response)
                self.assertEqual(preview["context"], project_sql_context(bundle, bundle["release"], scope))
                excluded = {item["id"]: item for item in preview["excluded"]}
                if scope != columns:
                    self.assertIn("invoices.tax_cents", excluded["booked-revenue"]["missing"])
                with request(server, "/api/sql-preview", {"model": bundle["payload"], "allowed_columns": sorted(scope)}) as response:
                    draft = json.load(response)
                self.assertEqual(draft["mode"], "draft")
                self.assertNotIn("release", draft["context"])
                self.assertEqual(draft["context"]["terms"], preview["context"]["terms"])
            invalid = [dict(body, expected_release=pair["historical"]["release"]),
                       dict(body, allowed_columns="invoices.tax_cents"),
                       dict(body, model=bundle["payload"])]
            tampered = json.loads(json.dumps(bundle))
            tampered["payload"]["nodes"][0]["definition"] += " changed"
            for bad in [*invalid, dict(body, bundle=tampered)]:
                with self.assertRaises(HTTPError) as error:
                    request(server, "/api/sql-preview", bad)
                self.assertEqual(error.exception.code, 400)

    def test_regression_explorer_resolves_all_24_published_rows(self):
        import csv

        with studio() as server:
            with request(server, "/research/discovery-graph.json") as response:
                graph = json.load(response)
            with request(server, "/research/regressions.csv") as response:
                rows = list(csv.DictReader(response.read().decode().splitlines()))
        nodes = {n["id"]: n for n in graph["nodes"]}
        def targets(key, relation):
            return [nodes[e["to"]] for e in graph["edges"] if e["from"] == key and e["relation"] == relation]
        self.assertEqual(len(rows), 24)
        self.assertEqual({q["id"] for q in nodes.values() if q["kind"] == "Question"}, {r["id"] for r in rows})
        for i, row in enumerate(rows, 1):
            question = row["id"]
            observation, = targets(question, "hasObservation")
            self.assertEqual((observation["source_row"], observation["excerpt"]), (i, row["observation"]))
            family, = targets(observation["id"], "classifiedAs")
            self.assertEqual(family["kind"], "ObservationFamily")
            full, = targets(question, "revisedPhase1")
            self.assertEqual(full["label"], "Passed" if row["recovery_full_phase1"] == "True" else "Failed")
            self.assertEqual(bool(targets(question, "priorProposalPassedIsolatedReplay")), row["decimal_rescue"] == "True")

    def test_evidence_report_is_served_as_html_with_exact_length(self):
        with studio() as server, request(server, "/evidence-report") as response:
            html = response.read()
            self.assertEqual(response.headers.get_content_type(), "text/html")
            self.assertEqual(int(response.headers["Content-Length"]), len(html))
            self.assertIn(b"Aurora", html)

    def test_json_response_preserves_text_with_html_delimiters(self):
        model = example()
        model["purpose"] = "Compare A < B & C > D"
        with studio(document=model) as server:
            with request(server, "/api/bootstrap") as response:
                raw = response.read()
                self.assertNotIn(b"<", raw)
                self.assertEqual(json.loads(raw)["model"]["purpose"], model["purpose"])

    def test_json_downloads_escape_delimiters_and_preserve_json_values(self):
        model = example()
        model["nodes"][0]["label"] = "Dépôt <A> & B"
        with studio() as server:
            for fmt in ("json", "jsonld"):
                with request(server, "/api/export", {"format": fmt, "model": model}) as response:
                    self.assertTrue(response.headers["Content-Disposition"].startswith("attachment;"))
                    content = response.read()
                    self.assertNotIn(b"<", content)
                    self.assertNotIn(b"&", content)
                    self.assertIn("Dépôt <A> & B", json.dumps(json.loads(content), ensure_ascii=False))

    def test_landing_preserves_process_workbench_and_links_governance(self):
        with studio() as server:
            with request(server, "/") as response:
                self.assertEqual(response.url, server.url + "/processi/")
                html = response.read().decode()
                self.assertIn("functional-editor.js", html)
                self.assertIn("../governance?from=processi", html)
                self.assertIn("script-src 'self';", response.headers["Content-Security-Policy"])
            with request(server, "/processi/boot.js") as response:
                self.assertTrue(response.read())
            with request(server, "/governance") as response:
                self.assertIn(b'id="inspector"', response.read())
            with self.assertRaises(HTTPError) as hidden:
                request(server, "/processi/../../study.sqlite")
            self.assertEqual(hidden.exception.code, 404)

    def test_server_validates_comparison_and_returns_application_cases(self):
        with studio() as server:
            with request(server, "/api/bootstrap") as response:
                bootstrap = json.load(response)
                self.assertFalse(bootstrap["registry"])
            with request(server, "/api/validate", {"model": bootstrap["model"], "base": bootstrap["base"]}) as response:
                result = json.load(response)
            self.assertEqual(result["digest"], digest(example()))
            self.assertEqual(len(result["probes"]), 8)
            self.assertEqual(result["blockers"], [])
            self.assertIn("pms", result["impact"])
            self.assertIn(["rules", "evidence-present", "requires", "inspection"],
                          [item["path"] for item in result["diff"]["items"]])
            with request(server, "/api/demo") as response:
                demo = json.load(response)
            self.assertEqual(demo["drift"]["applications"][1]["state"], "mismatch")

    def test_basis_for_editor_is_bound_to_actual_assertions_and_their_evidence(self):
        model = example()
        index = next(i for i, e in enumerate(model["edges"]) if e["predicate"] == "dependsOn")
        edge = model["edges"][index]
        claim = {"id": "finance", "confidence": 0.7, "criticality": 4, "assessor": "Finance",
                 "asserted_at": model["effective_at"], "evidence": model["evidence"][0]["id"],
                 "rationale": "Finance confirms the mapping."}
        edge["assertions"] = [claim, dict(claim, id="pmo", stance="challenges", assessor="PMO", criticality=5)]
        with studio() as server:
            def details():
                with request(server, "/api/assertion-basis", {"model": model, "edge_index": index}) as response:
                    return json.load(response)
            initial = details()
            self.assertEqual(initial["resolution_state"], "unresolved_conflict")
            self.assertIsNone(initial["assessment"])
            edge["resolution"] = {"basis": initial["basis"], "reviewer": "steward", "selected": "finance",
                                  "rationale": "Review applies to the Finance process.", "resolved_at": model["effective_at"]}
            self.assertEqual(details()["resolution_state"], "resolved")
            claim["rationale"] = "New interpretation."
            self.assertEqual(details()["resolution_state"], "stale_resolution")
            for format_name in ("mermaid", "plantuml"):
                with request(server, "/api/export", {"model": model, "format": format_name}) as response:
                    self.assertIn("sandbox", response.headers["Content-Security-Policy"])
                    self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
                    self.assertTrue(response.headers["Content-Disposition"].startswith("attachment;"))
                    self.assertIn(b"stale_resolution", response.read())

    def test_weighted_impact_validates_the_draft_and_exports_the_edge_assessment(self):
        model = example()
        edge = next(e for e in model["edges"] if e["predicate"] == "dependsOn")
        edge["assessment"] = {"criticality": 5, "confidence": 0, "assessor": "Steward",
                              "evidence": model["evidence"][0]["id"], "rationale": "Synthetic dependency check."}
        with studio() as server:
            with request(server, "/api/weighted-impact", {"model": model, "node_id": edge["target"]}) as response:
                report = json.load(response)
            path = next(row for row in report["paths"] if row["nodes"] == [edge["target"], edge["source"]])
            self.assertEqual((path["criticality"], path["confidence"]), (5, 0))
            for format_name in ("mermaid", "plantuml"):
                with request(server, "/api/export", {"model": model, "format": format_name}) as response:
                    self.assertIn("sandbox", response.headers["Content-Security-Policy"])
                    self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
                    self.assertTrue(response.headers["Content-Disposition"].startswith("attachment;"))
                    self.assertIn(b"criticality 5/5", response.read())
            model["required_assessment_origins"] = [edge["target"]]
            with request(server, "/api/weighted-impact", {"model": model, "node_id": edge["target"]}) as response:
                required = json.load(response)
            self.assertTrue(required["required"])
            self.assertGreater(required["coverage"]["unassessed_edges"], 0)
            with request(server, "/api/validate", {"model": model}) as response:
                self.assertIn(required["assessment_issue"], json.load(response)["blockers"])
            edge["assessment"]["confidence"] = 3
            with self.assertRaises(HTTPError) as invalid:
                request(server, "/api/weighted-impact", {"model": model, "node_id": edge["target"]})
            self.assertEqual(invalid.exception.code, 400)

    def test_paired_trial_leaves_an_unmeasured_incumbent_open_and_rejects_false_withdrawal(self):
        with studio() as server:
            with request(server, "/api/pilot-example") as response:
                dossier = json.load(response)
            with request(server, "/api/pilot/assess", dossier) as response:
                assessment = json.load(response)
            self.assertEqual(assessment["scope"], "synthetic")
            self.assertEqual(assessment["dossier_sha256"], digest(dossier))
            self.assertEqual(assessment["decision"], "incomplete")
            self.assertEqual(dossier["arms"]["incumbent"]["outcomes"], [])

            outcomes = dossier["arms"]["ontograph"]["outcomes"]
            unreachable = next(item for item in outcomes if item["case_id"] == "withdrawal_unreachable")
            self.assertEqual(unreachable["verdict"], "unproven")
            unreachable["verdict"] = "withdrawal_verified"
            with request(server, "/api/pilot/assess", dossier) as response:
                self.assertEqual(json.load(response)["decision"], "reject")
            unreachable["instance"] += "-different"
            with self.assertRaises(HTTPError) as wrong_instance:
                request(server, "/api/pilot/assess", dossier)
            self.assertEqual(wrong_instance.exception.code, 400)

    def test_pilot_uses_complete_paired_effort_only_after_matching_results(self):
        with studio() as server:
            with request(server, "/api/pilot-example") as response:
                dossier = json.load(response)
            for case in dossier["cases"]:
                case["activations"]["incumbent"] = "incumbent-run"
            for arm, minutes in (("incumbent", 45), ("ontograph", 20)):
                dossier["arms"][arm]["effort"] = dict.fromkeys(dossier["arms"][arm]["effort"], minutes)
            dossier["arms"]["incumbent"]["outcomes"] = [
                {**item, "activation": "incumbent-run"} for item in dossier["arms"]["ontograph"]["outcomes"]
            ]
            with request(server, "/api/pilot/assess", dossier) as response:
                assessment = json.load(response)
            self.assertEqual(assessment["decision"], "ontograph-lower-effort")
            self.assertEqual(assessment["effort"]["delta_minutes"], 100)
            dossier["scope"] = "customer"
            with self.assertRaises(HTTPError) as synthetic_relabel:
                request(server, "/api/pilot/assess", dossier)
            self.assertEqual(synthetic_relabel.exception.code, 400)

    def test_policywatcher_intake_returns_a_review_draft_and_rejects_withheld_source(self):
        change_id = "11111111-1111-4111-8111-111111111111"
        packet = {
            "schema": PW_SCHEMA, "schemaVersion": "1.1.0", "publicationGate": "published",
            "sourceConfidence": {"state": "verified-retrieval", "publicSnapshotEvidence": True},
            "snapshots": {"current": {"sha256": "b" * 64, "capturedAt": NOW}},
            "changeId": change_id, "contentDigest": "a" * 64,
            "changeUrl": "https://policywatcher.online/change/" + change_id,
        }
        with studio() as server:
            with request(server, "/api/policywatcher-draft", {"packet": packet, "excerpt": "Synthetic clause."}) as response:
                evidence = json.load(response)["evidence"]
            self.assertEqual(evidence["status"], "insufficient")
            self.assertEqual(evidence["upstream"]["id"], change_id)
            with self.assertRaises(HTTPError) as too_late:
                request(server, "/api/policywatcher-draft", {"packet": packet, "excerpt": "Synthetic clause.",
                                                            "effective_at": "2025-01-01T00:00:00Z"})
            self.assertEqual(too_late.exception.code, 400)
            invalid = json.dumps(packet).replace('"published"', '"published", "publicationGate": "published"')
            with self.assertRaises(HTTPError) as duplicate:
                request(server, "/api/policywatcher-draft", {"packet": invalid, "excerpt": "Synthetic clause."})
            self.assertEqual(duplicate.exception.code, 400)
            packet["publicationGate"] = "withheld"
            with self.assertRaises(HTTPError) as withheld:
                request(server, "/api/policywatcher-draft", {"packet": packet, "excerpt": "Synthetic clause."})
            self.assertEqual(withheld.exception.code, 400)

    def test_nested_diff_and_id_alignment(self):
        before, after = example(), example()
        after["nodes"].reverse()
        after["evidence"][0]["status"] = "insufficient"
        output = changes(before, after)
        self.assertEqual(output, {"items": [{"path": ["evidence", "diligence-rule", "status"],
                                            "op": "replace", "before": "confirmed", "after": "insufficient"}],
                                  "total": 1})
        self.assertTrue(inspect({"model": after})["blockers"])

    def test_workbook_upload_and_export_bundle_use_frozen_source(self):
        model = example()
        with studio() as server:
            with request(server, "/api/export", {"model": model, "format": "zip"}) as response:
                with ZipFile(BytesIO(response.read())) as archive:
                    self.assertEqual(json.loads(archive.read("model.json")), model)
                    self.assertIn("graph.jsonld", archive.namelist())
                    self.assertIn(b"flowchart LR", archive.read("graph.mmd"))
                    workbook = archive.read("model.xlsx")
            with request(server, "/api/import-workbook",
                         headers={"Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
                         binary=workbook) as response:
                self.assertEqual(json.load(response)["model"], model)

    def test_cross_origin_and_invalid_model_are_rejected(self):
        with studio() as server:
            with self.assertRaises(HTTPError) as not_local:
                request(server, "/api/validate", {"model": example()}, headers={"Origin": "https://other.example"})
            self.assertEqual(not_local.exception.code, 403)
            with self.assertRaises(HTTPError) as invalid:
                request(server, "/api/validate", {"model": {"format": "not-a-model"}})
            self.assertEqual(invalid.exception.code, 400)

    def test_registry_operations_use_existing_authority(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "local.sqlite"
            registry = Registry(path, clock=lambda: NOW)
            tokens = prepare(registry)
            with studio(path) as server:
                command = {"action": "propose", "arguments": {"payload": example(), "base": 0,
                           "reviewers": ["steward"], "quorum": 1, "reason": "Studio candidate"}}
                with self.assertRaises(HTTPError) as missing_token:
                    request(server, "/api/registry", command)
                self.assertEqual(missing_token.exception.code, 400)
                headers = {"Authorization": "Bearer " + tokens["author"]}
                with request(server, "/api/registry", command, headers) as response:
                    candidate = json.load(response)["result"]
                with self.assertRaises(HTTPError) as wrong_role:
                    request(server, "/api/registry", {"action": "publish", "arguments": {
                        "release_id": candidate, "expected_head": 0,
                    }}, headers)
                self.assertEqual(wrong_role.exception.code, 400)
