# Final methods audit of the OnToGraPh BIRD study

On 5 December 2026 we used Inkling-2-mini-uncensored (Q4_K, running locally in LM Studio) as a critical reader of the author manuscript. The model was asked to identify objections that could be tested against the paper or the artifact. The authors checked the objections against the frozen evaluation and the published case tables. The scientific interpretation below is the authors' responsibility. The model received all 23 pages in short excerpts plus a separate challenge on the main quantitative claims. We checked its comments against the full paper. One comment invented a +0.5-point native comparison with p = 0.0001; the actual Mini-Dev result is −0.60 points with question-level exact McNemar p = 0.755. Another comment suggested a larger action vocabulary in the revised DeepSeek run. Both frozen actor schemas use ASK, PROBE and SUBMIT. We rejected both premises.

## Mini-Dev endpoint and decision rule

Inkling questioned the hierarchy of endpoints. The archived [Mini-Dev protocol](../site/research/methodology/mini-dev-protocol.md) specifies the native head-to-head comparison, a minimum lift of two percentage points, a positive lower database-cluster interval bound, and preservation of the sign when omitting each database. The measured difference was −0.60 points. We checked the protocol bytes against its original local SHA-256 lock (`8abe93221c62014e186dc8c91f277524e7370a32960db3afa9bee77dbed33b97`); this documents identity, not an external preregistration timestamp. The manuscript now labels other contrasts as descriptive.

## Development exposure and statistical uncertainty

| Cohort | Earlier DeepSeek | Revised DeepSeek | Gains | Losses | Change, percentage points | Descriptive 95% database-cluster interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| All 410 | 64 | 82 | 35 | 17 | +4.39 | +0.75 to +8.33 |
| 24 inspected earlier failures | 0 | 11 | 11 | 0 | +45.83 | Selected on earlier failure |
| Remaining 386 previously evaluated tasks | 64 | 71 | 24 | 17 | +1.81 | −1.88 to +5.93 |

The earlier model had to have failed a task for it to enter the inspected set. Eleven of the 18 net gains occurred there. The second interval includes zero. Both intervals condition on one run of each configuration and resample whole databases; they do not capture variability from new model generations. Leaving one of the 22 databases out at a time gives +3.33 to +4.87 points for the full cohort and +0.55 to +2.44 for the remaining 386. The latter is an exploratory sensitivity analysis. All 386 had appeared in earlier project evaluations.

From the repository root, `python3 tools/verify_bird_paired_results.py site/research` recomputes these numbers offline. It joins the two public episode files by the identifiers in the frozen protocol and reconstructs the inspected set from the earlier Qwen and DeepSeek outcomes. [Recorded output](../site/research/methodology/paired-sensitivity.json)

## Checks against the evaluation records

- Rebuilding the catalog from the pinned public schema and metadata produced the frozen digest for the 22 databases. The authorized Query input also matched its frozen digest. [Setup and digests](BIRD-VALIDATION.md)
- The 410 distinct final session files matched their saved replay hashes. The public CSV and both sets of records agree on 57 first SQL successes, 82 Phase 1 successes, 58 Phase 2 successes and 1,112 submitted SQL verdicts.
- On the first launch, 356 distinct tasks received a score, with 75 Phase 1 passes. The other 54 were interrupted. Each later received one score after a fresh start, with seven passes. The two sets of scored IDs were disjoint. The saved pre-retry hash list covered 355 original sessions; the remaining original session appears in the first launch log and its final file matches its replay hash. Model receipts, including those returned for interrupted work, sum to USD 7.80064552488.
- For a new execution check, we selected one task with at least one SQL submission in each of the four paired Phase 1 outcome cells. Within a cell we selected the smallest SHA-256 digest of the UTF-8 string `inkling-final-audit-v1:` followed by the task ID. Each used a fresh task database under the same evaluator. The four IDs were `reverse_logistics_4` (3 submissions), `cross_border_4` (4), `insider_trading_8` (3) and `fake_account_9` (2). All 12 replayed verdicts matched. The original complete replay is a separate, earlier check. Fresh actor generations and an external BIRD run remain open.

## What the evidence supports

The primary result is an author-run system score of 82/410. The versioned-definition hypothesis has different evidence: current definitions improved accuracy on the 30 authored glossary questions, while a matched 22-question BIRD first-submission comparison gave 1/22 in both visible and masked conditions. The shared-generator Mini-Dev arms gave 31/500 with the OnToGraPh projection, 33/500 with flat source descriptions and 27/500 with NVIDIA column semantics. That experiment addresses packaging with fixed weights; the Full comparison combines actor and controller choices across systems. Each experiment has its own comparison and scope.

Inkling flagged an ambiguity in Figure 2. Three stored proposals passed when only the output type changed. The six successful live typed retries among 86 attempts have no matched live control. The caption now distinguishes the two kinds of evidence. A causal estimate for casting in the revised Full remains open.

The final-failure categories describe observed discrepancies. More than one semantic mechanism may explain an episode. The audit of the first 94 completed episodes is ordered by completion time and is exploratory. The 15 sufficient diagnostic explanations concern the 70 failures in that checkpoint.

Five of 25 published entries in the dated Raw DB snapshot scored above 20%; the next published score was 80/410. The earlier 64/410 result shows why tie handling matters: it yields a shared ninth at two-decimal display precision, and tenth when the source's mixed numeric precision is used. At 82/410 both conventions give sixth. BIRD determines the official setup category and placement. NVIDIA used Opus 5.5 as both SQL agent and simulator. [Dated snapshot](../site/research/leaderboard-snapshot.json) · [BIRD board](https://bird-interact.github.io/)

Inkling also flagged the early 30-case checkpoint and the evaluator’s treatment of reference queries. We linked the historical checkpoint to the later Full in the manuscript. Both DeepSeek runs failed all five tasks with a reference-execution error in the final diagnostic. Excluding the same five IDs yields 64/405 and 82/405 (+4.44 points) as an exploratory check. Official-rule denominators stay at 410.

The actor, simulator and frozen validation ZIP were preserved. This revision adds evidence about the recorded runs. A prospective, domain-held-out trial with repeated generations, a fixed simulator and controlled changes to the semantic context is required to estimate transfer and separate the contributions of model, adapter and ontology.
