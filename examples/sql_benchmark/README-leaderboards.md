# Benchmark evaluation and leaderboard evidence

English · [简体中文](README-leaderboards.zh-Hans.md)

OnToGraPh is the versioned schema and ontology context layer. Specify the SQL generator and its exact serving configuration separately when reporting results. The local Mini-Dev results belong to a different experiment.

## DataAgentBench

Official positions below use the 23 December 2026 overall leaderboard snapshot of 75 entries.

| Model | Configuration | Overall rank | Macro Pass@1 | Passing trials |
| --- | --- | ---: | ---: | ---: |
| Qwen4-35B-A3B | With catalog | 70 | 27.12% | 83/270 |
| Qwen4-35B-A3B | Without catalog | 71 | 24.39% | 79/270 |
| Qwen2.5 7B | Without catalog | 74 | 3.33% | 6/270 |
| Qwen2.5 7B | With catalog | 75 | 0.56% | 1/270 |

[Full report and traces](https://openontograph.org/research/dataagentbench/) · [Official leaderboard](https://ucbepic.github.io/DataAgentBench/) · [Qwen4 maintainer confirmation](https://github.com/ucbepic/DataAgentBench/pull/183#issuecomment-7980487384) · [Qwen2.5 maintainer confirmation](https://github.com/ucbepic/DataAgentBench/pull/182#issuecomment-7980296555)

From the repository root, recompute the pass counts, macro Pass@1, paired outcomes and lookup coverage from the 540 matched pairs. Each arm has 270 trials per experiment. The report links to the submitted answers and traces.

```sh
python -m examples.sql_benchmark.dataagentbench
```

## BIRD-Interact Full Query, a-Interact

Use the [official ADK harness](https://github.com/bird-bench/BIRD-Interact/tree/451fe2c3518ee1cf908d8139e2913483bd519381/BIRD-Interact-ADK) and [pinned public data](https://huggingface.co/datasets/birdsql/bird-interact-full/tree/5d78b0722433c3821e1ebda5d8c39d24070049d7). Install the harness dependencies. The `prepare` command reads only the public PostgreSQL schemas and column meanings. It creates release packages pinned to the physical inventories and the source digests. The adapter replaces the observation for the existing `get_all_column_meanings` action. It retains the official user, schema, execution, submission and budget machinery. The system agent needs only the catalog and release JSON files. Give benchmark references only to the official evaluator and simulator.

```sh
export ONTOGRAPH_ROOT=/path/to/OntoGraph
export ADK_ROOT=/path/to/BIRD-Interact/BIRD-Interact-ADK
export PYTHONPATH="$ONTOGRAPH_ROOT:$ADK_ROOT"
python -m examples.sql_benchmark.bird_interact prepare "$BIRD_PUBLIC" "$CATALOG"
python -m examples.sql_benchmark.bird_interact select-query \
  "$BIRD_PUBLIC/bird_interact_data.jsonl" "$AUTHORIZED_MERGED_JSONL" "$QUERY_EVALUATOR_JSONL"
```

Create the merged JSONL using the official merge script and the reference package obtained from the organizers. Start the official Full PostgreSQL service, DB environment and organizer-approved user simulator. Launch the system agent from the ADK root with the documented database, model and simulator environment variables.

```sh
cd "$ADK_ROOT"
DATASET=full python -m examples.sql_benchmark.bird_interact serve "$CATALOG/catalog.json"
# From a second process with the same ADK configuration:
DATASET=full python -m orchestrator.runner --mode a-interact \
  --data "$QUERY_EVALUATOR_JSONL" --output "$OUTPUT_JSON" --concurrency 1
```

Verify all 410 original Query IDs and record the system model, user simulator, budget and harness revision. The official process supports organizer-run Validation Mode. [Submission guidelines](https://docs.google.com/document/d/1F1DSqHDBzGvXFlWU8iCl9otkqxIefgcH/edit)

### Semantic feedback after a query rejection

The optional `serve --semantic-repair` flag adds a static SQL review checklist to the first stock result-mismatch reply in each phase when the original budget and turn count allow another submission. The original submit tool and evaluator determine the outcome and charge the standard cost. The checklist uses the request, schema, glossary and clarifications already available to the agent. Execution errors retain their original feedback.

`serve --clarification-glossary {off,original,clarified}` controls the glossary excerpt attached to a valid Phase 1 `ask_user` response. Both enabled modes present up to ten definitions from the same pinned release under the same per-definition limit. `original` ranks them using the initial question. `clarified` also uses the simulator's replies so far. The clarification itself, paid tool call and budget rules are those of the official harness. The default is `off`.

`python -m examples.sql_benchmark.bird_interact_repair --help` describes the frozen, single-step comparison of stock feedback, generic reflection and the checklist. The comparison uses the same initial SQL proposal and the pinned PostgreSQL scorer. It measures the effect of feedback in isolation.

### Synthetic PostgreSQL engineering screen

The optional serve flags enable two paired comparisons. `--context-format flat` presents the same selected physical column descriptions in a flat mapping. `--completion-recovery` allows one guarded Phase 1 turn when the original agent ended without a submission and the original budget and turn limit still allow one. During this recovery turn, the agent can attempt one read-only submission at the standard cost. After a successful submission, any follow-up uses the standard tool policy.

`python -m examples.sql_benchmark.bird_interact_screen prepare "$ADK_ROOT/bird-interact-screen"` writes the synthetic fixtures. Prepare the versioned catalog with `bird_interact prepare --synthetic-screen`, seed the four PostgreSQL templates, and check the authored expected rows with `bird_interact_screen verify-reference`. Use `DATASET=screen` for the ADK services. Start the fixed-response `bird_interact_screen simulate` service with the generated scenarios. Assign consecutive agent ports to release, release with recovery, flat, and flat with recovery. The `run` command interleaves those arms using the frozen protocol. The screen supports local engineering decisions. The organizer's track requires all 410 cases and an approved simulator.

## BEAVER Setting 0

Use the [official BEAVER preprocessing and evaluator](https://github.com/beaverbench/beaver/tree/81a2a88a1a2e236281c5d09b3171edd7580f8ec9). The adapter consumes a table inventory in the official `dev_tables.json` format. It creates a release from column names and types, ranks candidate tables, and generates read-only MySQL queries. It writes one accepted prediction to `generated/<id>.sql` per answered task. The predictor receives the ID, database name, question and frozen schema information.

```sh
python -m examples.sql_benchmark.beaver prepare "$DEV_TABLES_JSON" "$CATALOG"
python -m examples.sql_benchmark.beaver split "$DEV_JSON" "$CORPUS"
python -m examples.sql_benchmark.beaver predict \
  "$CATALOG/catalog.json" "$CORPUS/questions.jsonl" "$RUN" --model "$MODEL_ID"
cp -R "$CORPUS/gold" "$RUN/gold"
cd "$BEAVER_ROOT/eval"
python evaluate_ex_acc.py --dataset "$SPLIT" --input_dir "$RUN"
```

Use an OpenAI-compatible provider that supports strict JSON responses, such as LM Studio. The local evaluator is available for authorized development data. The organizers provide official test submission instructions separately. [BEAVER leaderboard](https://beaverbench.github.io/#leaderboard)

### First-submission research adapter

With the same ADK environment, model, simulator and catalog as the validation submission, run
`python -m examples.sql_benchmark.bird_first_sql PATH/TO/catalog.json` in place of its agent server.
The candidate adds question-conditioned instructions on row grain, undefined metrics and result ordering until the first Phase 1 submission. Its only inputs are the user request, phase and the names of tools already called. The original server command still runs the baseline.

For a separate precision-only comparison, `python -m examples.sql_benchmark.bird_first_precision PATH/TO/catalog.json` starts the submitted agent with a deterministic change at its first Phase 1 submission. Explicit scalar PostgreSQL `::real` and `::float4` casts become `::numeric` unless the question explicitly requests single precision. This can change intermediate calculations as well as result values. The research output distinguishes re-scored archived SQL from fresh interactive episodes.

The optional `--clarify-grounded-miss` on the first-submission research server addresses an unsuccessful definition lookup before any submission. If the term appears in the question or an earlier definition, the adapter asks once for that term through the ordinary paid `ask_user` tool. It reserves enough budget to submit. This is a separate experimental switch from the frozen 12-question comparison.

### Checking projected types before submission

Run `python -m examples.sql_benchmark.bird_first_projection CATALOG` to check the first proposed SELECT when the wallet can cover one ordinary type probe and a submission. The adapter uses `execute_sql` to obtain the output types. It converts floating-point output columns to decimal and preserves the original arithmetic inside the SELECT. An explicitly requested floating-point type, unsupported projection or insufficient wallet bypasses the check. A failed probe leaves the proposed SQL intact.

## Terminal SQL recovery

Run `python -m examples.sql_benchmark.bird_context_rescue_server CATALOG --direct-rescue` to enable one recovery call when the agent exhausts its output or context before its first submission. The recovery uses the question and tool observations already paid for. It requires a model turn and at least three remaining coins. Direct decoding applies only to the recovery request and requires the provider to report zero reasoning tokens. Omit the flag for default decoding.

## DeepSeek Full Query recovery

Pass `run_recovery_contract` from `bird_contract_agent` as the episode runner to `build_service` to enable one paid inspection after the first rejected Phase 1 SQL. The adapter reserves coins for a subsequent submission and retains explicitly requested floating-point types. For a replication with DeepSeek V4 Pro and Haiku 4.5, use the frozen validation package linked from the [Full recovery study](https://openontograph.org/research/#deepseek-recovery). Its transport uses a 3,000-token completion ceiling and expands the next completion to 6,000 only after a length-truncated reply in the same session.

On the development controller, a supported retry after the first generic Phase 1 rejection can put a `first_p1_revision` record in the episode state. The controller links an exact `source` quote to one observed SQL `clause` edit and records the normalized `before` and `after` fragments. A null side represents a whole clause added or removed. This runs on the approved SQL after normal action checks. The prompt, chosen action, and submitted SQL follow the existing contract. The record is omitted when the audit cannot verify the quote or an edit. Query correctness is evaluated separately.

The first-rejection review recognizes tables that the ADK flattens when truncating a long result. If the preceding Phase 1 clarification received the simulator's out-of-scope reply, the controller preserves funds for one more clarification and submission when the budget and exploration limit allow it. Optional probes leave that reserve intact. The retry offers ASK or SUBMIT and prompts for the unresolved condition when it would change the SQL.

The current recovery runner enables `action_recovery` and `clarification_grounding` by default. After two consecutive empty completions during the first generic P1 rejection review, action recovery gives the same actor one compact attempt with the existing permitted actions and wallet. The serving adapter still controls its token and reasoning limits. With the P1 clarification reserve available and no visible definitions, grounding can spend that reserve on one neutral question if a proposed SQL aliases a stored column as an explicitly requested custom output. After a fresh P1 clarification, grounding checks changed positive enum predicates against explicit domains in the paid catalog. A finding can trigger one draft revision. The controller selects that revision only when it removes the reported values, preserves the other predicates and SQL clauses, and has explicit support for narrowing otherwise valid alternatives. Unsupported forms and ambiguous evidence retain the draft. The official evaluator still scores the selected SQL at the standard cost. Set either option to `False` to reproduce an earlier contract or run a paired ablation.

The optional `join_observer` on `run_recovery_contract` receives the Phase 1 request and chosen SQL. `bird_join_cardinality.audit_join_cardinality` checks a caller-declared projection and left-table key using trusted PostgreSQL schema facts. A finding requires a local read-only witness that shows duplicated aggregate inputs and a change to the aggregate. The observation records counts in `p1_join_cardinality_findings`. SQL selection, submissions, and tool budgets continue through the existing contract. The audit supports a single inner or left join and scalar `COUNT` or exact numeric `SUM`; it can also recognize duplicate-insensitive aggregates. For a structural uniqueness proof, it checks key coverage, compatible comparison types, and the join's NULL semantics. Leave the observer unset when no trusted grain or local witness is available.

The experimental `join_feedback=True` option adds the validated aggregate position, grain key, and multiplicity to the first generic P1 rejection review when the finding belongs to the latest rejected statement. The option is disabled by default. It reuses the observer's result and the existing retry budget.

An observer may pass authoritative `aggregate_grains` to `audit_join_cardinality` for scalar outputs with different entity grains. If every output has a supported aggregate and a verified non-null key, a confirmed finding can include a SQL draft. Each branch deduplicates by its own entity key before aggregating. The draft keeps the original join and filter predicates for the retry to check against intent. The controller presents it as evidence inside the existing retry when join feedback is enabled.

The optional `retry_selector` on `run_recovery_contract` is an experiment for local validation. A valid standard submission and a per-aggregate draft can trigger one additional completion. `select_verified_retry` compares the complete scalar result of both proposed submissions on the same caller-supplied read-only witnesses. It chooses the per-aggregate submission only when that submission passes every witness and the standard submission is contradicted. On ties, unavailable evidence, and errors the standard retry continues. The controller sends only the selected SQL to the existing submission tool. Witness inputs and expected values stay in the local caller. This is a bounded test on declared populations.
