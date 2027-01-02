# OnToGraPh · Zion 1.0.0

[English](../README.md) · [简体中文](README.zh-Hans.md)

**Versiona le definizioni di business e verifica come vengono applicate.** OnToGraPh è un motore Python open source per i team che condividono termini e regole tra applicazioni e agenti AI. Collega ogni definizione alla fonte, alle approvazioni, ai campi autorizzati e alle prove sul comportamento dei sistemi.

[Release firmata](https://github.com/sev7enITA/OntoGraph/releases/tag/v1.0.0) · [Esegui la demo](../README.md#run-the-engine-and-studio) · [Novità di Zion](releases/1.0.0/README.md) · [Indice della documentazione](README.md)

## Perché usarlo

Un negozio conta i resi quando riceve la merce. La quantità e lo stato di ricezione sono entrambi necessari. Se l’applicazione ha accesso a entrambi i campi, Zion può consegnarle la definizione “Unità rese”. Se ha accesso solo alla quantità, la definizione resta fuori dal glossario. [Prova il glossario locale](AGENT-INTEGRATION.md)

Nel caso sintetico **Aurora 21**, due applicazioni dichiarano la stessa versione rilasciata. Una verifica indipendente mostra che il PMS applica ancora la regola precedente. La ricevuta descrive la consegna. L’osservazione documenta il comportamento sul caso testato. [Caso ed evidenze](wiki/AURORA-21.md)

Usa [Protégé](https://protege.stanford.edu/) per la modellazione OWL, [Apache Jena](https://jena.apache.org/) per RDF e SPARQL e [OPA](https://www.openpolicyagent.org/docs) per eseguire policy. OnToGraPh entra in gioco quando devi approvare e rilasciare definizioni con autorità esplicita, limitarne la consegna a ciascuna applicazione e documentare cosa accade dopo il rilascio. [Confronto e standard](wiki/MARKET-AND-STANDARDS.md)

## Il workflow

```mermaid
flowchart TB
    A["Definisci il termine e collega i campi"] --> B["Rivedi la fonte e approva il rilascio"]
    B --> C["Consegna il glossario autorizzato"]
    B --> D["Prova il comportamento delle applicazioni"]
    C --> E["Consulta ricevute e osservazioni"]
    D --> E
```

Zion aggiunge contratti per verificare popolazione, granularità dei risultati e copertura sulle evidenze fornite, oltre a un ranking locale dei candidati in SQLite. Ranking, approvazione e autorizzazione a eseguire SQL sono operazioni distinte. [Esempi Python](releases/1.0.0/SDK.md) · [Architettura](ARCHITECTURE.md)

[Academy in italiano](https://openontograph.org/academy/it/) · [Prework e film](https://openontograph.org/academy/it/race-to-the-top-10/) · [Verifica della release](RELEASE-VERIFICATION.md)

Il risultato storico BIRD-Interact **85/410** è **author-run · Result-Only (Unverified)**. La posizione citata nella ricerca era una proiezione degli autori, distinta dal piazzamento ufficiale. [Metodologia BIRD](BIRD-VALIDATION.md)
