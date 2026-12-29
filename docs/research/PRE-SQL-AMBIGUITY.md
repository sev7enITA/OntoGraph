# Disambiguazione preventiva prima del primo SQL

Questo documento descrive il prototipo e i suoi casi congelati. La [scheda RC10](../releases/1.0.0rc10/README.md) documenta la build di riferimento e la regressione appaiata.

La RC9 registra in ombra lingua, segmenti misti, termini ed evidenze deboli. Il prototipo aggiunge **un preflight semantico prima della prima chiamata al modello**, dopo le tre letture autorizzate. Un campanello scatta per una possibile differenza di ruolo, alias o filtro, oppure per un ruolo richiesto senza supporto. La sola incertezza della lingua e il solo vocabolario tecnico non avviano un chiarimento.

## Workflow

```mermaid
flowchart TD
    Q["Domanda originale"] --> L["RC9 · osservatore deterministico della lingua<br/>EN · IT · FR · ES · DE, termini, misto, incerto"]
    Q --> M["Tre letture iniziali<br/>schema, significati, definizioni autorizzate"]
    Q --> B["Associazioni al catalogo e spans originali"]
    M --> B
    L -. "annota lingua e confidenza" .-> O
    B --> V["Preflight in ombra<br/>confronta ruoli, alias e letture del filtro"]
    V --> D{"Quale evidenza manca?"}
    D -->|Nessuna conflittualità rilevata| C["Continuare"]
    D -->|Due letture materiali e coin sufficienti| A["Una domanda mirata candidata"]
    D -->|La domanda toglierebbe il SUBMIT| R["Preservare la riserva"]
    D -->|Ruolo senza fonte o più segnali| U["Rivedere l’evidenza"]
    C --> O["Audit · nessuna azione aggiuntiva"]
    A --> O
    R --> O
    U --> O
    B --> P["Percorso RC9 effettivo<br/>un piano tipizzato → compilazione e contratto"]
    P --> S["Primo SUBMIT se verificato<br/>recovery soltanto se necessario"]
    A -. "dopo qualifica separata" .-> H["Inviare la domanda, registrare la risposta<br/>e ricostruire il contratto sul fatto chiarito"]
    H -.-> P
```

Il tratto tratteggiato è l'intervento proposto. Il commit abilita solo l'osservazione opt-in con `p1_pre_sql_ambiguity=True`. Il controller attuale continua a generare e compilare con lo stesso input. La raccomandazione viene scritta prima del modello nello stato `p1_pre_sql_ambiguity`. Il log contiene ruolo, riferimenti autorizzati, offset e riserva residua.

Una data ambigua in forma numerica resta distinta dal ruolo della data. Una data ISO può essere chiara e lasciare comunque aperta la scelta fra creazione e consegna. L'osservatore non deduce il formato dalla lingua e non riscrive il valore. La verifica del formato è circoscritta a date numeriche non quotate con un campo data pertinente. I confronti maturi dovranno anche coprire letterali tipizzati, fusi orari, estremi e decimali monetari.

Un riferimento fuori dai grant non entra nelle alternative. Due alias dello stesso campo autorizzato formano una sola lettura. Una coincidenza dei risultati sullo snapshot non prova che due campi siano equivalenti. Se il catalogo autorizzato non supporta la misura richiesta, il preflight registra `review_metadata`. La proposta attiva dovrà dichiarare l'evidenza mancante senza rinominare il lordo come netto.

[Classifica e confronto dei metodi](PRE-SQL-TOP-TEN.md)

## Dieci set e revisione Fable 5.2 Alto

Sono dieci scenari locali su uno schema sintetico. Le varianti con doppia lettura hanno witness che producono risultati diversi. Questi scenari verificano un contratto di comportamento. La misura del trasferimento su altri schemi richiede una coorte diversa.

