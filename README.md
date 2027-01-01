# OnToGraPh

**Verify whether applications and AI agents apply the approved version of a business rule.** In Aurora 21, two simulated applications report the same release. One still uses the previous rule.

[Try Aurora 21 in your browser](https://openontograph.org/changelog/#aurora-21) · [What changed in 0.3.0](CHANGELOG.md#030--semantic-release-review) · [Run the local semantic review](docs/SEMANTIC-REVIEW.md) · [简体中文](docs/SEMANTIC-REVIEW.zh-Hans.md)

```sh
python3 -m ontograph demo
```

[![OnToGraPh. One rule, two applications. Aurora 21 shows the CRM applying the new decision while the PMS returns the previous decision. Both report the same release digest.](assets/brand/github-cover.png)](https://openontograph.org/demo/)

[![Security assessment evidence, 5 December 2026](https://img.shields.io/badge/Security_assessment-2026--12--05-36546d)](docs/ASSESSMENTS.md)
[![SonarQube quality gate](https://sonarcloud.io/api/project_badges/measure?project=sev7enITA_OntoGraph&metric=alert_status)](https://sonarcloud.io/dashboard?id=sev7enITA_OntoGraph)
[![SonarQube Python engine coverage](https://sonarcloud.io/api/project_badges/measure?project=sev7enITA_OntoGraph&metric=coverage)](https://sonarcloud.io/component_measures?id=sev7enITA_OntoGraph&metric=coverage)
[![SonarQube security rating](https://sonarcloud.io/api/project_badges/measure?project=sev7enITA_OntoGraph&metric=security_rating)](https://sonarcloud.io/project/issues?id=sev7enITA_OntoGraph)
[![CodeQL security analysis](https://github.com/sev7enITA/OntoGraph/actions/workflows/github-code-scanning/codeql/badge.svg?branch=main)](https://github.com/sev7enITA/OntoGraph/actions/workflows/github-code-scanning/codeql)
[![Dependabot updates](https://github.com/sev7enITA/OntoGraph/actions/workflows/dependabot/dependabot-updates/badge.svg?branch=main)](https://github.com/sev7enITA/OntoGraph/actions/workflows/dependabot/dependabot-updates)
[![Engine and integration tests](https://github.com/sev7enITA/OntoGraph/actions/workflows/verify.yml/badge.svg?branch=main)](https://github.com/sev7enITA/OntoGraph/actions/workflows/verify.yml)
[![Quality, package and provenance](https://github.com/sev7enITA/OntoGraph/actions/workflows/quality.yml/badge.svg?branch=main)](https://github.com/sev7enITA/OntoGraph/actions/workflows/quality.yml)
[![OPA policy verification](https://github.com/sev7enITA/OntoGraph/actions/workflows/policy-pilot.yml/badge.svg?branch=main)](https://github.com/sev7enITA/OntoGraph/actions/workflows/policy-pilot.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-dffb78?labelColor=101419)](#run-the-engine-and-studio)
[![Project site](https://img.shields.io/badge/Website-openontograph.org-dffb78?labelColor=101419)](https://openontograph.org/)

## OnToGraPh 1.0.0 · Zion

For a candidate answer, the new Python APIs compare an explicit contract with supplied evidence and rank supplied candidates using scoped local evidence. Use the capability map to see how those checks fit alongside source review, validation, controlled delivery, application observation and restoration.

[Signed release and downloads](https://github.com/sev7enITA/OntoGraph/releases/tag/v1.0.0) · [Capability map and installation](docs/releases/1.0.0/README.md) · [简体中文](docs/releases/1.0.0/README.zh-Hans.md) · [Novità in italiano](https://openontograph.org/changelog/it/#capabilities) · [Run the two Python examples](docs/releases/1.0.0/SDK.md)

<details>
<summary>SonarQube project metrics</summary>

The Quality Gate assesses new code. Coverage measures the Python engine. The badges below summarize the whole project.

[![SonarQube reliability rating](https://sonarcloud.io/api/project_badges/measure?project=sev7enITA_OntoGraph&metric=reliability_rating)](https://sonarcloud.io/component_measures?id=sev7enITA_OntoGraph&metric=reliability_rating)
[![SonarQube maintainability rating](https://sonarcloud.io/api/project_badges/measure?project=sev7enITA_OntoGraph&metric=sqale_rating)](https://sonarcloud.io/component_measures?id=sev7enITA_OntoGraph&metric=sqale_rating)
[![SonarQube duplicated lines across the project](https://sonarcloud.io/api/project_badges/measure?project=sev7enITA_OntoGraph&metric=duplicated_lines_density)](https://sonarcloud.io/component_measures?id=sev7enITA_OntoGraph&metric=duplicated_lines_density)
[![SonarQube security issues](https://sonarcloud.io/api/project_badges/measure?project=sev7enITA_OntoGraph&metric=software_quality_security_issues)](https://sonarcloud.io/component_measures?id=sev7enITA_OntoGraph&metric=software_quality_security_issues)
[![SonarQube reliability issues](https://sonarcloud.io/api/project_badges/measure?project=sev7enITA_OntoGraph&metric=software_quality_reliability_issues)](https://sonarcloud.io/component_measures?id=sev7enITA_OntoGraph&metric=software_quality_reliability_issues)
[![SonarQube maintainability issues](https://sonarcloud.io/api/project_badges/measure?project=sev7enITA_OntoGraph&metric=software_quality_maintainability_issues)](https://sonarcloud.io/component_measures?id=sev7enITA_OntoGraph&metric=software_quality_maintainability_issues)
[![SonarQube vulnerabilities](https://sonarcloud.io/api/project_badges/measure?project=sev7enITA_OntoGraph&metric=vulnerabilities)](https://sonarcloud.io/component_measures?id=sev7enITA_OntoGraph&metric=vulnerabilities)
[![SonarQube bugs](https://sonarcloud.io/api/project_badges/measure?project=sev7enITA_OntoGraph&metric=bugs)](https://sonarcloud.io/component_measures?id=sev7enITA_OntoGraph&metric=bugs)
[![SonarQube code smells](https://sonarcloud.io/api/project_badges/measure?project=sev7enITA_OntoGraph&metric=code_smells)](https://sonarcloud.io/component_measures?id=sev7enITA_OntoGraph&metric=code_smells)
[![SonarQube technical debt](https://sonarcloud.io/api/project_badges/measure?project=sev7enITA_OntoGraph&metric=sqale_index)](https://sonarcloud.io/component_measures?id=sev7enITA_OntoGraph&metric=sqale_index)
[![SonarQube lines of code](https://sonarcloud.io/api/project_badges/measure?project=sev7enITA_OntoGraph&metric=ncloc)](https://sonarcloud.io/component_measures?id=sev7enITA_OntoGraph&metric=ncloc)
[![Scanned on SonarQube Cloud](https://sonarcloud.io/images/project_badges/sonarcloud-orange.svg)](https://sonarcloud.io/dashboard?id=sev7enITA_OntoGraph)

</details>

**OnToGraPh is an independent open-source framework for semantic governance.** It began as the shared ontology layer for PALO Framework and PolicyWatcher. It connects dictionaries, taxonomies and ontology relationships to versioned rules, human approval and tests of downstream behavior. A data steward can trace a field back to its source, a reviewer can decide whether a rule should be released, and an operator can see which applications actually applied it.

[Project website](https://openontograph.org/) · [简体中文](https://openontograph.org/zh/) · [Wiki](https://github.com/sev7enITA/OntoGraph/wiki) · [Market and standards](docs/wiki/MARKET-AND-STANDARDS.md) · [Issues](https://github.com/sev7enITA/OntoGraph/issues)

[Governance](GOVERNANCE.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [Roadmap](ROADMAP.md) · [Release verification](docs/RELEASE-VERIFICATION.md)

## Start here

[OnToGraPh Academy](https://openontograph.org/academy/) · [简体中文](https://openontograph.org/zh/academy/) · [Italiano](https://openontograph.org/academy/it/). Learn to check AI answers, understand ontologies and trace an agent’s decision with the library example.

[Run the engine in ten minutes](QUICKSTART.md) · [First contribution](CONTRIBUTING.md#first-contribution-in-five-minutes) · [Protocol](docs/PROTOCOL.md) · [Python API](docs/API.md) · [Security assessments and evidence](docs/ASSESSMENTS.md)

[OnToGraPh Studio walkthrough (English)](https://openontograph.org/visual-studio/) · [Guida a OnToGraPh Studio (italiano)](https://openontograph.org/visual-studio/it/) · [简体中文](https://openontograph.org/zh/visual-studio/)

New to ontologies? Start with a short lesson in your browser. [What is an ontology?](https://openontograph.org/learn/ontology/) · [Che cos’è un’ontologia?](https://openontograph.org/learn/ontology/it/) · [什么是本体？](https://openontograph.org/zh/learn/ontology/)

[Try OnToGraPh](https://openontograph.org/try/) · [简体中文](https://openontograph.org/zh/try/) · [Italiano](https://openontograph.org/try/it/). Open the local Studio, check which terms reach the agent, then import a draft of your own definition.

With Python 3.10 or later, start in the checkout root:

```sh
python3 -m ontograph studio
```

In **Semantic Studio → SQL glossary**, the guided example starts with five available definitions. Remove `returns.status` and preview again. Four remain. The inspector explains why *Returned units* was withheld, and the JSON shows exactly what an agent would receive.

### See what changes when one field is missing

A shop counts a return once the goods arrive. The quantity tells us how many units are on the return record. The status tells us whether they have arrived. Both columns map to the same business concept in the sample release.

```mermaid
flowchart LR
    Q["returns.received_units"] -->|mapsTo| T["Returned units"]
    S["returns.status"] -->|mapsTo| T
```

Run this Python example from the repository root. It starts with just the two columns in the diagram, then removes the status column. The release digest pins the example to the bundled orders definition.

```python
import json
from pathlib import Path
from ontograph.sql_context import project_sql_context

bundle = json.loads(Path("examples/sql_benchmark/studio-orders.release.json").read_text())
pin = "e13fa903680628d6d2482cf05be9baed02cc83e07d85e0916f98350d306a7f75"
quantity = "returns.received_units"

for columns in ({quantity, "returns.status"}, {quantity}):
    context = project_sql_context(bundle, pin, columns)
    print([term["term"] for term in context["terms"]])
```

Expected output

```text
['Returned units']
[]
```

The empty list means the agent receives no eligible definition for that column scope. The warehouse could still contain returned goods. [Integration guide and release format](docs/AGENT-INTEGRATION.md)

## How it works

```mermaid
flowchart LR
    S[Steward defines a term] --> M[Map it to physical fields]
    M --> R[Review and version the release]
    R --> G[Project glossary for allowed columns]
    G --> A[Agent receives terms and release ID]
    R --> O[Test consumer behaviour on a dated case]
```

| If you are… | Start with | What you can check |
| --- | --- | --- |
| A data steward | [Try the Studio](https://openontograph.org/try/) | Edit a term and its two fields, then see when the term reaches an agent. |
| An agent developer | [Run the Python integration](docs/AGENT-INTEGRATION.md) | Give an agent a release-pinned glossary for its permitted columns. The example runs offline. |
| A governance reviewer | [Inspect Aurora 21](docs/wiki/AURORA-21.md) | Compare a consumer’s receipt with its observed decision after activation and withdrawal. |
| A researcher | [Read the evidence and limitations](docs/AGENT-INTEGRATION.md#choose-a-verification-target) | Locate paired SQL experiments and the internal BIRD Full evaluation. |

[Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Protocol reference](docs/PROTOCOL.md) · [Citation](CITATION.cff)

<details>
<summary>More examples, films and project resources</summary>

[Download from SourceForge](https://sourceforge.net/projects/openontograph/) · [OnToGraPh on Product Hunt](https://www.producthunt.com/products/ontograph)

[From hidden risks to verified decisions · 5:18](https://openontograph.org/launch/) · [简体中文字幕](https://openontograph.org/zh/launch/) · [Download MP4](https://openontograph.org/launch/verified-decisions/film.mp4)

[Second film · WBS 0017 and agent-ready ontology at 0:45](https://openontograph.org/launch/#agent-ready) · [观看 WBS 案例](https://openontograph.org/zh/launch/#agent-ready)

[Hidden Risks of Vibe Coding](https://openontograph.org/hidden-risks/) · [氛围编程的隐性风险](https://openontograph.org/zh/hidden-risks/) · Describe your app, inspect four proposals and open its private Studio draft. [Start my case](https://openontograph.org/hidden-risks/#my-case) · [描述我的应用](https://openontograph.org/zh/hidden-risks/#my-case).

[Choose a guided case and open its model in Studio](https://openontograph.org/journey/) · [简体中文](https://openontograph.org/zh/journey/)

[Explore all nineteen topics in English](https://openontograph.org/explore/) · [简体中文](https://openontograph.org/zh/explore/)

| Explore | What you can do |
| --- | --- |
| **[Run the interactive pilot](https://openontograph.org/pilot/)** · [中文](https://openontograph.org/pilot/zh/) | Follow a PolicyWatcher signal into a PALO case, change its evidence or authority, or try the standalone route. The public demo opens in a browser without an account. |
| **[Inspect the Aurora 21 evidence](https://openontograph.org/demo/)** · [中文](https://openontograph.org/demo/zh/) | Watch two simulated applications report the same release but produce different decisions. See how an unreachable application leaves withdrawal unproven. |
| **[Open the local Studio](#run-the-engine-and-studio)** | Edit a process visually, inspect individual properties and relationships, and review local versions with the bundled sample. |
| **[Run the OPA and CI pilot](examples/devops/README.md)** | Compile a reviewed rule, run its probes on the packaged OPA artifact, and trace the CI run through activation and withdrawal. |
| **[Watch the 90-second walkthrough](https://openontograph.org/film/)** · [中文](https://openontograph.org/film/zh/) | Follow the same pilot with narration, captions and a transcript. |

</details>

## From meaning to evidence

| Principle | What OnToGraPh connects |
| --- | --- |
| **O · Operational Ontology** | Stable dictionary and taxonomy identifiers, typed relationships, physical fields, processes, controls and consuming applications. |
| **T · Traceability to Every Field** | Source excerpts and applicability judgments, affected fields and rules, release manifests and consumer observations. |
| **G · Governance with Human Authority** | Frozen candidates, assigned reviewers, objections and quorum, separate publish authority and withdrawal. Release activation requires adequate evidence and approval. |
| **P · Proof of Behavior** | Per-application delivery and receipts, independent scoped probes, expiring observations and proof that a withdrawn rule stopped being used. |

The engine exports portable JSON release bundles and a JSON-LD projection using SKOS, OWL/RDFS and PROV-O terms. Release hashes and audit history can be checked against independently retained checkpoints. [Framework and roles](docs/FRAMEWORK.md) · [Formats, controls and CLI](docs/PROTOCOL.md)

## Run the engine and Studio

The reference engine runs with Python 3.10 or later and the standard SQLite module. It runs offline after cloning.

```sh
git clone https://github.com/sev7enITA/OntoGraph.git
cd OntoGraph
python3 -m ontograph demo
python3 -m ontograph studio
```

Open [the local Studio](http://127.0.0.1:8765/) to start in the Process Modeler. Choose **Semantic Studio** to inspect and edit nested properties, link a process to a control, and compare local drafts. [Practical guide](https://openontograph.org/guide/) · [Architecture puzzle](https://openontograph.org/architecture/) · [Studio guide](docs/wiki/STUDIO.md) · [Build a personal app, reconcile siloed files and ground a Copilot agent](examples/adoption/README.md)

In **Source review**, compare an observed workbook or JSON model with the active registry release, stage a proposal and review changes to supporting evidence. [English guide](docs/SOURCE-REVIEW.md) · [简体中文](docs/SOURCE-REVIEW.zh-Hans.md)

In **SQL glossary**, inspect the exact terms available to an agent under a pinned release and column scope. Use **Map SQL field** to preview a change in the draft. **Regression evidence** links all 24 development regressions to their published source rows. [Studio product tour](https://openontograph.org/visual-studio/) · [Reviewer walkthrough](docs/wiki/STUDIO.md#inspect-the-sql-agents-glossary)

[![Semantic Studio with the Aurora 21 graph, typed objects and the property inspector.](assets/studio/semantic-studio.png)](docs/wiki/STUDIO.md)

[Process Modeler preview](assets/studio/process-modeler.png) · [Evidence Workbench preview](assets/studio/evidence-workbench.png)

### Compile a rule for DevOps

In Semantic Studio, open **Release → Registry & CI**. A reviewed candidate produces Rego, scoped data and tests. GitHub Actions or Azure Pipelines can validate the source and build an OPA archive. The registry can require an auditor-recorded receipt for that exact release before activation. Consumer observations then show where the rule actually ran and whether it stopped after withdrawal. [DevOps quickstart](examples/devops/README.md) · [GitHub policy workflow](.github/workflows/policy-pilot.yml)

### Export the evidence locally

```sh
evidence_dir=$(mktemp -d)
python3 -m ontograph demo --report "$evidence_dir/aurora.json" --html "$evidence_dir/aurora.html"
python3 -m unittest discover -s tests -v
```

Open the exported `aurora.html` to inspect the observations. The verification workflow also publishes the HTML and JSON as its `ontograph-aurora-demo` artifact. [GitHub Actions runs](https://github.com/sev7enITA/OntoGraph/actions/workflows/verify.yml)

[Changelog](CHANGELOG.md) · [Benchmark Wiki and model inventory](https://github.com/sev7enITA/OntoGraph/wiki/Benchmark-Methodology)

## Evaluate a versioned glossary with SQL

Run the same model on 30 synthetic warehouse questions with schema alone, the current OnToGraPh glossary or a historical release. The evaluator compares results across three read-only SQLite snapshots and records gains and regressions per question. [SQLite glossary pilot](examples/sql_benchmark/README.md) · [简体中文](examples/sql_benchmark/README.zh-Hans.md)

The historical BIRD-Interact evaluations below were run by the authors and are reported as **Result-Only (Unverified)**. They carry no official leaderboard placement. [BIRD-Interact discussion](https://github.com/bird-bench/BIRD-Interact/issues/21)

In the BIRD-Interact Full Query rerun, the OnToGraPh adapter with DeepSeek V4 Pro and a Haiku 4.5 user simulator solved 85 of 410 Phase 1 tasks, compared with 82 of 410 in the earlier evaluation. The frozen source, per-task outcomes, comparison snapshot and manuscript are available for independent evaluation. [Reviewer guide](docs/BIRD-VALIDATION.md) · [Research results](https://openontograph.org/research/#deepseek-recovery)

DataAgentBench published four official OnToGraPh results. In the 23 December 2026 snapshot of 75 entries, Qwen4-35B-A3B ranked **70th at 27.12%** macro Pass@1 with the catalog and **71st at 24.39%** without it. Qwen2.5 7B ranked **74th at 3.33%** without the catalog and **75th at 0.56%** with it. The [benchmark report](https://openontograph.org/research/dataagentbench/) links all 1,080 traces and the [offline verifier](examples/sql_benchmark/README-leaderboards.md#dataagentbench).

[Official leaderboard](https://ucbepic.github.io/DataAgentBench/) · [Qwen4 maintainer confirmation](https://github.com/ucbepic/DataAgentBench/pull/183#issuecomment-7980487384) · [Qwen2.5 maintainer confirmation](https://github.com/ucbepic/DataAgentBench/pull/182#issuecomment-7980296555)

## What the pilot demonstrated

### Aurora 21 and standalone adoption

In **Aurora 21**, a simulated PMS reported the expected release digest while returning the previous rule's decision. During withdrawal, an unreachable PMS stayed unproven until a probe observed the withdrawn behavior had stopped. A newly approved candidate restored verified behavior on the declared cases. [Aurora 21 case notes](docs/wiki/AURORA-21.md) · [Evidence JSON](https://openontograph.org/demo/report.json)

A separate **calibration laboratory** used its own dictionary, taxonomy and rule. It returned allow, hold and out of scope with network access denied. Activation and withdrawal each required their own observation. [Run the standalone calibration](examples/hub_pilot/README.md#run-the-standalone-control)

### One hub, three frameworks

OnToGraPh grew out of **PolicyWatcher** and **PALO Framework**. It can serve as their shared ontology layer and can also be adopted on its own.

| Framework | Role in the hub |
| --- | --- |
| [PolicyWatcher](https://policywatcher.online/) | Provides bottom-up evidence of an observed policy change. A read-only adapter can resolve a released rule back to its source. |
| **OnToGraPh** | Binds the source change to an approved dictionary, rule and scope, and records what authorized consumers do. |
| [PALO Framework](https://github.com/sev7enITA/PALOframework) | Provides top-down human authority and lifecycle gates. Its Assessment Path can receive a case with its release evidence for review. |

A live PolicyWatcher record passed through a local OnToGraPh registry to a local instance of PALO’s Assessment Path. A signal with a mismatched change ID passed the format validator and was held by the scoped rule. The matched signal reopened **Measure** and **Prove** for human review. The case remained pending. [Recorded evidence](https://openontograph.org/pilot/evidence.json) · [Reproduction instructions](examples/hub_pilot/README.md)

## Where it fits

Use catalogs or ontology editors to maintain definitions, graph engines to query relationships, and Git and CI to manage code. OnToGraPh focuses on the point after a shared rule is approved. It helps teams establish what each application did, whether an exception is still open and whether a withdrawn rule stopped running.

The reference implementation uses one local registry per workspace. Aurora 21 uses simulators, and the hub pilot used scripted roles and a local PALO client. Observations cover declared cases and freshness windows. Qualification on real consumer systems, production tenancy and an independent observer deployment remain customer-pilot work. [Competitive landscape](https://openontograph.org/#market) · [Market proposal and adoption criteria](docs/MARKET.md) · [Cross-model reviews](docs/REVIEWS.md)

## Documentation and project files

| Start with | Read or use it for |
| --- | --- |
| [Documentation index](docs/wiki/README.md) and [GitHub Wiki](https://github.com/sev7enITA/OntoGraph/wiki) | Orientation, design principles, Visual Studio, the governance hub and Aurora 21 |
| [Framework](docs/FRAMEWORK.md) and [protocol](docs/PROTOCOL.md) | Governance roles, release operations, evidence contracts and interoperability |
| [Engine and local Studio](ontograph/) | Python modules and the visual workspace |
| [Examples](examples/) and [tests](tests/) | Reference fixtures, the optional hub adapters and regression checks |
| [Website](site/) and [brand assets](assets/brand/) | Source for the bilingual public site, pilot and project wordmark |

If you find an issue or want to propose an example, include the affected version, steps and the expected result. [Open an issue](https://github.com/sev7enITA/OntoGraph/issues/new) · [Citation metadata](CITATION.cff)

## License

The [MIT License](LICENSE) covers the original OnToGraPh software and its accompanying software documentation. Bundled third-party components retain their own licenses. The grant for the code does not extend to project logos, photographs, films or voice recordings.

## Assess the impact of a relationship change

Record confidence, criticality, an assessor, rationale and a source on a typed edge. Trace a changed field or concept into decision processes, inspect missing evidence and designate scopes that must be fully assessed before release. [Interactive case](https://openontograph.org/weights/) · [Research and practitioner evidence](https://github.com/sev7enITA/OntoGraph/blob/main/docs/WEIGHTED-RELATIONSHIPS-MARKET.md)

## When two teams disagree about WBS

Finance and PMO can attach dated, attributed assertions to one relationship, each with its own confidence, criticality, evidence and rationale. A named reviewer can resolve the disagreement against the exact assertion set. Updating the evidence invalidates that resolution. The authenticated portal now has a per-account evidence workspace. Final release approval and application observations run through the release registry.

[Try the authenticated relationship editor](https://openontograph.org/OntoGraph/decisions/?lang=en) · [中文界面](https://openontograph.org/OntoGraph/decisions/?lang=zh-Hans) · [Recorded WBS pilot](https://openontograph.org/wbs/) · [试点实测记录](https://openontograph.org/wbs/zh/) · [Reproduce the run](examples/wbs_pilot/README.md)
