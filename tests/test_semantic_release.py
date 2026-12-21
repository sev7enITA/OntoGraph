# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import asyncio
import json
import os
import shutil
import subprocess
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from ontograph.aurora import NOW, example, prepare, run
from ontograph.model import Rejected, digest, jsonld
from ontograph.semantic import aurora_review, graph_from_text, import_rdf, query_release, semantic_review
from ontograph.store import Registry
from test_studio import request, studio

SHAPE = """
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
<urn:shape:label> a sh:NodeShape ;
  sh:targetNode <urn:ontograph:aurora-21:node:building> ;
  sh:property [ sh:path skos:prefLabel ; sh:minCount 1 ] .
"""
VOCABULARY = """
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
<urn:asset:room> a skos:Concept ; skos:prefLabel "Room" ; skos:broader <urn:asset:floor> .
<urn:asset:floor> a skos:Concept ; skos:prefLabel "Floor" .
"""


class RegistryFixture:
    def setup_registry(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "registry.sqlite"
        self.registry = Registry(self.path, clock=lambda: NOW)
        self.tokens = prepare(self.registry)

    def propose(self, **options):
        return self.registry.propose(self.tokens["author"], example(), 0, ["owner"], 1,
                                     "Review scenario", **options)

    def approve(self, release):
        self.registry.review(self.tokens["owner"], release, "approve", "Reviewed bound release")


@unittest.skipUnless(shutil.which("node"), "requires a JavaScript runtime")
class SemanticStudioScriptTests(unittest.TestCase):
    def test_browser_modules_parse_as_javascript(self):
        web = Path(__file__).resolve().parents[1] / "ontograph" / "web"
        for name in ("studio.js", "semantic-studio.js"):
            with self.subTest(name=name):
                subprocess.run(["node", "--input-type=module", "--check"], input=(web / name).read_bytes(),
                               capture_output=True, check=True)


@unittest.skipUnless(all(find_spec(name) for name in ("rdflib", "pyshacl", "owlrl")), "requires RDF extra")
class SemanticReleaseTests(RegistryFixture, unittest.TestCase):
    def setUp(self):
        self.setup_registry()

    def test_synthetic_aurora_reports_inference_and_separate_operational_observations(self):
        data = aurora_review()
        self.assertIn("pms", data["review"]["affected_applications"])
        self.assertIn("pms-exception", data["review"]["probes_to_rerun"])
        self.assertTrue(any("pms-unit" in triple and "building-record" in triple
                            for triple in data["review"]["inferred"]["added"]))
        self.assertTrue(data["asserted_shape_check"]["conforms"])
        self.assertFalse(data["rdfs_shape_check"]["conforms"])
        recorded = run()
        self.assertTrue(any(app["state"] == "unproven" for app in recorded["unreachable"]["applications"]))

    def test_blank_node_renaming_and_atomically_bound_reports(self):
        model = example()
        base = "<urn:seed:a> <urn:seed:p> [ <urn:seed:q> <urn:seed:b> ] ."
        draft = "_:note <urn:seed:q> <urn:seed:b> . <urn:seed:a> <urn:seed:p> _:note ."
        report = semantic_review(model, model, base_axioms=base, draft_axioms=draft)
        self.assertEqual(report["asserted"]["added_count"], 0)
        self.assertEqual(report["inferred"]["removed_count"], 0)
        self.assertEqual(report, semantic_review(model, model, base_axioms=base, draft_axioms=draft))

    def test_removed_assertion_can_remain_entailed(self):
        axioms = """
        @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
        <urn:seed:A> rdfs:subClassOf <urn:seed:B> .
        <urn:seed:instance> a <urn:seed:A> .
        """
        left = axioms + "<urn:seed:instance> a <urn:seed:B> ."
        report = semantic_review(example(), example(), base_axioms=left, draft_axioms=axioms)
        self.assertEqual(report["asserted"]["removed_count"], 1)
        self.assertEqual(report["inferred"]["removed_count"], 0)
        self.assertEqual(report["assertion_transitions"]["still_entailed_count"], 1)

    def test_owl_rl_entailment_beyond_rdfs(self):
        common = ("@prefix owl: <http://www.w3.org/2002/07/owl#> . "
                  "<urn:seed:instance> a <urn:seed:A> . ")
        update = common + "<urn:seed:A> owl:equivalentClass <urn:seed:B> ."
        for profile in ("rdfs", "owl-rl"):
            with self.subTest(profile=profile):
                result = semantic_review(example(), example(), profile, base_axioms=common, draft_axioms=update)
                actual = any("<urn:seed:instance>" in triple and "<urn:seed:B>" in triple
                             for triple in result["inferred"]["added"])
                self.assertEqual(actual, profile == "owl-rl")

    def test_shacl_gate_before_approval_and_at_activation(self):
        invalid = self.propose(semantic_shapes=SHAPE.replace("sh:minCount 1", "sh:minCount 2"))
        self.assertFalse(self.registry.semantic_status(self.tokens["owner"], invalid)["shacl"]["conforms"])
        with self.assertRaisesRegex(Rejected, "SHACL"):
            self.approve(invalid)
        valid = self.propose(semantic_shapes=SHAPE)
        self.approve(valid)
        report = self.registry.semantic_status(self.tokens["owner"], valid)["shacl"]
        with patch("ontograph.semantic.validate_release_shapes", return_value={**report, "engine": "changed"}):
            with self.assertRaisesRegex(Rejected, "frozen"):
                self.registry.publish(self.tokens["publisher"], valid, 0)
        activation = self.registry.publish(self.tokens["publisher"], valid, 0)
        event = next(evt for evt in self.registry.events(self.tokens["auditor"]) if evt["seq"] == activation)
        self.assertEqual(event["payload"]["shacl_report_sha256"], digest(report))
        active = self.registry.semantic_review(self.tokens["owner"], example())
        self.assertEqual(active["baseline_release"], valid)

    def test_empty_focus_graph_and_reasoning_scope_are_explicit(self):
        no_target = SHAPE.replace(
            "sh:targetNode <urn:ontograph:aurora-21:node:building>",
            "sh:targetClass <urn:asset:unknown-class>",
        )
        with self.assertRaisesRegex(Rejected, "no focus nodes"):
            self.propose(semantic_shapes=no_target)

        shape = """
        @prefix sh: <http://www.w3.org/ns/shacl#> .
        <urn:shape:scope> a sh:NodeShape ;
          sh:targetNode <urn:ontograph:aurora-21:node:pms-unit> ;
          sh:not [ sh:class <urn:ontograph:aurora-21:node:building-record> ] .
        """
        axioms = """
        @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
        <urn:ontograph:aurora-21:node:pms-unit> <urn:asset:hasDossier> <urn:asset:unit> .
        <urn:asset:hasDossier> rdfs:domain <urn:ontograph:aurora-21:node:building-record> .
        """
        asserted = self.propose(semantic_shapes=shape, semantic_axioms=axioms)
        inferred = self.propose(semantic_shapes=shape, semantic_axioms=axioms + axioms, semantic_profile="rdfs")
        self.assertNotEqual(asserted, inferred)
        self.assertTrue(self.registry.semantic_status(self.tokens["owner"], asserted)["shacl"]["conforms"])
        after = self.registry.semantic_status(self.tokens["owner"], inferred)["shacl"]
        self.assertFalse(after["conforms"])
        self.assertEqual((after["evaluated_targets"], after["result_count"]), (1, 1))

    def test_shacl_blank_node_path_report_replays_and_preview_uses_closure(self):
        shapes = """
        @prefix sh: <http://www.w3.org/ns/shacl#> .
        <urn:shape:path> a sh:NodeShape ; sh:targetNode <urn:seed:person> ;
          sh:property [ sh:path [ sh:inversePath <urn:seed:mentions> ] ; sh:minCount 1 ] .
        """
        draft = example()
        first = semantic_review(draft, draft, shapes=shapes)
        self.assertFalse(first["shacl"]["conforms"])
        self.assertEqual(first, semantic_review(draft, draft, shapes=shapes))
        case = aurora_review()
        self.assertFalse(case["rdfs_shape_check"]["conforms"])
        direct = semantic_review(draft, draft, shapes=shapes, draft_axioms=(
            "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> . "
            "<urn:seed:source> <urn:seed:refers> <urn:seed:person> . "
            "<urn:seed:refers> rdfs:subPropertyOf <urn:seed:mentions> ."))
        self.assertTrue(direct["shacl"]["conforms"])

    def test_rdf_import_is_deterministic_and_rejects_remote_context_and_unconfirmed_publish(self):
        model = example()
        first = import_rdf(model, VOCABULARY, "turtle", "2026-11-25T13:00:00Z")
        second = import_rdf(model, VOCABULARY, "turtle", "2026-11-25T13:00:00Z")
        self.assertEqual(first, second)
        self.assertEqual(len(first["mapping"]), 2)
        self.assertEqual(first["unmapped_triple_count"], 0)
        self.assertEqual(first["model"]["edges"][-1]["assessment"]["evidence"], first["evidence_id"])
        self.assertEqual(first["model"]["evidence"][-1]["status"], "insufficient")
        node = next(row for row in first["model"]["nodes"] if row["label"] == "Room")
        self.assertEqual(node["rdf_source"], {"evidence": first["evidence_id"], "iri": "urn:asset:room"})
        portable = jsonld(first["model"], first["model"]["domain"], "preview")["@graph"]
        exported = next(row for row in portable if row["@id"].endswith(node["id"]))
        self.assertIn("prov:wasDerivedFrom", exported)
        with self.assertRaisesRegex(Rejected, "Invalid JSON-LD"):
            graph_from_text('{"@context":', "json-ld")
        with self.assertRaisesRegex(Rejected, "inline"):
            graph_from_text('{"@context":"https://example.invalid/context","@id":"urn:x"}', "json-ld")
        candidate = self.registry.propose(self.tokens["author"], first["model"], 0, ["owner"], 1, "RDF import")
        self.approve(candidate)
        with self.assertRaisesRegex(Rejected, "evidence"):
            self.registry.publish(self.tokens["publisher"], candidate, 0)

    def test_studio_routes_and_read_only_sparql(self):
        release = self.propose()
        bundle = self.registry.export(self.tokens["owner"], release)
        for query in ("SELECT * FROM <https://example.invalid/data> WHERE { ?s ?p ?o }",
                      "SELECT * WHERE { SERVICE <https://example.invalid/sparql> { ?s ?p ?o } }"):
            with self.assertRaisesRegex(Rejected, "external"):
                query_release(bundle, release, query)
        with self.assertRaisesRegex(Rejected, "Unexpected release"):
            query_release(bundle, "0" * 64, "ASK { ?s ?p ?o }")
        with studio() as server:
            with request(server, "/semantic-studio.js") as response:
                self.assertIn(b"Semantic release review", response.read())
            with request(server, "/api/semantic-review", {"base": example(1), "draft": example()}) as response:
                self.assertIsNotNone(json.load(response)["report_sha256"])
            data = {"bundle": bundle, "release": release, "query": "ASK { ?s ?p ?o }"}
            with request(server, "/api/semantic-query", data) as response:
                self.assertTrue(json.load(response)["answer"])


@unittest.skipUnless(find_spec("mcp"), "requires MCP extra")
class SemanticMCPTests(RegistryFixture, unittest.TestCase):
    def setUp(self):
        self.setup_registry()

    def test_stdio_is_scoped_to_consumer_pin_columns_and_current_activation(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        release = self.propose()
        self.approve(release)
        activation = self.registry.publish(self.tokens["publisher"], release, 0)
        with self.assertRaisesRegex(Rejected, "Role"):
            self.registry.set_consumer_columns(self.tokens["crm"], "crm", ["PMS.unit"])
        self.registry.set_consumer_columns(self.tokens["admin"], "crm", ["CRM.property"])
        params = StdioServerParameters(command=sys.executable,
                                       args=["-m", "ontograph", "mcp", str(self.path), "--release", release,
                                             "--column", "CRM.property", "--column", "PMS.unit"],
                                       env={**os.environ, "ONTOGRAPH_TOKEN": self.tokens["crm"]})

        async def exercise():
            async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
                await session.initialize()
                capabilities = await session.list_tools()
                self.assertEqual({tool.name for tool in capabilities.tools},
                                 {"release_info", "consumer_rules", "sql_glossary"})
                self.assertTrue(all(tool.annotations.readOnlyHint for tool in capabilities.tools))
                rules = await session.call_tool("consumer_rules", {})
                self.assertFalse(rules.isError, rules.content)
                self.assertEqual(rules.structuredContent["application"], "crm")
                self.assertNotIn("evidence", rules.structuredContent["rules"][0])
                scoped = await session.call_tool("sql_glossary", {"requested_columns": ["CRM.property"]})
                self.assertEqual([item["term"] for item in scoped.structuredContent["terms"]], ["Building"])
                blocked = await session.call_tool("sql_glossary", {"requested_columns": ["PMS.unit"]})
                self.assertTrue(blocked.isError)
                self.assertIn("registered consumer scope", str(blocked.content))
                self.registry.set_consumer_columns(self.tokens["admin"], "crm", [])
                denied_after_revoke = await session.call_tool("sql_glossary", {"requested_columns": ["CRM.property"]})
                self.assertTrue(denied_after_revoke.isError)
                self.registry.withdraw(self.tokens["supervisor"], activation, "Inspect withdrawal")
                self.assertTrue((await session.call_tool("release_info", {})).isError)

        asyncio.run(exercise())
