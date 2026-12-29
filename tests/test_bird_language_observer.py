# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

from contextlib import closing
import json
import sqlite3
import unicodedata
import unittest

from examples.sql_benchmark.bird_contract_agent import run_recovery_contract
from examples.sql_benchmark.bird_interact import physical_columns
from examples.sql_benchmark.bird_language_observer import observe_request_language
from ontograph.model import digest


MONOLINGUAL = {
    "en": (
        "List each locker that has a missing deposit.",
        "Which tickets remain open after the review?",
        "Return the account reference for every unmatched payment.",
        "Show only the invoices issued before last Monday.",
        "Count the rows with a recorded expiry date.",
        "How many radars are still running?",
    ),
    "it": (
        "Elenca le spedizioni senza peso dichiarato.",
        "Quanti abbonamenti rimangono attivi dopo il rinnovo?",
        "Restituisci un saldo per ogni tessera includendo le tessere inattive.",
        "Mostra il distretto di ciascuna stazione dopo il collaudo.",
        "Confronta tutte le fatture di ciascun reparto.",
        "Quali sono le rilevazioni senza scadenza?",
    ),
    "fr": (
        "Affichez le registre puis gardez uniquement les dossiers actifs.",
        "Combien de balises restent allumées après la relève ?",
        "Énumérez chaque dépôt sans date de fermeture.",
        "Montrez le secteur pour chaque point de contrôle.",
        "Comparez toutes les alertes avec les relevés.",
        "Lesquels restent en attente depuis hier ?",
    ),
}
MIXED = (
    ("Affichez le dépôt, then return the rows with a valid balance.", {"fr", "en"}),
    ("Mostra la stazione, puis gardez chaque alerte active.", {"it", "fr"}),
    ("List the receipts, poi elenca le fatture senza scadenza.", {"en", "it"}),
    ("Return the report. Elenca le anomalie. Donnez le total.", {"en", "it", "fr"}),
    ("Elenca le pesate and count the rows that refer to Mars.", {"it", "en"}),
    ("Which rows remain? Combien de tickets restent ouverts ?", {"en", "fr"}),
)
UNCERTAIN = (
    "data", "camera", "fine", "la", "stock", "the", "leasing",
    "shipping region", "regione di residenza", "date de livraison",
    "Q17 EUR 03/04/2026", "`show each row`", "'Mostra le righe'", "😀 42",
    "Devuelve los pedidos cerrados", "Zeige alle aktiven Aufträge",
    "أظهر قائمة التدقيق", "请逐一返回装置的保养记录", "show elenca show elenca",
)
# A cloud provider, simulator or benchmark runner is not needed for this fixture.
SCHEMA = """CREATE TABLE gauge_readings (
  station_code text,
  recorded_units integer,
  recorded_at date
);"""
MEANINGS = {
    "gauges|gauge_readings|station_code": "Stable code assigned to the station",
    "gauges|gauge_readings|recorded_units": "Number of recorded units, NULL when not recorded",
    "gauges|gauge_readings|recorded_at": "Date of the measurement",
}
ROWS = (("N-08", 12, "2026-03-26"), ("N-08", 12, "2026-04-04"), ("S-03", None, "2026-04-03"))
COSTS = {"get_schema": 1, "get_all_column_meanings": 1, "get_all_knowledge_definitions": 1,
         "submit_sql": 3, "execute_sql": 1, "ask_user": 2}


