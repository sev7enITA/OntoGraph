# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

from collections import Counter
import unittest

from examples.sql_benchmark.bird_language_observer import observe_request_language


MONOLINGUAL = {
    "en": (
        "Which harnesses are due for recertification before Friday?",
        "Show only the pressure logs with a written anomaly.",
        "How many requests were opened after the outage?",
        "Return the contractor and total hours for every closed shift.",
        "List each turbine whose first reading is missing.",
        "Count the contracts still signed but not delivered.",
        "Include all bins with broken seals and keep their bin reference.",
        "What is the lowest reading across the cold rooms?",
        "Which sensors have never sent a sample?",
        "Recalculate incoming stock.",
    ),
    "it": (
        "Quante guarnizioni rimangono in prova dopo il collaudo?",
        "Elenca le richieste senza un referente e includi il loro codice.",
        "Quali sono le tessere che risultano scadute dal mese scorso?",
        "Mostra il locale e la pressione per ogni bombola verificata.",
        "Restituisci per ciascuna cella gli eventi registrati prima del guasto.",
        "Confronta le corse delle officine che hanno concluso i controlli.",
        "Indica tutte le sospensioni per le quali manca il verbale.",
        "Quanti ingressi dal varco nord sono rimasti senza ricevuta?",
        "Quale misuratore si è fermato dopo l’aggiornamento?",
        "Verifica stato fabbrica.",
    ),
    "fr": (
        "Affichez le local et la pression pour chaque bouteille inspectée.",
        "Combien de vannes restent actives après le remplacement ?",
        "Donnez le compteur et la date du premier relevé pour chaque atelier.",
        "Quelles interventions depuis mardi sont encore en attente ?",
        "Listez les dossiers sans commentaire puis triez par identifiant.",
        "Montrez le secteur des équipes ayant annulé leur passage.",
        "Pour chaque garage, comparez les deux premiers relevés.",
        "Incluez uniquement les lots dont la réception est encore ouverte.",
        "Quels contrôles après la panne restent sans rapport ?",
        "Vérifier registre secours.",
    ),
    "es": (
        "¿Cuántas válvulas siguen activas después del cambio de turno?",
        "Devuelve los registros que siguen sin una lectura inicial.",
        "Muestra el nombre y el número de contratos sin recepción.",
        "Enumera las órdenes pendientes e incluye su referencia original.",
        "Ordena los avisos por fecha e incluye únicamente los que siguen abiertos.",
        "¿Cuáles de los sensores constan sin revisión después del día festivo?",
        "Filtra las visitas antes del mediodía y excluye las repetidas.",
        "Muéstrame los avisos sin una lectura válida, ordena por planta.",
        "Dame el recuento de baterías gastadas sin contar las de reserva.",
        "Verificar libros taller.",
    ),
    "de": (
        "Wie viele Ventile wurden während der Frühschicht geprüft?",
        "Zeige die Inventarnummer und den Status für jede gesperrte Maschine.",
        "Welche Sensoren wurden seit der Wartung ohne Protokoll erfasst?",
        "Gib mir die Lichtwerte für jeden offenen Lagerraum.",
        "Zähle alle Meldungen ohne Uhrzeit und sortiere sie nach Betrieb.",
        "Vergleiche die Laufzeiten der Pumpen vor und nach der Wartung.",
        "Gib die Raumkennung mit dem höchsten Pegel für jedes Gebäude aus.",
        "Welche Rechnungen gehören zum stillgelegten Standort und wurden nicht gebucht?",
        "Zeige alle Einträge zur Frühschicht und sortiere sie aufsteigend.",
        "Bestandsbuch Werk prüfen.",
    ),
}

MIXED = (
    ("Muestra el depósito, then list each alert with a timestamp.", {"es", "en"}),
    ("Return the open tickets, luego devuelve los registros sin firma.", {"en", "es"}),
    ("Comparez les alertes, danach zeige die fehlenden Schichtprotokolle.", {"fr", "de"}),
    ("Zeige die Alarmnummer, then return the rows without a receipt.", {"de", "en"}),
    ("Elenca le celle senza revisione, y muestra los equipos excluidos.", {"it", "es"}),
    ("Muestra el peso por caja, puis donnez le nombre de livraisons.", {"es", "fr"}),
    ("Elenca le lampade, danach zähle alle Geräte ohne Prüfdatum.", {"it", "de"}),
    ("Für jede Anlage zeige die Prüfzeit. Devuelve los tramos sin cierre.", {"de", "es"}),
    ("Gib mir die Akten. Donnez le total. Then list the rejected entries.", {"de", "fr", "en"}),
    ("For each depot show the status, y muestra el número de alertas por zona.", {"en", "es"}),
)

