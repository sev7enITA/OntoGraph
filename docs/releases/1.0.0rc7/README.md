# OnToGraPh 1.0.0rc7 · Multilingual first-SQL disambiguation

[简体中文](README.zh-Hans.md)

The RC7 PostgreSQL adapter extends the RC6 `contrastive` profile. The controller reads the same three initial metadata observations and generates one typed plan. The runner still requires a provider or local model that can produce the structured response described by `planner_response_schema`.

## How the first SQL is decided

```mermaid
flowchart TD
    Q[Question in any supported wording] --> L[Match phrases to authorized catalog roles and glossary aliases]
    L --> P[Propose one typed relational plan]
    P --> V[Validate fields, output, grain and supported date comparisons]
    V --> R[Compare the primary with a supported rival binding]
    R -->|Unique evidenced binding| S[Compile and dispatch first PostgreSQL SQL]
    R -->|Ambiguity or unsupported plan| A[Record abstention or rejection reason]
```

RC7 matches phrases directly in the request, allowing accents, case, apostrophes and mixed language. It records the phrase and its original offsets with the authenticated column reference and, where available, the pinned concept ID. Matching does not change PostgreSQL identifiers, JSON keys, date literals or category codes. Glossary aliases come from the already pinned and grant-scoped `glossary.terms` projection. Catalog labels with the same normalized match can remain ambiguous. A spelling match in a quoted value cannot authorize a field substitution.

The initial deterministic vocabulary covers selected regional, date and revenue roles in English, Italian and French. An adapter can supply other languages through declared, scoped glossary aliases. When the evidence does not establish a role, the engine can abstain. A field named `shipping_region` can be matched to the delivery vocabulary when the paid column meaning documents the destination. A shipping-origin field cannot use that association simply because both phrases concern shipments.

Supported localized date comparisons bind an explicitly named `DATE` field, an operator and a verbatim ISO date. The planner sees this as a population constraint, and the controller checks the comparison again after compilation and binding selection. The supported grammar is intentionally bounded. Ambiguous dates such as `03/04/2026` do not pick a locale, and a decimal-comma value cannot be used as evidence for one of its fragments. The shape check also recognizes explicit output width and selected grain and paired-average markers in Italian and French.

## Qualification

```sh
python -m unittest discover -s tests -p 'test_bird_intent*.py' -v
```

The synthetic comparison translated the six RC6 requests into the three languages, using the same schema and read-only PostgreSQL grader. Twelve language-case pairs had a determinate answer. RC6 scored 6/12 and RC7 scored 12/12 with six gains and zero lost passes. The other six pairs were ambiguity controls. RC7 submitted no SQL on them. The versions shared an identical model response when their structured prompts were byte-identical. Additional controls used fixed proposals to show that the region and date role affect the result independently of the model's first choice.

The synthetic cases were used during development and qualification. The RC6 requirements for an independent holdout and 350/410 strict first SQL remain separate promotion criteria.

The [frozen 0.3.0 comparison](paired-pilot-030.md) defines a new synthetic cohort for the next matched local pilot.