| Set | Distinzione verificata | Raccomandazione registrata |
| --- | --- | --- |
| 01 | Regione generica con residenza e spedizione autorizzate | Chiarimento candidato sul ruolo |
| 02 | Spedizione esplicita, anche con residenza a catalogo | Continuare |
| 03 | Data ISO con ruolo creazione/consegna aperto | Chiarimento candidato sul ruolo |
| 04 | Data consegna esplicita con giorno/mese scambiabili | Chiarimento candidato sul formato |
| 05 | Alias rettifiche associato a lordo e netto | Chiarimento candidato sulla misura |
| 06 | Testo quotato sulla spedizione, residenza esplicita | Continuare e conservare il valore letterale |
| 07 | Frase mista FR/DE con un alias di campo autorizzato | Continuare |
| 08 | Fatturazione fuori grant, una sola regione ammissibile | Continuare il percorso autorizzato |
| 09 | Ricavi netti richiesti, solo lordo documentato | Rivedere l'evidenza |
| 10 | Alternative materiali, budget residuo pari al SUBMIT | Preservare la riserva |

**Riscontro offline.** 10/10 raccomandazioni conformi, 4/4 controlli chiari conservati e 0 pass persi. Nelle 10 coppie, primo prompt, SQL emesso, risultati, azioni e wallet coincidono tra osservatore spento e acceso. I witness distinguono le letture di 01, 03, 04 e 05. Un controllo supplementare separa una dichiarazione di formato da un valore quotato che la contiene. Le risposte del modello sono simulate.

**Cross-check Fable 5.2 Alto.** Ha esaminato tutti i set e confermato che la confidenza nell'alias non esprime certezza semantica. Ha chiesto una distinzione esplicita tra equivalenza dichiarata e coincidenza sul fixture, una terza uscita per la misura non derivabile e il controllo della riserva di SUBMIT. Ho incorporato quei criteri. Quando la riserva impedisce il chiarimento, il prototipo registra il motivo. Una scelta per assunzione resta da qualificare separatamente. [Revisione Fable](https://claude.ai/chat/cf5a428d-b488-3a72-b5e6-17563d9f516a)

## Regressione pronta

- **Riferimento.** RC9 `bf5fe0370420738ed913dbc058b6926c7061ce52` e costi congelati a 1 coin per ciascuna lettura iniziale, 2 per ASK e 3 per SUBMIT. Nei casi con riserva di ASK il wallet iniziale è 8. Il controllo di conservazione della riserva usa 6.
- **A/B di compatibilità.** Stesso checkout, domande, metadati, piani registrati e ordine alternato. A usa il flag spento. B registra l'evidenza in ombra. Gate di 10/10 segnali attesi, zero pass persi e identità di prompt, SQL, strumenti, risultati e wallet.
- **Controlli da includere nel run di regressione.** Matrice RC9 delle cinque lingue, contratti del primo SQL e replay di sviluppo esposti. Il set Tencent rimane separato.
- **Misura successiva dell'intervento.** Appaiare casi chiari e materialmente ambigui con risposta e witness sigillati, stesso attore, budget, simulatori e regole. Misurare separatamente primo SQL zero-shot stretto e primo SQL assistito. Registrare P1 e P2, ASK utili e superflui, mancate emissioni sui chiari, recovery, numero di SUBMIT, latenza e costo. Conservare tutti i pass del controllo e richiedere segnali positivi di recupero o di riduzione delle interazioni a parità di correttezza. Il gate attivo proposto richiede zero ASK sui controlli 02, 06, 07 e 08, al massimo un ASK per caso e zero violazioni della riserva. Zero-shot stretto indica un primo SQL corretto dopo le sole letture dei metadati. Il primo SQL assistito usa una risposta o una sonda prima dell'invio. I due esiti vanno contati separatamente. La modalità ombra verifica compatibilità e qualità dei segnali. Il risparmio resta da misurare con l'intervento attivo.

Comando locale per il pacchetto di regressione. I file usano fixture e risposte simulate, senza credenziali.

```sh
python -m unittest discover -s tests -p 'test_bird*.py'
```

[Implementazione](../../examples/sql_benchmark/bird_pre_sql_ambiguity.py) · [Dieci set e scorer locale](../../tests/test_bird_pre_sql_ambiguity.py)
