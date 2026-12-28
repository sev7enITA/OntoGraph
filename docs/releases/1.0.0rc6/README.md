# OnToGraPh 1.0.0rc6 · Contrastive first-SQL evaluation

[简体中文](README.zh-Hans.md)

This evaluation candidate adds a typed intent stage to the PostgreSQL benchmark controller. The comparison starts at frozen RC5 `d8484913158fe5b6b9516ab164f6ea9ad6e7132b`. The new profile is opt-in. The benchmark adapter is in the source kit. The Python wheel packages the governance engine and its existing interfaces.

## First SQL

```mermaid
flowchart TD
    Q[Question] --> M[Schema, column meanings, definitions]
    M --> P[One typed plan proposal]
    P --> V[Pin column grants and compile with PostgreSQL types]
    V -->|Unsupported, unbound or contradicted| X[Record strict failure and reason]
    V -->|Compiles| R[Find a rival catalog binding]
    R -->|No rival on supported axes| S[Submit compiled primary]
    R -->|Rival found| E[Check request spans and compiled SQL identity]
    E -->|Primary supported or identical SQL| S
    E -->|One explicit rival supported| T[Submit compiled rival]
    E -->|Material ambiguity remains| X
    S --> F[Normal P1 result and recovery]
    T --> F
```

The plan represents output expressions and order, grouping, aggregate inputs, filters, NULL completeness, and cited formula sources. The compiler constructs SQL using available field types and declared key-preserving joins. It checks read-only dispatch, explicit width and supported common-cohort constraints. The audit shows the precise source fields, request spans, whether the match was explicit or related, and why the controller dispatched or abstained. A reported missing rule, an unsupported or unbound plan, a type or format problem, and a contradiction in an executable plan produce distinct evidence.

The rival search substitutes one field consistently in its expression sites and preserves projection names, operators, and literal boundaries. It searches fields of the same PostgreSQL type in the same relation and requires language shared by both catalog entries and the request. An explicit compound field label can justify a decision when the other role is incidental and only one eligible rival exists. Cases with conflicting or unlocated evidence may abstain. The release does not claim coverage of alternate join paths, open-ended formula equivalence, or business meanings absent from the paid catalog. Identical compiled SQL under the same catalog and dialect is the sole equivalence rule. Equality of observed results plays no part in it.

For example, `residence_region` and `shipping_region` can match in an initial snapshot. A consignment sent to a different region distinguishes the two interpretations. With a request for shipping region, the candidate can select that binding and keep its NULL bucket, duplicate contributions, and grouping together. With a request for region and both bindings available, the active profile records an abstention. A date-role substitution preserves the exact comparison and endpoint in the typed plan.

## Matched pilot

| Arm | First SQL profile | What the comparison measures |
| --- | --- | --- |
| A | Frozen RC5 hybrid | Historical runtime path against the same new cases |
| B | `typed` | One typed plan compiled from the initial evidence |
| R | `rival-shadow` | Deterministic rival discovery and primary SQL dispatch |
| G | `guard-shadow` | Compare the rival with the primary and record the proposed decision while dispatching the primary |
| C | `contrastive` | Apply an evidenced substitution or abstention before dispatch |

Call `run_recovery_contract` with `p1_zero_shot=True`, `p1_plan_first=True`, `p1_deterministic_plan=True`, `p1_plan_fallback=True`, and `p1_intent_profile` set to the table entry for B, R, G or C. Use the same common recovery flags for all arms. In A use the frozen controller with its matching hybrid settings. Freeze actor/model, provider, temperature, seed, completion limit, schema, versions, tool costs and wallet in one envelope. The first generation limit is one in all typed arms. Keep A's original behavior in the main comparison and report its actual turns. Run a matched one-call A sensitivity analysis for cases on which A consumed more than one pre-submit generation. B, R, G and C must use the exact same initial generation. Replay the response into their isolated states and bind their request, metadata, prompt and response digests before comparison. Gold SQL and adjudication stay in the scorer. For fixture-only axis controls, `decide_intent` accepts an eligible fixed rival; the runtime runner does not expose that argument.

Only the three paid metadata actions may precede the first SQL in the strict metric. Count an abstention, malformed proposal or terminal no-submit as a failure. Record P1 after recovery separately. Use 72 pre-registered cases, six tabular and three scalar per each of eight independently certified unseen database families. The existing public BIRD Full exposure audit has zero eligible families. The cohort can only be sealed when new family evidence is available. Synthetic counterexamples and the 410 historical episodes serve as qualification or protection evidence. They stay outside the unseen holdout.

The pilot gate is at least +6 correct strict first SQL net versus A over 72, with net gains in at least four families and zero paired losses. A C promotion also requires a positive C minus B and zero losses versus B. Reproduce the gains on independently checked counterexamples and a new holdout. Require zero false equivalences and zero losses on the sealed protected cases. The separate release promotion target stays 350/410 correct strict first SQL.

### Offline verification and scoring

```sh
python -m unittest discover -s tests -p test_bird_intent.py -v
python -m examples.sql_benchmark.bird_intent_pilot cohort.json receipts.json
```

The scorer's evaluator-side cohort has `scope`, `envelope_sha256`, a `family_certificates` map, `cases` with `id`, `family` and `stratum` (`tabular` or `scalar`), `protected_ids`, and `adversarial_ids`. Supply independent certificate digests; the scorer checks the frozen structure and comparisons. Receipts have per-case `id` and `arms`. Each arm has the initial metadata and envelope hashes, first prompt, response and SQL hashes, `initial_model_turns` and `tool_trajectory`, using the actual first `submit_sql` verdict. An absent first SQL has a null hash. Protected rows carry `id` and B/C pass flags. Equivalence rows carry `id`, `expected_equivalent` and `reported_equivalent`. The scorer blocks the gate on missing or incomparable pairs, incomplete protection or adversarial panels, and on synthetic-only evidence.
