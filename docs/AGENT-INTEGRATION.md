# Give an agent a governed business definition

Suppose an analyst asks for the number of units received from customer returns. The orders release defines this as the sum of received quantities on records whose status is received. A requested return can still be in transit. An agent with only the quantity column lacks the status needed to apply this definition.

## Use the stable Zion APIs

1. Obtain a trusted release pin and derive the caller's permitted columns. Use the scoped SQL projection below. Optionally call `ontograph.sql_grounding.ground_scoped_sql_request` with that already authorized `SqlContext` and caller-visible `SQLField` values. It returns lexical references, related titles or field candidates, when available. Lexical evidence does not establish a contract fact.
2. Define a typed `Contract` and collect candidate `Witness` records from evidence sources you verify. Use `evaluate_contract` and `choose_candidate`. An unverified primary is still a proposal. If your use requires verification, retain that decision as unresolved.
3. For advisory ordering, supply symbolic candidates and reviewed observations to a scoped `PredictionStore`. Read the order and any explicit approval separately. Apply your own access controls before any database operation.

[Run the contract and ranking examples against the signed wheel](releases/1.0.0/SDK.md) · [Python signatures](API.md)

## Run the projection

Run this from the repository root with Python 3.10 or later. It uses the same Python projection as the Studio. The digest below identifies the bundled synthetic release.

```sh
python3 - <<'PY'
import json
from pathlib import Path
from ontograph.sql_context import project_sql_context

bundle = json.loads(Path("examples/sql_benchmark/studio-orders.release.json").read_text())
pin = "e13fa903680628d6d2482cf05be9baed02cc83e07d85e0916f98350d306a7f75"
for columns in ({"returns.received_units", "returns.status"}, {"returns.received_units"}):
    context = project_sql_context(bundle, pin, columns)
    print([term["term"] for term in context["terms"]])
PY
```

Expected output:

```text
['Returned units']
[]
```

Here the first invocation supplies just the two columns for one term. The Studio quickstart starts with the entire example schema, so its counts are five and four. Both exercises withhold the same definition when the status column is removed.

## Read the graph behind the result

```mermaid
flowchart LR
    S["Field · returns.status"] -->|mapsTo| T["Concept · Returned units"]
    Q["Field · returns.received_units"] -->|mapsTo| T
```

These are two stored relationships from the [orders release](../examples/sql_benchmark/studio-orders.release.json). Read each edge from the physical field to the business concept. Both fields must be available to include this concept in the glossary.

| Object in the bundle | Read it when you need to… |
| --- | --- |
| `payload.nodes` | Find a concept’s stable ID, display label, definition and owner, or a physical field’s column label. |
| `payload.edges` | Trace each `mapsTo` relationship from its source field ID to its target concept ID. |
| `manifest` and `release` | Verify which frozen bundle produced the projection using a trusted release pin. |
| `graph` | Inspect the portable JSON-LD representation of the release. |

## Where the application connects

```mermaid
flowchart LR
    B[Release bundle] --> V[Verify release digest]
    P[Trusted release pin] --> V
    V --> F[Select fully mapped terms]
    S[Caller supplies permitted columns] --> F
    F --> C[Release, effective date and terms]
    C --> A[Agent prompt or tool context]
```

1. The application obtains the approved release pin through its trusted review or deployment channel. It verifies the bundle against that independent value.
2. The caller derives the permitted physical column labels for this request. A concept qualifies when every mapped field is in that set. An empty scope yields an empty list of terms.
3. Pass the returned context to the agent. Each term carries an ID, label, definition, aliases and mapped columns. Retain the release ID alongside the request for later inspection.
4. Database access controls still govern the query the agent runs. Release verification establishes integrity. Activation, expiry, application behaviour and SQL answer correctness each require their own checks.

[Projection implementation](../ontograph/sql_context.py) · [Release verification](../ontograph/exchange.py) · [Studio walkthrough](https://openontograph.org/try/)

## What changes during the release lifecycle

```mermaid
flowchart TD
    D[Steward edits draft and mappings] --> R[Reviewers examine frozen candidate]
    R --> P[Publisher activates approved release]
    P --> C[Consumer reports receipt]
    P --> O[Observer tests application on a dated case]
    C --> A[Audit record]
    O --> A
    P --> W[Publisher withdraws release]
    W --> T[Observer checks withdrawn behaviour has stopped]
    T --> A
```

In the synthetic Aurora 21 case, two applications report the same release digest. An observer finds that one application still returns the earlier decision. This is the reason for recording a receipt and a case outcome separately. Use the [Aurora walkthrough](wiki/AURORA-21.md) to follow the evidence and the [protocol](PROTOCOL.md) to inspect the authority and transition rules.

## Choose a verification target

| Question | What to inspect | Evidence boundary |
| --- | --- | --- |
| Which definition will my agent receive? | Run the projection above with both column lists. | The scoped glossary in the pinned synthetic release. |
| Did the reviewed rule reach an application and change its decision? | Run the [Aurora demonstration](wiki/AURORA-21.md). | Simulated applications, dated probes and receipts. |
| Did supplying a glossary improve SQL answers? | Inspect the [paired SQL study](https://openontograph.org/research/paired-sql-agents/) and its per-question outcomes. | Paired measurements for the tested agent, questions and data. |
| How did the complete adapter perform? | Inspect the [BIRD validation package](BIRD-VALIDATION.md). | Internal evaluation of 410 tasks, with development reuse. Official standing depends on the organisers’ validation. |
