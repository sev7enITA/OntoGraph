# OnToGraPh 1.0.0rc4 · Evidence-tracked P1 recovery

The benchmark profile builds SQL dynamically for each request. It first tries to compile a typed plan from the request and its authorized metadata, then uses structured generation if a first-SQL obligation remains open. RC4 adds an evidence ledger and controlled recovery after a rejected P1 submission. A resolved binding comes from the current episode and stays subject to catalog and SQL checks.

```mermaid
flowchart TD
    A["Request and authorized catalog"] --> B["Resolve population, grain, measure and projection"]
    B --> C["Compile first SQL or use structured generation"]
    C --> D{"P1 evaluator accepts?"}
    D -->|Yes| E["Continue to P2"]
    D -->|No| F["Record open, partial and resolved obligations"]
    F --> G["Choose a focused clarification or a reserved probe"]
    G --> H["Attach evidence and retain remaining obligations"]
    H --> I["Compile compact recovery plan with supported bindings"]
    I -->|Repairable join rejection| J["Audit and allow one dedicated JOIN repair"]
    I -->|Verified plan| K["Submit retry under the remaining budget"]
    J -->|Verified plan| K
```

In the pinned hybrid runner, obligation recovery, compact planning, the obligation ledger and the dedicated JOIN repair are enabled. The blind-retry guard remains in shadow mode. The local prediction store starts empty for the benchmark and supplies read-only episode views. The wheel and source distribution package the core engine. The BIRD adapter and benchmark harness are qualified from the tagged source and its pinned evaluation bundle.

## Qualification evidence

| Evaluation | Result |
|---|---:|
| Archived obligation transitions | 16/16 matched annotations |
| New synthetic full and partial clarifications | 10/10 complete bindings and 10/10 targeted follow-up questions |
| Other synthetic groups | 0/30 false closures and 20/20 unusable replies excluded |
| Frozen synthetic JOIN panel | 16/20 compilable after one repair |
| Archived first-SQL replay | 410/410 unchanged, including 55 accepted submissions |
| Historical positive P1 controls | 7/7 preserved |
| Completed compact-plan pilot | 0/4 P1 in each arm |
| Completed JOIN-repair pilot | 0/4 P1 in each arm, with no repair activation |

The archived first-SQL replay measures preservation of recorded behavior. The ledger's four-case live A/B and the RC4 Full still require scored results. The promotion target is 350/410 correct strict first SQL submissions with zero paired first-pass losses. Raw DB eligibility remains open.

[SQL semantic contract](../../sql-semantic-contract.md)
