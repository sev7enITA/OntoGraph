# Controller native SQL with evidence gates

The development profile is enabled through `run_recovery_contract(..., p1_atomic_native=True)`. The first proposal uses the archived 0.3.0 SQL envelope. The controller treats proposals and observations as data and makes the action decision independently.

| Decision | Deterministic entry condition | Effect |
| --- | --- | --- |
| `SUBMIT` | One read-only PostgreSQL expression, uniquely resolved scope and allowed functions, verified response-contract obligations and supported predicate evidence. An explicitly referenced external authority requires a versioned active entry in hash-pinned definitions and matching SQL constraints. The submission budget must be present. | Send the approved SQL bytes once for that decision. The receipt binds the request snapshot, catalog evidence and SQL digest. |
| `ASK` | One grounded ambiguity slot with two scoped SQL alternatives. The verifier masks the exact competing slot and checks that all other query structure agrees. Both options must pass the SQL gates, and the wallet must retain the full submission cost after the question. | Make one numbered query to the user. An exact choice selects the already verified SQL. The journal binds both options and records the confirmed choice. |
| `ABSTAIN` | Verified authority gap, conflicting authority, unconfirmed material ambiguity, inadequate budget, stale snapshot, or inability to produce a verifiable proposal within the repair allowance. | Record the reason and dispatch zero SQL. A model's own claim of missing evidence can receive one internal repair and never establishes the authority status. |

The snapshot binds the request, phase, wallet and scope. The controller claims the episode before the first asynchronous read, checks the snapshot immediately before dispatch, and records the pending decision before awaiting the tool. A timeout records delivery as unknown. Re-entry with the same episode state cannot dispatch the same decision again. This is a local controller invariant. A distributed deployment requires a persisted episode state, an authorization snapshot at the database boundary and transport idempotency.

Language identification records confidence and mixed spans. Catalog bindings can inform repair and ASK, while neither a language verdict nor a translation of the original request authorizes an action. Quoted values go through in the SQL proposal. The meaning of an ambiguous date is supplied by a verified option, independent of the detected language.

The semantic validator checks named obligations and supported literals. It also distinguishes a redundant non-NULL condition from a new restriction. A conjunctive comparison that already rejects NULL on the same operand is a proof of redundancy. The validator covers the obligations it recognizes and records the gates applied. It does not claim denotational equivalence for arbitrary SQL.

## Fable 5.2 High risk review

Fable reviewed an anonymized architecture and aggregate results in a read-only Claude session. Its risks and threats were:

- Grant checks alone allow SQL that relies on an unsupported business rule. Conflicting or stale citations can imitate authority.
- SQL, comments, glossary entries and replies can attempt to promote themselves to evidence. Keep authority in pinned metadata and replies restricted to numbered choices.
- Changes in catalog, grants, SQL, wallet or phase between decision and action can invalidate the decision. Unknown delivery and duplicate repair or ASK can consume the same budget twice.
- Checks based on broad lexical cues, language guesses or an unfamiliar query shape can erode correct submissions. Preserve native query semantics and record which gate blocks a proposal.
- Views, unapproved functions and execution privileges require controls at the database boundary. A syntactic SELECT alone cannot establish those guarantees.

[Implementation](../../examples/sql_benchmark/bird_native_controller.py) · [Semantic gates](../../examples/sql_benchmark/bird_native_semantics.py) · [Controller tests](../../tests/test_bird_native_controller.py)
