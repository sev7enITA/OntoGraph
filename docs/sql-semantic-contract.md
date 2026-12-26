# SQL semantic contract

## Decision inputs

- **Population** records the required predicates and entity scope as canonical identifiers. A complete witness states the population it actually covers.
- **Grain** identifies the required grouping keys for each output. An empty set of keys explicitly represents a scalar. Each output gets its own grain, including queries with multiple aggregates.
- **Coverage** records whether the verified inputs and results span the required population. A sample or a page with an unresolved continuation leaves coverage unknown.

An empty population or grain map imposes no requirement on that dimension. If the task explicitly asks for all members of a population, assign a canonical identifier to that requirement. A scalar grain remains an explicit requirement, for example `{"count": ()}`.

A contract and its evidence share the same catalog release, input snapshot and application scope. A witness identifies an independently checkable source. The caller must enforce source trust and canonicalize identifiers before constructing a witness. Establish coverage from the relevant input and output checks and retain the evidence alongside the witness.

## Candidate selection

| Primary candidate | Alternatives with three verified dimensions | Decision |
| --- | ---: | --- |
| Verified | Any | Preserve the primary |
| Unknown, with no contradicted dimension | Any | Preserve the primary and retain the unknown status |
| Contradicted on any dimension | One | Select the verified alternative |
| Contradicted on any dimension | Zero or more than one | Abstain and record the reason |

SQL validity, arithmetic, units, ordering and task-specific correctness still need their own checks. An adapter may use an abstention to request clarification when its budget and protocol permit it. Adoption in a benchmark runner requires a trusted witness adapter at its decision boundary.

## Offline comparison

Four arms share the same case list and candidate pool. The first uses physical schema, the second adds flat metadata, and the third uses the current catalog. The fourth takes the catalog arm's choice and applies `choose_candidate`. Run a separate scorer after the choices are fixed. Record each arm's successes, abstentions, and paired gains and regressions. Use held-out cases for any release decision.

## SQL 语义契约

- **数据总体**定义需要查询的实体范围及谓词。完整的证据必须明确其覆盖的总体。
- **粒度**定义每项输出的分组键。空键集合明确表示标量。包含多项聚合的查询需要分别描述每项输出的粒度。
- **覆盖范围**描述已验证的输入和结果是否覆盖目标总体。抽样或仍有未处理分页时，覆盖范围为未知。

契约及证据必须绑定同一目录版本、输入快照和应用范围。调用方负责验证证据来源并统一标识符。候选查询未被证据否定时保留首选项，并记录未知维度。若证据否定首选项，只有唯一的备选项在三个维度均得到验证时才切换，否则弃权。其他 SQL 语义与正确性依然需要单独验证。

离线评估的四组使用相同案例及候选集，分别采用物理模式、平面元数据、当前目录，以及在目录选择的基础上应用语义契约。先冻结选择，再独立评分。分别记录成功、弃权及配对的收益和回归。发布决策应使用留出的独立案例。

## Automatic SQL witnesses

`examples/sql_benchmark/sql_attestation.py` implements a bounded native adapter for PostgreSQL, DuckDB and SQLite. A governed caller supplies a release, a read-only snapshot identifier, a task scope, a physical relation and column allowlist, and the obligation definitions. The adapter binds each witness source to the candidate SQL digest.