NEUTRAL = (
    "Tag", "Gift", "data", "total", "und", "es", "no", "Versandregion",
    "fecha de entrega", "DE ES FR IT", "2030-07-14 40,75",
    "status:devuelve `zeige_die` 'muestra los avisos' \"gib mir die Liste\"",
    "Valide as fichas recusadas", "Toon de oudste reserveringen", "請列出各站點的工單",
)


def grades():
    result = {}
    for language, prompts in MONOLINGUAL.items():
        counts = Counter(correct=0, uncertain=0, error=0)
        for prompt in prompts:
            row = observe_request_language(prompt)
            grade = "uncertain" if row["language"] == "und" else "correct" if row["language"] == language else "error"
            counts[grade] += 1
        result[language] = dict(counts)
    counts = Counter(correct=0, uncertain=0, error=0)
    for prompt, expected in MIXED:
        row = observe_request_language(prompt)
        observed = {span["language"] for span in row["segments"]}
        if row["language"] == "und":
            counts["uncertain"] += 1
        elif row["language"] == "mul" and observed == expected:
            counts["correct"] += 1
        else:
            counts["error"] += 1
    result["mixed"] = dict(counts)
    return result


class FiveLanguageQualificationTests(unittest.TestCase):
    def test_language_gate_on_new_questions(self):
        for language, result in grades().items():
            with self.subTest(language=language):
                self.assertEqual(0, result["error"])
                self.assertLessEqual(result["uncertain"], 2)

    def test_new_neutral_terms_and_literals(self):
        for prompt in NEUTRAL:
            with self.subTest(prompt=prompt):
                result = observe_request_language(prompt)
                self.assertEqual("und", result["language"])
                self.assertEqual("low", result["confidence"])
        self.assertEqual("de", observe_request_language("Versandregion")["term_spans"][0]["language"])
        self.assertEqual("es", observe_request_language("fecha de entrega")["term_spans"][0]["language"])

    def test_borrowed_terms_do_not_create_sentence_switches(self):
        french = observe_request_language("Donnez le montant du poste Versandregion pour chaque caisse.")
        self.assertEqual("fr", french["language"])
        self.assertEqual("de", french["term_spans"][0]["language"])
        german = observe_request_language("Gib mir die Anzahl je fecha de entrega für jede Anlage.")
        self.assertEqual("de", german["language"])
        self.assertEqual("es", german["term_spans"][0]["language"])
        spanish = observe_request_language("Muestra el importe para todos los códigos de \"zeige die Station\".")
        self.assertEqual("es", spanish["language"])
        self.assertEqual([], spanish["term_spans"])


SCHEMA = """CREATE TABLE inspection_samples (
  room_code text,
  displayed_value integer
);"""
MEANINGS = {
    "inspections|inspection_samples|room_code": "Stable room code",
    "inspections|inspection_samples|displayed_value": "Recorded displayed value, NULL when absent",
}
ROWS = (("R01", 0), ("R02", 11), ("R02", 11), ("R03", 18), ("R04", None))
PROJECTION = [{"name": "room_code", "expr": "inspection_samples.room_code"},
              {"name": "displayed_value", "expr": "inspection_samples.displayed_value"}]
