# OnToGraPh 1.0.0rc1 · structural zero-shot SQL

The BIRD canary candidate pins engine commit `85f224ed22c58a89234dd816ed1fa59a64551cf7` and source archive SHA-256 `29ec250c7d5f3e834e192867b24428dbd47207c2f16a7fb918d93e152fdc18bc`. The Git release tag also includes these diagrams. The pinned engine package is the artifact used for execution.

## Workflow comparison

![Two pipelines from paid metadata to the first P1 submission, with an optional clarification or probe on 0.3.0 and a request contract on 1.0.0rc1.](workflow.svg)

![A qualifier is rewritten only when the derived source directly projects the fields from that exact inner alias.](alias-review.svg)

The default first submission uses the episode request and its three initial budgeted metadata calls. No ASK or PROBE precedes the first submitted SQL. Once a rejected first submission returns, the controller can use evidence to choose a clarification, probe or targeted revision within the remaining budget. The [semantic contract](../../sql-semantic-contract.md) specifies the conditions and recorded decisions.

## What has been measured

![Horizontal bars for the archived 0.3.0 outcomes and the 350 of 410 strict first SQL promotion target.](evidence.svg)

The 21 December 0.3.0 author run recorded 55 correct first submissions, including 27 strict zero-shot, 85 Phase 1 passes and 54 Phase 2 passes. The alias qualification retained all 139 accepted SQL submissions in the 410 archived episodes. The full release gate requires 350 correct strict first submissions on 410 tasks and zero paired losses. The canary measures eight pinned episodes and has a cap of USD 5, one worker and 25 minutes, with fallback disabled. Aggregate canary results are reported separately after the run. [Historical evaluation and DB setup discussion](https://github.com/bird-bench/BIRD-Interact/issues/21)

## 简体中文

候选版的默认路径在首次 P1 SQL 提交前只使用当前请求及三项有成本的元数据。0.3.0 在首次提交前可选择澄清或探查。新版先建立请求契约，并仅在派生来源能证明内部别名与直接投影关系时修正限定符。首次提交被拒绝后，控制器恢复预算受限的交互。

离线复核覆盖 410 个归档任务，保留全部 139 条已通过的 SQL。晋级目标为 410 次首次零样本 SQL 中至少 350 次正确，而且配对比较无首次通过损失。传输试跑使用固定八项任务、单工作进程、25 分钟及 5 美元上限。
