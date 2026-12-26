<!-- SPDX-FileCopyrightText: 2026 OnToGraPh contributors
     SPDX-License-Identifier: MIT -->

# BIRD-Interact tabular first-submission holdout

[简体中文](#简体中文)

The [machine-readable protocol](../examples/sql_benchmark/data/bird_p1_tabular_holdout_protocol.json) freezes the design for OnToGraPh 0.3.3-dev at engine commit `9dcee5a`. Status is **HOLD** pending a certified cohort and execution preflight. The local verified Query manifest contains 410 task IDs across 22 database IDs. Each database appears in the historical episode manifest. Those traces remain available for regression checks. This protocol records no new benchmark result or authorization.

## Cohort and pairing

Select eight certified database families with six tabular tasks and three scalar controls each. A nonempty output key in the authoritative, actor-visible task contract defines a tabular case. An explicitly empty key defines a scalar case. Exclude unknown cases before selection. Freeze the same permitted contract inputs for B and C. Build source obligations from the request and permitted schema, metadata or clarifications. Evaluator references and expected outputs stay with the independent scorer.

Certify independence at the database-family level. Resolve canonical IDs, aliases, schema and snapshot fingerprints, and source lineage. Check them against historical episodes and the inventory of development prompts, catalogs, logs, caches, pilot inputs, traces, replays and diagnostics. Record the sources and digests before opening outcomes. Any unresolved lineage makes that family ineligible for certification. With fewer than eight certified families that meet both quotas, stop at HOLD. An unused task ID from an exposed family remains a regression case.

Rank eligible families and tasks by the protocol's SHA-256 seed and canonical fields, using the canonical ID as the tie-breaker. Freeze the first eight eligible families and the first six tabular and three scalar cases in their respective rankings. Record all 72 task IDs, strata, approved contract sources, snapshot bindings and exclusions. Freeze the selection before generation. No outcome-based replacements are allowed.

| Arm | First-submission inputs and behavior |
|---|---|
| A | Flat rendering of the same authorized source schema and metadata. |
| B | Versioned catalog rendering of those sources. Ordinary recovery controller. |
| C | B's checkpoint followed by a read-only PostgreSQL check and at most one deterministic, evidence-backed SQL rewrite. |

Use the same pinned actor, simulator, parameters, token and turn limits, tool permissions and starting coin allowance. At seed 272, B establishes the prefix and draft through the first dispatchable P1 SQL. C takes the same prefix digest, evidence, draft and wallet immediately before dispatch. C preserves B's continuation when it makes no change and both arms have identical budget state. After a rewrite, continue with isolated session, simulator and SQL state. Treatment evidence never enters the actor prompt. The secondary B–A analysis can use the two additional frozen seeds, 273 and 274. Those extra runs are outside the C–B gate.

C can issue at most three native statements on a bound read-only snapshot, each with a two-second timeout. It uses no extra completion or submission slot. Report actual provider cost, benchmark coins, read count, database time and latency. Report sensitivity at the authorized `execute_sql` tariff separately. If Raw requires debits or access rules the frozen runner cannot enforce, the Raw comparison remains on HOLD. A diagnostic result under different permissions carries its own scope.

## Scoring and gate

The independent grader, blind to the arm, scores the first SQL actually passed to `submit_sql` in P1. It uses the official evaluator as the primary verdict and checks native results against the frozen independent reference, with row order applied where required. Scoring receives the submitted SQL after treatment. Probes and later retries are outside the primary measure. For an intact episode, a terminal timeout or failure to dispatch counts as an incorrect first SQL. A documented infrastructure loss before scoring can be replayed once under the identical pinned settings. A remaining missing triplet blocks GO. Hold if more than 10% of tabular verdicts disagree between reference checks, or an unresolved disagreement can change the decision.

Each tabular task contributes once to the denominator of 48, including abstentions and unsupported candidates. Report both-pass, C-only, B-only and neither-pass counts. Net gain is C-only minus B-only. A loss is a B pass that C loses on the same task. Report paired counts by database family and descriptive cluster intervals. Eight families provide an operational screen.

A valid **GO** requires all 72 primary triplets, at least five tabular rewrites, at least **five net gains** on the first tabular SQL, gains across at least **three** families, and at most **40%** of gains from any one family. Permit **zero** first-SQL losses on the tabular cohort, **zero** lost P1 passes across the full cohort and **zero** scalar control differences. On tasks with a follow-up, require nonnegative net P2 passes and at most one P2 loss. Report P1, P2, Reward*, cost, coverage and B–A separately.

A confirmed first-SQL or P1 loss, or a scalar control change on comparable evidence, is **NO-GO**. A complete, sufficiently activated comparison missing the gains, spread or P2 threshold is also NO-GO. Insufficient activation, incomplete evidence, an unbound pool or unresolved execution conditions give **HOLD**. This tightening of the reviewed proposal requires a full primary cohort and rules out any confirmed P1 loss for the current candidate. An operational GO only supports a separately authorized broader comparison.

The execution freeze must additionally bind cohort, dataset, independent evaluator, snapshots, permitted evidence, actor and simulator routes, exact controller settings, budget caps and the authorization for execution. Raw eligibility and the permission and accounting of native reads remain prerequisites for a scored Raw comparison.

## 简体中文

本协议冻结 OnToGraPh 0.3.3-dev 的三组配对试点设计，引擎提交为 `9dcee5a`。本地核验的 Query 清单有 410 个任务和 22 个数据库，22 个均见于历史归档。当前状态为 **HOLD**，待绑定独立样本并完成执行预检。

按数据库来源家族隔离样本。排除开发、调优、诊断、历史试点和回放中使用的数据源，以及其别名、克隆和其他快照。对来源、快照和使用历史留证。按固定 SHA-256 种子选择 8 个合格数据库家族，每个选 6 个表格任务和 3 个标量对照，共 48 和 24 个。无明确粒度的任务不纳入。生成之前冻结样本与依据。结果出现后不得替换。

A 组使用平面元数据，B 组使用同源版本化目录，C 组沿用 B 组首个 P1 SQL 提交前的检查点，并进行只读 PostgreSQL 检查。C 组每个表格任务最多运行三条原生语句，每条限时两秒，最多执行一次由反例支持的确定性改写，不增加模型轮次或提交次数。改写后独立继续会话。标量任务不运行原生检查。运行前核验 Raw 是否允许该读取方式及其预算计量。

独立评估器在 48 个已冻结表格任务上评定首条实际提交的 P1 SQL。完整记录中的未提交或终止超时计失败。基础设施事故仅允许按相同设置重试一次。缺少任一正式三元组则 HOLD。通过门槛要求净增至少 5 个首条 SQL 正确案例，收益覆盖至少 3 个数据库家族，单一家族占比不超过 40%，表格首条 SQL 与全样本 P1 均无通过损失，标量对照无变化。P2 净通过数须非负，最多损失 1 个。至少 5 个表格任务发生实际改写。任一经证实的首条 SQL 或 P1 回退为 NO-GO。B–A、P2、Reward* 和成本单独报告。通过内部试点只支持另行授权的更大规模比较。
