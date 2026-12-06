# Security assurance case

This case covers the reference engine, local Studio, hosted adapter and release distribution. Its claims cover the documented operating conditions and the tests linked below.

| Trust boundary | Security requirement and evidence |
| --- | --- |
| Imported JSON, workbook and release bundles | Treat external documents as untrusted. Validate the structure and bounded inputs. Verify the release against an independently supplied digest before projecting or applying rules. The model tests cover malformed data, incompatible schema, corrupted bundles and historical fixtures. [Protocol](PROTOCOL.md) · [Engine tests](../tests/) |
| Local CLI and Studio | Use the loopback binding on a controlled workstation. The local user controls files and the browser session. Keep customer inputs outside the public example tree and protect local registry files with OS access controls. Verify the installed wheel and both Studio views with the isolated runtime checks. [Architecture](ARCHITECTURE.md) · [Installed-package checks](../tools/check_install.py) |
| Hosted browser, gateway and worker | Require TLS and authenticate the session before a private operation. Check ownership, role, request origin and revision. Keep drafts and service credentials outside public paths. The synthetic tests exercise role and ownership checks, stale writes and recovery. The operator validates deployed secrets, storage isolation and restored data in staging. [Hosted assurance](HOSTED-ASSURANCE.md) · [Operator acceptance](https://github.com/sev7enITA/OntoGraph/issues/5) |
| Registry and consuming applications | Tie reviewer authorization and policy receipts to a frozen candidate and scope. Verify application behaviour with fresh observations. A receipt is evidence of delivery; each consuming application remains responsible for decision behaviour and observation integrity. The Aurora and WBS tests exercise inconsistent outcomes, withdrawal and recovery. [Release protocol](PROTOCOL.md) · [Assessment evidence](ASSESSMENTS.md) |
| Build and public mirrors | Require signed source tags, two-runner reproducibility and provenance at the recorded commit. Verify independent OpenPGP signatures on the downloaded release artifacts. A mirror is a distributor. Establish trust from the key fingerprint published in the canonical repository. [Verification instructions](RELEASE-VERIFICATION.md) |

## Review and maintenance

Review changes that affect input handling, authorization, cryptography, data retention, package provenance or external integrations against these boundaries. CodeQL, SonarQube, dependency review, automated tests and runtime checks provide evidence at known revisions. Triage findings through the [security policy](../SECURITY.md) and keep private case material in the reporting channel. Reassess the relevant claims when adding a network surface, changing deployment ownership or releasing from a new signing identity.
