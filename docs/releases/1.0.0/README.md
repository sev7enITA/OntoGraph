# OnToGraPh 1.0.0 · Core semantic governance

[简体中文](README.zh-Hans.md)

The core engine reviews and versions ontology changes, delivers approved rules and field definitions, and records how consumers apply them. This version carries forward the qualified RC4 engine behaviour with the stable package version.

## Included capabilities

- Compare an XLSX workbook or release JSON with the active registry. Review changes by stable identifier and stage a source proposal for assigned reviewers.
- Use the optional RDF tools to inspect RDFS and OWL 2 RL consequences and replay a frozen SHACL report. A typed field change that requires migration needs a versioned note. Apply physical database changes through the database owner's migration process.
- Serve three read-only MCP tools: `release_info`, `consumer_rules` and `sql_glossary`. Rules follow the consumer's application binding. A glossary term is returned only when its whole mapping falls within the requested columns, the registered consumer grant and the server operator's scope.
- Restore an exact historical payload as a new activation. Fresh delivery receipts and independent observations establish the restored consumer behaviour.

Glossary hints can surface documented aliases. Typed language or locale interpretation, automatic semantic disambiguation, conversational clarification, independent SQL proof and SQL execution authorization are outside this release. EQSI, SEG and benchmark execution tooling are outside the distribution. A scoped glossary or approval gives no authority to run a database query.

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
