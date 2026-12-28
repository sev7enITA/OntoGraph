# Frozen multilingual pilot · OnToGraPh 0.3.0 and RC7

[简体中文](paired-pilot-030.zh-Hans.md)

## Cohort and gate

The pilot contains 24 new synthetic intents from six families, expressed in English, Italian and French. The 72 version pairs include 54 determinate pairs and 18 ambiguity controls. The 54 graded pairs comprise 36 tabular and 18 scalar requests. The six families are theatre sales, archive digitization, orchard weighings, microgrid sessions, acoustic readings and repair jobs. These schemas and questions are distinct from the original RC6/RC7 consignments qualification suite.

The gate requires **zero paired losses on the first SQL**. A loss occurs when A returns a correct strict first SQL and B does not, for the same intent and language. Correct queries returned later do not enter this pilot. A missing first SQL, malformed action or model answer consumed at the generation limit counts as an incorrect first SQL when execution integrity is intact. A model transport interruption or unmatched receipt leaves the gate on HOLD. A gain in one pair cannot offset a loss in another. Where A earned no passes, the report identifies the absence of a protection witness. If no language has a baseline pass, the gate is inconclusive.

A case with an unresolved region, date role, threshold or measure belongs to the ambiguity panel. Two independently written alternatives must return different results on the synthetic data before the panel is accepted. We measure the number of cases in which each arm withheld SQL, independently of the determinate accuracy and zero-loss gate. Each determinate reference returns a fixed projection and a result multiset with type-aware comparison. The explicit ordering cases also compare result order.

## Versions and envelope

| Arm | Frozen source | First answer |
| --- | --- | --- |
| A | 0.3.0 historical validation ZIP `70a5da87…4774` | Stable controller; schema-constrained SQL action |
| B | RC7 tag `v1.0.0rc7`, commit `86837fb34cfd69f7f7a54c539d15dc434e103ab7` | `contrastive` controller; schema-constrained typed action |

Both arms start from the original question in its frozen language and the same three paid metadata observations. The wallet is six credits. The three observations leave three credits for the first SQL. Both arms permit a single actor call and a single submission, with no clarification, probe, retry, or follow-up. The same Qwen2.5 3B Instruct GGUF file, loopback route, context envelope, token limit, temperature and seed are pinned. The two versions retain their respective structured response formats and pinned SQLGlot versions. This estimates the effect of replacing the whole first-SQL pipeline under one common local actor. It does not isolate a single change in the engine.

The actor receives the original request, schema, meanings and scoped glossary. It does not receive seed rows, references, or adjudications. The grader runs on isolated PostgreSQL 17.12 with a read-only role and a Unix socket. The frozen schedule fixes the order of pairs and alternates the order of A and B. The envelope allows at most 144 model calls for the full local pilot.

## Files and offline preflight

- [Protocol](../../../examples/sql_benchmark/data/rc7_multilingual_pilot/protocol.json) freezes the actor envelope, case order and SHA-256 digests of the fixtures, references and pilot runner.
- [Questions](../../../examples/sql_benchmark/data/rc7_multilingual_pilot/questions.json) contains the language triplets. [Fixtures](../../../examples/sql_benchmark/data/rc7_multilingual_pilot/fixtures.json) supplies synthetic schema, rows and scoped metadata. [References](../../../examples/sql_benchmark/data/rc7_multilingual_pilot/references.json) is evaluator-only.
- [Runner](../../../tools/rc7_multilingual_pilot/pilot.py) exposes `preflight`, `run` and `score`. `preflight` hashes the weights and both controller sources, imports both pinned engines with their own interpreters, exercises the first-SQL route with a separate recorded probe, and evaluates the frozen references on PostgreSQL. It does not contact the actor endpoint.

```sh
python tools/rc7_multilingual_pilot/pilot.py preflight \
  --baseline /path/to/OnToGraPh-0.3.0-validation-source.zip \
  --baseline-python /path/to/0.3.0/python \
  --candidate-python .venv/bin/python \
  --model-file /path/to/qwen2.5-3b-instruct-q4_k_m.gguf
```

Preflight verified 18 determinate reference queries and 12 ambiguity witnesses. Both archived controllers dispatched the protocol smoke query after exactly three metadata actions, and the gate unit tests confirmed that one lost pass fails even when net gains are positive. No model calls were made. The actual loopback model connection and the leaderboard-independent scoring of the 72 pairs belong to the subsequent authorized local run.
