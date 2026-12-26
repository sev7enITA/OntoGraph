<!-- SPDX-FileCopyrightText: 2026 OnToGraPh contributors
     SPDX-License-Identifier: MIT -->

# BIRD-Interact tabular first-submission holdout

[简体中文](#简体中文)

The [machine-readable protocol](../examples/sql_benchmark/data/bird_p1_tabular_holdout_protocol.json) freezes design **v2** for OnToGraPh 0.3.3-dev at engine commit `9dcee5a`. It supersedes the first freeze at `70bbe0b` and keeps the original cohort sizes and seeds. Status is **HOLD** pending a certified cohort and execution preflight. The local verified Query manifest contains 410 task IDs across 22 database IDs. Each database appears in the historical episode manifest. Those traces remain available for regression checks. This protocol records no new benchmark result or authorization.

The [cohort audit](../examples/sql_benchmark/data/bird_p1_tabular_holdout_cohort_audit.json) compares the public Full task manifest with the local verified input and historical episode indexes. The published file contains 410 Query tasks and 190 Management tasks. Its 22 database IDs all occur in the Query history. Exact matches within this release are sufficient to exclude all 22 from enrollment. The ADK README reports 26 Full databases; enrollment uses the published task IDs and their database assignments. The audit records **0/8 families, 0/48 tabular tasks and 0/24 scalar controls**. A separate eligible task manifest with auditable database lineage is needed before selection. [Public Full task files](https://huggingface.co/datasets/birdsql/bird-interact-full/tree/main) · [ADK dataset documentation](https://github.com/bird-bench/BIRD-Interact/blob/main/BIRD-Interact-ADK/README.md#dataset)

## Cohort and pairing

Select eight certified database families with six tabular tasks and three scalar controls each. A nonempty output key in the authoritative, actor-visible task contract defines a tabular case. An explicitly empty key defines a scalar case. Exclude unknown cases before selection. Freeze the same permitted contract inputs for B and C. Build source obligations from the request and permitted schema, metadata or clarifications. Evaluator references and expected outputs stay with the independent scorer.

Certify independence at the database-family level. Resolve canonical IDs, aliases, schema and snapshot fingerprints, and source lineage. Check them against historical episodes and the inventory of development prompts, catalogs, logs, caches, pilot inputs, traces, replays and diagnostics. Record the sources and digests before opening outcomes. Any unresolved lineage makes that family ineligible for certification. With fewer than eight certified families that meet both quotas, stop at HOLD. An unused task ID from an exposed family remains a regression case.

Rank eligible families and tasks by the protocol's SHA-256 seed and canonical fields, using the canonical ID as the tie-breaker. Freeze the first eight eligible families and the first six tabular and three scalar cases in their respective rankings. Record all 72 task IDs, strata, approved contract sources, snapshot bindings and exclusions. Freeze the selection before generation. No outcome-based replacements are allowed.

| Arm | First-submission inputs and behavior |
|---|---|
| A | Flat rendering of the same authorized source schema and metadata. |
| B | Versioned catalog rendering of those sources. Ordinary recovery controller. |
| C | B's checkpoint followed by a read-only PostgreSQL check and at most one deterministic, evidence-backed SQL rewrite. |

Use the same pinned actor, simulator, parameters, token and turn limits, tool permissions and starting coin allowance. At seed 272, B establishes the prefix and draft through the first dispatchable P1 SQL. C takes the same prefix digest, visible evidence, structured obligations, first draft and wallet immediately before dispatch. Freeze this checkpoint before treatment has seen any outcome or counterexample. C preserves B's continuation when it makes no change and both arms have identical budget state. After a rewrite, continue with isolated session, simulator and SQL state. Treatment evidence never enters the actor prompt. The secondary B–A analysis can use the two additional frozen seeds, 273 and 274. Those extra runs are outside the C–B gate.

C can issue at most three native statements on a bound read-only snapshot, each with a two-second timeout. It uses no extra completion or submission slot. Freeze permitted routes, tariffs, spending ceilings and stop policy. Verify actual route, provider receipts, tokens, benchmark coins, read count, database time and latency. Report sensitivity at the authorized `execute_sql` tariff separately. If Raw requires debits or access rules the frozen runner cannot enforce, the Raw comparison remains on HOLD. A diagnostic result under different permissions carries its own scope.

## Independent checks

Before any generation, the grader seals two task-specific PostgreSQL variants and independent references for each tabular task. One changes join multiplicity or equal-valued contributions while preserving the original task contract. The other challenges an independent obligation, such as a filter, NULL behavior, output key, numeric type or ordering. For every claimed first-SQL gain and every rewrite of an independently correct B query, run the fixed B and C SQL on both variants. C must meet the independent reference in both. The variants stay outside BIRD trajectories and never reach the actor. A result difference must be attributable to the governed output and grain. The check compares row keys, projected columns and native types, and required row order with independently defined expectations.

The separate offline regression panel contains at least 60 independently known-correct SQL statements, including at least 40 tabular statements and at least 24 tabular statements with completed native checks. Use historical and synthetic fixtures here. Cover duplicates and equal amounts, NULL and unmatched rows, duplicate-insensitive queries and signed changes that cancel globally. Include correct results with required keys, columns, types and ordering. Require zero lost passes and zero false contradictions. Use additional negative fixtures with separately frozen expectations. A fan-out fix must not certify a query that still has an incorrect independent filter. Verify the approved relation allowlist, actual snapshot identity and repeatable read-only binding at preflight and account for those checks separately. Exercise timeout and driver failure paths and verify fallback to the original SQL. Record unsupported cases, unknown evidence and read failures separately. Neither the variants nor the regression panel adds a fourth benchmark arm.

## Scoring and gate

The independent grader, blind to the arm, scores the first SQL actually passed to `submit_sql` in P1. It uses the official evaluator as the primary verdict and checks native results against the frozen independent reference, with row order applied where required. Every counted first-SQL gain also requires independent confirmation. Scoring receives the submitted SQL after treatment. Probes and later retries are outside the primary measure. For an intact episode, a terminal timeout or failure to dispatch counts as an incorrect first SQL. A documented infrastructure loss before scoring can be replayed once under the identical pinned settings. A remaining missing triplet or any unresolved verdict disagreement blocks GO. Preserve both verdicts and the resolution record.

Each tabular task contributes once to the denominator of 48, including abstentions and unsupported candidates. Report both-pass, C-only, B-only and neither-pass counts. Net gain is C-only minus B-only. A loss is a B pass that C loses on the same task. Report paired counts by database family and descriptive cluster intervals. Eight families provide an operational screen.

A valid **GO** requires all 72 primary triplets and all independent checks. Require at least six tabular rewrites and **six net first-SQL gains** across at least **four** families. A family may account for at most **one third** of gains. Require at least **two net tabular P1 gains** in at least **two** families. Permit **zero** first-SQL losses on the tabular cohort and **zero** lost P1 or P2 passes. Scalar controls must agree on first SQL, P1 and P2, with no treatment reads. The follow-up safeguard requires at least six B P2 passes across three families. Report retrieval and shape diagnostics separately from SQL correctness. Report P1, P2, Reward*, coverage, cost and B–A separately.

A confirmed first-SQL, P1 or P2 loss, a scalar control change, a failed variant or regression check, or a false contradiction on known-correct SQL is **NO-GO**. A complete, sufficiently activated comparison missing a gain or spread threshold is also NO-GO. Insufficient activation or follow-up controls, incomplete evidence, an unbound pool or unresolved execution conditions give **HOLD**. An operational GO only supports a separately authorized broader comparison. BIRD Raw eligibility and official standing remain separate from this engineering outcome. DataAgentBench uses its own cohort and gate.

The execution freeze must additionally bind cohort, dataset, independent evaluator, snapshots, permitted evidence, actor and simulator routes, exact controller settings, budget caps and the authorization for execution. Raw eligibility and the permission and accounting of native reads remain prerequisites for a scored Raw comparison.

## 简体中文

本协议冻结 OnToGraPh 0.3.3-dev 的三组配对试点设计，引擎提交为 `9dcee5a`。本地核验的 Query 清单有 410 个任务和 22 个数据库，22 个均见于历史归档。当前状态为 **HOLD**，待绑定独立样本并完成执行预检。

[样本审计](../examples/sql_benchmark/data/bird_p1_tabular_holdout_cohort_audit.json) 对照了公开任务清单和历史索引。Full 清单包括 410 个 Query 任务和 190 个 Management 任务，涉及的 22 个数据库均出现在历史 Query 中。ADK 文档列出 26 个 Full 数据库，样本筛选以发布的任务及其数据库标识为依据。本次确认 0/8 个数据库家族、0/48 个表格任务和 0/24 个标量对照。

按数据库来源家族隔离样本。排除开发、调优、诊断、历史试点和回放中使用的数据源，以及其别名、克隆和其他快照。对来源、快照和使用历史留证。按固定 SHA-256 种子选择 8 个合格数据库家族，每个选 6 个表格任务和 3 个标量对照，共 48 和 24 个。无明确粒度的任务不纳入。生成之前冻结样本与依据。结果出现后不得替换。

A 组使用平面元数据，B 组使用同源版本化目录，C 组沿用 B 组首个 P1 SQL 提交前的检查点，并进行只读 PostgreSQL 检查。C 组每个表格任务最多运行三条原生语句，每条限时两秒，最多执行一次由反例支持的确定性改写，不增加模型轮次或提交次数。改写后独立继续会话。标量任务不运行原生检查。运行前核验 Raw 是否允许该读取方式及其预算计量。

生成前，为每个表格任务封存两项变体及独立参考结果。第一项改变连接的重复程度或相同数值的贡献，第二项检验独立条件，例如过滤、NULL、行键、类型或排序。每个计入收益的案例及每个被改写的已正确案例均须通过针对固定 SQL 的两项检查。另设至少 60 条已确认正确的 SQL 作为离线回归对照，其中至少 40 条为表格查询，且至少 24 条表格查询完成原生检查。要求零损失、零错误矛盾。单独检查连接重复修复后仍存在独立过滤错误的反例。验证真实快照和只读绑定，并检验超时及驱动失败时是否保留原始 SQL。

独立评估器评定 48 个表格任务的首条实际提交 P1 SQL。完整记录中的未提交或终止超时计失败。基础设施事故最多按相同设置重试一次。缺少任一三元组或存在未解决的评分分歧时为 HOLD。v2 要求至少改写 6 例，首条 SQL 净增至少 6 例并覆盖至少 4 个数据库家族，单一家族占比不超过三分之一。表格任务 P1 净增至少 2 例并覆盖至少 2 个家族。表格首条 SQL、P1 和 P2 均不得损失任何已通过案例，标量对照不得变化。P2 对照须在 B 组至少有 6 个通过案例，分布于至少 3 个家族。确认的损失、变体或回归检查失败均为 NO-GO。单独报告 B–A、P2、Reward* 和费用。内部试点结论与官方 Raw 排名分开。
