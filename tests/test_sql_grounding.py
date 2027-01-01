# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import json
from pathlib import Path
import unittest

from ontograph.sql_context import project_sql_context
from ontograph.sql_grounding import SQLDefinition, SQLField, ground_scoped_sql_request, ground_sql_request


class SQLGroundingTests(unittest.TestCase):
    def test_exact_metric_and_its_dependency_are_distinct_from_a_classification(self):
        definitions = (
            SQLDefinition("Shipment Fill Rate (SFR)", "Accepted Units divided by Requested Units."),
            SQLDefinition("Accepted Units", "Units shipped and accepted by the customer."),
            SQLDefinition("Shipment Fill Rate Class", "SFR above 0.9 is classified as High."),
        )
        result = ground_sql_request("Return Shipment Fill Rate for each route.", definitions, ())
        self.assertEqual([(i["title"], i["match"]) for i in result["definitions"]], [
            ("Shipment Fill Rate (SFR)", "named_in_request"), ("Accepted Units", "mentioned_in_definition"),
        ])
        self.assertEqual(result["related_titles"], ["Shipment Fill Rate Class"])

    def test_related_and_conflicting_sources_do_not_become_contract_facts(self):
        sources = (SQLDefinition("Energy Sustainability Grade", "Classifies a rating into color bins."),
                   SQLDefinition("Energy Sustainability Grade", "Classifies a rating as pass or fail."))
        for request in ("Give me the sustainability rating", "What is the Energy Sustainability Grade?"):
            with self.subTest(request=request):
                result = ground_sql_request(request, sources, ())
                self.assertNotIn("definitions", result)
                self.assertEqual(result["related_titles"], ["Energy Sustainability Grade"])

    def test_physical_path_and_unit_survive_evidence_selection(self):
        paths = (SQLField("DeviceStats", "Telemetry", "REAL. Conversion efficiency percentage.",
                          ("PowerState", "ConversionEffPct")),
                 SQLField("DeviceStats", "Telemetry", "TEXT. Firmware build.", ("Software", "Version")))
        result = ground_sql_request("Return conversion efficiency for each device", (), paths)
        self.assertEqual(result["field_candidates"][0], {
            "relation": "DeviceStats", "column": "Telemetry", "json_path": ("PowerState", "ConversionEffPct"),
            "meaning": "REAL. Conversion efficiency percentage.",
        })
        self.assertEqual(ground_sql_request("Return conversion efficiency for each device", (), ()), {})

    def test_scoped_glossary_links_a_registered_alias_to_existing_fields(self):
        context = {"release": "pinned", "effective_at": "2026-01-01", "terms": [
            {"id": "net", "term": "Recognized Revenue", "aliases": ["Net Sales"],
             "definition": "Recognized transaction revenue after returns.",
             "columns": ["orders.net", "restricted.charge"]},
        ]}
        result = ground_scoped_sql_request("Show net sales", context, iter([SQLField("orders", "net", "Net sales dollars")]))
        self.assertEqual(result["release"], "pinned")
        self.assertEqual(result["definitions"][0]["mapped_columns"], ["orders.net"])
        self.assertEqual(result["definitions"][0]["match"], "named_in_request")

    def test_pinned_release_withholds_a_definition_when_its_grant_is_incomplete(self):
        fixture = Path(__file__).resolve().parents[1] / "examples/sql_benchmark/studio-orders.release.json"
        bundle = json.loads(fixture.read_bytes())
        fields = (SQLField("invoices", "gross_cents", "Invoice gross amount in cents"),
                  SQLField("invoices", "tax_cents", "Invoice tax in cents"),
                  SQLField("invoices", "status", "Whether the invoice is draft or posted"))
        granted = {f"{field.relation}.{field.column}" for field in fields}
        allowed = project_sql_context(bundle, bundle["release"], granted)
        result = ground_scoped_sql_request("Show BR for posted invoices", allowed, fields)
        self.assertEqual(result["definitions"][0]["title"], "Booked revenue")
        self.assertEqual(result["definitions"][0]["mapped_columns"], sorted(granted))
        restricted = project_sql_context(bundle, bundle["release"], granted - {"invoices.tax_cents"})
        result = ground_scoped_sql_request("Show BR for posted invoices", restricted, fields[::2])
        self.assertNotIn("definitions", result)
