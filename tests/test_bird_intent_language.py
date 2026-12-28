# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import json
import sqlite3
import unicodedata
import unittest
from contextlib import closing

from examples.sql_benchmark.bird_contract_agent import run_recovery_contract
from examples.sql_benchmark.bird_intent import decide_intent, scoped_catalog
from examples.sql_benchmark.bird_intent_language import ground_language
from examples.sql_benchmark.bird_interact import physical_columns
from examples.sql_benchmark.bird_plan_sql import build_plan_catalog
from examples.sql_benchmark.bird_zero_shot import paid_columns
from ontograph.model import digest
from test_bird_intent import COSTS, DDL, DESTINATION, ORIGIN, PAID, SCHEMA_TOOLS, grouped


QUERIES = {
    "shipping": {
        "en": "Return each shipping region and its total volume. Include the NULL group.",
        "it": "Restituisci il volume totale per ogni regione di spedizione. Includi il gruppo NULL.",
        "fr": "Donnez le volume total pour chaque région de livraison. Incluez le groupe NULL.",
    },
    "residence": {
        "en": "Return each residence region and its total volume. Include the NULL group.",
        "it": "Restituisci il volume totale per ogni regione di residenza. Includi il gruppo NULL.",
        "fr": "Donnez le volume total pour chaque région de résidence. Incluez le groupe NULL.",
    },
    "delivered": {
        "en": "Return total volume where delivered date is on or after 2026-03-01.",
        "it": "Restituisci il volume totale con data di consegna dal 2026-03-01 incluso.",
        "fr": "Donnez le volume total si la date de livraison est le 2026-03-01 ou après.",
    },
    "created": {
        "en": "Return total volume where created date is on or after 2026-03-01.",
        "it": "Restituisci il volume totale con data di creazione dal 2026-03-01 incluso.",
        "fr": "Donnez le volume total si la date de création est le 2026-03-01 ou après.",
    },
    "region-ambiguous": {
        "en": "Return total volume by region.",
        "it": "Restituisci il volume totale per regione.",
        "fr": "Donnez le volume total par région.",
    },
    "date-role-ambiguous": {
        "en": "Return total volume on or after 2026-03-01.",
        "it": "Restituisci il volume totale a partire dal 2026-03-01 incluso.",
        "fr": "Donnez le volume total à partir du 2026-03-01 inclus.",
    },
}
CREATED = "consignments.created_date"
DELIVERED = "consignments.delivered_date"
ROWS = [(1, "east", "east", 5, "2026-02-28", "2026-03-01"), (2, "east", "east", 5, "2026-03-01", "2026-03-01"),
        (3, "east", "west", 8, "2026-03-01", None), (4, None, "west", 9, "2026-02-27", "2026-02-27"),
        (5, "east", None, 4, "2026-03-02", "2026-03-02")]
EXPECTED = {
    "shipping": {("east", 10), ("west", 17), (None, 4)}, "residence": {("east", 22), (None, 9)},
    "delivered": {(14,)}, "created": {(17,)},
}


def date_plan(reference, value="2026-03-01"):
    return {"project": [{"name": "volume", "expr": ["sum", "consignments.volume"]}],
            "where": [["ge", reference, value]]}


class MultilingualIntentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.catalog = build_plan_catalog(DDL, PAID)
        self.columns = paid_columns(PAID, DDL)

    async def episode(self, question, plan, glossary=None):
        state = {"user_query": question, "current_phase": 1, "initial_budget": 6, "budget_remaining": 6}
        record = {"glossary": glossary or {"release": "a" * 64, "terms": []},
                  "column_meanings_sha256": digest(PAID), "physical_columns": tuple(physical_columns(DDL).values())}
        metadata = dict(zip(SCHEMA_TOOLS, (DDL, json.dumps(PAID), "[]"), strict=True))
        reads, proposals, submitted = [], [], []

        async def tool(action, args):
            reads.append(action)
            state["budget_remaining"] -= COSTS[action]
            if action == "submit_sql":
                submitted.append(args["sql"])
                state["task_done"] = True
                return "Captured for independent grading"
            return metadata[action]

        async def complete(_system, prompt):
            proposals.append(json.loads(prompt.split("\n", 1)[1]))
            return json.dumps({"action": "SUBMIT", "value": plan})

        await run_recovery_contract(state, record, tool, complete, tool_costs=COSTS, p1_plan_first=True,
                                    p1_deterministic_plan=True, p1_plan_fallback=True, p1_intent_profile="contrastive")
        self.assertEqual(len(proposals), 1)
        self.assertEqual([*SCHEMA_TOOLS, *(["submit_sql"] if submitted else [])], reads)
        return state["p1_intent"], proposals[0], submitted

    async def test_same_six_cases_and_corrected_first_sql_in_three_languages(self):
        right_wrong = {"shipping": (grouped(DESTINATION), grouped(ORIGIN)),
                       "residence": (grouped(ORIGIN), grouped(DESTINATION)),
                       "delivered": (date_plan(DELIVERED), date_plan(CREATED)),
                       "created": (date_plan(CREATED), date_plan(DELIVERED))}
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute(DDL)
            db.executemany("INSERT INTO consignments VALUES (?, ?, ?, ?, ?, ?)", ROWS)
            for case, (correct, wrong) in right_wrong.items():
                sql = None
                for locale, question in QUERIES[case].items():
                    with self.subTest(case=case, locale=locale):
                        audit, prompt, kept = await self.episode(question, correct)
                        self.assertEqual("explicit_primary", audit["contrast"])
                        corrected, same_prompt, revised = await self.episode(question, wrong)
                        self.assertEqual(prompt, same_prompt)
                        self.assertEqual("explicit_rival", corrected["contrast"])
                        self.assertEqual(kept, revised)
                        self.assertEqual(EXPECTED[case], set(db.execute(kept[0])))
                        self.assertEqual(sql or kept, kept)
                        sql = kept
                        if locale != "en":
                            start, end = corrected["rival"]["request_span"]
                            self.assertEqual(question[start:end], corrected["rival"]["language_evidence"]["text"])
                            self.assertTrue(prompt["request_field_bindings"])
            for case, proposal in (("region-ambiguous", grouped(ORIGIN)), ("date-role-ambiguous", date_plan(CREATED))):
                for locale, question in QUERIES[case].items():
                    with self.subTest(case=case, locale=locale):
                        audit, _, sent = await self.episode(question, proposal)
                        self.assertFalse(sent)
                        self.assertEqual("material_binding_ambiguous", audit["contrast"])

    async def test_accents_apostrophes_mixed_language_and_unknown_numeric_date(self):
        for question in ("Return total volume per regione di spedizione.",
                         unicodedata.normalize("NFD", "Volume total par région d’expédition."),
                         "Volume total par région d'expédition."):
            audit, _, sent = await self.episode(question, grouped(ORIGIN))
            self.assertEqual("explicit_rival", audit["contrast"])
            self.assertIn('"shipping_region"', sent[0])
        for question in ("Volume where delivered date is on or after 03/04/2026.",
                         "Volume con data di consegna a partire dal 03/04/2026.",
                         "Volume dont la date de livraison commence le 03/04/2026."):
            audit, _, sent = await self.episode(question, date_plan(DELIVERED, "03/04/2026"))
            self.assertEqual("ambiguous_date_literal", audit["reason"])
            self.assertFalse(sent)

    async def test_local_date_role_and_inclusive_boundary_are_explicit_obligations(self):
        for locale in ("it", "fr"):
            question = QUERIES["delivered"][locale]
            dropped = date_plan(DELIVERED)
            del dropped["where"]
            dropped["group"] = [DELIVERED]
            audit, prompt, sent = await self.episode(question, dropped)
            self.assertEqual({"field": DELIVERED, "operator": "ge", "value": "2026-03-01"},
                             {key: value for key, value in prompt["request_date_comparison"].items() if key != "span"})
            self.assertEqual("request_date_comparison_missing", audit["reason"])
            self.assertFalse(sent)
            boundary = date_plan(DELIVERED)
            boundary["where"][0][0] = "gt"
            audit, _, sent = await self.episode(question, boundary)
            self.assertEqual("request_date_comparison_missing", audit["reason"])
            self.assertFalse(sent)

    async def test_negation_quotes_and_local_width_do_not_authorize_wrong_sql(self):
        for question in ("Raggruppa per regione, ma non per regione di spedizione.",
                         "Volume par région, pas par région de livraison.", "Volume par région, texte «région de livraison»."):
            audit, _, sent = await self.episode(question, grouped(ORIGIN))
            self.assertEqual("material_binding_ambiguous", audit["contrast"])
            self.assertFalse(sent)
        for question in ("Restituisci esattamente 3 colonne per ogni regione di residenza.",
                         "Donnez exactement 3 colonnes pour chaque région de résidence."):
            audit, prompt, sent = await self.episode(question, grouped(ORIGIN))
            self.assertEqual(3, prompt["zero_shot_contract"]["explicit_width"])
            self.assertEqual("request_mismatch", audit["reason"])
            self.assertFalse(sent)

    def test_pinned_aliases_use_concept_id_and_exclude_missing_or_ambiguous_grants(self):
        def term(ident, label, reference):
            return {"id": ident, "term": label, "definition": "A scoped field role", "aliases": ["zone finale"],
                    "columns": [reference]}

        shipping = term("shipment_region", "Shipping region", DESTINATION)
        residence = term("resident_region", "Residence region", ORIGIN)
        glossary = {"release": "b" * 64, "terms": [shipping]}
        language = ground_language("Donnez le volume par zone finale.", self.catalog, glossary)
        verdict = decide_intent("contrastive", grouped(ORIGIN), "Donnez le volume par zone finale.", self.catalog,
                                [], self.columns, language=language)
        self.assertEqual("explicit_rival", verdict.audit["contrast"])
        self.assertEqual("shipment_region", verdict.audit["rival"]["language_evidence"]["concept"])
        denied = scoped_catalog(self.catalog, [ORIGIN])
        self.assertFalse(ground_language("zone finale", denied, glossary).prompt_hints())
        shared = ground_language("zone finale", self.catalog, {**glossary, "terms": [shipping, residence]})
        self.assertEqual({"related"}, {value["status"] for value in shared.bindings.values()})

    def test_delivery_is_not_an_alias_for_shipment_origin(self):
        paid = {**PAID, "demo|consignments|shipping_region": "Region the consignment ships from"}
        local = build_plan_catalog(DDL, paid)
        request = "Donnez le volume par région de livraison."
        evidence = ground_language(request, local)
        self.assertEqual("related", evidence.bindings[DESTINATION]["status"])
        verdict = decide_intent("contrastive", grouped(ORIGIN), request, local, [], self.columns, language=evidence)
        self.assertIsNone(verdict.sql)

    async def test_localization_does_not_change_category_literals(self):
        plan = {"project": [{"name": "volume", "expr": ["sum", "consignments.volume"]}],
                "where": [["eq", DESTINATION, "east"]]}
        audit, _, sql = await self.episode("Calcola il volume per regione di spedizione uguale a 'east'.", plan)
        self.assertEqual("explicit_primary", audit["contrast"])
        self.assertIn(" = 'east'", sql[0])
        plan["where"][0][2] = "east"
        audit, _, sql = await self.episode("Calcola il volume per regione di spedizione uguale a 'est'.", plan)
        self.assertEqual("unsupported_or_unbound_plan", audit["reason"])
        self.assertFalse(sql)
        plan["where"] = [["gt", "consignments.volume", 3]]
        audit, _, sql = await self.episode("Calcola il volume dove il volume supera 3,5.", plan)
        self.assertEqual("partial_localized_numeric_literal", audit["reason"])
        self.assertFalse(sql)
