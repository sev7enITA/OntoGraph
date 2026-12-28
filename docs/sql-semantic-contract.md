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

### Zero-shot first submission

`run_recovery_contract` defaults to structural zero-shot for the first Phase 1 submission. Its sources are the request, schema, column meanings and filtered definitions received by the episode. It offers only `SUBMIT` until that submission, including on format recovery. The contract records the request's population, row grain, outputs, measures and ordering. Free-text cues guide drafting. Only an independently explicit field list or width establishes a projection-count obligation. `p1_zero_shot=False` selects the interactive comparison path. Frozen truncation arms and the low-level `run_contract` retain their existing defaults.

`ontograph.sql_grounding.ground_sql_request` builds an evidence packet from supplied definitions and fields. `ground_scoped_sql_request` also accepts an already authorized, pinned SQL glossary from `project_sql_context`, with its release digest and registered aliases. The packet separates directly named definitions, their dependencies and related titles. It preserves physical identifier case, JSON path segments and source descriptions. Glossary mappings are listed only for fields present in the caller's supplied scope. Related titles and lexical field candidates guide selection without establishing intent.

Before dispatch, a local PostgreSQL AST check records provable width and qualifier mismatches, and marks unresolved star projections as unknown. A bare star can expand on a single physical table when a standalone output list names exact paid fields and the remaining clauses are independent of projection width. An unbound qualifier in the outer SELECT can be corrected when a single visible derived source binds that qualifier internally and directly projects every referenced column under its original name. Undeclared aliases and computed projections leave a diagnostic and preserve the draft. The original controller resumes after dispatch. The first dispatch bypasses the native tabular attestor, the prior specialized draft review and the native join observer. The frozen truncation arms cannot be combined with this option.

When the request names two averages, the default prompt asks the actor to establish their populations and aggregate inputs. The SQL audit may confirm an identical explicit non-NULL mask on the two inputs. The check establishes denominator consistency for that draft and leaves the intended cohort, formula and join multiplicity open.

The optional `p1_case_metrics=True` research profile activates metric contracts bound to the initial paid definitions and fields. These contracts were developed on exposed episodes and are disabled for the default benchmark profile. Their replay records evidence on the inspected drafts. For a single unqualified request for the most liquid venue, a supported ADVT definition binds the numeric volume and price paths, the fund-to-exchange link, the grouping key and the venue-only result. A local AST rewrite requires the expected inner join, grouping, descending measure and top-one limit. It leaves unsupported predicates, alternate sources and opaque projections intact.

A generic public-health risk list can bind PHRS, the medical support ratio and the emergency threshold. The supported rewrite counts contributions per operation over the paid event joins before filtering for coverage or score. It emits an operation only when there is exactly one contribution, the denominator is positive and the warranted PHRS lower bound exceeds the unrounded threshold. A documented nonnegative casualty or injury count with a missing value contributes zero solely to the lower endpoint. Missing staff, disease or environmental values keep the bound unknown. The output names the score as a lower bound. If the paid definitions, draft scope, request shape or threshold do not support the rewrite, the review preserves the draft and reports unresolved grain or NULL policy. Both reviews use the three initial metadata responses and record their findings under the first-submission audit.

For a per-show rating list, the adapter binds the show identifier and title to the paid columns and carries the case-sensitive `core.genreclass ->> 'User_Score'` path into drafting. A coverage definition can describe bands for a count without authorizing the thresholds for the requested row classification. A visible, independent band definition or explicit request boundaries stay available for review. In their absence, the adapter records the threshold as unresolved. A bounded four-column draft with unsupported scalar thresholds in an independent final category projection can retain the category column as NULL text. The adapter leaves the original SQL intact when ordering or other SQL shape relies on that projection. This review preserves the observed numeric value and supplies no unit conversion or alternate JSON key.

