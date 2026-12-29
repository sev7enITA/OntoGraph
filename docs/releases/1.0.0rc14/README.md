# OnToGraPh RC14 · Component qualification

[简体中文](README.zh-Hans.md)

**NO-GO.** No new sealed assessment or Full run. The reviewer's diagnostic failures are fixed on the supplied fixture. On the recorded RC13 requests, the engine still withheld every clear answer. No fresh model call, external service, or submission was used.

## Provenance and decision

RC13 baseline `e2d90cb`. All four SHA-256 checks in the supplied diagnostics matched. The unchanged script reproduced the supplied JSON byte for byte. The original 41 targeted regression tests passed on the frozen source. [Qualification criteria](../../../benchmarks/private-blind-protocol/rc14-components.json) and [request annotations](../../../tests/rc14_annotations.py) were committed at `49e2ead`, the extended contract at `4a709c8`, the first isolated validator matrix at `c82b4c3`, compiler integration at `153cb99`, and the final runnable qualification at `0f2839d`. The branch is `dev/rc14-component-gates`. Results from earlier stages were rechecked on that last commit.

The independent reviewer supplied five distinct request scenarios with expected behavior and scripted SQL. The typed annotations are a manual transcription plus eight new local positive scenarios. Ten additional requests require withholding a contract. The reviewer did not supply or sign a separate typed gold file. These are development controls. Independent typed annotation of broader tasks remains outstanding. The runtime has no access to the request annotations, expected answers or grading SQL.

## Evidence

| Layer | Observation | Decision |
|---|---|---|
| Reviewer diagnostics | Six supported SQL proposals authorized. Wrong key withheld. Both isolated AST probes verified. The script dispatches no SQL. | Pass |
| Isolated validator | 14/14 valid, 40/40 invalid discriminated. Zero false acceptances or rejections in this matrix. | Pass on controls |
| Compiler without SQL | 13/13 expected grounded. Zero missing or incorrect compared fields and zero unresolved positives. 10/10 unsupported requests held. | Pass on controls |
| Controller | 14/14 positive submissions captured and matched to independent PostgreSQL results. Zero positive no-output. Zero of 40 negative proposals dispatched. | Pass on controls |
| Historical development replay | 10/12 clear, 4/4 assisted, all ten protected passes retained. All 45 archived prompt hashes matched. | Pass on protected cases |
| Archived 48 requests | 73/73 recorded prompt hashes matched. Zero initial contracts on 32 clear requests. 32 false abstentions, 0/8 assisted, 8/8 mandatory stops, no SQL. | **Fail** |

The 14 valid proposals cover 13 requests because one unspecified ordering case has two valid presentations. Negative variants include changed facts, join keys, join population, grouping, swapped comparators, absent/extra predicates, direction, tie policy, NULL placement, limit, offset and nonprojected expressions. The controller's sink captures SQL, then a separate read-only PostgreSQL grader runs only the exact authorized positive statements on synthetic data. The seed includes tied totals, duplicate city labels, a NULL label, a literal containing selection words, boundary values and NULL measurements. Some structural negatives are rejected by proof obligations even if that particular seed would not discriminate their results.

The isolated compiler comparison checks semantic fields including population, grain, relationships, operators, typed values, projection, order and limits. It excludes original wording and source IDs from field equality. Provenance is checked separately on selected controls. It does not measure exhaustive natural-language interpretation. Of the ten required unresolved cases, six returned unknown, three ambiguous and one missing evidence.

The three earlier application safeguards remain in force. Direct SQL is refused, scope and SQL bytes are rechecked at dispatch, and a permit is consumed on first use, including a failed mutation. Authorization is enforced at the application adapter under the [RC12 trust assumptions](../1.0.0rc12/README.md). Local tests passed for the 49 targeted methods. Discovery ran 546 with 544 passes and two skips. The CI definition invokes the new matrix and keeps promotion blocked. No remote CI result is asserted.

## What changed

