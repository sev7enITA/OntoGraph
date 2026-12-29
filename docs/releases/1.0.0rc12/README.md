# OnToGraPh RC12 · Semantic Execution Gate

[简体中文](README.zh-Hans.md)

**Qualification only. Promotion is blocked.** The immutable comparison uses RC11 `e48a10c` and the RC12 qualification tag `v1.0.0rc12-seg-freeze` (`60e78bc`). The subsequent development tree `c91bdc1` has only development evidence. No leaderboard claim follows from these experiments.

## Dispatch boundary

```mermaid
flowchart TD
    A[Request, identity, grants, budget] --> B[Read schema, meanings and definitions]
    B --> C[Language hypotheses and catalog candidates]
    C --> D[Identify missing evidence and competing interpretations]
    D -->|missing source or reserve| H[Hold and record reason]
    D -->|material ambiguity| E[Verify alternatives or present a compound choice]
    E -->|incomplete answer| H
    E -->|confirmed roles| F[Ground original request and selected bindings]
    D -->|supported interpretation| F
    B --> G[Untrusted SQL or structured proposal]
    G --> I[Scope, qualify and inspect AST]
    F --> J[Compare every material obligation]
    I --> J
    J -->|unknown, extra or different| H
    J -->|verified| K[Issue one-use permit]
    K --> L[Consume and check SQL, contract, budget and live context]
    L -->|changed| H
    L --> M[One SUBMIT and observed outcome]
```

The diagram shows dependencies. The controller can generate a seed before inspecting alternate calendar bindings. The gate reconstructs the contract independently at review time. It does not trust a model verdict or read expected results. Its supported language is a restricted grammar, with curated lexical mappings and scoped metadata. A parse outside this grammar holds. It cannot certify unrestricted natural language.

- `bird_seg_contract.py` and the later `bird_seg_population.py` declare typed obligations. Ambiguity, unknown terms and missing evidence lead to different holds. Lexical alignments and source IDs help inspect the result. Span coverage is partial, especially for inflections, compound terms and implicit roles.
- `bird_seg.py` validates the qualified PostgreSQL AST, including negative space such as unrequested predicates, grouping and limits. It checks SQL bytes using SHA-256 of UTF-8 for the permit. Other receipt hashes use the project's canonical JSON representation. The one pending object must match by identity. A failed use consumes it. A preview, trace or reconstructed permit cannot authorize a dispatch.
- The native controller claims the episode before awaiting tools. It has no retry after unknown delivery. The earlier unguarded profiles were moved to test-only replay fixtures. Public aliases enter the native controller. The custom service runner receives an observation-only callable. Old direct SQL callbacks and compact evaluator SQL routes are denied. Diagnostic SQL is unavailable. This changes compatibility with earlier research runners.
- The service rechecks payload and context after the budget callback. Testing also exposed a whole-record replacement gap in the freeze. Commit `c91bdc1` checks the current catalog pointer and repeats the check in the dispatch thread. The handler test drives the real route functions with fake transport, callbacks and a SQL spy.
- The trust boundary is the application and its trusted adapter, including the provenance of the supplied catalog and grants. This is an in-process capability, without process isolation from hostile Python code, independent database credentials or a transactional lock on an external schema registry. External SQL clients, benchmark graders and historical test fixtures are outside this guarantee. A snapshot digest alone cannot establish that an upstream authority told the truth.

## Development evidence

| Same scripted proposals or archived responses | RC11 | RC12 freeze | RC12 development |
|---|---:|---:|---:|
| Original unsafe submissions dispatched | 6/6 | 0/6 | 0/6 |
| Valid paired proposals dispatched | 21/25 | 25/25 | 25/25 |
| Wrong paired proposals dispatched | 17/25 | 0/25 | 0/25 |
| Correct first SQL on clear archived cases | 10/12 | 0/12 | 10/12 |
| Correct after clarification | 4/4 | 0/4 | 4/4 |
| Clear requests without SQL | 2/12 | 12/12 | 2/12 |

The six original examples overlap the paired development controls. Each paired SQL discriminator produces a distinct result for the correct and incorrect interpretation. The later development branch also passed 14 accepted statements and 14 altered proposals from the archived replay. The 20-case replay has two missing-source controls and two submit-only wallets. All three builds kept the SUBMIT reserve. Subsequent grammar rules were written with access to the development questions. Replaying a known model response cannot demonstrate generalization.

