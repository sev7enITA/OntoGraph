# SQLite glossary pilot

English · [简体中文](README.zh-Hans.md)

Does giving the same model the current version of a business glossary improve the SQL it writes? This offline warehouse pilot compares schema alone, schema plus the current glossary, and schema plus the previous glossary. The warehouse, business definitions and approvals are synthetic.

For submissions to the public BIRD-Interact and BEAVER leaderboards, see the [evaluation adapters](README-leaderboards.md).

## Run the pilot

From the repository root, use Python 3.10 or later and an OpenAI-compatible chat completions endpoint. Start the local server in LM Studio and use the model ID it shows. The runner writes to a new directory.

```sh
python3 -m examples.sql_benchmark.run \
  --model qwen2.5-3b-instruct \
  --output out/sql-glossary-local
```

Use `--prepare-only` to create the experiment manifest and validate the expected results without calling a model. Use `--limit 3` for a connection and scoring smoke test. For endpoints that implement Qwen chat-template settings, `--no-thinking` disables the thinking pass. See the program's `--help` for the full options.

Gemini 4 uses the same runner with an existing API key and an explicit thinking level. The hosted endpoint receives the synthetic schema, glossary and questions.

```sh
python3 -m examples.sql_benchmark.run \
  --base-url https://generativelanguage.googleapis.com/v1beta/openai/ \
  --model gemini-4-neon --reasoning-effort high --max-tokens 4096 \
  --api-key-env GEMINI_API_KEY --output out/sql-glossary-gemini
```

## What the adapter supplies

`ontograph.sql_context.project_sql_context(bundle, expected_release, allowed_columns)` verifies an exported package against a release digest retained by the caller. It projects concept IDs, terms, aliases and definitions connected by `mapsTo` to physical `table.column` labels. A concept is omitted when any mapped column is outside the supplied allowlist. The result carries the release digest and effective time for attribution. The caller selects the release for its evaluation time and controls whether that glossary is safe to share. Package integrity establishes the identity of the exported content. Activation and distribution authority come from the owning registry and deployment.

The fixture publishes two versions through the local registry and simulates the old version's observed withdrawal. Three definitions change, covering booked revenue, returned units and trading customers. The same physical schema remains available in every arm.

## How the measurement works

- The 30 questions cover 12 cases for changed terms, eight for stable terms and ten answerable from the schema. All definitions are sent in each glossary arm. Each model sees the same question, schema, instructions, completion cap and temperature in all three arms, in separate conversations and a seeded arm order.
- The model returns SQLite SQL as JSON. Gold queries and expected rows stay in the evaluator. SQL is executed against three read-only snapshots of the warehouse. A task passes when the returned column count and result multiset match on every snapshot. Duplicate rows count. The pilot questions never require an output row order.
- `manifest.json` records model settings, selected questions, snapshots and digests. `predictions.jsonl` records each response, prompt digest, outcome and any usage returned by the endpoint. `report.json` records cohort totals and names improved and regressed cases. An incomplete run retains its predictions and exits before writing a summary.
- The additional replay checks how much formatting affected accuracy. It uses the same logged responses and execution checks, also accepting an unwrapped `SELECT` or `WITH` statement returned as-is. The JSON-contract result remains the primary measure.

```sh
python3 -m examples.sql_benchmark.replay out/sql-glossary-local
```

## Observed results on 30 November 2026

Both local runs completed all 90 calls using Q4_K_M quantization. A cell counts correct SQL across all three snapshots and uses the primary JSON response contract.

| Model and runtime | Schema only | Historical glossary | Current glossary | Current vs. schema |
| --- | ---: | ---: | ---: | ---: |
| Qwen2.5 3B Instruct · LM Studio | 7/30 | 8/30 | 17/30 | 11 improved, 1 regressed |
| Qwen2.5 7B · Ollama | 14/30 | 16/30 | 26/30 | 12 improved, 0 regressed |

On the 12 questions about changed definitions, the current glossary scored 6/12 and 8/12, while the historical glossary scored 0/12 with either model. The 7B model still missed all four trading-customer questions, which require linking customers to posted invoices through orders. The 3B model incorrectly applied the glossary's current meaning of returned units to one question that explicitly requested the rejected quantity. The bare-SQL replay gave 8/30, 11/30 and 20/30 respectively for the 3B model. The 7B scores stayed the same.

Gemini 4 Neon High reviewed the methodology in Antigravity. Its review highlighted clustered questions, coincidental result matches and the additional tokens in the glossary prompts. The final fixtures vary market sizes across snapshots. The tests check that historical queries differ from current gold on at least two snapshots for every changed-definition question and reject selected mutations such as a dropped filter and a swapped column order. The mean prompt sizes were approximately 329, 715 and 771 tokens respectively, so the observed gain includes the effect of providing that extra context.

## Scope of the evidence

For the public-data comparison, see the [BIRD Mini-Dev paired evaluator](README-bird.md) · [简体中文](README-bird.zh-Hans.md).

The cases cluster around five glossary concepts from one warehouse. The current glossary adds more information than schema alone, and the historical glossary shows what changes when outdated meanings enter the prompt. A further comparison with identical definitions and weaker version handling would test the contribution of the release machinery to selection. A public study should use unseen schemas and independently authored questions, lock the allowed source materials and model settings before inference, and include a context of comparable length without relevant definitions. Apply the benchmark's official scorer for any leaderboard result. [BIRD Mini-Dev](https://github.com/bird-bench/mini_dev) · [BIRD-Interact](https://bird-interact.github.io/)
