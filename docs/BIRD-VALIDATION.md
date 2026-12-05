# Reproducing the OnToGraPh Full Query evaluation

On 5 December 2026 the authors measured 82/410 Phase 1 successes (20.00%) with DeepSeek V4 Pro 0813 through Baidu FP8 and Claude Haiku 4.5 simulating the user. Of these, 57 passed at the first SQL submission. Phase 2 had 58 successes. All 410 Query tasks, including 14 without a submission, count towards the denominator. The requested track is BIRD-Interact Full, Query, Stress, a-Interact. BIRD determines the applicable database setup and official placement.

## Which build to evaluate

Use the [frozen validation package](../site/research/deepseek-recovery/validation-source.zip) in this tag. It contains the evaluated actor service, simulator transport, adapter, release projection, protocol, portable runner and replay instructions. The development tree includes other experiments in `bird_interact.py`, `bird_first_sql.py` and `bird_rank_candidate.py`. The development SQLite pilot also handles the Python 3.10 multi-statement exception in `evaluate.py`. The Full scoring path uses PostgreSQL. Extract the package into an empty directory to keep its imports isolated. Its SHA-256 is `ddf588af50a533966a18f6bb9ee8ef94e5bfe1f232cb759aa3687dcf93b5cd29`.

From the root of the tagged checkout, verify the evidence and read the reproduction steps:

```sh
shasum -a 256 -c docs/bird-interact-recovery.sha256
review_dir=$(mktemp -d)
unzip -q site/research/deepseek-recovery/validation-source.zip -d "$review_dir"
cd "$review_dir"
shasum -a 256 -c SHA256SUMS
cat README.md
```

Use the [upstream ADK revision](https://github.com/bird-bench/BIRD-Interact/tree/451fe2c3518ee1cf908d8139e2913483bd519381/BIRD-Interact-ADK), the official PostgreSQL databases, the authorized references and executable tests from BIRD, and access to both model endpoints. Follow the extracted README to prepare the catalog, launch the three services, score the 410 sessions and replay the submissions. The public dataset metadata supplies the column definitions used to construct the catalog before inference. No provider credentials are included.

## Offline check of the paired results

From the repository root, run `python3 tools/verify_bird_paired_results.py site/research`. The checker reads the two public case tables, the inspected regression list and the IDs in the frozen protocol. It recomputes the original two-run comparison and a post-hoc sensitivity analysis excluding the 24 earlier regressions. [Expected output](../site/research/methodology/paired-sensitivity.json)

When reproducing the agent, build the catalog from the [pinned public dataset](https://huggingface.co/datasets/birdsql/bird-interact-full/tree/5d78b0722433c3821e1ebda5d8c39d24070049d7) with the dependencies in the validation package. Compare the SHA-256 of the resulting `catalog.json` with `catalog_sha256` in the extracted `protocol.json` before starting services. The same protocol gives the SHA-256 of the verified Query file. Use a new empty episode directory for each independent run. Resuming the same directory skips existing IDs. Run the provided validation scripts with normal Python assertions enabled.

## What to compare

| Phase 1 evaluation | Passed | First SQL | Phase 2 |
| --- | ---: | ---: | ---: |
| Previously submitted Qwen configuration | 42 | 39 | 26 |
| DeepSeek before the recovery change | 64 | 48 | 42 |
| DeepSeek after the recovery change | 82 | 57 | 58 |

Against the previous DeepSeek run, 35 questions improved and 17 regressed. The 24 previously inspected regressions account for 11 successes in the new run. The other 386 account for 71. All 410 questions had been evaluated before. The authors independently replayed 1,112 SQL verdicts on fresh databases with zero disagreements. Replay checks stored submissions. New model generations can vary. The five reference execution failures documented in the results retain the evaluator's score. Recorded provider receipts total USD 7.8006 for the recovery run.

At 20.00%, five of the 25 published entries in the dated Raw DB comparison scored higher. NVIDIA Auto-Ontology scored 172/410 with Claude Opus 5.5 in both roles. The chart inserts OnToGraPh for comparison. An official placement requires an independent BIRD evaluation. [Dated snapshot](../site/research/leaderboard-snapshot.json) · [Official board and submission instructions](https://bird-interact.github.io/)

## What the experiment establishes

The reusable SQL projection selects definitions, aliases and field mappings from a release whose digest the caller pins. It includes a concept only when every mapped field is in the caller's allowed column set. The consumer supplies that set and selects its trusted release. The BIRD adapter translates the resulting context and live observations into PostgreSQL actions under the benchmark's budget. Output-type checks after rejection and a larger response allowance after truncation belong to the adapter.

The Full result measures the configured agent, simulator and adapter together. The smaller controlled glossary study compared current and historical definitions on 30 authored questions. A claim about the contribution of versioning on new enterprise tasks calls for a paired comparison on unseen databases, with the same model, simulator, permissions, budget and adapter, varying only the supplied context. A governance evaluation also needs cases with a superseded definition, a withdrawn release and a scope restriction, with observable outcomes for each.

[Per-question outcomes](../site/research/deepseek-recovery/episodes.csv) · [24 inspected regressions](../site/research/deepseek-recovery/regressions.csv) · [94-case diagnostic checkpoint](../site/research/deepseek-recovery/checkpoint94.csv) · [Results and costs](../site/research/deepseek-recovery/results.json) · [Author manuscript](../site/research/ontograph-text-to-sql.pdf) · [Manuscript source](../site/research/deepseek-recovery/paper-source.zip) · [Bilingual study site](https://openontograph.org/research/)

[Methods, model inventory and research figures](https://openontograph.org/research/#methodology) · [Release history](../CHANGELOG.md)

[Final methods audit and retry accounting](BIRD-FINAL-AUDIT.md)