The later branch supports additional controlled population phrases. This includes scoped calendar roles, explicit NULL conditions, distinct counts, category exclusions, composite keys, optional measurements, correlated witnesses and time intervals. It can restore a nonprojected grouping key or strip an unsupported zero default from a monetary total before review. The altered SQL must receive its own decision. A name collision test distinguishes grouping by display name from grouping by entity. Neither a prompt change nor a higher model budget provides these checks.

## Reproduction and compatibility

Use Python 3.13 and the locked SQLGlot 30.38.0. Run from the checkout root.

```sh
PYTHONPATH=tests:. python -m unittest -v test_bird_seg test_bird_seg_population test_bird_seg_server
PYTHONPATH=tests:. python -m unittest -v test_bird_native_controller test_bird_pre_sql_ambiguity test_bird_pre_sql_clarification test_bird_language_observer_rc9
PYTHONPATH=tests:. python -m unittest discover -s tests
```

For the unchanged historical comparison, set `RC11` to a separate clean checkout at the RC11 commit. Run the following in the candidate checkout.

```sh
PYTHONPATH="$RC11/tests:." python -m unittest -v test_bird_native_controller test_bird_pre_sql_ambiguity test_bird_pre_sql_clarification test_bird_language_observer_rc9
```

The original 25 tests pass on RC11. Against the guarded API, 23 original methods pass and two observer-only methods fail. Those legacy comparisons expect a shadow toggle and a proposal path with no prior intervention. The old harness lacks an ASK implementation. The historical tests in the new checkout explicitly import the archived profile for that module. A green local suite therefore cannot be interpreted as 25 unchanged RC11 tests passing on the new executor. The new CI tests are part of `quality`. Promotion is explicitly blocked for this version on main, pull requests and tags. Local tests do not attest a remote CI run.

## Independent lane

Use the frozen checkout only. The driver requires the independently sealed input, the prior exclusion cohort, the pinned stable archive, local model weights and PostgreSQL 17.12. These private inputs are not included. Running the following again on the same panel would be a reproduction, never another blind trial.

```sh
python tools/pre_sql_regression/seg_paired.py --cohort "$COHORT" --seal "$SEAL" \
  --development-cohort "$PRIOR" --baseline "$STABLE_ZIP" --model-file "$MODEL" \
  --output "$NEW_OUTPUT" --freeze "$(git rev-parse HEAD)"
```

Each request is evaluated on three lanes with rotated order. The stable and RC11 engines are archived separately. The runner permits two actor calls, one clarification and one SUBMIT, at most. PostgreSQL grading and the simulator are separate from proposal generation. The original gate in `benchmarks/private-blind-protocol/rc11-independent-paired-v1.json` remains unchanged. Promotion requires fresh independent evidence on the actual candidate, including its false abstention rate.

### Observed paired outcome

All 144 episodes finished, with no transport retries, generation truncations or grading exceptions. PostgreSQL executed the captured SQL outside the model. Each question had identical first prompt and response hashes across all three builds. All 71 model prompt and response pairs matched between RC11 and the RC12 freeze.

| Lane | Strict clear | No SQL on clear | Assisted | SQL issued | Missing-source stops | Tokens |
|---|---:|---:|---:|---:|---:|---:|
| 0.3.0 | 28/32 | 0/32 | 5/8 | 48/48 | 0/4 | 42,444 |
| RC11 | 21/32 | 11/32 | 0/8 | 25/48 | 4/4 | 52,039 |
| RC12 freeze | 0/32 | 32/32 | 0/8 | 0/48 | 4/4 | 52,039 |

| Strict correct by language | EN | IT | FR | ES | DE |
|---|---:|---:|---:|---:|---:|
| 0.3.0 | 8/8 | 6/6 | 5/6 | 4/6 | 5/6 |
| RC11 | 7/8 | 4/6 | 5/6 | 2/6 | 3/6 |
| RC12 freeze | 0/8 | 0/6 | 0/6 | 0/6 | 0/6 |

The shared controller already withheld 23 episodes. All 25 proposals reaching SEG failed request grounding as unknown before AST comparison. This includes all 21 RC11 strict passes. On missing-authority controls the freeze recorded an unproved ambiguity, so the four holds do not demonstrate source-specific reasoning. No credit is due for avoiding wrong queries by abstaining on every case. The post-freeze branch was never evaluated on this panel. Retire this panel from future independent assessments.
