# Planner dev con chiarimenti verificati

Il profilo `p1_pre_sql_ambiguity="verified"` usa la richiesta originale, il catalogo autorizzato e le definizioni per compilare aggregazioni su una sola relazione. La grammatica copre misura, grana facoltativa e un predicato esplicito, incluse le date. La compilazione decide la popolazione dalle clausole presenti. In assenza di una restrizione, l'aggregazione usa le righe pertinenti della relazione con la semantica NULL nativa di SQL.

- Con una sola lettura completa, il controller compila e invia il piano.
- Con più letture, il controller chiede solo se ciascuna alternativa è compilabile e le query risultanti sono distinte. La domanda mantiene la riserva di tre coin per `SUBMIT`.
- Una risposta numerica autorevole seleziona il piano già compilato. L'audit conserva la scelta, la posizione nella richiesta e i digest delle alternative. Una risposta incompleta o incompatibile lascia il caso sospeso.
- Il percorso tipizzato preesistente rimane disponibile per le forme estranee alla grammatica. Il contratto deterministico della popolazione è verificato sulle forme che il nuovo parser può consumare integralmente.

Il codice deriva il piano dai metadati a ogni richiesta. I riferimenti SQL dell'evaluatore e le righe dei fixture restano nel runner, separati dal materiale consegnato al controller.

## Protocollo offline

Il confronto usa gli stessi dieci scenari del [report RC10](../releases/1.0.0rc10/paired-regression.md). Il riferimento 0.3.0 proviene dall'archivio della validazione con SHA-256 `70a5da87da707fa19abc9eeb286d0904a111dcd42a7234865b16d9f7d4fe4774`. RC9 è fissata a `bf5fe0370420738ed913dbc058b6926c7061ce52`. La dev valutata è `1c3f007`.

Tre bracci, stesso PostgreSQL 17.12, stessa domanda, grant e wallet per ogni coppia. Qwen3.8 27B in LM Studio è l'attore dei controller archiviati. Nella dev il motore compila direttamente i piani coperti. Le risposte ai chiarimenti provengono dal simulatore congelato. Il replay controllato usa le proposte già fornite ai controller di confronto. Il gate richiede zero perdite sui casi appaiati, zero domande superflue e zero violazioni della riserva.

Le varianti su un altro schema verificano due scelte opposte, un solo campo autorizzato, una data alternativa, duplicati, un gruppo NULL, la conservazione del filtro esplicito, la risposta incompleta e il comportamento dopo un rifiuto. Sono inclusi anche la misura priva di evidenza e il wallet con i soli coin per il `SUBMIT`.

## Risultato

| Braccio | Primo SQL zero-shot sui chiari | Primo SQL corretto dopo chiarimento | Totale corretto | ASK | ASK superflue | Violazioni della riserva |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.3.0 archiviata | 2/4 | 2/4 | 5/8 | 5 | 3 | 0 |
| RC9 | 0/4 | 0/4 | 0/8 | 0 | 0 | 0 |
| Dev verificata | 4/4 | 4/4 | 8/8 | 4 | 0 | 0 |

Il totale della 0.3.0 comprende anche il caso 07, risolto dopo una domanda a cui il simulatore non ha fornito un fatto utile. La dev conserva tutti i cinque risultati corretti della 0.3.0 e aggiunge 03, 04 e 08. Il replay controllato conferma zero perdite anche contro i quattro pass stretti di ciascun riferimento. Nei quattro chiarimenti della dev, ogni risposta seleziona un piano con digest già registrato e rimangono tre coin per l'invio. I casi 09 e 10 preservano rispettivamente il vincolo sulla misura e la riserva.

Entrambe le regressioni hanno chiuso 30 episodi ciascuna. Nel confronto con generazioni nuove, i riferimenti hanno usato 25 chiamate locali e la dev ha compilato tutti gli otto SQL senza chiamate al modello. La suite locale dell'adapter ha superato 291 test. Le metriche si riferiscono alla coorte di sviluppo congelata.

[Implementazione](../../examples/sql_benchmark/bird_evidence_planner.py) · [Runner](../../tools/pre_sql_regression/run.py) · [Test delle varianti](../../tests/test_bird_evidence_planner.py)