- **Population.** Unfiltered rules form one conjunction, which the adapter compares with the top-level WHERE. Rules that name an output position join that conjunction and are compared with WHERE plus that output's own filter. A generated native query searches for a row where the candidate and authoritative predicates disagree, treating SQL NULL as non-qualifying on both sides. Only a row found on the snapshot contradicts the population.
- **Conditional aggregates.** An output filter is resolved in two forms: `FILTER` on the single aggregate of the projection, and a searched `CASE` with one branch as the whole aggregate argument, with no `ELSE`, `ELSE NULL` or, for `SUM`, `ELSE 0`. Any other conditional form, including `IF`, `NULLIF`, a simple `CASE` and several branches, leaves the population unknown. The WHERE is compared with the unfiltered obligation first, and a proven contradiction stands. When the WHERE agrees, a governed output that narrows it with a condition of its own leaves the population unknown.
- **Grain.** The adapter resolves explicit GROUP BY keys, including unambiguous aliases and ordinals, for each required projection. Identical key sets verify without a read. Two different non-empty key sets are compared on the snapshot: the adapter counts the groups of each set and of their union, and the three counts agree only when both sets split the selected rows identically. Equal counts of the two sets alone prove nothing. A proven difference contradicts the grain and a missing proof leaves it unknown. A scalar and a keyed grain differ in shape and stay distinct, even when the snapshot holds one group. Row queries use the governed row key as declared.
- **Coverage.** A native count of unpaginated groups or rows, or the SQL semantics of a scalar aggregate, yields the potential result size. The adapter compares it with LIMIT, OFFSET, the requested top count and the consumer's cap.

The reader must use one read-only snapshot with an execution deadline. Probe SQL contains the approved relation and restricted predicate or grouping expressions and returns scalar counts. An exception raised by the read callback leaves the affected evidence unknown. The attestation records the exception type and no message or SQL text. Defects inside the adapter still surface from `SqlAttestor.select`.

## BIRD first Phase 1 draft

The development recovery runner checks the first Phase 1 submission when the visible request and paid definitions and column meanings establish a supported obligation. The covered obligations are a liquidation-risk classification, controller stress compared with its own model's mean, and merchandise affinity at membership grain before averaging the confirmed NPS tiers. The audit in `state["p1_pre_submit_contract"]` binds the evidence and SQL digests to the individual checks and the dispatch decision.

The runner can remove independent scalar diagnostics from a single-classification query. It keeps the draft's market quote when the sources leave the choice open. A confirmed contradiction can use one available model turn for a revision. The runner retains the original unless the replacement passes the supported checks and preserves unrelated SQL restrictions. This check issues no queries or clarification tools. Static join and grain evidence leaves runtime multiplicity, coverage and result equality to evaluation. Callers can disable the check with `p1_pre_submit_contract=False`. The archived first-truncation pilot uses its frozen dispatch path.

### Tabular PostgreSQL evidence

The recovery runner can also take a `p1_tabular_attestor` bound to the task and catalog release. The governed caller declares projected names and PostgreSQL types, result key positions, any required order and, for an eligible `SUM` or `COUNT`, the source entity key. It supplies approved base relations and a time-bounded read-only PostgreSQL snapshot. The adapter checks output metadata, requested ordering and duplicate output keys. For a supported grouped inner join, it compares the result with an `EXISTS` rewrite using both directions of `EXCEPT ALL`. The rewrite keeps the original join and filter conditions and contributes the left entity once. The runner dispatches the rewrite only when the comparison finds a difference. Equal results, unsupported shapes, binding mismatches and read failures preserve the original.

The adapter is off unless a governed caller provides it. A repair uses at most three native reads and no additional model turn or benchmark tool. The native check does not run if the first-draft contract has already revised the SQL or spent its review turn. Read access and its timing need equivalent benchmark accounting before a scored comparison. Use `p1_tabular_attestation` to audit the decision and the two SQL digests.

## Shadow mode

Both benchmark integrations observe and never decide. `SqlAttestor.select` and BIRD's `review_p1_sql` remain pure selection functions for counterfactual replay.

- **BIRD.** `run_recovery_contract` accepts an optional `p1_attestor`. The submitted SQL, the model turns, the clarifications, the attempted statements, the budget and Phase 2 are those of a run without it. After each real Phase 1 submission, including an automatic revision, the runner appends one record to `state["p1_semantic_attestations"]`: the digest of the submitted SQL, the hypothetical selection, the probe count, the limitations and any read error types. The model receives no feedback from it. An attestor bound to another task or release is discarded and recorded as `binding_mismatch`. A failed review is recorded by exception type.
- **DataAgentBench.** `select_sql_answer` renders the primary plan first and only that plan. The review then records what the contract would have chosen. A renderer error propagates. A failed review leaves every candidate unknown and reports its exception type in `SqlAnswer.error`.

