# OnToGraPh project governance

The project uses GitHub issues for proposals and pull requests for changes. The maintainer records decisions in the proposing issue or pull request. Changes to supported interfaces, approval rules, release formats or hosted trust boundaries require an explanation of the affected contract and evidence from the relevant tests. Private vulnerabilities and conduct reports follow the reporting routes for those cases.

| Role | Current assignment | Responsibilities |
| --- | --- | --- |
| Repository maintainer and release owner | Fabrizio Degni (`@sev7enITA`) | Prioritize issues, decide changes, maintain branch rules and publish verified release artifacts. |
| Security and conduct contact | Fabrizio Degni (`@sev7enITA`) | Triage private reports, coordinate fixes and disclosure, and maintain an escalation route. |
| Hosted operator | Fabrizio Degni | Maintain the gateway, hosting controls, protected backups and recorded recovery tests. |
| Backup maintainer and independent reviewer | Open | Exercise issue triage, a real pull-request review, release verification, and recovery with separate credentials. |

Contributors can propose changes, report issues and provide reviews without a maintainer role. Reviewers assess the exact revision and record their findings using the [code review procedure](CONTRIBUTING.md#code-review). The [conduct policy](CODE_OF_CONDUCT.md) applies to these interactions.

## Continuity of access

Use named accounts, two-factor authentication and individual credentials. Keep a private inventory of repository administration, reporting, signing, mirror publication, hosting and backup access. Where a role needs delegation, grant and test that access directly. The incoming maintainer must be able to handle an issue, review and merge an eligible signed change, take custody of a private report, and verify or recover a release without the incumbent's account. Record the handoff outcome and date in the [succession issue](https://github.com/sev7enITA/OntoGraph/issues/4). Keep operational details and credentials in their authorized stores.

For key rotation, publish the replacement public key and fingerprint, validate them through the repository, exercise a signed tag and release verification with the incoming signer, and retain the prior key for historical verification. Apply least privilege during any hosting or release handoff.
