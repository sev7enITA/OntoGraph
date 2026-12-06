# Reporting a security issue

Use [GitHub private vulnerability reporting](https://github.com/sev7enITA/OntoGraph/security/advisories/new). Include the affected commit or artifact digest, surface, observed impact and a minimal synthetic example. Keep customer records, credentials, private keys and production database copies out of reports.

The maintainer triages current main and the 0.1.x reference engine. Include the installed revision for hosted copies and older snapshots. The operator owns the deployed gateway configuration, access logs, private storage and recovery.

The maintainer aims to acknowledge reports within two working days and provide an initial assessment within five. Urgent reports receive priority. Fix timing depends on impact and exposure. The maintainer coordinates containment, regression checks, release and advisory timing with the reporter and affected operators. Share status updates in the private thread. A backup responder is still being recruited.

For an exposed credential, the responsible operator revokes or rotates it first, checks relevant access logs, reviews affected history and artifacts, and verifies that the replacement works. Retain sensitive evidence privately. Security dashboard counts and the scope of the latest checks are described in the [assessment register](docs/ASSESSMENTS.md).

When a fix becomes public, acknowledge the reporter in the advisory or release notes unless they request anonymity. Identify publicly assigned vulnerability references in the release notes.

See the [security assurance case](docs/SECURITY-ASSURANCE.md) for requirements, evidence and operating conditions, and the [conduct policy](CODE_OF_CONDUCT.md) for non-security reports.