PLANS = (
    {"project": PROJECTION},
    {"project": [{"name": "recorded", "expr": ["count", "inspection_samples.displayed_value"]}]},
    {"project": PROJECTION, "where": [["gt", "inspection_samples.displayed_value", 10]]},
)
EXPECTED = (ROWS, ((4,),), (("R02", 11), ("R02", 11), ("R03", 18)))
SQL_CASES = {
    "en": (
        "Return the room_code and displayed_value for every inspection.",
        "How many inspections have a recorded displayed_value?",
        "Show the room_code and displayed_value where displayed_value is greater than 10.",
    ),
    "it": (
        "Mostra il room_code e displayed_value per ogni verifica.",
        "Quante verifiche hanno un displayed_value registrato?",
        "Mostra il room_code e displayed_value se il displayed_value è maggiore di 10.",
    ),
    "fr": (
        "Donnez le room_code et displayed_value pour chaque contrôle.",
        "Combien de contrôles ont un displayed_value renseigné ?",
        "Affichez le room_code et displayed_value si displayed_value est supérieur à 10.",
    ),
    "es": (
        "Devuelve los campos room_code y displayed_value de cada inspección.",
        "¿Cuántas inspecciones tienen un displayed_value registrado?",
        "Muestra el room_code y displayed_value, filtra si displayed_value es mayor que 10.",
    ),
    "de": (
        "Zeige die Felder room_code und displayed_value für jede Prüfung.",
        "Wie viele Prüfungen haben einen erfassten displayed_value?",
        "Gib mir room_code und displayed_value für jede Prüfung mit displayed_value über 10.",
    ),
}
MIXED_SQL_CASES = (
    "Devuelve los room_code, then return the displayed_value for each inspection.",
    "Wie viele Prüfungen haben einen recorded displayed_value? Count the inspections with a recorded value.",
    "Elenca le colonne room_code e displayed_value, und zeige die Prüfungen mit displayed_value über 10.",
)


async def sql_observations():
    """Execute the same recorded proposals on a new local database."""
    from contextlib import closing
    import json
    import sqlite3

    from examples.sql_benchmark.bird_contract_agent import run_recovery_contract
    from examples.sql_benchmark.bird_interact import physical_columns
    from ontograph.model import digest

    metadata = {"get_schema": SCHEMA, "get_all_column_meanings": json.dumps(MEANINGS),
                "get_all_knowledge_definitions": "[]"}
    costs = {**dict.fromkeys(metadata, 1), "submit_sql": 3, "execute_sql": 1, "ask_user": 2}
    record = {"glossary": {"release": "f" * 64, "terms": []}, "column_meanings_sha256": digest(MEANINGS),
              "physical_columns": tuple(physical_columns(SCHEMA).values())}
    results = {}
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(SCHEMA)
        db.executemany("INSERT INTO inspection_samples VALUES (?, ?)", ROWS)
        for group, queries in (*SQL_CASES.items(), ("mixed", MIXED_SQL_CASES)):
            rows = []
            for index, question in enumerate(queries):
                state = {"user_query": question, "current_phase": 1, "initial_budget": 6, "budget_remaining": 6}
                prompts, actions, submitted = [], [], []

                async def complete(system, prompt):
                    prompts.append(digest((system, prompt)))
                    return json.dumps({"action": "SUBMIT", "value": PLANS[index]})

                async def tool(action, args):
                    actions.append(action)
                    state["budget_remaining"] -= costs[action]
                    if action == "submit_sql":
                        statement = args["sql"]
                        observed = Counter(db.execute(statement).fetchall())
                        submitted.append({"sha256": digest(statement), "correct": observed == Counter(EXPECTED[index])})
                        state["task_done"] = True
                        return "Synthetic SQL scored by row multiplicity"
                    return metadata[action]

                await run_recovery_contract(state, record, tool, complete, tool_costs=costs,
                                            p1_zero_shot=True, p1_plan_first=True, p1_deterministic_plan=True,
                                            p1_plan_fallback=True, p1_intent_profile="contrastive",
                                            p1_response_contract="candidate")
                rows.append({"prompt_digests": prompts, "actions": actions, "submissions": submitted,
                             "coins_remaining": state["budget_remaining"]})
            results[group] = rows
    return results


class FiveLanguageSQLCompatibilityTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_controller_on_new_projections_counts_and_filters(self):
        for group, rows in (await sql_observations()).items():
            for case in rows:
                with self.subTest(group=group, case=case):
                    self.assertEqual(["get_schema", "get_all_column_meanings", "get_all_knowledge_definitions",
                                      "submit_sql"], case["actions"])
                    self.assertEqual(0, case["coins_remaining"])
                    self.assertEqual(1, len(case["prompt_digests"]))
                    self.assertEqual(1, len(case["submissions"]))
                    self.assertTrue(case["submissions"][0]["correct"])
