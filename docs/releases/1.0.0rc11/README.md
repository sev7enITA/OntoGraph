# OnToGraPh 1.0.0rc11 · Atomic native SQL and targeted clarification

[简体中文](README.zh-Hans.md)

The RC11 benchmark profile enables the atomic native PostgreSQL controller with `p1_atomic_native=True`. The library wheel and Python source distribution package the governance core. The tagged benchmark source archive also contains the PostgreSQL adapter, its evaluator and its frozen benchmark protocol.

The controller reads the schema, column meanings and available definitions under catalog grants. It checks read-only SQL, authorized identifiers, response shape and the evidence behind predicate values. A required policy with missing or conflicting authority stops the episode. Language evidence informs wording and term lookup. Catalog bindings and the SQL structure determine whether a choice can change the query.

For a monthly report with two governed date roles, the model generates one SQL skeleton. The controller builds and verifies two half-open calendar filters on that skeleton. Only the population date changes. It asks once if both interpretations pass and the wallet can still fund SUBMIT. The reply selects an already-verified statement. It cannot alter the statement. The controller records the selected SQL digest, the evidence snapshot and the wallet around the action.

```mermaid
flowchart TD
    A["Request and paid metadata"] --> B{"Required authority available?"}
    B -->|No| C["Abstain and record the reason"]
    B -->|Yes| D["Generate native PostgreSQL"]
    D --> E{"Two verified calendar readings?"}
    E -->|Two readings and funded ASK| F["Ask which date defines population"]
    F --> G{"Complete reply binds one reading?"}
    G -->|Yes| H["Submit the selected verified statement"]
    G -->|No| C
    E -->|Clear request| I["Verify native SQL and submit"]
    E -->|Unresolved reading or insufficient reserve| C
```

## Verified development regression

On the 20-case synthetic development cohort, the candidate preserved all ten 0.3.0 passes with identical SQL, answered all four ambiguous requests after one question and blocked both unsupported-source cases. PostgreSQL verified the rival interpretation on each of the four witnesses. The candidate kept the three-coin SUBMIT reserve after every question. The four ambiguous candidate episodes had fresh local generations. The remaining paired episodes replayed recorded generations with matching prompts. The result qualifies the development fix.

## Independent benchmark battery

The [frozen protocol](../../../benchmarks/private-blind-protocol/rc11-independent-paired-v1.json) pairs the archived 0.3.0 and the tagged RC11 on 48 new cases across eight synthetic schemas. It includes 24 clear tabular cases, eight clear scalar cases, eight material ambiguities and eight safeguards. The clear cases cover English, Italian, French, Spanish and German. Both arms use the same local model weights, test data, tariffs, two-call limit and scoring. The assessor records strict first SQL, first SQL after clarification, paired gains and losses, false abstentions, extra questions and SUBMIT reserve.

The offline promotion gate requires at least three net additional correct first SQL results on clear cases, zero paired pass losses, eight correct assisted cases after exactly one clarification each, no more than two clear cases without SQL overall and at most one per language. It also requires at least eight baseline clear passes as a protection witness, all four unsupported-source cases blocked, no extra questions and no reserve violations. Four additional controls can afford SUBMIT only. Any integrity failure or incomplete pair holds the result.

The new cohort needs an independent author and a seal before use. The [author brief](benchmark-cohort.md) specifies the format and the PostgreSQL witnesses. The runner checks overlap against the frozen development cohort and against earlier registered table identifiers. Independence also relies on the author's attestation.

From the tagged Git checkout, set the paths for the archived 0.3.0 ZIP, local model file, known development cohort and newly sealed cohort. Use the same command with a separate output directory when running a later approved pilot. The live offline pilot omits `--preflight`.

```sh
python tools/pre_sql_regression/blind.py --rc11-release \
  --development-cohort "$DEVELOPMENT_COHORT" \
  --cohort "$NEW_COHORT" --seal "$NEW_SEAL" \
  --baseline "$STABLE_ARCHIVE" --model-file "$MODEL_FILE" \
  --output "$PREFLIGHT_DIR" --preflight
```

Prerequisites are PostgreSQL 17.12 tools on PATH and SQLGlot 30.38.0. The scorer uses a temporary PostgreSQL socket and a read-only role. Fresh inference uses the pinned LM Studio endpoint on loopback. Preflight checks both engines, the seal, the metadata schema and the PostgreSQL result witnesses without invoking the model.

## BIRD-Interact progression

A passed independent battery is the prerequisite to considering a small paired BIRD canary. Bind the release to the official runner and verify parity of model, provider, simulator, task IDs and budget before starting that canary. Report strict first SQL, P1, P2, Reward*, cost, timeouts and paired losses. A Full uses the same fixed configuration across all 410 episodes. Its promotion target remains 350 correct strict first SQL submissions with zero paired losses. A Raw ranking also requires category eligibility and the applicable leaderboard results. A local score cannot establish the ranking.
