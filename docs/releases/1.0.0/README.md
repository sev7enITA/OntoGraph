# OnToGraPh 1.0.0 · Zion

[Project overview](../../../README.md) · [Italiano](../../README.it.md) · [简体中文](README.zh-Hans.md)

Zion is the signed stable Python engine released on 1 January 2027. It packages the qualified core with explicit contract and candidate evidence APIs.

[GitHub](https://github.com/sev7enITA/OntoGraph/releases/tag/v1.0.0) · [SourceForge](https://sourceforge.net/projects/openontograph/files/python-engine/v1.0.0/) · [Verification run](https://github.com/sev7enITA/OntoGraph/actions/runs/53130906824)

## New in the stable package

- **Typed semantic contract assessment and guarded candidate selection.** `Contract`, `Witness` and `evaluate_contract` compare population, the grain of each declared output and coverage bound to a release, snapshot and scope. The three states are `verified`, `contradicted` and `unknown`. `choose_candidate` retains an uncontradicted primary, which may be explicitly unverified. After a contradiction it selects a single fully verified supplied alternative or returns no selection if none or several qualify. [Tagged implementation](https://github.com/sev7enITA/OntoGraph/blob/v1.0.0/ontograph/semantic_contract.py)
- **Local advisory ranking and explicit approval records.** `PredictionStore` records caller-supplied evidence under a `PredictionScope`. A detached view ranks symbolic candidates by accepts minus rejects and keeps input order for ties. Explicit approvals and revocations are separate operations. The caller verifies evidence and authorizes writes. [Tagged implementation](https://github.com/sev7enITA/OntoGraph/blob/v1.0.0/ontograph/sql_prediction.py)
- **Companion lexical evidence helper.** `ground_scoped_sql_request` extracts references and candidates from a pinned, already authorized glossary and caller-visible fields. The caller establishes authorization for the supplied glossary context. A lexical match provides a lead for inspection. [Tagged implementation](https://github.com/sev7enITA/OntoGraph/blob/v1.0.0/ontograph/sql_grounding.py)
- **Optional SHACL replay correction.** Zion avoids reusing stale blank-node message text from a previous graph. The frozen report, reasoning profile and zero-target policy retain their existing contract. [Tagged regression](https://github.com/sev7enITA/OntoGraph/blob/v1.0.0/tests/test_semantic_release.py)

[Run both synthetic examples against the installed wheel](SDK.md) · [Generated Python API](../../API.md)

## Capability map

| Workflow | What the stable engine supports | Status and boundary |
| --- | --- | --- |
| Model the meaning | Define a dictionary, taxonomy and typed graph with stable IDs, nested properties and scoped controls. Edit local Studio drafts and exchange XLSX or JSON. | Carried forward. Local drafts and authenticated pilot workspaces have their own authority. |
| Trace and review | Compare an observed source with the active version, review changes and potentially affected consumers, stage a proposal and retain amendments. Assigned reviewers approve or object under quorum, and a publisher activates an eligible candidate. | Carried forward. Staging and reviewing are distinct from activation. |
| Validate and approve | Inspect RDFS or OWL 2 RL consequences and replay a frozen SHACL report, with coverage and zero-target checks. Attach a versioned note to an incompatible typed field change where required. OPA and CI receipts can supply additional evidence. | Optional RDF tooling and external OPA/CI. The database owner applies physical changes. |
| Assess contract and candidate evidence | Assess supplied witnesses and choose a candidate with a typed result. Rank caller-supplied candidates from local SQLite evidence and record explicit approvals separately. | New core APIs. They depend on caller evidence and do not confer execution authority. |
| Deliver approved scope | Deliver per-application bundles and digests. Optional read-only MCP exposes `release_info`, `consumer_rules` and `sql_glossary`. Every mapped column must fit the intersection of requested columns, the registered consumer grant and the server's ceiling. | Carried forward. A legacy registry without a saved glossary grant starts with empty scope. Query authority and row access are separate. |
| Observe behavior | Record delivery receipts and independent, phase-bound probes with activation, time, freshness and artifact references. Read `verified`, `mismatch` and `unproven` as evidence for the registered cases. | Carried forward. Receipts establish delivery. Independent probes assess application behavior. Business outcomes and external custody require separate evidence. Zion does not guarantee order-independent adjudication of conflicting evidence. |
| Withdraw and restore | Stop serving the withdrawn bundle and reconcile consumers through phase-aware checks. Restore the exact historical payload with a new review, activation and fresh consumer evidence. | Carried forward. Confirmed inactivity is recorded as `withdrawal_verified`. Unobservable inactivity stays unproven. External side effects require their own remediation. Binary rollback uses a backup. |
| Verify the supply chain | Verify the signed wheel, source archive, manifest, ZIP and tag. Use the build attestation and public mirror verification. Install the base offline with Python 3.10+ and SQLite. | Stable release. RDF/MCP are opt-in and OPA is external. |

Zion ships the Python core. Studio carries forward modeling, draft comparison, source review and registry receipt and probe workflows. Use Python for the typed contract and ranking examples. The package does not provide typed language or locale interpretation, automatic semantic disambiguation, conversational clarification, independent SQL proof, SQL execution authorization, EQSI, SEG or benchmark execution tooling. The research film is prework and its candidate results belong to the configurations described there.

## Install and upgrade

The base package requires Python 3.10 or later and standard-library SQLite. The core has no third-party runtime dependency. RDF/SHACL and MCP are opt-in through the `rdf` and `mcp` extras. OPA is an external optional integration. Use the reviewed dependency set for any workflow whose stored SHACL digests must replay exactly.

1. Verify the wheel, source archive, and signed manifest before distribution or installation. [Release verification guide](../../RELEASE-VERIFICATION.md)
2. Record the current engine version, active release, event-chain tip, grants and consumer pins. Capture a consistent SQLite backup using SQLite's backup API. Preserve the old installer and its trust records.
3. Install into a separate environment. Use the reviewed wheel and local, pinned extra dependencies for offline installation.

   ```sh
   python3 -m venv ontograph-1.0
   ontograph-1.0/bin/python -m pip install --no-index --no-deps ./ontograph-1.0.0-py3-none-any.whl
   ontograph-1.0/bin/python -m ontograph demo
   ```

4. Open a copy of the registry first. Compare the active release, exact payload and delivery digests, event prefix, grants and consumer status. Legacy `ontograph.release/1` fixtures were exercised from 0.1.0, 0.2.0, 0.3.0 and 0.3.1. Registries without a saved glossary grant start with empty glossary scope. Explicitly review any requested grant changes.
5. Before retiring the old environment, confirm that consumer pins and readback agree with the intended active release. [Source review](../../SOURCE-REVIEW.md) · [Semantic review](../../SEMANTIC-REVIEW.md)

## Rollback

**Restore the payload on the current engine.** Preserve the active event history. Withdraw and reconcile the current activation, then propose the exact historical payload as a restore. Obtain the required approvals and a new activation. Re-pin consumers as needed. Verify fresh receipts and independent observations for that activation.

**Return to the old binary.** Pause changes and retain the current registry and consumer ledger for reconciliation. Restore a verified copy of the consistent pre-upgrade backup and open it with the original binary. Compare the saved release, grants and event-chain tip, then re-pin and obtain fresh readback where applicable. Review any later events or receipts separately before resuming activity. This procedure uses a backup rather than opening a post-upgrade database with the older binary.
