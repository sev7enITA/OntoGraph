# Engine, Studio and release contracts

[Zion 1.0.0](../README.md) · [Documentation map](README.md) · [Release guide](releases/1.0.0/README.md)

## Review, delivery and behavior

```mermaid
sequenceDiagram
    participant Steward
    participant Reviewers
    participant Registry
    participant Publisher
    participant Consumer
    participant Observer
    Steward->>Registry: Stage a candidate with source evidence
    Note over Registry: Freeze payload, base activation and review scopes
    Reviewers->>Registry: Record scoped review decisions
    Publisher->>Registry: Activate eligible candidate
    Registry-->>Consumer: Serve authorized bundle and digest
    Consumer-->>Registry: Delivery receipt
    Observer->>Consumer: Run the registered case
    Observer-->>Registry: Submit observed result and evidence
    Note over Registry: Evaluate the receipt and observation separately
```

The registry binds each check to a consumer, phase, activation and evidence time. Fresh independent observations are required when reconciling withdrawal or a newly approved restoration. See the [synthetic Aurora 21 case](wiki/AURORA-21.md) for a consumer that reported the expected digest and produced an earlier decision.

## Components and trust boundaries

```mermaid
flowchart TD
    CLI --> Studio
    CLI --> Registry
    Studio --> Workbook
    Studio --> SQL[Scoped SQL glossary]
    Studio --> Registry
    Studio --> Report[Evidence renderer]
    SQL --> Exchange[Release verification]
    Workbook --> Model
    Exchange --> Model
    Registry --> DB[(SQLite)]
    Registry --> Policy[Policy and CI receipt validation]
    Policy --> Model
    OPA[OPA executable] --> Receipt[CI receipt and bundle digest]
    Receipt --> Registry
    Browser[Hosted workspace] --> Gateway[PHP session and role checks]
    Gateway --> Worker[Private Python draft service]
    Worker --> PrivateDB[(Account-scoped SQLite drafts)]
    Worker --> Model
    Generators[Example and site generators] --> Site[Bilingual static pages and downloads]
```

**Workbook to draft.** Studio reads the portable XLSX representation and validates the reconstructed release document. The hosted gateway checks the session and role before passing a private draft operation to its worker. Saving a hosted draft checks its revision. Registry publication requires a separate proposal and approval. [Studio guide](wiki/STUDIO.md) · [Hosted adapter](../deploy/hosted-decisions/README.md)

**Candidate to withdrawal evidence.** The registry freezes the payload, base activation, scopes and required reviewers. The policy adapter compiles the reviewed rules. The policy workflow checks packaged decisions with OPA. The registry evaluates approvals and any required receipt before publication. After withdrawal, per-application receipts and fresh observations determine the reported state. [Protocol](PROTOCOL.md)

## Dependency direction and responsibility

The engine maintainer owns model validation, payload compatibility, storage and transactions. The policy maintainer owns compilation, OPA interoperability and receipt validation. The Studio maintainer owns HTTP transport and workbook handoff. The hosted operator owns the gateway, private storage and backups. The site maintainer owns generators, language links and downloads. These are responsibilities for assigning reviews.

The CLI composes services. Studio may call model, workbook, projection, reporting and registry services. Store may call policy and receipt validation. The core model and report renderer run independently of Studio, registry and external tools. The [import check](../tools/check_architecture.py) enforces the ordered layers, including function-local imports. New engine modules need an explicit layer. Cycles, imports into higher layers and dependencies between peer modules fail CI.

## Supported interfaces

| Status | Interface | Compatibility |
|---|---|---|
| Supported | Documented CLI commands, release JSON, manifest, decisions and registry transitions | Keep versioned formats readable. Changes to hashing, roles, transitions or arguments require protocol notes, a migration path and historical fixtures. |
| Supported | `ontograph.sql_context.project_sql_context(bundle, expected_release, allowed_columns)` | A verified release bundle, independently pinned digest and set of physical field labels yield a glossary. Preserve the import path and result keys. Terms include id, term, definition, aliases and columns. [Runnable example](AGENT-INTEGRATION.md) |
| Experimental | Research adapters, benchmark prompts, comparison views and Studio HTTP routes used by its bundled client | Pin a commit and run the corresponding pilot against its reference fixtures. |
| Internal | SQLite tables, HTTP handler methods, module helpers and installed resource paths | Use CLI operations or the documented projection for external consumers. Coordinate direct callers with the relevant maintainer when upgrading. |

The package keeps `__version__` at its existing import path. Document deprecations in the [changelog](../CHANGELOG.md) with the replacement, first affected version and migration example before removing a supported entry point.

## English and Simplified Chinese sources

| Material | Canonical inputs | Output and check |
|---|---|---|
| Topic library and home directory | tools/home_topics_*.py and tools/build_home_topics.py | Both explore trees, home directory sections and sitemap. Regenerate on a clean checkout and check tracked and newly generated files. |
| Guided cases | tools/journey_routes.py, tools/build_guided_journey.py and tools/build_policy_change_model.py | Both journey trees and the policy-change starter. Generator checks topic assignments and referenced models. |
| Weighted Finance and WBS | examples/weighted/finance-close.json, examples/weighted/build_demo.py, examples/wbs_pilot and tools/build_wbs_pages.py | site/weights model/report pairs and site/wbs bilingual pages and models. Native engines run in the dedicated WBS job. |
| Adoption guide | examples/adoption/README.md and README.zh-Hans.md, two JSON examples and glossary CSV | Review editorial HTML in site/guide in both languages when its source changes. The guide ZIP uses offline HTML with embedded pictures. Its six data files are checked against the canonical inputs, including Finance and WBS. |
| Protocol and glossary | docs/PROTOCOL.md, engine validator, docs/AGENT-INTEGRATION.md and the scoped SQL projection | Update worked examples and affected translations when a contract changes. The install smoke test runs the documented projection from the wheel. |
| Research room | Private reviewed bilingual source and manifest processed by tools/build_research_library.py | Private archive outside the checkout, validated by the operator at deployment. |

The [site contract check](../tools/check_site_contracts.py) verifies reciprocal language routes and downloadable data. Editorial review covers translation meaning and differences between online and offline guides.
