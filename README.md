# OnToGraPh · Zion 1.0.0

**Version business definitions and verify what applications do with them.** OnToGraPh is an open-source Python engine for teams that share terms and rules across applications and AI agents. Use its local registry alongside ontology editors, graph stores or policy engines to record approved meaning, deliver definitions within each consumer’s scope and check what applications do.

[Download the signed release](https://github.com/sev7enITA/OntoGraph/releases/tag/v1.0.0) · [Run the local demo](#run-the-engine-and-studio) · [Review the Zion capabilities](docs/releases/1.0.0/README.md) · [Italiano](docs/README.it.md) · [简体中文](docs/README.zh-Hans.md) · [Explore Studio](#ontograph-studio)

[![Zion 1.0.0, with the simulated Aurora 21 case](assets/brand/github-zion.png)](docs/wiki/AURORA-21.md)

## OnToGraPh Studio

**Model processes and business meaning in Studio.** Use Process Modeler for activities and decisions, and Semantic Studio for concepts, field mappings and the scoped glossary an agent receives.

[Open the Studio tour](https://openontograph.org/visual-studio/#interface) · [Run Studio from the signed Zion wheel](https://openontograph.org/try/) · [Explore Studio · Zion 1.0.0](https://openontograph.org/changelog/#studio)

[![Semantic Studio graph showing Booked revenue, its mapped fields and its definition in the inspector](assets/studio/zion/graph.webp)](assets/studio/zion/graph.webp)

*Semantic Studio · Booked revenue and its field mappings.*

### Release workflow

```mermaid
flowchart TB
    A["Model in Studio"] --> B["Review and approve"]
    B --> C["Activate and deliver approved scope"]
    C --> D["Observe and reconcile behavior"]
```

The release receipt records what reached the application. An independent test records what the application did on a specific case. Withdrawal and restoration need fresh evidence.

<details>
<summary>More Studio screenshots</summary>

**Process Modeler.** Arrange the activities and inspect the decisions that apply the rule.

[![Process Modeler with activities, decision nodes and their connections](assets/studio/zion/process.webp)](assets/studio/zion/process.webp)

**Field mapping.** Inspect the effect of a proposed mapping before saving the draft.

[![Draft preview for associating a SQL field with the Booked revenue concept](assets/studio/zion/mapping.webp)](assets/studio/zion/mapping.webp)

**Scoped glossary.** In the synthetic exercise, removing `returns.status` reduces the available terms from five to four.

[![SQL glossary preview showing terms scoped to the permitted columns](assets/studio/zion/glossary.webp)](assets/studio/zion/glossary.webp)

</details>

## Why use OnToGraPh?

Your glossary defines **Returned units** as the quantity received. That meaning depends on both quantity and receipt status. If the agent’s authorized scope includes both fields, Zion can supply the definition. If it only includes quantity, Zion withholds the term. The same release can yield a different glossary for each application. [Try the local SQL glossary](docs/AGENT-INTEGRATION.md)

When you change a shared rule, the registry records what was approved and delivered. A separate probe shows what each application did. In the synthetic **Aurora 21** case, CRM and PMS report the same release digest. An observation shows the PMS still applies the previous rule. [Inspect the case](docs/wiki/AURORA-21.md) · [Open the evidence report](https://openontograph.org/demo/)

## What Zion 1.0.0 adds

- **Semantic contracts.** Check supplied evidence for population, output grain and coverage against a release, snapshot and scope. Each dimension can be verified, contradicted or unknown. An uncontradicted primary can remain explicitly unverified. After contradiction, selection requires exactly one verified alternative. [Run the contract example](docs/releases/1.0.0/SDK.md#assess-an-explicit-semantic-contract)
- **Local candidate ranking.** SQLite evidence ranks the candidates you supply. Approval and revocation are separate explicit operations. [Run the ranking example](docs/releases/1.0.0/SDK.md#rank-supplied-candidates-with-local-evidence)
- **Companion changes.** A Python helper extracts lexical evidence from an authorized glossary. Optional SHACL replay avoids reusing stale blank-node message text from a preceding graph. [Capability map and tagged code](docs/releases/1.0.0/README.md#new-in-the-stable-package)

Contract assessment compares supplied attestations. The caller collects and validates the evidence, and the application governs SQL execution. Optional read-only MCP delivers a term only if all mapped columns fit the request, the registered consumer grant and the server’s ceiling. In direct Python projection, the caller provides the allowed columns. The base engine runs offline with Python 3.10+ and SQLite. RDF tooling is optional. [Wheel-based examples](docs/releases/1.0.0/SDK.md) · [Verification, upgrade and rollback](docs/releases/1.0.0/README.md#install-and-upgrade)

## Where it fits

- Use [Protégé](https://protege.stanford.edu/) to author an OWL ontology. Add OnToGraPh when application teams need to link approved definitions to physical fields and manage releases.
- Use [Apache Jena](https://jena.apache.org/) to store and query RDF. Add OnToGraPh when you need approvals, per-consumer scope and evidence after delivery.
- Use [Open Policy Agent](https://www.openpolicyagent.org/docs) to evaluate policies. The [OnToGraPh OPA/CI example](examples/devops/README.md) connects policy artifacts and receipts to semantic release review and observations.

The reference registry is local to each workspace. Independent observations are scoped to declared test cases and points in time. [Architecture and scope](docs/ARCHITECTURE.md) · [Detailed comparison](docs/wiki/MARKET-AND-STANDARDS.md)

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
