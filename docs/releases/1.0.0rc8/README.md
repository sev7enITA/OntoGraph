# RC8 first-SQL acceptance protocol

[简体中文](README.zh-Hans.md)

## Candidate implementation

The RC8 benchmark adapter uses `p1_intent_profile="contrastive"` with the typed plan-first and zero-shot options. Within the first call envelope it extracts narrow request obligations from authorized field labels and glossary aliases. It forwards clear grouping, documented category and presence constraints to the planner, then reconciles the returned proposal against the same evidence. It removes an inoperative scalar cap, retains explicit top limits, and canonicalizes SQL-quoted category tokens where their exact stored value is documented and requested. The planner and compiler continue to enforce the existing read-only and key-preserving join rules.

The final guard resolves rival evidence per binding. `ignore NULL` modifies coverage. It does not erase the named measure. The adapter keeps the original proposal, records auditable edit codes and source spans, and distinguishes invalid action, compile rejection, contract mismatch and disambiguation. The first dispatch remains a single compiled query.

A local development check reused the exact archived RC7 proposals. The compiled RC8 results matched the references on all 23 previously rejected proposals and on all eight prior RC7 first-SQL passes tested. Those exposed fixtures establish coverage of the proposed repairs. The sealed cohort measures performance on unseen inputs.

## Independent holdout

An independent author creates the questions and schemas without receiving the RC6 or RC7 development fixtures, prompts, outcomes or gold SQL. The author and the evaluator who holds the seal are distinct from the people developing RC8. The custodian checks provenance against the team's development and pilot inventory. Translations, paraphrases and renamings of previously used cases or database families are ineligible. The novelty claim concerns the project's recorded exposure and does not attest to a model's training corpus.

The holdout contains six new schema families. Each has three determinate intents and one materially ambiguous intent, with equivalent Italian, English and French forms. That freezes **54 clear language-cases** and **18 ambiguous language-cases**, across 24 underlying intents. For each ambiguous intent, the evaluator records a specific missing distinction and a fixture on which the plausible interpretations produce different results.

The custodian hashes the questions, normalized schema, seed data, answer labels, reference results and adjudication rules in a private manifest. The RC8 commit, actor, PostgreSQL snapshot and common one-generation envelope are frozen before exposing any case to any arm. Every arm receives the same original question and authorized initial metadata for that case. The strict metric uses the first attempt after those observations, before any clarification, probe or retry. The seal remains separate from the model input and the development team. Freeze the comparison order before running. The stable 0.3.0 and frozen RC7 are measured against RC8 on the same holdout.

## Success gate

All criteria in [acceptance.json](acceptance.json) must pass together.

| Criterion | Threshold |
| --- | --- |
| Correct first SQL on determinate cases | At least **47/54** overall and **15/18** per language |
| Clear cases without a first SQL | At most **2/54** overall and **1/18** per language |
| Justified abstentions on materially ambiguous cases | At least **15/18** overall and **4/6** per language |
| Paired baseline passes lost | **0** for cases the 0.3.0 answers correctly on the first SQL |

On a determinate case, every outcome without a first SQL counts as a false abstention and an accuracy failure. Report the reason separately, including a deliberate refusal, a rejected plan, or an invalid model action. An emitted SQL that fails parsing, execution or result comparison is an accuracy failure with a SQL emission. On ambiguous cases, the first answer earns credit only when it withholds SQL and identifies the material ambiguity prescribed by the independent reference. Silence, generic uncertainty and a format failure earn no ambiguity credit. Report these metrics for **all three versions**, including RC7's false abstentions. Progress an incomplete comparison to HOLD. An infrastructure interruption is recorded separately from an engine outcome. No outcome-dependent substitutions are permitted.

The 47/54 gate is the smallest integer threshold on this sample that reaches the project's 350/410 target proportion. It applies to this local holdout. The official benchmark target requires separate evidence.

## Evaluation handoff

Execution requires the custodian's independent seal receipt and the exact candidate commit. The gate is fixed before scoring. The assessor exports one row per intent and language with `intent`, `family`, `language`, `kind` and `outcomes` keyed by `0.3.0`, `RC7` and `RC8`. The packet carries each family's `schema_sha256` and a `provenance` object with author, custodian, developers, seal digest, RC8 commit and attestation of independent review and blind freeze. These attestations come from the custodian. The scorer validates their presence and the case structure.

```sh
python tools/score_rc8_holdout.py adjudications.json
```

For `clear` cases use `correct_first_sql`, `wrong_first_sql` or `no_first_sql`. For `ambiguous` cases use `justified_abstention`, `other_no_first_sql` or `emitted_sql`. Use `infra_missing` when an arm cannot be independently scored. The scorer reports the same breaks by language for each arm and checks the paired losses against the stable control.
