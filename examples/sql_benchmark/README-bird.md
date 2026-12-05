# BIRD Mini-Dev paired evaluation

English · [简体中文](README-bird.zh-Hans.md)

The SQLite research workflow compares four configurations on the same 500 public question IDs. The common generator receives schema alone, schema plus flat descriptions, or schema plus the versioned OnToGraPh projection. The fourth configuration obtains SQL from NVIDIA Auto Ontology's native ReAct path. A win between the full systems covers the whole configured pipeline. The comparison with flat descriptions tests the effect of packaging the same metadata in a release.

## Pin and prepare source data

Use [BIRD Mini-Dev](https://github.com/bird-bench/mini_dev/tree/1c49a375e76c471e218564da3f4617513d33e371) for the SQLite evaluator and database Complete Package. Use the [October 2026 annotation update](https://huggingface.co/datasets/birdsql/bird_mini_dev/tree/5b256b5a9c17478f06ed6912612e9a14d17065c8) for the 500 questions and their gold SQL. Its SQLite JSONL SHA-256 is `926af2a0d1b47e5d0d15a7aa8a34d4721007f4550a881555b6a89496b54a2606`.

Prepare `DB_ROOT/<db_id>/<db_id>.sqlite` and the adjacent `database_description/` directories from the Complete Package. NVIDIA's pinned `scripts/seed/seed_bird.py` converts those CSVs to the adjacent `metadata.json`. Its `_write_metadata_json` helper can do this with a database directory as its sole argument. Keep the question files separate from the metadata directory. Run `prepare` before supplying the annotation JSONL to `split`.

```sh
python3 -m examples.sql_benchmark.bird prepare "$DB_ROOT" out/bird-catalog
python3 -m examples.sql_benchmark.bird split "$PINNED_SQLITE_JSONL" out/bird-corpus
python3 -m examples.sql_benchmark.bird predict \
  out/bird-catalog/catalog.json out/bird-corpus/questions.jsonl \
  out/bird-common --model "$MODEL_ID" --base-url "$MODEL_API"
```

`prepare` validates each source-to-column mapping through a frozen OnToGraPh export and records source database and metadata hashes. The local approvals in this benchmark are scripted. `predict` accepts only fields for the current question, database, difficulty and ID. Per-question evidence and gold SQL are kept out of generation.

After an interruption, repeat the same `predict` command with `--resume` and the existing output directory. The runner verifies saved question IDs, configurations, model IDs and prompt digests. It keeps completed responses, archives the original rows when recovering provider errors and retries those calls. The original manifest and the resume history record the runner versions.

For a separate LM Studio evaluation, set `--base-url http://127.0.0.1:1234/v1`, the loaded `--model` identifier, and `--sql-json-schema --request-seed 127` on every condition. The manifest records these request options. A smaller exploratory corpus requires an explicit `--expected-count` when scoring. The main 500-question protocol retains its original model and request options.

## Native NVIDIA arm

Install the [NVIDIA evaluation stack](https://github.com/NVIDIA/auto-ontology-eval/tree/7eba11ea9c1986c55be9c9acae12b76d57161e98) with its lock file. Create a dedicated PostgreSQL catalog with pgvector. Link `datasets/bird/dev` to the metadata-only database tree. Configure the `POSTGRES_*` variables, a `CONNECTION_STRINGS` entry for each actual database, the same chat model endpoint as the common generator, and compatible embedding and reranking endpoints. Disable interactive mode and leave question-level anchors and exemplars unset.

From the NVIDIA evaluation checkout, run `uv run --frozen python main.py --database-name bird --skip-eval`. Verify that compile completed for all 11 databases and that no database silently lacks its semantic layer before generating predictions. Set `PYTHONPATH` to the root of this OnToGraPh checkout when running the native adapter with that environment's Python.

```sh
python -m examples.sql_benchmark.bird_nvidia \
  "$RUN_ROOT/bird-corpus/questions.jsonl" "$RUN_ROOT/bird-nvidia" --model "$MODEL_ID"
```

The adapter uses the request builder and streaming agent pinned by the NVIDIA evaluation repository. It retains native trace events and errors. The local `nvidia_local_embeddings` adapter is available when the NVIDIA catalog expects 2,048 dimensions and the LM Studio Nomic model yields 768. Padding uses zeros, so cosine similarity is preserved. Its optional reranker uses Nomic cosine. Cite these substitutions as part of the local setup. NVIDIA leaderboard configurations may use different models and budgets.

Resume an interrupted native run with `--resume` and the same questions, model and worker settings. The adapter verifies its checkpoint and archives failed provider responses before retrying them.

After the native compiler completes, export its physical-column semantics to evaluate those descriptions through the same SQL generator as the flat descriptions arm. This uses the compiled `ColumnAttribute` documents, including their descriptions and sample values, with the same lexical selector, flat serialization and size limits. Provide the export's predictions to the scorer alongside the other saved arms.

```sh
python -m examples.sql_benchmark.bird_nvidia_glossary \
  out/bird-catalog/catalog.json "$DB_ROOT" out/bird-nvidia-glossary.json --pg "$CATALOG_DSN"
python -m examples.sql_benchmark.bird predict \
  out/bird-catalog/catalog.json out/bird-corpus/questions.jsonl \
  out/bird-nvidia-common --model "$MODEL_ID" --base-url "$MODEL_API" \
  --nvidia-glossary out/bird-nvidia-glossary.json
```

## Score saved outputs

Use a Python environment with `func-timeout`, `psycopg2-binary` and `pymysql` for the upstream SQLite scorer imports. No model connection is needed at scoring time.

```sh
python -m examples.sql_benchmark.bird_score \
  "$DB_ROOT" "$BIRD_SCORER_DIR" out/bird-catalog/catalog.json \
  out/bird-corpus/questions.jsonl out/bird-corpus/gold.jsonl out/bird-score \
  out/bird-common/predictions.jsonl out/bird-nvidia/predictions.jsonl
```

The scorer calls the pinned BIRD executor with a read-only connection and independently replays the saved queries. It validates complete per-arm coverage and database hashes. Reports include raw outcomes, gains and regressions, difficulty and database breakdowns, timeout diagnostics and a paired database-cluster interval. Mini-Dev is public development material. General superiority requires a comparable native run, an ontology-level ablation and replication on independently held-out questions and another model.

## Secondary retrieval diagnostic

`bird_retrieval` ranks the same physical table candidates for all 500 questions using the frozen OnToGraPh lexical field mappings and the actual Table vectors persisted in NVIDIA's local catalog. It compares all-table coverage and mean table recall at 1, 3 and 5. This component test has its own output and uses neither the native ReAct answering loop nor the SQL accuracy endpoint. Provide the catalog, redacted questions, separate gold file and a read-only PostgreSQL connection. Use the same NVIDIA evaluation environment and embedding model as preparation.

For a question and template holdout, `bird_holdout` takes the [pinned BIRD Dev JSON](https://huggingface.co/datasets/birdsql/bird_sql_dev_20251106/tree/3c11fb193e5439b338e23677fa0aae11e8b85db9), the BIRD Complete Package archive and the October 2026 Mini-Dev annotation JSONL. It saves the retained Dev question IDs, exclusion reasons and source hashes. Pass the original run's `table-vectors.json` as `--vector-snapshot` with the retained count as `--expected-count`. Evaluate top-one all-table coverage on cases with exactly one physical table. The two datasets share schemas.

## Loss-driven SQLite adapter follow-up

Use the [canonical Spider 1.0 download](https://yale-lily.github.io/spider) for a cross-schema transfer check. This workflow seals three eligible Spider Dev questions per database by a fixed digest order. Eligibility requires a nonempty executable reference, schema and normalized-question separation from the BIRD input, and distinct normalized question and SQL text within the sampled database. The reference stays in the scorer's input folder. The generator receives the redacted questions, physical schema, and approved column labels; compile feedback contains a SQLite error message and the previous candidate.

The candidate renders a compact projection of the frozen release, ranks split column identifiers, and can request one repair for selected SQLite compilation errors. The SQLite connection is read-only and the repair uses EXPLAIN. The paired controls measure the historical and compact formats with and without repair, plus the same repair policy on flat original labels. The original Mini-Dev runner remains the development baseline. The follow-up evaluates one SQLite snapshot using BIRD's result-set rule.

```sh
python3 -m examples.sql_benchmark.bird_followup prepare "$SPIDER_ZIP" "$BIRD_REDACTED" "$RUN/locked-spider"
python3 -m examples.sql_benchmark.bird_followup predict "$RUN/locked-spider" "$RUN/lmstudio-run"
python3 -m examples.sql_benchmark.bird_followup_controls "$RUN"
python3 -m examples.sql_benchmark.bird_score "$RUN/locked-spider/databases" "$BIRD_EVALUATOR" \
  "$RUN/locked-spider/catalog.json" "$RUN/locked-spider/questions.jsonl" "$RUN/locked-spider/gold.jsonl" \
  "$RUN/scored-spider-controls" "$RUN/lmstudio-run/predictions.jsonl" "$RUN/controls-predictions.jsonl" \
  --expected-count 60 --timeout 30 --workers 1
```

The default model identifier is qwen25-bird-7b served by LM Studio on loopback. Retain the model SHA-256, runtime settings, input and adapter digests, matched outcomes and repair attempts. Public Spider Dev may have appeared in model training. Treat this as a local transfer study of the adapter pipeline.

## Declared joins and counting grain

The second Spider sample reuses the frozen database snapshots and glossary from the first transfer study. The lock selects up to two questions per database by a new fixed digest order and excludes earlier question IDs, normalized question text and normalized SQL within a database. The balanced target may be smaller when a schema has fewer eligible rows. Both arms use the compact adapter and the same compiler retry. The treatment adds declared primary and foreign keys, a counting-grain check and an explicit instruction on output columns and ties. It reads schema metadata only. Composite foreign keys remain paired. This treatment measures the combined prompt change on new questions with familiar schemas.

```sh
python3 -m examples.sql_benchmark.bird_relationships lock "$SPIDER_ZIP" "$PRIOR_LOCK" "$NEXT/locked"
python3 -m examples.sql_benchmark.bird_relationships predict "$PRIOR_LOCK" "$NEXT/locked" "$NEXT/lmstudio-run"
python3 -m examples.sql_benchmark.bird_score "$PRIOR_LOCK/databases" "$BIRD_EVALUATOR" \
  "$PRIOR_LOCK/catalog.json" "$NEXT/locked/questions.jsonl" "$NEXT/locked/gold.jsonl" \
  "$NEXT/scored" "$NEXT/lmstudio-run/predictions.jsonl" --expected-count "$LOCKED_COUNT" --timeout 30
```

## Grounded PostgreSQL candidate for BIRD-Interact

The a-Interact candidate pays the official tool costs for schema, column meanings and task-visible business knowledge. It verifies the meaning catalog against its versioned release, retrieves relevant business formulas and follows metric names mentioned inside them. It keeps clarification replies and database probe results in the episode. Before submitting a single read-only statement, it resolves unquoted, mixed-case physical identifiers within the PostgreSQL query scope. It reserves three bird-coins for a submission. Both phases use the original evaluator.

Run the service in the pinned BIRD-Interact ADK environment, with the ADK root and this repository on `PYTHONPATH` and the evaluator and simulator ports set for that environment. Supply an inference credential through `BIRD_AGENT_API_KEY` for a hosted endpoint. Use a catalog prepared by `bird_interact prepare`.

```sh
python -m examples.sql_benchmark.bird_grounded_server "$CATALOG/catalog.json" \
  --model z-ai/glm-5.3 --provider wafer/us
```

The standard BIRD orchestrator uses the service's `/init_session` and `/run_session` endpoints. For a local OpenAI-compatible inference server, pass its URL with `--base-url` and its loaded model with `--model`. The December GLM evaluation used the OpenRouter connector with high reasoning and a 6,000-token completion cap. A new endpoint, model, or simulator defines a separate run. A replay of the previously evaluated Full questions measures system performance on that corpus. Independent questions and a same-model comparison are needed to isolate the glossary's contribution.

The validation service includes the initial and remaining bird-coin budget and official action costs in each inference prompt. The earlier 220-episode GLM checkpoint enforced costs in the controller and omitted the numeric budget from the model prompt. Keep the two configurations in separate score ledgers. A complete new run is required to score the validation service.

The GPU research configuration uses the same Qwen 27B Q6_K weights for the actor and for a separate, stateless call from the BIRD user simulator. It uses the official budget callbacks and evaluator, exposes the numeric budget to the actor, and permits one information-gathering action and up to two different submissions per phase. Start the actor with `python -m examples.sql_benchmark.bird_gpu_server CATALOG/catalog.json` after launching the inference gateway and BIRD simulator from the validation bundle. A Qwen simulator and a Haiku simulator define separate system comparisons.

## First-submission research adapter

The combined adapter uses the Qwen weights and Haiku 4.5 user simulator from the submitted configuration. Before the first SQL it checks the requested row grain and ordering, can ask about a named formula after its lookup fails, and can spend one bird-coin checking the types of its output columns. The system agent reads the prepared domain releases through the existing column-meanings tool.

To reproduce the evaluated source, unpack the deposited baseline and overlay `full/candidate/` from the study bundle. Its `full/README.md` lists the environment and command. Verify the adapter files against `evidence/Protocollo-Full-interattivo.json` and the domain packages against `evidence/Catalogo-Full-sha256.json`. The development checkout also contains separate experimental options.

A clarification belongs to the current session. A reusable change to a metric needs a domain definition with its source and scope, followed by registry review, publication and adoption of the new release by the consumer. To measure that change, hold the adapter fixed and run both releases on the same fresh questions.
