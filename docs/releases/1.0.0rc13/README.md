# RC13 · Semantic Contract Compiler

[简体中文](README.zh-Hans.md)

**Qualification failed. Do not promote.** The private paired experiment used `v1.0.0rc13-scc-freeze` at `e2d90cb`. The [preregistered protocol](../../../benchmarks/private-blind-protocol/rc13-scc-v1.json) was committed at `f5e0f77`. The 28/32 historical stable score came from a different cohort.

## Boundary

```mermaid
flowchart TD
    A[Request and paid scoped evidence] --> B[Compile typed semantic obligations]
    B --> C[Record initial status, bindings and hash]
    C --> D[Native controller and optional normalization]
    C --> E[Evidence-backed clarification if funded]
    E --> F[Compile confirmed choice]
    F --> D
    D --> G[Qualify candidate AST]
    G --> H[Compare against independent contract]
    C --> H
    F --> H
    H -->|unknown or mismatch| I[Hold]
    H -->|verified| J[Single-use permit]
    J --> K[Check exact bytes and current scope]
    K -->|changed| I
    K -->|unchanged| L[SUBMIT and receipt]
```

The diagram represents dependencies. An initial hold can coexist with a generated proposal. Preview results cannot authorize execution. The compiler in `bird_semantic_compiler.py` receives the scoped catalog, glossary, pinned rules and request, without a proposed SQL argument. It reuses the restricted RC12 grammar and adds multilingual composition in `bird_concept_graph.py`. The optional normalizer is outside the gate. The structural comparator in `bird_seg_validator.py` receives a qualified AST and contract. The native precheck still inspects request wording and can stop a proposal before that comparison. `bird_seg.py` owns the protected sink and binds the live session, query and contract to a one-use object. A receipt is public audit data within the episode and grants no authority. The trust assumptions and application perimeter of [RC12](../1.0.0rc12/README.md) still apply.

## Independent qualification

An author with a separate context sealed eight new synthetic schemas and 48 questions. SHA-256 `14f35fc0e3cbeac43742482ba1e6b22472ec3e6051cf0f0ab0f79eb137080523`. PostgreSQL checked 44 nonempty references and 12 distinct alternatives. The paired runner used two isolated archives, Qwen3.8 27B Q6_K via local LM Studio, temperature 0, seed 272, at most two generations of 512 output tokens, one clarification and one submission. Each arm received the same 8 or 6 unit budget. The set is spent. No leaderboard inference is warranted.

| Measure | 0.3.0 | RC13 |
|---|---:|---:|
| Initial contract coverage on clear requests | unavailable | 0/32 |
| Correct first SQL without clarification | 24/32 | 0/32 |
| Clear cases without SQL | 0/32 | 32/32 |
| Correct after clarification | 3/8 | 0/8 |
| Mandatory stops | 0/8 | 8/8 |
| SQL captured | 48 | 0 |
| Tokens | 43,730 | 57,771 |

All 48 initial generations matched. All 24 strict stable successes had identical candidate SQL. Fourteen were stopped at unresolved contract review and ten earlier in the native controller. On clear requests the compiler returned 31 unknown and one ambiguous. No independent dispatch was authorized, so authorization precision is undefined. No missing-source case received a specific missing-authority classification. Zero of eight ambiguous cases received a clarification. The gate missed both the 30/32 coverage threshold and the 26/32 strict threshold. The validator also excludes top-level ordering, required by 17 of the 24 withheld successes. This finding comes from static diagnostics after the run. No held-out cases were used to change the frozen engine.

The 25 accepted positive and 25 blocked negative proposals are development controls. Historical replay preserved ten strict passes and four assisted passes. Two original RC11 observation-profile test methods remain incompatible on both the RC12 parent and RC13. The maintained suite ran 538 tests with two skips. Fresh traces and expected answers are private. The runner is `tools/pre_sql_regression/scc_paired.py`. Run the following development checks with the locked SQL parser environment.

```sh
PYTHONPATH=tests:. python -m unittest -v test_bird_seg test_bird_seg_population test_bird_seg_server test_bird_scc test_bird_native_controller test_bird_pre_sql_ambiguity test_bird_pre_sql_clarification test_bird_language_observer_rc9
```
