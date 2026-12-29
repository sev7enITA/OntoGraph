# OnToGraPh 1.0.0rc10 · Preventive first-SQL ambiguity

[简体中文](README.zh-Hans.md)

RC10 is the new development reference. Its PostgreSQL adapter records preventive ambiguity in shadow mode on the scoped first-SQL path. After the three initial metadata reads, it examines authorized field roles, shared aliases and ambiguous date formats before the first planner call. Language identification is independent of evidence for the requested SQL.

The experimental `p1_pre_sql_ambiguity="clarify"` profile requires the contrastive intent and response contracts. It offers one numbered choice if the authorized catalog supports competing readings and the wallet can fund the question and a submission. A complete, exact option number updates the planning request. The original request remains available for audit. The contract checks that a submitted plan uses the selected interpretation. An unresolved reply leaves the original planning request intact. Shadow mode is the release default.

## Paired offline regression

The ten development scenarios and their evidence are described in the [workflow](../../research/PRE-SQL-AMBIGUITY.md). The four lanes use the same schema, grants, questions, tariff and initial wallet for each case. The archived 0.3.0 controller uses its native SQL action. RC9 and RC10 use typed intents with the candidate response contract. RC10 runs in shadow and experimental clarification mode.

PostgreSQL 17.12 scores the first submitted query under a read-only role against separately written result references. Four clear cases measure strict first-SQL accuracy. Four ambiguous cases use two result-distinguishing readings and a fixed simulated user answer. A match with the hidden preference before clarification is counted separately. The unsupported measure and insufficient-wallet cases are safeguards. Every first SQL following a clarification is reported as assisted.

The clarification gate requires zero lost clear passes and zero lost reference matches against either archived controller, zero superfluous questions, at most one question per episode, no reserve violations, and at least one independently scored correct assisted first SQL. Both RC10 modes are qualified on the same fixtures, which were used during development.

**Result.** RC10 shadow reproduced all ten RC9 traces. Active clarification scored 0/4 with fresh generations and 4/4 with supplied plans. The default remains shadow. [Read the scored regression](paired-regression.md).

[Runner and score definitions](../../../tools/pre_sql_regression/run.py) · [Frozen cases](../../../tests/test_bird_pre_sql_ambiguity.py)
