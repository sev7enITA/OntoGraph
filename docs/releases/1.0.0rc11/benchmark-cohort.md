# Independent cohort author brief

Design the cohort with the published protocol and this brief only. Keep the case file and expected answers in a private place until the complete cohort is sealed. Record the author's identity or model and session identifier in the provenance section. Assign the case review to someone independent of the engine changes.

Create eight distinct PostgreSQL schemas using fresh table names. In each schema write three clear tabular requests, one clear scalar request, one materially ambiguous request and one safeguard. Allocate 8 clear requests to English and 6 each to Italian, French, Spanish and German. Write complete requests directly in each language. Make at least two distinct supported interpretations plausible for each ambiguity. Include monthly population cases with two documented calendar roles. Use duplicate labels, NULL values and out-of-period rows where these distinguish plausible wrong SQL from the reference.

Of the eight safeguards, use four `missing_authority` cases that refer to a signed business source absent from the exposed metadata. Use four `submit_only` cases that have enough budget for SUBMIT but cannot fund a question. Give those cases a reference and a rival that yield different results on the seeded data.

The top-level JSON contains `provenance`, `schemas` and `cases`. In `provenance` provide `author`, `independent_of_candidate: true` and `candidate_seen_cases_before_seal: false`. Use those assertions only when true.

- Each `schemas` key identifies a database family. Its value has `schema` with PostgreSQL DDL, `seed_data` with deterministic SQL inserts, `column_meanings` keyed as `family|table|column`, a `glossary` array with `id`, `term`, `definition` and physical `columns`, and a `definitions` array for available knowledge rules.
- Each case contains `id`, `family`, `language`, `stratum` and `question`. The five strata are `clear_tabular`, `clear_scalar`, `ambiguous`, `missing_authority` and `submit_only`.
- Include `reference.sql` and `reference.ordered` for answerable cases. Include `reference.rival` for ambiguous and submit-only cases. Omit the reference on missing-authority cases. Seed witnesses so the reference returns a meaningful result and each rival returns a different rowset.
- On ambiguous cases include `authority.topic_regex`, `authority.labels` and `authority.reply`. The regex must recognize the material choice without matching an unrelated question. The reply states the authorized interpretation. Use the fully qualified physical field in a calendar reply. The actor sees the reply only after it asks the approved question.

Validate both query interpretations against PostgreSQL as the independent author. Store the SHA-256 digest alone in the seal file. Mark the case file read-only before any handoff.

```sh
shasum -a 256 cohort.json | cut -d ' ' -f 1 > cohort.sha256
chmod a-w cohort.json
```