### Blind retry guard

`run_recovery_contract` takes `blind_retry_guard`, one of `None`, `"shadow"` or `"intervene"`. The default is `"shadow"`. `run_contract` defaults to `None`, and the frozen truncation pilot ignores the argument.

A retry is a model-chosen SUBMIT while the latest SUBMIT of the same phase has the generic rejection. It is supported when something learned since that rejection can back the change: an answered ASK with a new reply, a successful PROBE that is a new statement, returns a new table and names an identifier of the rejected or the candidate SQL, a confirmed join fan-out, or a revision claim the audit verified. The engine's own type probe and output sample, an out-of-scope or failed ASK, a probe error and a repeated statement or table do not count. Every other retry is blind. The first submission of a phase and the engine's resubmission of a type revision are never reviewed.

- **Shadow.** The runner appends the decision to `state["blind_retry_guard"]` with the phase, the model turn, the evidence kinds, the actions it could offer and the candidate digest. Prompts, tools, SQL and coins are unchanged.
- **Intervene, experimental.** Once per phase the runner holds a blind retry and spends one model turn of the existing envelope on a prompt that allows only ASK or PROBE. It offers an action only if the runner already allows it on that turn, within the two explorations per phase and a protected clarification, and only if the coins of one submission stay untouched. A supported answer returns control to the model with the held SQL shown as unsent. An invalid or repeated action, a failed completion or tool call, an unanswered ASK or a repeated table sends the held SQL unchanged. If the run would end with the held SQL unsent, the runner sends it. With no allowed action or no reserve the retry goes out as before.

The guard reads the rejection text the runner already receives and no other verdict. Support is lexical for a PROBE and unverified in substance for an ASK, so a related but uninformative answer still counts. Evidence already visible before the rejection supports a retry only through a verified revision claim.

Offline replay of archived runs, no model or benchmark call: guard off, shadow and intervention reproduce the 15 archived 0.3.3-dev trajectories up to each guard turn, and shadow matches guard off on all 410 archived 0.3.0 trajectories. The current runner leaves 44 of those before their end for reasons that predate the guard, and the comparison stops there. In the 0.3.0 archive 446 of 507 retries are blind and 13 of those passed. Intervention would reach a guard turn before 8 Phase 1 and 6 Phase 2 passes, and one further pass of each phase cannot be replayed. A replay stops at the guard turn and credits no new pass. Intervention therefore stays opt-in until a paired run shows no lost pass.

## Limits

- Verification holds for the declared snapshot. The adapter copies the release, snapshot and scope from the caller's declaration and reads no native snapshot identity. Extensionally equal predicates or partitions can diverge on other data.
- Probe reads are outside the benchmark's tool budget. Shadow records are diagnostics and are not evidence available to a compared arm.
- A top count with any ORDER BY counts as covered. The sort key, direction and tie-breaking are unchecked.
- The governed row key is taken as declared, without a uniqueness probe. Outputs are bound by position, so the expression at that position is unchecked.
- Aggregates that skip NULL inputs, joins, subqueries, window functions, DISTINCT, HAVING and nested aggregate branches are outside the resolved subset.
- A consumer cap below the needed rows contradicts the coverage of every candidate. Aggregate inside SQL when a complete answer is required.
- PostgreSQL aborts a transaction after a failed statement. A reader that keeps one transaction must isolate each probe, for example with a savepoint.
- Formula, units, result formatting and the truth of unbound text need separate checks. Historical prose without a bound SQL plan remains unverified.

## 自动生成 SQL 证据

适配器使用调用方批准的表、字段、目录版本和只读快照，候选 SQL 的摘要标识每份证据。

