# Verify a business-definition revision after an ACS tool call

[简体中文](README.zh-Hans.md)

An analyst is allowed to call a read-only sales tool. The fixture injects a legacy SQL view under an existing v2 acknowledgement. This replay pairs native Agent Control Specification (ACS) decisions with an OnToGraPh release, consumer receipt and separate SQLite readback.

The fixture contains a sale of 100 and a return of 25. The legacy view sums both. The approved v2 view counts sales only. The same OnToGraPh activation and consumer receipt apply throughout the replay.

| Case | ACS | Tool total | Verification | Returned as verified |
| --- | --- | ---: | --- | ---: |
| Guest claims analyst identity and is denied | deny | — | not_run | — |
| Observer cannot access its source | allow | 100 | unproven | — |
| Legacy view still installed | allow | 125 | mismatch | — |
| Approved view installed | allow | 100 | verified | 100 |
| Observer loses its source after verification | allow | 100 | unproven | — |

The host sets the session identity and enforces the ACS verdict. The observer opens a read-only connection in a separate process and reads the installed SQL and both fixture totals in one SQLite transaction. Both checks query the installed view. The main fixture must yield 100 and pass the rule. The second fixture yields 80 and must be held by the rule. A source-open failure is recorded as `unobservable` for both probes and changes the registry status to `unproven`, even after verification. Unexpected observer failures stop the run and surface as errors.

The registry reports adoption from its probes. The per-call check also compares the tool's returned value with the readback and withholds it on disagreement. The observer uses an exact hash of the stored SQLite view text to identify the definition. Equivalent SQL with a different stored definition fails that check. The call record correlates ACS identities with the release, delivery, receipt and observation. Those identities describe ACS policy inputs. The observer and fixture share a host and approvals are scripted. The expected totals are fixed canary values.

## Run locally

Use Python 3.11 or newer and a Rust toolchain for the ACS SDK build. The checked SDK is built from Agent Governance Toolkit commit `3483c7f18b4dba867557657dd2198da5bfda048b` and reports `0.4.0b0`. After dependency installation the replay runs locally without API keys or network calls.

From the OnToGraPh repository root:

```bash
git clone https://github.com/microsoft/agent-governance-toolkit.git /path/to/agt
git -C /path/to/agt checkout --detach 3483c7f18b4dba867557657dd2198da5bfda048b
python3.12 -m venv /path/to/acs-replay-venv
source /path/to/acs-replay-venv/bin/activate
python -m pip install maturin==1.8.7 pytest pyyaml
python -m pip install --no-build-isolation /path/to/agt/policy-engine/sdk/python
python -m pytest -q examples/acs_semantic_replay
python -m examples.acs_semantic_replay.run /path/to/new-evidence-directory
```

The new evidence directory holds the verified release export, scoped delivery, per-case registry status, probe and unavailable-source artifacts, JSON event chain, summary and local SQLite files. Keep the summary's audit tip independently if using it to check the event chain later. Use a new directory for each run.

[Agent Governance Toolkit ACS host example](https://github.com/microsoft/agent-governance-toolkit/tree/3483c7f18b4dba867557657dd2198da5bfda048b/examples/acs-email-tool) · [OnToGraPh protocol](../../docs/PROTOCOL.md) · [Earlier semantic-revision replay](https://github.com/NVIDIA/auto-ontology/issues/916#local-end-to-end-result)
