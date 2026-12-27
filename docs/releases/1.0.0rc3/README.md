# OnToGraPh 1.0.0rc3 · Evidence-bound SQL planning

This release candidate introduces a deterministic first-SQL route and a governed local buffer. The benchmark profile first tries to compile a plan using only the current request and the three initial metadata observations. It uses the structured SQL generator when the deterministic route leaves the contract unresolved. A correct submission counts as strict zero-shot when schema, column meanings and available definitions were the only preceding tool calls.

![First SQL and recovery workflow](workflow.svg)

## From a request to a submission

The contract tracks population, result grain, output columns, measure and ordering. The resolver binds explicit aggregation, supported rankings, documented products, common-cohort averages and explicit numeric bands. It accepts a typed literal only when the request supports it and verifies documented value domains when available. It records unresolved obligations separately from SQL errors or incomplete provider responses.

The compiler derives the contribution relation from the bound fields, checks projection and grouping and constructs PostgreSQL SQL dynamically. Exact JSON paths come from authorized metadata. An additional relation requires a unique key-preserving path. When only a paid meaning establishes target uniqueness, the SQL includes a duplicate-key guard. Shared averages carry an explicit complete-input mask where the intended population is common. The final controller applies its read-only SQL and physical-column checks to both routes.

When the deterministic route leaves a clause open, the structured generator receives the authorized metadata and the first-submission contract. Its initial action set contains only submission. Rejections lead to the normal bounded recovery flow. The audit identifies the initial route, bound clauses, unresolved obligations, plan and SQL digests, and subsequent submission decisions. Semantic controls attached to particular exposed development cases stay in the separately selectable research profile.

## Predictive buffer

![Evidence and approval workflow](prediction.svg)

The application can enable the buffer through the deterministic controller. One local SQLite file records distinct accepted or rejected evidence for symbolic candidates. Evidence is deduplicated and tied to the exact application and dataset namespace, release, grant set and metadata fingerprint. The resolver reads a stable view during the episode. The score is the count of accepted evidence minus rejected evidence. Ties retain their current discovery order.

An explicit approval can select a measure, aggregate and result grain for a supported top-one ranking. A caller with authority must verify the source and record the precise evidence reference. A change to request qualifiers, schema, definitions or grants invalidates prior reuse. Revocation retracts an approval for future views. SQL is compiled for the current request. The bounded in-memory catalogue index is separate from durable SQLite evidence and reuses parsing while projecting fields and join endpoints onto current grants.

The Full research profile starts with an empty store and never learns from benchmark answers. Structural validation checks joins and coverage rules supported by current facts. It cannot determine the intended cohort from join syntax alone.

## Integrated controls

| Stage | 0.3.0 historical path | 1.0.0rc3 |
| --- | --- | --- |
| Context | Versioned glossary and current tool observations | Source-bound fields, declared JSON paths and current definitions |
| First action | Agent could request clarification or run a probe before the first SQL | Strict initial SUBMIT boundary, deterministic plan followed by structured SQL generation when needed |
| Query construction | Model produces SQL | Typed contribution plan or dynamic structured generation, with local projection, alias and coverage checks |
| Join review | Archived outputs and retry review | Optional native fan-out witness and per-aggregate correction, constrained to declared grain and evidence |
| Rejection | Model reviews outcome and remaining budget | Bounded clarification reserve, evidence-directed review and blind-retry shadow audit |
| Semantic validation | Existing SHACL replay | Isolation of message formatting state in the SHACL cache |
| Local evidence | Versioned glossary | Optional scoped index and evidence store with approval and revocation |

The independently configurable controls remain available for production and paired experiments. Raw DB eligibility for the benchmark setup awaits confirmation from the organizers.

## Evidence at the candidate freeze

| Check | Observation |
| --- | --- |
| Historical frozen-profile replay | 410 episodes, 55 first accepted submissions including 27 strict zero-shot, zero accepted first SQL changes |
| Deterministic grammar on the original historical requests | 0 of 410 dispatches with and without an empty buffer. In 352 episodes it did not fully bind the request shape |
| Controlled explicit variants | 10 of 10 preserved SQL digests across cold, empty-store and ranking-only modes |
| Scoped ETF mechanism | External synthetic approval produces the same digest as the explicit variant previously verified on PostgreSQL. Reversed direction and revocation restore abstention |
| Promotion | A complete paired 410-case evaluation must produce at least 350 correct strict first SQL submissions and retain every baseline strict first pass |

The historical numbers above come from archived results. The deterministic comparison measures dispatch coverage, and the explicit variants measure regression on supported input. The freeze precedes any new Full score, so neither the evidence buffer nor the hybrid route has a measured Full uplift.

## Interfaces

- The evidence store in ontograph.sql_prediction exposes observe, approve and revoke APIs to authorized callers.
- The release benchmark selects p1_plan_first, p1_deterministic_plan and p1_plan_fallback. The library also exposes a deterministic arm that can abstain.
- Run comparisons with a pinned dataset, evaluator, actor and simulator, and a single reconciled ledger. Report actual episodes completed, strict first SQL, first SQL of any kind, P1, P2, Reward* and spend separately.

[Semantic SQL contract](../../sql-semantic-contract.md) · [Research page](https://openontograph.org/research/semantic-planning/)

## 简体中文

该候选版本先根据请求和当轮元数据编译关系计划。确定性路径无法确定总体、粒度、
度量或输出时，控制器使用结构化 SQL 生成。本阶段首次提交前仅调用模式、列含义和
定义三个元数据工具。两个路径都经过只读语句与字段授权检查。

本地 SQLite 按应用、数据集、版本、元数据和权限隔离证据。评分只能改变候选项
顺序。受信调用方验证并明确批准的证据才可确定度量和粒度。变更限定词、权限或
元数据后须重新核验。基准运行从空缓冲区开始，不会根据评测答案学习。

历史回放保留了 55 个首次接受的 SQL，其中 27 个符合严格零样本条件。确定性
路径在历史 410 条原始请求上均未生成 SQL，10 条明确变体的查询摘要保持一致。
晋级目标为 410 条中至少 350 条首次 SQL 正确，且配对比较不丢失已有的严格首次通过。