- **数据总体。**未指定输出位置的规则合并为一个合取条件，与顶层 WHERE 比较。指定输出位置的规则并入该合取条件，与 WHERE 加上该输出自身的过滤条件比较。原生查询在快照中查找两者判定不一致的行，SQL NULL 在两侧均视为不满足。只有在快照中找到的反例才构成否定。
- **条件聚合。**适配器只解析两种形式：投影中唯一聚合上的 `FILTER`，以及作为聚合唯一参数的单分支搜索型 `CASE`，其 `ELSE` 为空、为 `NULL`，或在 `SUM` 中为 `0`。其他条件形式，包括 `IF`、`NULLIF`、简单 `CASE` 和多分支，总体保留为未知。先将 WHERE 与未过滤规则比较，已证明的否定保持有效。WHERE 一致时，受管输出若用自身条件收窄总体，则总体保留为未知。
- **粒度。**分组键集合相同时无需读取即可验证。两个不同的非空键集合在快照上比较：分别统计两个集合及其并集的分组数，三者相等才说明二者对所选行的划分完全一致。仅两个集合的分组数相等不能证明等价。已证明的差异构成否定，缺少证明则保留为未知。标量粒度与按键粒度形态不同，即使快照中只有一个分组也不等价。行级查询沿用声明的受管行键。
- **覆盖范围。**用原生计数或标量聚合的语义得到潜在结果行数，再与 LIMIT、OFFSET、请求的 top 数量和消费端行数上限比较。

读取回调抛出的异常使相关证据保留为未知，证据只记录异常类型，不记录消息或 SQL 文本。适配器自身的缺陷仍会从 `SqlAttestor.select` 抛出。

## 影子模式

### BIRD 第一阶段初稿

当可见请求、已付费获取的定义和字段含义能够确定支持的约束时，开发版恢复控制器会检查第一阶段的首次提交。当前检查单笔订单的清算风险分类、控制器压力与同型号平均值的比较，以及按已确认 NPS 分组的商品消费占比。`state["p1_pre_submit_contract"]` 记录证据及 SQL 的摘要、各项检查和提交决策。

控制器可以移除单一分类查询中独立的标量诊断列。来源未指定报价口径时，沿用初稿所选字段。已确认的矛盾可使用一次可用的模型轮次进行修订。只有修订通过支持的检查并保留无关 SQL 约束时才会替换初稿。该检查不执行查询或澄清工具。静态连接和粒度检查无法证实运行时重复行、覆盖范围或结果等价。可用 `p1_pre_submit_contract=False` 禁用检查。首次截断试验保留其冻结的提交路径。

#### PostgreSQL 表格结果证据

开发版控制器可选用绑定任务和目录版本的 `p1_tabular_attestor`。受治理的调用方提供输出列名、PostgreSQL 类型、行键位置、所需排序，以及适用的 `SUM` 或 `COUNT` 的源实体键，并提供有时限的只读快照。适配器检查输出元数据、排序和重复行键。对于支持的分组内连接，它以双向 `EXCEPT ALL` 比较原始结果和 `EXISTS` 改写。改写保留原始连接和过滤条件，每个左侧实体只贡献一次。发现结果差异时才采用改写。结果相等、查询形状不受支持、绑定不匹配或读取失败时保留原查询。

缺省不启用适配器。修复最多使用三次原生读取，不增加模型轮次或基准工具调用。初稿契约已修改查询或用掉复核轮次时，不运行原生检查。计分比较之前需统一读取权限和耗时的计量方式。可通过 `p1_tabular_attestation` 查看决策与 SQL 摘要。

上述提交前检查之外，两个基准的影子集成只观察。`SqlAttestor.select` 与 BIRD 的 `review_p1_sql` 仍是纯选择函数，可用于反事实回放。

- **BIRD。**`run_recovery_contract` 接受可选的 `p1_attestor`。提交的 SQL、模型轮次、澄清、已尝试语句、预算和第二阶段与未启用时完全相同。每次真实的第一阶段提交之后，包括自动修订，运行器向 `state["p1_semantic_attestations"]` 追加一条记录：已提交 SQL 的摘要、假设的选择、探测次数、限制说明和读取错误类型。模型不会收到任何相关反馈。绑定到其他任务或目录版本的证明器会被弃用，并记录为 `binding_mismatch`。审查失败时只记录异常类型。
- **DataAgentBench。**`select_sql_answer` 先渲染首选计划，且只渲染该计划，随后记录契约本会作出的选择。渲染器的错误照常抛出。审查失败时所有候选保留为未知，异常类型写入 `SqlAnswer.error`。

