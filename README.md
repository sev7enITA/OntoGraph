# OnToGraPh · Zion 1.0.0

**Version business definitions and verify what applications do with them.** OnToGraPh is an open-source Python engine for teams that share terms and rules across applications and AI agents. Use its local registry alongside ontology editors, graph stores or policy engines to record approved meaning, deliver definitions within each consumer’s scope and check what applications do.

[Download the signed release](https://github.com/sev7enITA/OntoGraph/releases/tag/v1.0.0) · [Run the local demo](#run-the-engine-and-studio) · [Review the Zion capabilities](docs/releases/1.0.0/README.md) · [Italiano](docs/README.it.md) · [简体中文](docs/README.zh-Hans.md)

[![Zion 1.0.0, with the simulated Aurora 21 case](assets/brand/github-zion.png)](docs/wiki/AURORA-21.md)

## Why use OnToGraPh?

Your glossary defines **Returned units** as the quantity received. That meaning depends on both quantity and receipt status. If the agent’s authorized scope includes both fields, Zion can supply the definition. If it only includes quantity, Zion withholds the term. The same release can yield a different glossary for each application. [Try the local SQL glossary](docs/AGENT-INTEGRATION.md)

When you change a shared rule, the registry records what was approved and delivered. A separate probe shows what each application did. In the synthetic **Aurora 21** case, CRM and PMS report the same release digest. An observation shows the PMS still applies the previous rule. [Inspect the case](docs/wiki/AURORA-21.md) · [Open the evidence report](https://openontograph.org/demo/)

| Your main job | Start with | Where OnToGraPh fits |
| --- | --- | --- |
| Author an OWL ontology | [Protégé](https://protege.stanford.edu/) | When application teams need controlled releases, retain the approved business meaning and its source alongside field mappings, authority and consumer evidence. |
| Store and query RDF graphs | [Apache Jena](https://jena.apache.org/) | Use the graph tools for RDF and SPARQL. Use the registry for versioned approvals, scoped delivery and evidence of application behavior. |
| Evaluate executable policies | [Open Policy Agent](https://www.openpolicyagent.org/docs) | Use OPA for policy decisions. OnToGraPh’s [optional OPA/CI example](examples/devops/README.md) connects policy artifacts and receipts to semantic release review and observations. |

Choose OnToGraPh when you need to connect **what a rule means**, **who approved it**, **what a particular consumer received** and **what a test observed**. The registry runs locally, one workspace per registry. Observations cover registered cases at specific points in time. [Architecture and scope](docs/ARCHITECTURE.md) · [Detailed comparison](docs/wiki/MARKET-AND-STANDARDS.md)

## Release workflow

```mermaid
flowchart TB
    A["Model the definition and map fields"] --> B["Review source changes and validate the candidate"]
    B --> C["Registry approval and activation"]
    C --> D["Deliver authorized rules and glossary"]
    D --> E["Record delivery receipt"]
    C --> F["Independently test consumer behavior"]
    F --> H["Record probe observation"]
    E --> G["Review receipts and observations by consumer"]
    H --> G
```

Once a release is active, applications receive scoped definitions and record delivery receipts. Independent probes record their observed behavior on declared cases. Withdrawal and restoration need fresh evidence for their own phases. [Architecture and workflow](docs/ARCHITECTURE.md) · [Registry protocol](docs/PROTOCOL.md)

## What Zion 1.0.0 adds

| Capability | What you can check | Evidence |
| --- | --- | --- |
| Semantic contracts | Compare supplied evidence for population, output grain and coverage against a release, snapshot and scope. Each evidence dimension is verified, contradicted or unknown. A contradicted primary can be replaced only if exactly one supplied alternative verifies. An uncontradicted primary can remain explicitly unverified. | [Contract example](docs/releases/1.0.0/SDK.md#assess-an-explicit-semantic-contract) |
| Candidate ranking | Advisory ranking orders the candidates you supply using scoped evidence in local SQLite. Approval and revocation are explicit, separate operations. | [Ranking example](docs/releases/1.0.0/SDK.md#rank-supplied-candidates-with-local-evidence) |
| Companion changes | Extract lexical evidence from an authorized glossary with the Python helper. Optional SHACL replay rebuilds its report without carrying stale blank-node message text into the next graph. | [Capability map and tagged code](docs/releases/1.0.0/README.md#new-in-the-stable-package) |

Contract assessment compares supplied attestations. The caller collects and validates the evidence, and the application governs SQL execution. Optional read-only MCP delivers a term only if all mapped columns fit the request, the registered consumer grant and the server’s ceiling. In direct Python projection, the caller provides the allowed columns. The base engine runs offline with Python 3.10+ and SQLite. RDF tooling is optional. [Wheel-based examples](docs/releases/1.0.0/SDK.md) · [Verification, upgrade and rollback](docs/releases/1.0.0/README.md#install-and-upgrade)

## Run the engine and Studio

Download the stable wheel from the [signed Zion release](https://github.com/sev7enITA/OntoGraph/releases/tag/v1.0.0) and follow [release verification](docs/RELEASE-VERIFICATION.md). From the folder containing the verified wheel:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --no-index --no-deps ./ontograph-1.0.0-py3-none-any.whl
.venv/bin/python -m ontograph demo --report aurora.json --html aurora.html
```

Open `aurora.html` to compare delivery and observed behavior side by side. The example uses simulated applications and synthetic data. Use the [checkout quickstart](QUICKSTART.md) to start the local Studio from source.

| What do you want to do? | Start here |
| --- | --- |
| Edit definitions and review source changes | [Local Studio](docs/wiki/STUDIO.md) · [Source review](docs/SOURCE-REVIEW.md) |
| Deliver a scoped glossary to an application | [Python and MCP integration](docs/AGENT-INTEGRATION.md) |
| Review or restore a release | [Semantic review](docs/SEMANTIC-REVIEW.md) · [Zion rollback](docs/releases/1.0.0/README.md#rollback) |
| Learn the concepts and teach them | [Academy](https://openontograph.org/academy/) · [Italiano](https://openontograph.org/academy/it/) · [简体中文](https://openontograph.org/zh/academy/) |
| Find interfaces, evidence or a place to contribute | [Documentation map](docs/README.md) · [Contributing](CONTRIBUTING.md) |

## Research prework and evidence

[Race to the Top 10 · research film and transcript](https://openontograph.org/academy/race-to-the-top-10/) · [Original LinkedIn post](https://www.linkedin.com/posts/fdegni_airesearch-ailiteracy-ontograph-ugcPost-7543457609287233537-nn12/)

The historical BIRD-Interact result of **85/410** is **author-run · Result-Only (Unverified)**. The authors’ historical projection is separate from official leaderboard placement. DataAgentBench provides a separate [published evaluation](https://openontograph.org/research/dataagentbench/). [Research guide and limitations](docs/BIRD-VALIDATION.md)

[![Engine and integration tests](https://github.com/sev7enITA/OntoGraph/actions/workflows/verify.yml/badge.svg?branch=main)](https://github.com/sev7enITA/OntoGraph/actions/workflows/verify.yml)
[![Quality, packaging and provenance](https://github.com/sev7enITA/OntoGraph/actions/workflows/quality.yml/badge.svg?branch=main)](https://github.com/sev7enITA/OntoGraph/actions/workflows/quality.yml)

OnToGraPh is an independent open-source project that grew out of [PALO Framework](https://paloframework.org/) and [PolicyWatcher](https://policywatcher.online/). [Project site](https://openontograph.org/) · [Security and quality evidence](docs/ASSESSMENTS.md) · [Citation](CITATION.cff) · [MIT software license](LICENSE)

The license covers original software and its accompanying software documentation. Bundled third-party components keep their own licenses. Project logos, photographs, films and voice recordings are outside the software license grant.
