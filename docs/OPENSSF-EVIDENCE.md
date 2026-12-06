# OpenSSF Passing and Silver evidence

This evidence covers the maintained OnToGraPh Python engine and identifies where the hosted deployment or a human confirmation needs a separate record. The criteria are published by [OpenSSF](https://www.bestpractices.dev/en/criteria?details=true).

| Area | Evidence to use |
| --- | --- |
| Public repository, license and contribution | [README](../README.md), [MIT license](../LICENSE), [contribution requirements](../CONTRIBUTING.md), [public issues](https://github.com/sev7enITA/OntoGraph/issues) and [changelog](../CHANGELOG.md). |
| Governance, conduct, roles and roadmap | [Governance](../GOVERNANCE.md), [code of conduct](../CODE_OF_CONDUCT.md) and [roadmap through December 2027](../ROADMAP.md). |
| User documentation and upgrade path | [Quick start](../QUICKSTART.md), [API reference](API.md), [architecture and supported interfaces](ARCHITECTURE.md), and the [upgrade procedure](QUALITY-AND-PACKAGING.md#upgrade-an-installed-engine). |
| Security and maintenance | [Private reporting policy](../SECURITY.md), [assurance case](SECURITY-ASSURANCE.md), [assessment register](ASSESSMENTS.md), [automation](../.github/workflows/quality.yml), and [dependency updates](../.github/dependabot.yml). |
| Build, tests and signing | [Quality and packaging](QUALITY-AND-PACKAGING.md), [public verification key and commands](RELEASE-VERIFICATION.md), and [protected branches and tags](https://github.com/sev7enITA/OntoGraph/rules). Record the published release and mirror evidence against their exact artifact digests. |

## Evidence still needed for a badge claim

- **Passing** requires an accurate submission. The primary developer confirms the secure-design knowledge criteria and checks private-case response times and vulnerability status against the underlying records. Record the evidence rather than inferring compliance from a scanner status.
- **Silver** additionally requires a successful continuity handoff. Demonstrate that a second maintainer can triage issues, accept changes, maintain access to private reporting and verify or release the project independently. Record the actual handoff in [issue 4](https://github.com/sev7enITA/OntoGraph/issues/4).
- **Silver regression coverage** requires a six-month bug-fix inventory with each fix matched to its automated regression evidence. Use the actual fixes and tests to calculate the fraction. Track hosted operations that are outside the installed-engine test scope in [issue 5](https://github.com/sev7enITA/OntoGraph/issues/5).