Within the research profile, paired outcome averages carry a common-cohort obligation. The adapter can recognize a shared complete-case predicate on the two AVG inputs with a known grouping value and the requested completed status. Formula authority and match multiplicity have separate checks. Observed cold time, expected cold time and expected transport time retain their source meanings. When the total interval is unspecified, the adapter records it as unknown. Vehicle breakdown contracts bind the paid rate path and disaster key while leaving an ambiguous access boundary open. Facility gap contracts distinguish encounter location from primary practice and carry the paid gap formula and related attrition indicator. Missing composite rules and limits remain open. These diagnostic checks keep the draft SQL. After the first P1 rejection, a missing definition can receive a focused clarification in the existing recovery path. The recovery path preserves the ASK and subsequent submission budget by skipping the automatic rejection sample when the unresolved definition can be clarified.

The structural path is the default when zero-shot is enabled. `p1_zero_shot_grounding=True` opts into semantic prompt evidence only when the request names an available definition. Without a named definition, the first prompt is identical to the structural path. The earlier broad grounding experiment produced fewer executable queries on its paired development sample, so related titles alone do not trigger prompt changes.

With this experiment enabled, when a qualified field is absent from a complete paid table declaration, and the same relation has a replacement linked to the anchored request evidence, the controller can spend one model turn before submission. It accepts a revision only when the replacement is a named candidate and the SQL AST is identical apart from the diagnosed field names. This preserves populations, joins, measures, ordering and other outputs. The check and the revision use the original episode evidence without a probe.

`state["p1_zero_shot_contract"]` holds the requirements, grounding and evidence digests before generation, and records the draft, submitted digest, checks and dispatch decision when available. Compare first SQL with and without the contract against the same snapshot in an independent scoring step. An archived draft that survives static review demonstrates preservation of that draft. A paired generation run measures the effect of the new prompt. The major release target is 350 correct first SQL submissions on 410 episodes using the zero-shot protocol, with zero first-pass losses in the paired promotion comparison.

### Dynamic plan-first SQL

The `p1_plan_first=True` research profile builds each Phase 1 query from a fresh relational plan for the current request. The actor proposes typed references, population filters, grain, projection and ordering. The optional JSON response schema enumerates fields, relations and definitions projected for the current request. The PostgreSQL adapter derives the contribution relation when the measures share one source, resolves declared paths to required tables and compiles the plan into a read-only SELECT. The compiler uses the current paid declarations and column meanings. It permits exact declared JSON paths and joins with one documented key-preserving edge. When only a paid meaning establishes a target's uniqueness, the SQL includes a duplicate-key guard. It checks grouping and the presence of a request or clarification source for filter literals and limits. Formula citations bind to visible, unambiguous definitions. The adapter checks these structural obligations without asserting that the actor chose the correct concept or expression.

Templates, task IDs and archived SQL supply no first-submission SQL in this profile. A malformed plan receives a bounded retry. An unresolved first plan can end without a submission. After a rejection the actor can clarify within the existing budget and submit a new plan. The path skips automatic SQL rewrites, query probes and the native first-submission attestor in Phase 1. Audits identify the profile and record plan and compiled SQL digests. The profile is separate from case-specific research and frozen benchmark scoring.

The deterministic variant uses `p1_plan_first=True, p1_deterministic_plan=True`. A bounded English analytical grammar binds the requested measure, population, result grain, outputs and coverage to the current catalog. It supports explicit aggregation, ranked groups, a documented two-input product, shared-cohort averages and explicit numeric bands. A filter literal needs a request span and must agree with the documented domain when one is available. The resolver records unresolved clauses and checks the resulting contribution graph before dispatch. Phase 1 uses no model completion in this variant. The first dispatch can be withheld when an obligation is open. The dedicated audit records the resolution separately from SQL compilation.

Offline contrastive checks can run independently compiled interpretations on an approved read-only snapshot. A different result disproves equivalence on that snapshot. An identical result certifies only the alternatives checked on that snapshot. Those checks do not run inside the controller.

The hybrid profile also sets `p1_plan_fallback=True`. The first submission uses a
compiled deterministic plan when all obligations bind. If the plan remains open, the
structured zero-shot SQL generator uses the same initial metadata and submission-only
action set. After an initial submission, the normal recovery path applies. The audit
records `plan-first-hybrid` and the selected first route. An empty evidence store is
suitable for a benchmark of this profile.

