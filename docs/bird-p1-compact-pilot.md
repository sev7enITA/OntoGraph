<!-- SPDX-FileCopyrightText: 2026 OnToGraPh contributors
     SPDX-License-Identifier: MIT -->

# BIRD-Interact Phase 1 first-truncation pilot

[简体中文](#简体中文)

**Preregistered design.** The [machine-readable gate](../examples/sql_benchmark/data/bird_p1_compact_pilot_gate.json) entered the repository at `ee95238`. This document specifies how to apply the gate in a future pilot. It records no pilot results and authorizes no execution or submission.

**Frozen candidate cohort.** The [execution freeze](../examples/sql_benchmark/data/bird_p1_compact_pilot_freeze.json) fixes 12 archived trigger episodes and six controls, the database snapshot, the actor and simulator routes, and a USD 10 ceiling. Every trigger uses the first model turn in P1. The six controls use archived responses, with predefined metadata changes for four of them. The offline preflight checks the cohort on the current controller. A live evaluation still requires the pinned ADK evaluator and transport bindings, verified routes and rates, and separate authorization.

## Comparison and trigger

The proposed setting is BIRD-Interact **Full, Query, Stress, a-Interact, Raw DB**, subject to eligibility confirmation. Both arms use the same pilot build derived from development baseline `1f09aebe`. A uses the existing generic format retry. B is the proposed compact retry on that base. The historical Raw freeze `54468d24` and the submitted stable 0.3.0 build are historical references. Neither is the control for this comparison.

Use the first eligible Phase 1 truncation in each episode. The provider must report `finish_reason == "length"` for the controller-visible completion, and the normal validation path must find no dispatchable action. An empty string, malformed JSON or a timeout is insufficient by itself. A complete, permitted, budget-feasible action follows ordinary dispatch even when the response carries `length`. Missing metadata cannot establish a trigger. The completion remains compatible with string consumers and exposes the optional `.finish_reason` attribute. Preserve the metadata at the provider boundary and record it alongside the action-validation result. Keep provider transport attempts separate in the trace from the controller's retry slot.

| Pilot setting | Behavior at the first qualifying checkpoint |
|---|---|
| `p1_truncation_pilot=None` | Pilot off. The controller follows its ordinary format-recovery path. |
| `p1_truncation_pilot="generic"` | Arm A uses the existing generic format retry in its next eligible completion slot. |
| `p1_truncation_pilot="compact"` | Arm B uses the compact prompt in that same slot under the same action permissions and generation limits. |

The arms fork from one frozen state immediately before the retry. Preserve the request, permitted schema and catalog information, observations already acquired, validation state, attempted SQL and remaining coins. Compact formatting can reorganize the same visible evidence. It cannot reveal knowledge before its ordinary discovery point, import answers from another episode or expose reference SQL, fixtures with expected answers or evaluator-only gold to either actor. The independent evaluator and official simulator retain only their authorized inputs. Isolate post-fork episode state, database state and simulator histories.

Treatment adds no completion, query, probe, submission slot or BIRD coins. Keep every other flag and continuation rule identical. Any existing rescue path must have the same limits in both arms. Never use an extra rescue to make up for a failed pilot slot. Count the action from that slot first. If it dispatches a permitted `ASK` or `PROBE`, follow the same preregistered continuation and official P1 stop rule in both arms. Freeze any continuation call limit before launch. The final P1 verdict can reflect the resulting action sequence. End this pilot at the P1 verdict or the ordinary P1 terminal condition. No P2 or Reward measurement is needed for this gate.

In both arms the measured slot uses one model completion. The legacy empty-action rescue, aggregate selector and auxiliary clarification completion cannot run inside that slot. The ordinary rules apply to subsequent turns. Everything else in the retry context, including the user message, visible schema, budget reminder and review evidence, stays identical at the fork.

Shadow observation is a separate mode and stays inactive for this comparison. It cannot generate an action or influence the prompt, tools, wallet or verdict. A future shadow study needs its own manifest and results.

## Cohort and controls

Freeze a screening pool before seeing pilot outcomes. Keep known development cases, prior tuned-on episodes, the six-case pilot, archived scored traces and synthetic fixtures in the diagnostic or regression set. Exclude cases with shared database or source lineage from a claimed independent holdout when the source has already informed tuning. If the official pool has no qualifying unseen origin, label a valid future comparison as an **operational pilot on a previously exposed pool** and keep any transfer claim pending. Replaying a shared prefix establishes comparability within the pair.

One possible sampling rule is to freeze the eligible IDs, source-family groups, a public seed and a screening cap. Order the eligible IDs by the hash of seed and ID, with a predeclared per-source cap. Screen one common prefix per eligible episode in that order. Select the first eligible trigger per episode and the first prespecified number of non-trigger controls. A practical planning target is at least 12 trigger pairs and 6 controls spread across database families. This is a proposed enrollment rule. It establishes neither statistical power nor an expected effect. Set exact counts, cap and control categories in the recorded manifest before screening. If the frozen pool or cap leaves the minimum unmet, report `HOLD` with counts. Retain every frozen pair, including cases with no retry action or no P1 success. Neither arm's output can affect inclusion or order.

Include non-trigger controls with missing or non-`length` metadata, a complete dispatchable action carrying `length`, and a truncation with no format retry left. Include an episode without a qualifying P1 truncation. For each category, compare routing, ordinary prompts, allowed actions, calls, tools and budget behavior on matching inputs. Check at a fixed post-slot control point that a later truncation cannot start a second compact retry. A P2 control, if used, checks only that the pilot stays inactive in P2.

## Freeze and authorize before running

- Record the gate revision and digest, shared source and package digests, runner and evaluator revisions, dataset, catalog and database snapshot digests, and Raw DB eligibility. Keep the historical comparators separate.
- Freeze the cohort manifest, selection rule, dropped-case policy, order or pairing schedule, controls, checkpoint digest per pair and the original observations strictly through the trigger. Hash the allowed action list, attempted SQL, budget and original completion metadata. Record whether the common prefix can be replayed and how the first trigger is selected.
- Fix actor and simulator identities, request parameters, expected and **actual** serving routes, fallback policy, completion token cap, reasoning settings, retries, tool tariffs, start coins and continuation limits. Verify the effective route for both arms. Keep actor calls, simulator calls and transport attempts distinct in logs.
- Pin evaluator inputs and its pass/fail rule. Store time, status, dispatch result, action class, coins, prompt/completion tokens and reported reasoning-token counts, provider receipts and per-provider charges separately. Preserve missing receipts as missing. Parity is the same allowed envelope, so actual use and charges can differ and must be reported.
- Set a total call, cost and wall-clock ceiling and an operational stop policy before launch. Obtain separate authorization to run with the specified accounts, routes, data and caps. Any benchmark submission, release promotion or external publication requires its own authorization.

## Score and disposition

The [offline preflight](../examples/sql_benchmark/bird_p1_compact_preflight.py) verifies frozen input digests, replays both settings, checks the measured retry prompt, and rejects tampered observations. For the controls it preserves both arms' archived inputs. It accepts a prior controller's rejection instruction only when the current build has replaced or added its known review instruction and the rest of the prompt is identical. This supports an invariance check on fixed responses.

```bash
python3 -m examples.sql_benchmark.bird_p1_compact_preflight \
  --archive ARCHIVE_DIR --query QUERY_JSONL --catalog CATALOG_JSON --output CERTIFICATION_JSON
```

The [driver](../examples/sql_benchmark/bird_p1_compact_driver.py) rechecks the cohort and binds authorization to the exact freeze and certification digest. It requires a pinned evaluator and a single-request transport, uses the [paired transport](../examples/sql_benchmark/bird_p1_compact_transport.py) to check archived observations and wallets, and journals each reservation before dispatch. It validates the serving route and the receipt before releasing any unused reservation. The ADK simulator's action parser and response generator each pass through this ledger. Their output caps are 500 and 1,024 tokens and their separate prompt ceilings allow the full ADK schema and reference context on the simulator side. The driver checks the published tariff ceiling for all 72 possible actor calls and 96 possible simulator calls against the USD 10 study cap. A transport mismatch or operational stop produces an incomplete pair and prevents further requests.

The [official ADK runtime adapter](../examples/sql_benchmark/bird_p1_compact_runtime.py) checks the source commit, runtime file digests, dependency lock, source snapshot and PostgreSQL copy on a private Unix socket. It compares all 18 cases' initial observations and wallets with the archive before a live session. Without a journal argument it performs that local preflight only. For an authorized live study it requires an approval identifier, exclusive journal, and a credential in the process environment. Its OpenRouter request pins one endpoint, disables fallback and retries, and sets price limits before dispatch. The tariff window must cover the entire authorized execution window.

One unit is one frozen paired episode. Mark a valid retry action only when the controller dispatches a complete, permitted, budget-feasible `ASK`, `PROBE` or new read-only `SUBMIT` from the existing retry slot. Report two paired 2×2 tables for trigger pairs, one for valid action at the slot and one for the independent official-style P1 verdict. Each table gives both succeed, A only, B only and neither. Net valid actions and net P1 passes are each **B only minus A only**. A-only P1 passes are losses. Report separately the frozen, completed, missing and non-trigger counts, budget and route checks, and any unscored outcome. A documented terminal episode with no successful P1 counts as a P1 failure. A missing trace or verdict makes the comparison incomplete.

The [offline scorer](../examples/sql_benchmark/bird_p1_compact_pilot.py) takes the frozen manifest and episode JSON receipts. Preserve its `disposition`, `reasons`, `cohort.expected`, `cohort.triggers`, `cohort.non_trigger_controls` and `cohort.complete_pairs` fields in any report. Read paired counts from `metrics.valid_retry_actions` and `metrics.p1` for the trigger cohort and `metrics.control_p1` for controls. Each table has `denominator`, `both`, `only_a`, `only_b`, `neither` and `net`. `costs` covers comparable pairs. `reported_costs` also includes usable receipts from incomplete pairs. Track screening and attempts without usable cost receipts separately. Report the wallet at the checkpoint and at P1 termination in thousandths of a coin. The difference must equal the recorded spend.

```bash
python3 examples/sql_benchmark/bird_p1_compact_pilot.py MANIFEST.json RECEIPTS.json
```

| Disposition | Decision |
|---|---|
| `GO` | The frozen comparison is complete, effective route and budget attestations match, controls show no treatment effect, net valid actions are at least **+3**, net P1 passes are at least **+1**, and there are **zero** P1 losses. |
| `NO_GO` | A complete, auditable comparison misses a gate. For example, an otherwise valid comparison records a P1 loss or confirms pilot behavior leaking into a non-trigger control. |
| `HOLD` | A pair or trace is missing, a prerequisite is unresolved, or effective route, budget, checkpoint or configuration differs. Stop for those integrity faults, an exceeded ceiling or insufficient enrollment. Preserve what ran. Any replacement or resumption must follow the frozen rules and applicable authorization. |

A gate pass supports a promotion decision for this mechanism. Keep the sample frame, trigger-enriched denominator and paired deltas in any report. Official leaderboard reporting must specify the full eligible division, benchmark revision, database category, interaction mode, stress setting, aggregate metric and denominator. An official placement comes from the relevant evaluation, so do not project this pilot's conditional P1 rate onto a Full score, P2, Reward or a rank. [Adapter and scoring setup](../examples/sql_benchmark/README-leaderboards.md#bird-interact-full-query-a-interact) · [Historical Full-run scope and scoring](BIRD-VALIDATION.md)

## 简体中文

[English](#bird-interact-phase-1-first-truncation-pilot)

**预注册设计。** [机器可读验收门槛](../examples/sql_benchmark/data/bird_p1_compact_pilot_gate.json) 随提交 `ee95238` 加入仓库。本文规定未来试点如何使用该门槛，当前没有试点结果或执行与提交授权。

**候选样本已冻结。** [运行冻结清单](../examples/sql_benchmark/data/bird_p1_compact_pilot_freeze.json) 固定 12 个有触发记录的历史会话、6 个对照、数据库快照、执行模型与模拟器路由，以及 10 美元支出上限。每个触发均发生在 P1 的首个模型轮次。六个对照使用归档生成结果，其中四个按预定规则修改元数据。离线预检在当前控制器上校验样本。实时评估仍须绑定固定版本的 ADK 评估器和传输方式，核验实际路由和费率，并取得单独授权。

### 比较对象与触发条件

拟采用 BIRD-Interact **Full、Query、Stress、a-Interact、Raw DB**，参评资格仍待确认。两组使用同一试点构建，开发基线为 `1f09aebe`。A 组使用现有的通用格式重试，B 组使用同一基线上的精简重试候选。历史 Raw 冻结版本 `54468d24` 和曾提交的稳定版 0.3.0 仅供历史对照，不作为本次对照组。

每个会话仅使用 P1 中首次符合条件的截断。控制器收到的生成结果必须有供应方元数据 `finish_reason == "length"`，常规校验同时确认没有可分派动作。仅凭空字符串、JSON 格式错误或超时无法触发。即使结束原因为 `length`，完整、获准且预算可负担的动作仍按常规分派。缺少元数据不能确认触发。生成结果保持字符串兼容，并提供可选的 `.finish_reason` 属性。在供应方边界保留元数据并记录动作校验结果，将传输层重试与控制器的格式重试槽分别记录。

| 试点设置 | 首个合格检查点的行为 |
|---|---|
| `p1_truncation_pilot=None` | 试点关闭，控制器沿用常规格式恢复路径。 |
| `p1_truncation_pilot="generic"` | A 组在下一个符合条件的生成槽使用现有通用格式重试。 |
| `p1_truncation_pilot="compact"` | B 组在同一生成槽使用精简提示，沿用相同的动作权限和生成上限。 |

两组从重试前同一个冻结状态分叉，保留请求、获准读取的模式和目录、已取得的观察、校验状态、已提交过的 SQL 和剩余金币。精简模式可重新组织相同的可见证据。两组均不得提前获知知识、引入其他会话中的答案或向执行智能体提供参考 SQL、含预期答案的样本或评估器专用标准答案。独立评估器和官方模拟器各自只接收获准输入。分叉后的会话、数据库状态和模拟器历史相互隔离。

处理组不增加生成、查询、探查、提交机会或 BIRD 金币。其他开关与后续规则保持一致，既有的救援路径在两组遵循同一上限。不得在试点重试槽失败后追加救援来补计结果。先统计该槽分派的动作。若分派允许的 `ASK` 或 `PROBE`，两组按同一预注册规则继续，遵循官方 P1 终止规则。启动前冻结后续调用上限。最终 P1 判定可反映由该动作产生的后续序列。P1 获得判定或达到正常终止条件即结束。本门槛不衡量 P2 或 Reward。

两组在被测槽均只生成一次。旧版空动作救援、聚合选择器和额外澄清生成均不在此槽运行。后续轮次遵循常规规则。分叉点的用户消息、可见模式、预算提醒和审查证据完全相同。

影子观察是独立模式，在本比较中保持关闭。它不能生成动作，也不能影响提示、工具、预算或判定。未来如开展影子试验，需单独定义清单和结果。

### 样本与对照

在看到试点结果前冻结筛选池。已知开发案例、曾用于调优的会话、六案例试点、归档评分轨迹及合成用例只用于诊断或回归。若数据库或来源谱系已参与调优，不能把同源案例计入独立留出集。官方池若无法提供符合条件的未见来源，则将有效的未来比较标为**基于已接触样本池的运行试点**，暂不提出泛化结论。重放共同前缀用于确认配对可比性。

可预先冻结合格 ID、来源家族分组、公开种子与筛选上限。按种子和 ID 的哈希排序，并预定每个来源的数量上限。按顺序对每个会话筛选一份共享前缀，选取每个会话的首次合格触发，再纳入预定数量的非触发对照。可考虑至少 12 个触发对与 6 个对照，覆盖多个数据库家族。这是样本规划建议，不代表已有统计功效或效应证据。筛选前在清单中固定具体数量、上限和对照类型。筛选池或上限导致数量不足时，报告 `HOLD` 和实际数量。冻结的每一对都须保留，包括没有重试动作或 P1 成功的会话。两组的输出不得影响纳入或排序。

非触发对照应涵盖缺少元数据或结束原因并非 `length`、携带 `length` 但已有可分派动作，以及已无格式重试机会的截断。应有一个 P1 全程未触发的会话。用相同输入比较路由、常规提示、获准动作、调用、工具和预算行为。在固定的槽后对照点，校验再次截断无法启动第二次精简重试。若设置 P2 对照，仅核验试点在 P2 不启用。

### 执行前的冻结与授权

- 记录门槛版本与摘要、共享源码与软件包摘要、运行器与评估器版本、数据集、目录与数据库快照摘要，以及 Raw DB 资格。历史配置单独保存。
- 冻结配对清单、抽样规则、缺失样本处理、执行顺序或配对计划、对照、每对检查点摘要，以及截至触发点的原始观察。对获准动作、已尝试 SQL、预算和原始生成元数据计算摘要。记录共同前缀能否重放及首次触发选择方式。
- 固定执行智能体和模拟器身份、请求参数、预期及**实际**推理路由、备选路由策略、生成 token 上限、推理设置、重试、工具价格、起始金币与后续调用上限。核验两组实际生效的路由。分别记录执行智能体、模拟器与传输层的调用。
- 固定评估器输入及通过规则。分别记录时间、状态、分派结果、动作类型、金币、提示与生成 token、供应方报告的推理 token 计数、供应方账单与各服务费用。缺失账单照实记录。预算一致指获准上限相同，实际消耗和费用可不同，且须报告。
- 启动前设定总调用量、费用、运行时间上限以及停机规则。运行必须另行取得针对账户、路由、数据和上限的授权。基准提交、版本晋级及对外发布须分别授权。

### 计分与门槛判定

[离线预检](../examples/sql_benchmark/bird_p1_compact_preflight.py) 校验冻结输入摘要、重放两个设置、验证被测重试提示并拒绝篡改后的观察。对照的两组共用归档输入。旧审查指令仅在当前构建应用已知审查更新且其余提示完全一致时获准重放。该步骤核验固定响应下的行为一致性。

[运行器](../examples/sql_benchmark/bird_p1_compact_driver.py) 重新核验样本，将授权与冻结清单及认证摘要绑定，并要求使用固定评估器和单次请求传输方式。[配对传输层](../examples/sql_benchmark/bird_p1_compact_transport.py) 检查归档观察和余额。每次发送前记录并预留费用，核验实际路由和账单后才释放未使用金额。ADK 模拟器的动作解析和回答生成分两次记账，分别限制为 500 和 1,024 个输出 token，并设有独立的提示上限，以容纳仅在模拟器侧读取的完整模式和参考内容。运行器根据发布费率核算最多 72 次执行模型调用和 96 次模拟器调用的总费用，校验是否低于 10 美元上限。传输不一致或运行中断会使配对不完整并阻止后续请求。

[官方 ADK 运行适配器](../examples/sql_benchmark/bird_p1_compact_runtime.py) 校验源码版本、运行文件摘要、依赖锁、源快照和使用私有 Unix 套接字的 PostgreSQL 副本。在实时会话前，将 18 个案例的初始观察和余额与归档比较。未指定费用日志时只执行本地预检。已授权的实时试点需要批准标识、专用日志和环境中的凭据。OpenRouter 请求固定单一端点，关闭备用路由及重试，并在发送前设置价格上限。费率校验的有效期必须覆盖整个授权执行窗口。

以同一冻结会话的一对结果为单位。只有当控制器从既有重试槽分派完整、允许且预算可负担的 `ASK`、`PROBE` 或新只读 `SUBMIT`，才记为有效重试动作。触发样本提供两张配对 2×2 表，分别报告该槽的有效动作和独立评估器按官方方式给出的 P1 判定。每张表列两组成功、仅 A 成功、仅 B 成功与两组失败。有效动作和 P1 通过的净变化均为 **仅 B 成功减仅 A 成功**。仅 A 通过 P1 计作损失。另报冻结、完成、缺失和非触发的数量，预算与实际路由核验，以及任何未评分结果。有完整记录且以 P1 未通过终止的会话计为失败。缺失轨迹或判定则比较不完整。

[离线评分器](../examples/sql_benchmark/bird_p1_compact_pilot.py) 输入冻结清单及各会话的 JSON 凭据。报告保留 `disposition`、`reasons`、`cohort.expected`、`cohort.triggers`、`cohort.non_trigger_controls` 和 `cohort.complete_pairs`。触发样本读取 `metrics.valid_retry_actions` 和 `metrics.p1`，对照读取 `metrics.control_p1`。各表包含 `denominator`、`both`、`only_a`、`only_b`、`neither` 和 `net`。`costs` 涵盖可比较配对，`reported_costs` 也涵盖不完整配对中可用的凭据。筛选成本以及无可用费用凭据的尝试单独记录。检查点和 P1 终止余额以千分之一金币为单位，两者之差须等于记录的消耗。

```bash
python3 examples/sql_benchmark/bird_p1_compact_pilot.py MANIFEST.json RECEIPTS.json
```

| 判定 | 条件 |
|---|---|
| `GO` | 冻结比较完整，实际路由与预算证明一致，对照未受处理影响，净有效动作至少 **+3**，净 P1 通过至少 **+1**，且 P1 损失为 **0**。 |
| `NO_GO` | 完整、可审计的比较未达到门槛，例如出现 P1 损失，或在非触发对照中确认试点行为发生泄漏。 |
| `HOLD` | 缺少配对或轨迹、先决条件未解决，或实际路由、预算、检查点与配置不符。遇到这些完整性问题、超出上限或样本不足时停止，保留已运行记录。替换或恢复必须遵循冻结规则和适用授权。 |

达到门槛支持该机制的晋级决策。报告必须保留样本范围、富集触发案例的分母和配对变化。正式榜单须注明完整合格组别、基准版本、数据库类别、交互方式、压力设置、汇总指标与分母。正式名次来自相应评估。本试点的条件 P1 比率不外推为 Full 成绩、P2、Reward 或名次。[适配器与计分设置](../examples/sql_benchmark/README-leaderboards.md#bird-interact-full-query-a-interact) · [历史全量评估范围与计分](BIRD-VALIDATION.md)