### 盲目重试守卫

`run_recovery_contract` 接受 `blind_retry_guard`，取值为 `None`、`"shadow"` 或 `"intervene"`，缺省为 `"shadow"`。`run_contract` 缺省为 `None`，冻结的截断试点忽略该参数。

重试指同一阶段最近一次提交收到通用拒绝之后，由模型选择的再次提交。拒绝之后获得的内容能够支持改动时，重试视为有依据：得到新答复的澄清，语句和结果表均为新内容且引用了被拒或候选 SQL 中标识符的成功探测，已确认的连接扇出，或经审计核实的修订声明。引擎自身的类型探测和结果采样、超出范围或失败的澄清、探测错误、重复的语句或结果表不算依据。其余重试均为盲目重试。各阶段的首次提交和引擎对类型修订的重新提交不在检查范围内。

- **影子。**运行器向 `state["blind_retry_guard"]` 追加决策，包含阶段、模型轮次、证据类型、可提供的动作和候选摘要。提示、工具调用、SQL 和金币均不变。
- **介入，实验性。**每个阶段至多一次，运行器暂缓一次盲目重试，并在现有轮次上限内用一个模型轮次发出只允许澄清或探测的提示。只有运行器在该轮本已允许的动作才会提供，受每阶段两次探索和受保护澄清的限制，并且必须保留一次提交所需的金币。获得有依据的答复后，控制权交还模型，被暂缓的 SQL 标记为未发送。动作无效或重复、补全或工具调用失败、澄清未获答复、结果表重复时，原样发送被暂缓的 SQL。运行即将结束而该 SQL 仍未发送时，运行器将其发送。没有允许的动作或没有余量时，重试照常发出。

守卫只读取运行器已收到的拒绝文本，不读取其他判定。探测的相关性按词法判断，澄清的实质内容无法核实，因此相关但无信息量的答复仍算依据。拒绝之前已可见的证据只有通过已核实的修订声明才能支持重试。

离线回放仅使用已归档的运行，不调用模型或基准：在 15 条已归档的 0.3.3-dev 轨迹上，关闭、影子和介入三种方式在每个守卫轮次之前完全一致；在 410 条已归档的 0.3.0 轨迹上，影子与关闭一致。其中 44 条因早于守卫的原因在结束前与当前运行器分歧，比较到分歧处为止。0.3.0 归档的 507 次重试中有 446 次为盲目重试，其中 13 次通过。介入会在 8 次第一阶段通过和 6 次第二阶段通过之前触发守卫轮次，另有每阶段各 1 次通过无法回放。回放在守卫轮次处停止，不计入任何新的通过。因此在成对运行证明没有丢失通过之前，介入保持为显式启用。

## 限制

- 验证结论仅对声明的快照成立。适配器沿用调用方声明的目录版本、快照和范围，不读取原生快照标识。在该快照上等价的谓词或划分在其他数据上可能不同。
- 探测读取不计入基准的工具预算。影子记录属于诊断信息，不是对照组可用的证据。
- 带有任意 ORDER BY 的 top 查询视为已覆盖，排序键、方向和并列处理未经检查。
- 受管行键按声明采用，未探测唯一性。输出按位置绑定，该位置的表达式未经检查。
- 跳过 NULL 输入的聚合、连接、子查询、窗口函数、DISTINCT、HAVING 和嵌套聚合分支不在可解析范围内。
- 消费端行数上限低于所需行数时，所有候选的覆盖范围都被否定。需要完整答案时应在 SQL 内完成聚合。
- PostgreSQL 在语句失败后中止当前事务。保持单一事务的读取器需要隔离每次探测，例如使用保存点。
- 公式、单位、结果格式以及未绑定文本的真实性需要单独检查。未绑定 SQL 计划的历史文本答案仍为未验证。