### Recovery guided by unresolved obligations

Enable `p1_obligation_recovery=True` with the hybrid plan-first profile in
`run_recovery_contract`. The initial strict zero-shot submission stays the same.
After its generic P1 rejection, the controller carries the initial plan's open
obligations into recovery. It prioritizes clarification of intent, measure,
population and grain. When every remaining initial gap concerns a physical field
or a documented value, it prioritizes a related data probe. The evidence action
must leave enough coins for another submission.

The guided initial action takes precedence over routine type probes and automatic
resubmission. Requests may use a second evidence action within the existing
exploration limit. Partial replies stay in the history. When an enum filter
contains both an out-of-domain value and an unconfirmed category, the controller
can ask for the exact documented category before submitting again. Previously
seen questions and unrelated or repeated probe statements are skipped. A bounded
review may hold a blind candidate for an evidence action. The existing held-SQL
fallback preserves it if that action fails to return a useful fact.
The `p1_obligation_recovery` audit records the initial gaps, the preferred action,
the reserved coins and any exact-domain clarification. This opt-in profile
leaves the frozen benchmark configuration available for comparison.

The guided profile distinguishes a received reply from a fact supporting a SQL
edit. An adapter may mark incomplete clarification stages. A truncated or invalid
reply does not become a source or close a pending requirement. After a truncation
or new evidence, the next completion can return one compact JSON plan. The
controller compiles it using the current request, grants, catalogue and verified
replies. Each independent aggregate may use a separate branch grouped at a
verified common key. A missing scale, category or link requires clarification
when an ASK is available. The audit records compiled drafts and rejected plans
with their reason. The controller checks canonical SQL for repeated rejected
drafts and holds weak changes while a useful evidence action is available.
Set `p1_compact_recovery_plan=False` for a paired control that keeps the guided
recovery and the probe reservation while using the existing SQL generation
path. Both profiles share the same initial zero-shot submission.

A malformed bridge hint can receive one repair generation per P1, independently
of earlier truncations. The compiler identifies the exact list or element. The
repair response supplies only that bridge list. The engine requires the same
relations in the same order, accepts explicit equalities only for unique
catalogue edges, and recompiles the rest of the original plan verbatim. It
records the rejected structured payload, its digest, the failed element and
the repair outcome in the private episode audit. Set `p1_join_repair=False` for
a paired control with the same compact planner, compiler and audit. The control
uses the standard retry limit after a compiler rejection.

The recovery audit distinguishes clarification delivery from obligation changes.
The controller derives request-local bindings for explicit catalogue categories,
two-operand sums and named formulas with unresolved numeric dependencies. It
records the source span and its digest, keeps partial bindings open, and gives
an available follow-up to the most specific known residual requirement. A value
probe records its comparison as a separate obligation. Unusable replies and
conflicting authoritative choices cannot resolve a requirement. The compact
prompt replaces the initial list with supported observations and the current
residual list after an evidence action. The compact compiler holds an
ambiguous category and requires any resolved category filter to match the
confirmed set of values.
Set `p1_obligation_ledger=False` for the paired control. The control keeps the
compact planner, legacy clarification behavior, value witness and join repair.

When a rejected SQL compares a granted textual column to a value named in the
request, the controller reserves one exploration slot and its tariff for a
read-only probe. An initial ASK requires enough coins for the probe and the
submission. An incomplete reply still leaves the reserved slot to the probe.
The probe checks for stored case or padding variants. With a positive witness
the compiled plan must preserve that equality, and the controller normalizes
the specific comparison. Closed domains and requests for an exact comparison
keep their original handling.

### Local predictive buffer

A governed application can pass `p1_prediction_store=PredictionStore(path)` and
`p1_prediction_namespace="application.dataset"` alongside both plan-first flags.
Use a caller-owned SQLite file outside the repository. The controller reads one
snapshot per request. A bounded in-process index reuses the parsed catalogue and
projects it onto the current column grants. The frozen benchmark configuration
leaves this integration disabled.

