# Semantic release review

OnToGraPh compares asserted RDF, inferred consequences and the typed dependencies of a draft. The review identifies possibly affected applications and suggests their existing probes for replay.

```sh
uv run --extra rdf python -m ontograph demo --semantic --report aurora.json --html aurora.html
uv run --extra rdf python -m ontograph studio
```

In Semantic Studio, choose **Semantic review**, then **Run Aurora 21**. The hypothesis gives one RDF property a domain that classifies a property unit as a building record. The asserted-graph SHACL check passes and the same check fails on the RDFS closure. The independent Aurora 21 policy simulation separately records what CRM and PMS actually returned and whether withdrawal was observed.

## Review a change

- **Compare with draft** uses the reference selected in Versions or, with a registry connected, a role token and the active release. RDFS or OWL 2 RL runs using RDFLib and OWL-RL on both sides. A report contains the profile, engine version, payload and optional axiom fingerprints, counts, affected IDs and declared probes. The first 200 additions and removals are shown in deterministic order. The report lists removed assertions that remain entailed and previously entailed facts that are now explicit. Blank-node identities are compared using RDFLib canonicalization. Changes to a blank-node component can relabel its other triples.
- **Stage RDF vocabulary** accepts local Turtle or JSON-LD with inline contexts. Select the observation time in UTC, inspect the mapping, then apply it to the draft. The supported mapping covers named SKOS concepts, named OWL/RDFS classes, labels, descriptions, broader and subclass links. The original source is attached as insufficient evidence pending confirmation. The preview lists unprojected triples. RDF alone cannot grant approval or define a consumer rule.
- **Query a pinned release** takes an exported bundle and an independently retained release digest. Local SPARQL SELECT and ASK work on the verified bundle. SELECT output is capped at 200 rows. Federated queries and external datasets are disabled.
- **Require SHACL for a candidate** in Registry & CI by pasting SHACL Core shapes, selecting a graph profile, and supplying any auxiliary Turtle axioms. The profile and inputs are frozen. Reviewers can replay the report before voting. Approval and publication require conformance. The comparison preview checks the closure under the selected comparison profile. The registry gate uses the separately pinned profile.

The optional engines are installed with `uv run --extra rdf` or `pip install '.[rdf]'` in an isolated Python environment. The adapter targets local RDF graphs within input and closure bounds and implements RDFS and OWL 2 RL inference.

## Review field changes and rollback evidence

The comparison lists native fields independently of the RDF projection, including stable IDs, physical labels, concept mappings, rule fact roles and expected values. For a SHACL-governed candidate, a removed field, changed field label, removed mapping or rule fact, or changed rule value type requires a migration note with an ID, strategy and rationale. The candidate binds the note to the typed-change digest. The reference engine reports physical database schema as unevaluated.

SHACL reports each native model node as conforming, in violation or outside the evaluated scope. A check with zero focus nodes has status `not_evaluated` and cannot satisfy a required gate. Existing releases retain their original report contract for replay.

To restore a historical release, set its digest in **Historical release digest** when proposing the exact historical payload. Repeat any SHACL or CI requirements bound to that release. After the new activation, **Application evidence** shows rollback execution separately from observed consumer behavior. Fresh receipts and independent observations for the restored activation are required for verified behavior.

[Gemini and Inkling review findings and regression evidence](SEMANTIC-REVIEW-FINDINGS.md)

## CLI and CI

```sh
uv run --extra rdf python -m ontograph semantic-review baseline.json draft.json --profile owl-rl --shapes shapes.ttl
uv run --extra rdf python -m ontograph rdf-draft draft.json vocabulary.ttl --format turtle --observed-at 2026-11-25T13:00:00Z
uv run --extra rdf python -m ontograph sparql release.json query.rq --release "$ONTOGRAPH_RELEASE"
```

For a connected registry use `call registry.sqlite semantic-review` (input fields `draft`, optional `profile`, `shapes` and `draft_axioms`) and `call registry.sqlite semantic-status` (input field `release_id`). A proposal accepts `semantic_shapes`, `semantic_profile`, `semantic_axioms`, optional `semantic_migration` with `version`, `strategy` and `notes`, and `restores_release` for an explicit rollback. Keep the same RDF and SHACL dependency versions in the review and publication environments.

## Read-only MCP

Configure your client for stdio using an application consumer credential via `ONTOGRAPH_TOKEN` and a trusted release digest. A registry administrator grants columns to the exact principal. The server operator can narrow that grant with repeated `--column` arguments. The default glossary grant is empty.

```sh
# With the registry admin credential in ONTOGRAPH_TOKEN:
printf '%s\n' '{"principal":"crm","columns":["CRM.property"]}' | python -m ontograph call registry.sqlite set-consumer-columns

# Run the server with the CRM consumer credential in ONTOGRAPH_TOKEN:
uv run --extra mcp python -m ontograph mcp registry.sqlite --release "$ONTOGRAPH_RELEASE" --column CRM.property
```

The client can read release metadata, the rules delivered to its application, and glossary definitions whose full field mappings fall within the requested columns. Replacing or withdrawing the pinned activation causes subsequent calls to reject it. Release metadata carries the payload and delivery digests, the published SHACL profile and report digest when present, and the observation status for that application. A response already delivered to a client is historical evidence.

## Optional independent certificate

The checker can replay an Open Ontologies `oo-cert/1` certificate with an operator-selected `oo-cert` executable. It records input fingerprints and the returned theorem. This verifies the supplied inference certificate. It establishes release equivalence only if the caller separately verifies that the assertions are the intended release graph. See the [upstream certificate format](https://github.com/fabio-rovai/open-ontologies/blob/v2.2.0/docs/lean-certificates.md).

```sh
python -m ontograph check-ontology-certificate /path/to/oo-cert asserted.tsv derivations.tsv
```
