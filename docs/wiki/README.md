<img src="../../assets/brand/github-zion.png" alt="Zion 1.0.0. In Aurora 21, the simulated CRM applies the new rule while the simulated PMS applies the old rule." width="900">

# OnToGraPh Wiki source · Zion 1.0.0

**Follow a rule change from the source to the evidence observed in each application.** OnToGraPh is an independent open-source engine that grew out of the ontology work in PALO Framework and PolicyWatcher. [Project overview](../../README.md) · [Italiano](../README.it.md) · [简体中文](../README.zh-Hans.md)

| Step | Open | What you will find |
| --- | --- | --- |
| Install Zion | [Signed release and guide](../releases/1.0.0/README.md) | Verification, installation, upgrades and safe rollback |
| Review what changed | [Python examples](../releases/1.0.0/SDK.md) | A semantic contract, an alternative with verified evidence and ranking without an approval |
| Trace a release | [Architecture and sequence diagram](../ARCHITECTURE.md#review-delivery-and-behavior) | Candidate freeze, review, activation and application observations |
| Model in Studio | [Screenshots and workflow](../../README.md#ontograph-studio) · [Italiano](../README.it.md#ontograph-studio) · [简体中文](../README.zh-Hans.md#ontograph-studio) | Process modeling, semantic field mappings and the scoped glossary. |
| Decide whether it fits | [Market and standards](MARKET-AND-STANDARDS.md) · [Aurora 21](AURORA-21.md) | Tool boundaries and a simulated consumer that applies an older decision despite reporting the expected digest |

## Start here

[Research changelog](https://github.com/sev7enITA/OntoGraph/blob/main/CHANGELOG.md) · [Benchmark methodology and model inventory](https://github.com/sev7enITA/OntoGraph/wiki/Benchmark-Methodology) · [评测方法](https://github.com/sev7enITA/OntoGraph/wiki/Benchmark-Methodology-zh-Hans)

[Download from SourceForge](https://sourceforge.net/projects/openontograph/) · [OnToGraPh on Product Hunt](https://www.producthunt.com/products/ontograph)

- [From hidden risks to verified decisions · 5:18](https://openontograph.org/launch/) · [从隐性风险到可验证的决策](https://openontograph.org/zh/launch/). [WBS 0017 use-case film · 5:00](https://openontograph.org/launch/#wbs-case) · [WBS 0017 案例影片](https://openontograph.org/zh/launch/#wbs-case).

- [Hidden Risks of Vibe Coding](https://openontograph.org/hidden-risks/) · [氛围编程的隐性风险](https://openontograph.org/zh/hidden-risks/). [Field guide](https://github.com/sev7enITA/OntoGraph/wiki/Hidden-Risks) · [中文指南](https://github.com/sev7enITA/OntoGraph/wiki/Hidden-Risks-zh-Hans).
- **Choose a case, try the relevant tools and download a Studio model.** [English](https://openontograph.org/journey/) · [简体中文](https://openontograph.org/zh/journey/) · [Workflow guide](GUIDED-JOURNEY.md) · [简体中文文档](GUIDED-JOURNEY.zh-Hans.md).
- [Try the interactive pilot](https://openontograph.org/pilot/) or [简体中文](https://openontograph.org/pilot/zh/). Follow the PolicyWatcher-to-PALO case or switch to the standalone scenario.
- [Inspect Aurora 21 evidence](https://openontograph.org/demo/). Compare what the simulated CRM and PMS report with their observed decisions.
- [Run the engine and local Studio](../../README.md#run-the-engine-and-studio). Start with the bundled model and inspect individual fields, rules and controls.

## How the framework works

| Principle | What it means in practice |
| --- | --- |
| **O · Operational Ontology** | Dictionaries, taxonomies and typed graph relations connect shared definitions to executable rules and the applications that use them. |
| **T · Traceability to Every Field** | Inspect individual properties and follow their links to source evidence, affected rules and downstream consumers. |
| **G · Governance with Human Authority** | Assigned reviewers approve or object, operators monitor observations, and supervisors can withdraw an activation. |
| **P · Proof of Behavior** | Separate what each consumer declares from what a scoped test observes, including after withdrawal. |

| Page | What it covers |
| --- | --- |
| [Why OnToGraPh exists](WHY-ONTOGRAPH.md) | The problem, who faces it and the questions the project answers |
| [Market position and standards](MARKET-AND-STANDARDS.md) | How the project can complement catalogs, knowledge graphs and Git/CI workflows |
| [Practical guide](https://openontograph.org/guide/) | Importable personal and enterprise models, a Copilot glossary and the [architecture puzzle](https://openontograph.org/architecture/) |
| [Visual Studio](STUDIO.md) | The native Process Modeler, semantic layers, field-level editing and paired pilot |
| [Governance hub](HUB.md) | Top-down PALO authority, bottom-up PolicyWatcher evidence and the shared OnToGraPh engine |
| [Aurora 21](AURORA-21.md) | A rule changes, the PMS declares the expected digest and produces a divergent result |
| [Framework](../FRAMEWORK.md) | Roles, accountability, the six PALO phases and the scope of evidence |
| [Protocol and CLI](../PROTOCOL.md) | Formats, operations, PolicyWatcher exchange, observation and withdrawal |
| [Market proposal](../MARKET.md) | Buyer, first pilot and decision criteria |

## How PolicyWatcher and PALO benefit

OnToGraPh runs independently with your own model and evidence. In the three-framework hub, this spin-off of PolicyWatcher and PALO Framework provides dictionaries, taxonomies, typed relationships and versioned controls. PolicyWatcher provides source evidence from the bottom up. PALO provides authority and review gates from the top down. OnToGraPh links both to a version, application and observed outcome. [Three-framework hub](HUB.md)

| Project | What it contributes | What OnToGraPh can return |
| --- | --- | --- |
| **PolicyWatcher** | A change record, evidence packet and authorized excerpt to import offline for human review. [PolicyWatcher](https://policywatcher.online/) · [Evidence exchange](../PROTOCOL.md#inputs-and-optional-adapters) | A trace from the source change to affected fields, the approved release and the outcome observed in each application. A future feedback adapter could attach those results to the policy change record. |
| **PALO Framework** | Governance roles, lifecycle gates and evidence requirements. [PALO Framework](https://paloframework.org/) · [Lifecycle and controls](../FRAMEWORK.md#the-six-gates) | An executable semantic-release workflow and exportable records of approval, observation and withdrawal that can support a PALO review. |

A live PolicyWatcher packet passed through a local OnToGraPh release into PALO’s Assessment Path. PALO reopened Measure and Prove for human review. A separate calibration laboratory exercised the same engine offline with its own model. [Run the integration and standalone pilots](https://github.com/sev7enITA/OntoGraph/tree/main/examples/hub_pilot)

The original 0.1 release documented the offline reference workflow. The Aurora 21 example follows two simulated applications. Testing an adopter’s live consumers remains a separate pilot activity.

[Public project site](https://openontograph.org/) · [Repository quick start](../../README.md)

[Weighted relationships and decision impact](https://openontograph.org/weights/) · [Comparative research](../WEIGHTED-RELATIONSHIPS-MARKET.md)

## Evidence disagreements and verified withdrawal

[Read the WBS pilot](https://openontograph.org/wbs/) · [简体中文](https://openontograph.org/wbs/zh/) · [Downloadable inputs and reproduction steps](../../examples/wbs_pilot/README.md)