The first supported ambiguity is a qualitative top-one ranking. The resolver
lists current, compilable candidates for the aggregate, documented measure and
result grain. The request fingerprint retains word order and population
qualifiers. The scope also binds the resolver version, current release, schema,
definitions and authority. A change to this context requires fresh evidence.
An observation ranks the current candidates by accepted minus rejected evidence,
with stable ties. A score alone leaves the ambiguity open.

An authorized caller verifies provenance and calls `observe` with the exact current
scope (from `plan_prediction_scope`), slot, request signature, candidate ID and a
unique SHA-256 reference to its evidence. Retries with the same reference count
once. `independent_semantic_check` evidence can affect rank. An
`approved_definition` or `authorized_clarification` can authorize the binding
when the caller also calls `approve` with that reference. The approval covers the
measure, aggregate and grain, including their contribution relation and complete
inputs. The resolver checks current filters, grants and key-preserving joins and
compiles SQL anew. It cannot certify the intended cohort from join structure alone.
`revoke` removes the approval and its evidence from future snapshots.

SQLite holds identifiers, evidence digests and decisions. The controller writes
no observations based on model output, SQL execution or benchmark verdicts. A missing
or unavailable database falls back to fresh resolution. The audit under
`p1_plan_resolution.prediction` records scope and snapshot digests. An approved
binding cites its evidence digest in `p1_plan_resolution.bindings`. Evaluate any
warm-buffer gain separately from strict zero-shot scoring.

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

#### 零样本首次提交

`run_recovery_contract` 的第一阶段首次提交默认使用结构化零样本路径。可用来源包括请求及本轮取得的模式、字段含义和已过滤的定义。首次提交前仅允许 `SUBMIT`，格式恢复也遵循此限制。契约记录总体、行粒度、输出、度量和排序。只有独立明确的列清单或列数建立投影数量要求。`p1_zero_shot=False` 启用交互对照路径。冻结的截断试验和底层 `run_contract` 保留原默认设置。

`ontograph.sql_grounding` 可使用调用方提供的字段与定义，也可使用已授权且固定版本的 SQL 术语表。证据包分别记录请求中直接提及的定义、它们的依赖和相关术语，并保留物理名称、JSON 路径和字段含义。正式映射仅列出当前调用范围内的字段。词法相似的候选项用于辅助判断。

提交前，本地 PostgreSQL AST 检查记录可证实的列数及限定符差异，无法展开的星号投影标为未知。单一物理表的星号投影具备独立明确的字段清单，且已有字段元数据支持时，可以展开。外层 SELECT 的未绑定限定符仅在能够排除复合字段访问、且所有引用字段只匹配一个可见来源时修复。其他发现只记录，保留原 SQL。首次提交禁用原生见证检查、既有专项初稿复核及连接观察，提交后恢复原流程。此选项不能与冻结的截断试验同时使用。`state["p1_zero_shot_contract"]` 记录需求、证据摘要及检查结果，供独立离线比对。

默认零样本模式会检查两个平均值是否使用相同的显式非空掩码。该检查独立于公式来源和连接粒度。以下专用指标契约只在显式启用 `p1_case_metrics=True` 的研究模式中运行。配对结果的两个平均值应使用同一批具有完整输入的记录。适配器分别检查共同样本、公式来源和匹配记录粒度。当缺少总缺血时间的区间定义时，该公式保持未知。车辆故障率绑定到已授权的字段和事件连接，含义模糊的通行级别边界保持未知。机构差值契约区分就诊地点与临床人员的主要执业机构，并分别记录差值公式、人员流失指标和缺失的综合规则。这些诊断保留原始 SQL。第一阶段首次提交被拒绝后，若预算充足，现有恢复路径可保留一次澄清和下一次提交。