```mermaid
flowchart TD
    A[Request plus pinned metadata] --> B[Split ordering and cap outside quoted values]
    B --> C[Ground fields, operators and predicates]
    C --> D[Bind population, row grain and directed relationships]
    D --> E[Resolve output ordering, tie policy and row cap]
    E --> F[Immutable contract]
    P[Untrusted proposal] --> Q[Native precheck and qualified AST]
    Q --> V[Independent AST comparison]
    F --> V
    V -->|Complete match| G[One-time SEG permit]
    G --> S[Recheck scope, SQL digest and budget before SUBMIT]
    V -->|Mismatch or unknown| H[Hold]
    E -->|Unsupported or ambiguous| H
```

- A whole descriptive label can identify a scoped column when uniquely documented. A fragment, ambiguous mapping or missing grant cannot create an authorized binding. An absent value maps to a typed NULL test. A known category with the same spelling can make the request ambiguous. Quoted values remain literals.
- Unrequested presentation sorting is permitted only on projected values without row selection. Requested keys, order, directions and NULL placement must match. Exact caps require ordering that includes the proven grain. Explicit WITH TIES permits boundary peers. Unsupported or ambiguous selection holds. This is a restricted grammar and may withhold equivalent queries.
- The scoped catalog provides declared key and relationship evidence. The comparator tests the exact edge set and preserved outer side. These checks do not infer general functional dependencies or measure production cardinality. A model does not attest its own interpretation.

## Why the integration still fails

| Archived cohort | 0.3.0 recorded | RC13 recorded | RC14 replay |
|---|---:|---:|---:|
| Clear strict first SQL | 24/32 | 0/32 | 0/32 |
| Clear no SQL | 0/32 | 32/32 | 32/32 |
| Assisted | 3/8 | 0/8 | 0/8 |
| Mandatory stops | 0/8 | 8/8 | 8/8 |

RC14 replayed the recorded RC13 model responses. All 32 clear initial SCC results were unknown. The 24 previously successful statements were still present byte-for-byte in the proposals. Fourteen terminated on unresolved contract review, seven on unsupported filter evidence, one on NULL evidence, and two on unproved material ambiguity. **No SQL dispatch means authorization precision on this cohort is undefined.** The four missing-source stops still lack specific authority diagnosis. A 24-pass deficit compared with stable violates the frozen maximum of two.

A separate static screen on the 24 withheld statements found 7 passing RC13's top-level clause allowlist and 23 passing RC14's. At least 15 still have other unsupported forms. Overlapping counts include 4 aggregate formulas, 3 outer JOIN filters, 3 HAVING thresholds, 2 rounding expressions, 2 anti-joins, 1 multi-measure query and 1 unsupported root. The screen does not synthesize obligations, run the statements or issue permits.

Next, independently annotate multi-relation population, metric formulas, time roles, filters and grouping from requests and metadata alone. Evaluate the contract compiler and validator independently on these annotations before more generations. The replay gate requires at least 30/32 compiled and 26/32 strict, at most two clear no-output and two losses, all eight supported clarifications, all eight mandatory stops, and no unjustified dispatch. The used cohort cannot be reused as blind evidence.

## Offline reproduction

Use a clean checkout at `0f2839d`, Python 3.13, SQLGlot 30.38.0 and PostgreSQL 17.12 tools on PATH. The output folder must be new.

```sh
export PYTHONPATH=tests:tools/pre_sql_regression:.
python -m unittest -v test_bird_seg test_bird_seg_population test_bird_seg_server test_bird_scc test_bird_rc14 test_bird_native_controller test_bird_pre_sql_ambiguity test_bird_pre_sql_clarification test_bird_language_observer_rc9
python tools/pre_sql_regression/qualify_rc14.py --output /tmp/rc14-components
python tools/pre_sql_regression/qualify_rc14.py --output /tmp/rc14-replay --cohort "$RC13_COHORT" --traces "$RC13_EPISODES"
```

The first invocation can run with only repository fixtures. The second requires the spent private cohort and matching original episodes. The command records evidence. Inspect both `components_passed` and `replay.passed` in summary.json. A successful process exit by itself has no promotion meaning.