class RequestLanguageTests(unittest.TestCase):
    def test_monolingual_and_mixed_variants(self):
        for language, prompts in MONOLINGUAL.items():
            for prompt in prompts:
                with self.subTest(prompt=prompt):
                    result = observe_request_language(prompt)
                    self.assertEqual((language, "identified"), (result["language"], result["status"]))
                    self.assertIn(result["confidence"], ("medium", "high"))
                    self.assertEqual("heuristic", result["score_kind"])
        for prompt, languages in MIXED:
            with self.subTest(prompt=prompt):
                result = observe_request_language(prompt)
                self.assertEqual(("mul", "mixed"), (result["language"], result["status"]))
                self.assertEqual(languages, {segment["language"] for segment in result["segments"]})
                offsets = [segment["span"] for segment in result["segments"]]
                self.assertTrue(all(left[1] <= right[0] for left, right in zip(offsets, offsets[1:])))

    def test_ambiguous_terms_are_not_used_as_sentence_evidence(self):
        for prompt in UNCERTAIN:
            with self.subTest(prompt=prompt):
                result = observe_request_language(prompt)
                self.assertEqual(("und", "uncertain", "low"),
                                 (result["language"], result["status"], result["confidence"]))
        prompt = "Donnez le volume par shipping region."
        result = observe_request_language(prompt)
        self.assertEqual("fr", result["language"])
        self.assertEqual([{"language": "en", "span": [21, 36]}], result["term_spans"])
        self.assertEqual({"fr"}, {entry["language"] for entry in result["candidates"]})
        repeated = observe_request_language("show show show show show")
        self.assertEqual(("und", 1), (repeated["language"], repeated["candidates"][0]["score"]))

    def test_quotes_identifiers_and_dates_do_not_vote(self):
        pairs = (
            ("Mostra il valore per ogni `show_where_rows`.", "it"),
            ("Mostra il valore per ogni \"return the rows\".", "it"),
            ("Elenca le misure di demo.show_rows in data 03/04/2026.", "it"),
            ("Mostra la stazione per ogni caso, valore 'affichez le dépôt pour chaque'.", "it"),
            ("Show the amount for each 'mostra il valore per ogni", "en"),
            ("Show each depot with code `affichez le contenu", "en"),
            ("Donnez le volume pour l'équipement avec secteur «show the rows».", "fr"),
            ("Montrez le rapport auprès de l’entreprise avec status = 'only show'.", "fr"),
            ("Elenca le zone per ogni risorsa measure:show o etichetta listRows.", "it"),
            ("Show the amount for each token 3f015b70-0509-4381-a0aa-4ac7f4692ff9.", "en"),
        )
        for prompt, expected in pairs:
            with self.subTest(prompt=prompt):
                result = observe_request_language(prompt)
                self.assertEqual(expected, result["language"])
                self.assertEqual({expected}, {candidate["language"] for candidate in result["candidates"]})

    def test_repeatability_unicode_and_original_spans(self):
        text = "😀 Énumérez chaque dépôt avec un détail."
        variants = (text, unicodedata.normalize("NFD", text), text.casefold())
        outcomes = [observe_request_language(item) for item in variants]
        self.assertTrue(all(row["language"] == "fr" for row in outcomes))
        self.assertTrue(all(row["candidates"] == outcomes[0]["candidates"] for row in outcomes))
        self.assertEqual(outcomes[0], observe_request_language(text))
        self.assertEqual("Énumérez", text[slice(*outcomes[0]["evidence"][0]["span"])])
        self.assertEqual("input_too_long", observe_request_language("a" * 32769)["reason"])


class LanguageObserverControllerTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_first_sql_path_keeps_correct_results_and_budget(self):
        projection = [{"name": "station_code", "expr": "gauge_readings.station_code"},
                      {"name": "recorded_units", "expr": "gauge_readings.recorded_units"}]
        observed_requests = (
            ("Return the station_code and recorded_units for each row.", "en"),
            ("Mostra il valore station_code e recorded_units per ogni riga.", "it"),
            ("Affichez le station_code et recorded_units pour chaque relevé.", "fr"),
            ("Mostra il station_code, then list the recorded_units for each row.", "mul"),
            ("station_code, recorded_units", "und"),
        )
        record = {"glossary": {"release": "f" * 64, "terms": []},
                  "column_meanings_sha256": digest(MEANINGS),
                  "physical_columns": tuple(physical_columns(SCHEMA).values())}
        paid = {"get_schema": SCHEMA, "get_all_column_meanings": json.dumps(MEANINGS),
                "get_all_knowledge_definitions": "[]"}
        with closing(sqlite3.connect(":memory:")) as connection:
            connection.executescript(SCHEMA)
            connection.executemany("INSERT INTO gauge_readings VALUES (?, ?, ?)", ROWS)
            for request, language in observed_requests:
                with self.subTest(request=request):
                    state = {"user_query": request, "current_phase": 1, "initial_budget": 6, "budget_remaining": 6}
                    actions, prompts, submitted = [], [], []

                    async def tool(action, args):
                        actions.append(action)
                        state["budget_remaining"] -= COSTS[action]
                        if action == "submit_sql":
                            submitted.extend(connection.execute(args["sql"]).fetchall())
                            state["task_done"] = True
                            return "Accepted synthetic result"
                        return paid[action]

                    async def complete(system, prompt):
                        prompts.append((system, prompt))
                        return json.dumps({"action": "SUBMIT", "value": {"project": projection}})

                    await run_recovery_contract(state, record, tool, complete, tool_costs=COSTS,
                                                p1_zero_shot=True, p1_plan_first=True, p1_deterministic_plan=True,
                                                p1_plan_fallback=True, p1_intent_profile="contrastive",
                                                p1_response_contract="candidate")
                    evidence = state["p1_language_evidence"]
                    self.assertEqual(language, evidence["language"])
                    self.assertEqual("shadow", evidence["mode"])
                    self.assertCountEqual([row[:2] for row in ROWS], submitted)
                    self.assertEqual([*paid, "submit_sql"], actions)
                    self.assertEqual(0, state["budget_remaining"])
                    self.assertEqual(1, len(prompts))
                    self.assertNotIn(evidence["profile_sha256"], "".join(prompts[0]))