默认采用结构检查。显式启用 `p1_zero_shot_grounding=True` 后，只有请求直接提及可用定义时才将语义证据加入首次提示。在此模式下，若限定字段在本轮取得的完整表定义中不存在，且同一关系具备受证据支持的备选字段，可在提交前使用一次模型复核。仅当替换字段属于候选集，并且 AST 的其他部分完全一致时才采用修订。主要版本的验收目标是在 410 个零样本任务中首次提交正确至少 350 个 SQL。

#### 动态查询计划

`p1_plan_first=True` 研究模式为每次请求构建新的关系查询计划。模型选择字段、总体、粒度和投影，适配器使用当前已授权的模式与字段含义生成只读 SQL。适配器检查键保持连接、字段路径、分组和筛选常量的证据。已有查询、任务编号与预编译模板不参与生成。首次计划缺少必要语义时可以结束而不提交。此模式与冻结的基准配置及专用指标实验分开。

启用 `p1_deterministic_plan=True` 后，控制器使用有限的英语分析语法确定度量、总体、粒度和覆盖规则。它按照当前数据字典绑定字段、校验显式筛选值，并记录无法解析的条件。该模式在第一阶段无需模型生成。离线对照只证明所检查的解释在特定快照上的结果是否相同。

混合模式还设置 `p1_plan_fallback=True`。计划完整时编译 SQL，语义未决时用相同的初始元数据生成结构化 SQL，且首次仅允许提交。首次提交后恢复常规纠错流程。

#### 依据未决条件恢复

在混合计划模式下启用 `p1_obligation_recovery=True`。首次严格零样本提交保持原有
行为。首次查询在第一阶段被拒绝后，控制器将初始计划的未决条件带入恢复流程，
优先澄清总体、度量、公式或粒度。未决条件只涉及字段或已有值时，优先执行相关的
只读探测。每个证据动作保留再次提交所需的预算。查询中的枚举值超出文档范围且
其他类别未确认时，可以再次询问具体类别。新证据不可用时，原有暂存查询机制仍提供
回退。默认冻结评测配置保留原有行为。

恢复流程区分收到澄清与获得支持 SQL 修改的事实。适配器可以标记未完成的澄清阶段。
被截断或无效的回答不作为证据，也不会关闭未决条件。精简重试保留未决条件，连续
两次未生成完整操作时仍可使用剩余的澄清机会。控制器比较规范化后的 SQL，并在
仍可获取相关证据时暂存缺乏依据的修改。

若被拒绝的 SQL 使用请求写明的值与授权文本列比较，控制器可保留第二次探索机会，
进行只读探测。只有查到大小写或首尾空格的实际变体时才规范化该比较，其他子句
保持原样。封闭值域及明确要求精确比较的情况沿用原有处理。

#### 本地预测缓冲区

调用方可在启用两个计划优先选项时，同时提供
`p1_prediction_store=PredictionStore(path)` 和
`p1_prediction_namespace="application.dataset"`。SQLite 文件由调用方管理，保存在
代码仓库之外。控制器为每个请求读取一次快照，并按当前字段权限复用有界的目录索引。
冻结的基准配置默认关闭此功能。

首个支持场景是定性排名的首位查询。当前的度量定义、聚合方式和输出粒度共同构成
候选项。请求摘要保留词序与总体限定条件。作用域还绑定解析器版本、发布版本、模式、
定义和权限。证据分数仅用于排序，分数相同则保留原有顺序。调用方验证来源后才可以
使用 `observe` 登记证据。同一证据引用只计一次。独立语义核查可以影响排序；有权的
澄清或已批准的定义经 `approve` 才能授权绑定。调用方应核实度量、聚合、粒度、
贡献关系及完整输入。控制器根据当次的筛选条件、权限和保持键的连接重新编译 SQL。
`revoke` 使批准和对应证据在后续快照中失效。

SQLite 保存标识符、证据摘要与决定。控制器不会从模型响应、SQL 执行结果或基准判定
自动写入证据。数据库不可用时恢复当次解析。`p1_plan_resolution` 提供作用域、
快照和批准证据的摘要。缓冲区预热后的效果应与严格零样本评分分别评估。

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
