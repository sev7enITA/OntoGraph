# OnToGraPh · Zion 1.0.0

[English](../README.md) · [简体中文](README.zh-Hans.md)

**Versiona le definizioni di business e verifica come vengono applicate.** OnToGraPh è un motore Python open source per i team che condividono termini e regole tra applicazioni e agenti AI. Collega ogni definizione alla fonte, alle approvazioni, ai campi autorizzati e alle prove sul comportamento dei sistemi.

[Release firmata](https://github.com/sev7enITA/OntoGraph/releases/tag/v1.0.0) · [Esegui la demo](../README.md#run-the-engine-and-studio) · [Novità di Zion](releases/1.0.0/README.md) · [Indice della documentazione](README.md) · [Esplora Studio](#ontograph-studio)

## OnToGraPh Studio

**Modella processi e definizioni di business in Studio.** Usa Process Modeler per attività e decisioni, e Semantic Studio per concetti, associazioni ai campi e il glossario circoscritto che riceve l’agente.

[Apri il tour di Studio](https://openontograph.org/visual-studio/it/#interface) · [Avvia Studio dal wheel firmato di Zion](https://openontograph.org/try/it/) · [Esplora Studio · Zion 1.0.0](https://openontograph.org/changelog/it/#studio)

[![Grafo di Semantic Studio con il ricavo contabilizzato, i campi associati e la definizione nell’ispettore](../assets/studio/zion/graph.webp)](../assets/studio/zion/graph.webp)

*Semantic Studio · Il ricavo contabilizzato e i campi associati. Interfaccia in inglese.*

### Flusso di rilascio

```mermaid
flowchart TB
    A["Modella in Studio"] --> B["Rivedi e approva"]
    B --> C["Attiva e distribuisci le definizioni autorizzate"]
    C --> D["Osserva e verifica il comportamento"]
```

La ricevuta registra cosa ha ricevuto l’applicazione. Un test indipendente registra il comportamento in un caso preciso. Ritiro e ripristino richiedono nuove evidenze.

<details>
<summary>Altre schermate di Studio</summary>

**Process Modeler.** Disponi le attività e ispeziona le decisioni in cui si applica la regola.

[![Process Modeler con attività, decisioni e relativi collegamenti](../assets/studio/zion/process.webp)](../assets/studio/zion/process.webp)

**Associazione ai campi.** Esamina l’effetto dell’associazione proposta prima di salvare la bozza.

[![Anteprima in bozza dell’associazione tra un campo SQL e il concetto Booked revenue](../assets/studio/zion/mapping.webp)](../assets/studio/zion/mapping.webp)

**Glossario per l’agente.** Nel caso sintetico, togliendo `returns.status` i termini disponibili passano da cinque a quattro.

[![Anteprima del glossario SQL filtrato in base alle colonne consentite](../assets/studio/zion/glossary.webp)](../assets/studio/zion/glossary.webp)

</details>

## Perché usarlo

Un negozio conta i resi quando riceve la merce. La quantità e lo stato di ricezione sono entrambi necessari. Se l’applicazione ha accesso a entrambi i campi, Zion può consegnarle la definizione “Unità rese”. Se ha accesso solo alla quantità, la definizione resta fuori dal glossario. [Prova il glossario locale](AGENT-INTEGRATION.md)

Nel caso sintetico **Aurora 21**, due applicazioni dichiarano la stessa versione rilasciata. Una verifica indipendente mostra che il PMS applica ancora la regola precedente. La ricevuta descrive la consegna. L’osservazione documenta il comportamento sul caso testato. [Caso ed evidenze](wiki/AURORA-21.md)

Usa [Protégé](https://protege.stanford.edu/) per la modellazione OWL, [Apache Jena](https://jena.apache.org/) per RDF e SPARQL e [OPA](https://www.openpolicyagent.org/docs) per eseguire policy. OnToGraPh entra in gioco quando devi approvare e rilasciare definizioni con autorità esplicita, limitarne la consegna a ciascuna applicazione e documentare cosa accade dopo il rilascio. [Confronto e standard](wiki/MARKET-AND-STANDARDS.md)

Zion aggiunge contratti per verificare popolazione, granularità dei risultati e copertura sulle evidenze fornite, oltre a un ranking locale dei candidati in SQLite. Ranking, approvazione e autorizzazione a eseguire SQL sono operazioni distinte. [Esempi Python](releases/1.0.0/SDK.md) · [Architettura](ARCHITECTURE.md)

[Academy in italiano](https://openontograph.org/academy/it/) · [Prework e film](https://openontograph.org/academy/it/race-to-the-top-10/) · [Verifica della release](RELEASE-VERIFICATION.md)

Il risultato storico BIRD-Interact **85/410** è **author-run · Result-Only (Unverified)**. La posizione citata nella ricerca era una proiezione degli autori, distinta dal piazzamento ufficiale. [Metodologia BIRD](BIRD-VALIDATION.md)
