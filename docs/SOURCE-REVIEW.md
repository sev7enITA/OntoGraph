# Review an observed source in Studio

Use an active registry release as the baseline for an observed OnToGraPh workbook or release JSON. Open **Source review** in the semantic workspace at `/governance` after launching `python3 -m ontograph studio --registry REGISTRY.sqlite`. Enter a registry role token and choose the observed file, or compare the current Studio draft. Studio shows the activation and release digest used for the comparison.

- **Compare a source.** Changes in definitions, aliases and graph relationships align with model identities. The result identifies potentially affected processes, controls and applications. A changed release effective time alone does not create a proposal.
- **Stage a proposal.** An author records the source reference and exact observed draft. An amendment creates another saved proposal and points to the original. A reviewer can reject a draft with a rationale. An author can create an ordinary release candidate with named reviewers and a quorum. Active SHACL and CI requirements carry forward. A typed change under a SHACL gate may need versioned migration notes.
- **Review changed evidence.** Studio shows the earlier and observed evidence, linked rule and node IDs, and any decision whose assertion basis is stale. An observation-time-only change is labelled separately. The review report identifies differences in the supplied source model. It does not retrieve the source or test application behavior.

## Authenticated Studio

Sign in with an enrolled Studio account and open **Source review** in [Aurora 21](https://openontograph.org/OntoGraph/decisions/?lang=en&workspace=source-aurora-21#source-review) or [Personal Library](https://openontograph.org/OntoGraph/decisions/?lang=en&workspace=journey-personal-library#source-review). Viewers can compare sources and read proposals. Editors can stage changes, amend proposals and create candidates. Assigned reviewers can approve or object. Activation follows the existing publisher workflow.

## Synthetic pilots

**Aurora 21.** A building definition gains the requirement for a separately identified inspection dossier. The Studio comparison points to the due-diligence process and both participating applications. A correction is recorded as a second proposal and promoted to a candidate. The published baseline remains active during these steps.

**Personal Library.** The handover evidence for a copy adds a staff check. The ontology definition remains identical. Studio displays the revised excerpt alongside its prior evidence and the linked lending rules.

[Examples with Studio screenshots](https://openontograph.org/source-review/) · [Semantic release review](SEMANTIC-REVIEW.md)

## Registry API

Call `POST /api/registry` with `Authorization: Bearer …` and an object containing `action` and `arguments`.

| Action | Arguments | Roles |
| --- | --- | --- |
| `source_compare` | `observed` | Administrator, author, reviewer, publisher, auditor |
| `source_stage` | `observed`, `source`, `expected_activation`, optional `amends` | Author |
| `source_list` | Empty object | Administrator, author, reviewer, publisher, auditor |
| `source_draft` | `proposal` | Administrator, author, reviewer, publisher, auditor |
| `source_reject` | `proposal`, `reason` | Reviewer |
| `source_promote` | `proposal`, `reviewers`, `quorum`, `reason`, optional versioned `migration` | Author |

Proposals and dispositions are committed to the existing append-only ledger. Staging and candidate creation check the active baseline inside the write transaction. The candidate manifest links the immutable proposal and still binds the payload. Candidate approval, withdrawal reconciliation and publication use the existing registry procedures.
