# Zion 1.0.0 Python API examples

[简体中文](SDK.zh-Hans.md) · [Capability map and release guide](README.md) · [Generated signatures](../../API.md)

Start with the [signed Zion wheel](https://github.com/sev7enITA/OntoGraph/releases/tag/v1.0.0). Follow the [verification and install steps](README.md#install-and-upgrade), then save the two example scripts beside the `ontograph-1.0` environment. Run them from that directory. They require neither RDF nor MCP and use only synthetic data.

```sh
ontograph-1.0/bin/python -I contract-demo.py
ontograph-1.0/bin/python -I ranking-demo.py
```

[Contract script](../../../site/changelog/demos/contract-demo.py) · [Expected contract JSON](../../../site/changelog/demos/contract-demo.expected.json) · [Ranking script](../../../site/changelog/demos/ranking-demo.py) · [Expected ranking JSON](../../../site/changelog/demos/ranking-demo.expected.json)

## Assess an explicit semantic contract

`Contract` declares a release, a snapshot ID, a scope ID, a population of stable atom IDs, a map from output names to grain keys, and whether full coverage is required. `Witness` supplies matching context identifiers, a source label and optional attestations for population, grain and coverage. The caller collects the evidence, verifies its provenance and supplies the source.

| Check | Input and result |
| --- | --- |
| Context binding | A missing witness, blank source, or different release, snapshot or scope makes all three dimensions `unknown`. |
| Population | Compare the whole set of IDs when the contract declares one. Ordering and duplicate IDs do not affect equality. Use `None` if evidence is partial. A differing attested set is `contradicted`. |
| Output grain | Evaluate the exact name and key set of every declared output. Missing output evidence is `unknown` unless another declared output is contradicted. For a required scalar output, explicitly attest `()`. Extra outputs are outside this check. |
| Coverage | When required, `True`, `False` and `None` produce `verified`, `contradicted` and `unknown`, respectively. For bound evidence, an empty declared population or grain and optional coverage each leave the corresponding dimension satisfied. |

`evaluate_contract(contract, witness)` yields an `Assessment` with `population`, `grain` and `coverage`. `verified` is true only when all three states are verified. `contradicted` is true if any one is contradicted. Invalid records and invalid argument types raise `ValueError`.

`choose_candidate(primary, candidates, contract)` expects the primary ID in the caller's mapping from IDs to witnesses (or `None`). It returns `Selection(selected, reason, assessments)`.

| Primary assessment | Result |
| --- | --- |
| Fully verified | Retain it with `primary_verified`. |
| Incomplete and without contradiction | Retain it as a proposal with `primary_unverified`. Treat that state as unresolved where the caller requires verified evidence. |
| Contradicted and exactly one fully verified alternative | Return the alternative with `alternative_verified`. |
| Contradicted and zero or multiple fully verified alternatives | Return `None` with `no_verified_alternative` or `ambiguous_alternatives`. |

**Synthetic example.** Invoices and receipts total €150 each in January. They are different populations with different keys. Moving one €30 receipt to February leaves invoices at €150 and moves January receipts to €120. Supplied receipts evidence verifies the cash contract and the invoice evidence contradicts population and grain. The check compares supplied attestations. It does not interpret a request, inspect SQL or results, prove query equivalence, authenticate evidence or authorize execution.

## Rank supplied candidates with local evidence

Create a `PredictionStore` at a caller-owned SQLite file. Construct a `PredictionScope` from the namespace and SHA-256 digests of the release, visible metadata and authority. The schema version is included in the scope digest. Use canonical symbolic IDs for namespace, slot and candidate. Supply 64-digit hexadecimal SHA-256 values for the request signature and evidence ID.

- `observe` inserts an accepted or rejected signal with one of `authorized_clarification`, `approved_definition` or `independent_semantic_check`. It returns `True` on insert and `False` on exact replay. Invalid input or conflicting reuse of the evidence ID raises `ValueError`.
- `view(scope)` takes a detached read-only snapshot. `rank(slot, signature, candidates)` returns a tuple ordered by recorded accepts minus rejects, excluding revoked evidence. Ties keep input order. Ranking only reorders supplied candidates.
- `approve` is an explicit write. An accepted matching observation from `authorized_clarification` or `approved_definition` may be activated if the observation is still unapproved and there is no active approval for that slot and signature in the scope. It returns a boolean. `independent_semantic_check` can affect rank, but cannot activate a rule. `approved` returns the active `(candidate, evidence_id)` pair or `None`.
- `revoke` returns whether the active approval was revoked. Its evidence is removed from ranking and approval in **future views**. Existing views remain detached. Revoked evidence cannot be approved again.
- The store requires a file path and rejects the special in-memory path. Handle SQLite read, write and lock errors at the calling boundary. Establish provenance and authorize each write outside the store.

The ranking example moves `cash` ahead of `invoice` after recording one supplied synthetic signal. Its approval result stays `null`. Evidence ranking is separate from semantic contract assessment, query authorization and model training.

[Glossary projection and integration sequence](../../AGENT-INTEGRATION.md) · [Release protocol and authorization](../../PROTOCOL.md)
