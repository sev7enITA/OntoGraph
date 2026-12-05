# How OnToGraPh was evaluated on BIRD-Interact

The Full run asks whether a configured SQL agent can answer 410 interactive database questions. The glossary experiments ask how an unchanged model responds when the supplied definitions change. The two designs measure different things. [Manuscript](https://openontograph.org/research/ontograph-text-to-sql.pdf) · [Change history](https://github.com/sev7enITA/OntoGraph/blob/main/CHANGELOG.md) · [Validation build](https://github.com/sev7enITA/OntoGraph/blob/bird-interact-recovery-2026-12-05-r1/docs/BIRD-VALIDATION.md)

## Which models were exercised?

Five actors completed the same twelve questions with Haiku 4.5 as simulated user. Dark bars show correct first submissions and the full bar shows Phase 1 successes. Kimi and DeepSeek Pro shared two successes and each solved one question the other missed. Pro was selected after observing the pilot, on cost and task coverage.

![Correct first submissions and Phase 1 successes for five actors](https://openontograph.org/research/methodology/model-screen.png)

| Model | Role or sample | Observed strength | Limitation or negative result |
| --- | --- | --- | --- |
| Claude Opus 5.5 | SQL actor, 12 scored | Highest observed Phase 1 count (5/12) and most first-SQL successes (4/12). It alone among the five complete agents solved the museum and exchange-traded-funds questions. | Seven questions remained unsolved. The SQL agent alone cost $2.5579. Its Haiku simulator cost was not separately metered. |
| Kimi K3.1 Pro | SQL actor, 12 scored | Submitted SQL on all twelve questions. It solved two at the first submission, completed two follow-ups and alone solved the reverse-logistics question. | The same Phase 1 total as DeepSeek Pro cost 8.4 times as much. Nine submitted answers still missed Phase 1. |
| DeepSeek V4 Pro 0813 | SQL actor, 12 scored | Kept both Flash successes and added the sports-events question. Across twelve tasks that extra success cost about half a US cent more than Flash, including the simulator. | Two episodes ended without SQL. It reached the output ceiling in 19/46 model calls and had the slowest median episode among the three metered pilots (141 s). |
| DeepSeek V4.1 Flash 1017 | SQL actor, 12 scored | Lowest measured end-to-end cost ($0.1181). Both Phase 1 successes also passed their follow-ups. Its median episode took 68 seconds. | It solved two initial requests and missed ten. Clarifications accounted for about 82% of total spending, limiting the savings from its low SQL-agent price. |
| GLM 5.3 | SQL actor, 12 scored | Submitted SQL on every question and revised the households query successfully through both phases. SQL-agent charges were $0.0846. | It solved 1/12 and had no first-submission successes despite 45 submissions. A separate diagnostic run solved 34/220 with different settings, including a budget omitted from the prompt; those results cannot be pooled. |
| Qwen3.8 27B Uncensored Q6_K | SQL actor, 2 scored | The separate first-submission pipeline completed 410 tasks with these weights and Haiku, solving 60 in Phase 1 and 51 at first submission. The originally submitted configuration solved 42/410. | Only two episodes of the current twelve were scored; neither submitted SQL. The third failed a transport check. The other ten have no valid score, so the new pilot cannot be compared as a complete arm. |
| Qwen3-Coder-Next Q3_K_M | separate SQL study | A matched 24-task screen directly compared the coding model with Qwen 27B under the same Qwen simulator and adapter. | Both solved 0/24. This screen found no advantage for switching weights and quantisation. |
| Qwen2.5 3B Instruct | synthetic SQL study | On 30 authored questions, correct executions rose from 7 with schema only and 8 with historical definitions to 17 with current definitions. | Thirteen cases still failed with current definitions. These were synthetic questions and a different evaluation protocol. |
| Qwen2.5 7B | synthetic and SQLite SQL studies | On the same 30 authored questions it solved 14 with schema only, 16 with historical definitions and 26 with current definitions. | On 500 BIRD Mini-Dev cases the local OnToGraPh pipeline solved 31 and the native NVIDIA agent using the same weights solved 34. The synthetic gain did not establish superiority on Mini-Dev. |
| Claude Haiku 4.5 | user simulator | Provided the common user simulator for the five complete local arms. Separate receipts in the three-model extension made clarification costs measurable. | Here it answered clarification requests. These runs give no SQL-agent accuracy score for Haiku. NVIDIA used Opus 5.5 for this role. |
| Gemini 4 Argon | diagnostic reviewer | Proposed retaining an eligible executed query for episodes that ended without submission. This suggested a concrete fallback to test. | A replay of the tested filtered fallback recovered 0/67 additional answers. Reviewer suggestions carry no BIRD score. |
| Dolphin Mistral 24B Venice Edition | diagnostic reviewer | Independently proposed a final submission using evidence already obtained during the episode, drawing attention to missing submissions. | In the blind fallback replay none of 147 additional submissions recovered an answer. The reviewer itself did not run as a scored SQL agent. |
| Gemini 4 Neon High | Later checkpoint review | Suggested checking column permutations and paired SQL clauses. | Suggestions require executable witnesses. |
| GLM4 9B via Ollama | Later checkpoint review | Offered hypotheses on schema differences from an anonymized report. | A different table count alone did not establish the need for another join. |

Qwen2.5 3B also reviewed the checkpoint locally in LM Studio. Qwen3.8 27B Uncensored later served as a manuscript critic. Qwen4 35B A3B, MiniMax M3.1 Flash and Kimi K2.5 appeared in pricing comparisons only. [Pilot results and costs](https://openontograph.org/research/paired-sql-agents/results.json)

## How did a finding change the adapter?

The earlier DeepSeek configuration gained 28 tasks and lost 24 against Qwen. The 24 losses were inspected one by one. Unit, sign, filtering, row grain, projected fields, rounding and event sequence were among the differences. Casting the output alone rescued three archived proposals. After the revision, 11 of the 24 passed in new sessions. The revisited questions had already informed development. [All 24 observations](https://openontograph.org/research/deepseek-recovery/regressions.csv) · [Question-to-evidence graph](https://openontograph.org/research/methodology/discovery-graph.json)

![Four paths from a model observation through a test to an engineering decision](https://openontograph.org/research/methodology/discovery-map.png)

The blanket fallback and a filtered fallback added zero correct answers in their respective replays. The adopted revision included budget-aware output inspection and a higher response cap after truncation. Their individual contributions to the net change remain unknown.

| Main observation in the 24 inspected cases | Cases | Passed in the revised Full |
| --- | ---: | ---: |
| Numeric output type | 3 | 3 |
| Projected fields and granularity | 6 | 4 |
| Measure, sign, units or rounding | 4 | 1 |
| Filter or population | 2 | 1 |
| Number of result rows | 1 | 0 |
| Event sequence | 1 | 0 |
| Join and numeric cast | 1 | 0 |
| Boolean or text representation | 1 | 1 |
| No submitted query | 5 | 1 |

## Why keep the original ER example?

The 94-case checkpoint came from the revised run, after the adapter was frozen. Of the 70 failures, 15 had at least one sufficient dataset-specific explanation under the tested changes. The remaining 55 were unresolved by those checks.

![Case 85: five tables joined by five declared foreign keys, including three shared tables](https://openontograph.org/research/methodology/case85.png)

In checkpoint case 85 the reference used two extra tables. The arrows reproduce the original declared foreign keys, from child to parent, with anonymous labels. Changing a single conditional constant in the second proposal passed the replay while retaining the same three tables. This ruled out a claim that those extra joins were necessary for that verdict. [94-case audit](https://openontograph.org/research/deepseek-recovery/checkpoint94.csv) · [ER graph source](https://openontograph.org/research/methodology/case85.dot)

## What changed on the 410 tasks?

DeepSeek and Haiku solved 64 before and 82 after the revision. Of 410 tasks, 47 passed in both runs, 35 improved, 17 regressed and 311 failed in both. The five reference execution failures kept their original score. [Per-question outcomes](https://openontograph.org/research/deepseek-recovery/episodes.csv)

![Paired outcomes and final observation on 328 failures](https://openontograph.org/research/methodology/paired-full.png)

The reported sixth position is an insertion in a dated Raw DB snapshot. NVIDIA used Opus 5.5 for both roles. Model identity, database setup, prior question exposure and run-to-run variation limit causal interpretation. [Official board](https://bird-interact.github.io/) · [Methods and reproducibility materials](https://openontograph.org/research/#methodology)

## What did the manuscript challenge change?

A separate Qwen3.8 27B Uncensored review in LM Studio questioned the post-hoc actor selection, attribution of bundled revisions, causal reading of foreign keys and independence of a replay. We made the missing Qwen outcomes explicit, distinguished a stored SQL verdict from a new generation and included the case-85 counterexample. We checked the reviewer's suggested simulator change against the two protocols: Haiku stayed fixed in the 64-to-82 comparison. Individual adapter effects and transfer to new domains remain open. This was an automated critique, separate from journal peer review.

## Does the gain persist outside the 24 inspected questions?

On the 386 previously evaluated tasks outside that development subset, the earlier DeepSeek system solved 64 and the revised system solved 71. There were 24 gains and 17 losses. A paired bootstrap over the 22 databases yields +1.81 percentage points with a descriptive 95% interval of −1.88 to +5.93. Repeating the calculation on all 410 gives +4.39 points (+0.75 to +8.33). The remaining 386 still have prior benchmark exposure. [Public counts and intervals](https://openontograph.org/research/methodology/paired-sensitivity.json) · [Offline verification code](https://github.com/sev7enITA/OntoGraph/blob/main/tools/verify_bird_paired_results.py)

The final Inkling methods review includes retry accounting, a new SQL spot check and the scope of the ranking comparison. [Read the audit](https://github.com/sev7enITA/OntoGraph/blob/main/docs/BIRD-FINAL-AUDIT.md)
