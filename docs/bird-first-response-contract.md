# First-SQL response contract

The PostgreSQL benchmark adapter accepts an opt-in `p1_response_contract` argument on `run_recovery_contract` and `run_contract`. It applies to the first zero-shot SQL in Phase 1. The default `None` preserves existing profiles and prompts.

| Mode | Entry point configuration | Behavior |
| --- | --- | --- |
| Shadow | `p1_zero_shot=True`, `p1_response_contract="shadow"` | Checks the first SQL before dispatch and records evidence, coverage and findings. The SQL, actor prompt and tool trajectory stay identical to the selected control profile. |
| Candidate | `p1_zero_shot=True`, `p1_plan_first=True`, `p1_deterministic_plan=True`, `p1_plan_fallback=True`, `p1_intent_profile="contrastive"`, `p1_response_contract="candidate"` | Supplies the contract in the initial prompt. Reconciles evidenced details of the typed proposal, compiles on the scoped catalog, and checks primary and rival SQL against the contract. |

The response contract records explicit projection width and fields, order, granularity, scalar aggregates, categories and complete-case coverage for paired means. A count can replace a sum of the same key when the request names the counted entity and its single-column primary key is attested by the paid schema. The repair preserves the root and leaves ambiguous operands unresolved. Scope outside the supported request forms or SQL shapes has no attestation.

The candidate consumes no additional actor turns, probes or clarifications for the contract itself. A finding on the typed candidate is recorded as `response_contract_mismatch` at the `contract` stage. A compilation failure keeps its own reason and path. The shadow has no dispatch authority. Audit consumers can inspect `coverage` to distinguish a completed check from a field the adapter could not verify.

The development replay measures deterministic processing of archived plans. Qualification of the first prompt requires new matched generations on unseen schema families, with per-language counts of correct first SQL, clear requests left without SQL, justified ambiguity decisions and paired passes lost.

## 中文

PostgreSQL 适配器通过 `p1_response_contract` 提供首条 SQL 的可选校验。默认值 `None` 保持现有流程。影子模式记录可核验范围、证据与发现，提交的 SQL 和提示词保持原样。候选模式将基于问题与元数据的输出契约交给规划器，校验投影、排序、粒度、聚合和共同样本覆盖范围。开发回放仅验证已有计划的确定性处理。候选版本仍需在未见过的数据库结构上进行配对验证。
