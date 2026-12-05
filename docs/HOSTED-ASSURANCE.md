# Hosted workspace assurance

The static site serves public synthetic material. Loopback Studio trusts the local host and serves its bundled resources. The hosted gateway authenticates the session, checks the account and role, and passes a scoped operation to a private worker. A saved draft can contain unpublished customer data. Registry publication has its own approval path.

| Boundary | Operator check |
|---|---|
| Browser and session gateway | Use HTTPS, validate the upstream certificate and the trusted origin. Anonymous API calls return 401. Confirm private responses carry no-store and are excluded from CDN caching. |
| Mutating operations | Test viewer and editor accounts with synthetic records. Confirm CSRF enforcement, account ownership, revision conflict handling and the 5 MiB JSON input limit. Preserve separate initial state for each account and workspace. |
| Worker and storage | Keep private executable, gateway configuration and SQLite outside the document root. Restrict service-account file and directory permissions. Configure CPU and memory limits appropriate to the host. |
| Logs and retention | Keep operational timestamps, outcomes, revisions and request identifiers. Exclude session cookies, tokens, draft contents and customer identifiers. Record a named owner, retention window and deletion process for drafts, logs and backups before rollout. |
| Backup and recovery | Use the SQLite online backup API for a consistent snapshot. Restrict and encrypt operator backups. Restore to a new private location, check integrity, account scoping and revisions before any cutover. Retain the previous copy until acceptance. |

The repository tests run a synthetic backup/restore and exercise stale revisions and per-account scoping through the worker. Instructions for authenticated gateway deployment and rollback are in the [adapter guide](../deploy/hosted-decisions/README.md). A staging operator must record version, environment, outcomes and reviewer in the [acceptance task](https://github.com/sev7enITA/OntoGraph/issues/5). Production settings and real data retention are independently administered.
