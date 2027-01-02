# Zion 1.0.0 draft review evidence

| Reference | Pinned identity |
| --- | --- |
| [Documentation baseline](https://github.com/sev7enITA/OntoGraph/commit/f0f614a3aabced0328354e562d0889c99155a921) | `f0f614a3aabced0328354e562d0889c99155a921` |
| [Signed source commit](https://github.com/sev7enITA/OntoGraph/commit/eb0359f9c45160d4eb149db83666785fd59a77b0) | `eb0359f9c45160d4eb149db83666785fd59a77b0` |
| [Signed release](https://github.com/sev7enITA/OntoGraph/releases/tag/v1.0.0) | Tag `v1.0.0`, tag object `8c632f3323b718baa794d9e604f69ce45e41fd72` |
| Official wheel SHA-256 | `8ded42de2eed084c0f3f4f149f5f40d2c7c819ecd82e0e0523aa54b3a1550e19` |
| OpenPGP fingerprint | `264F38A456C40270B6B5A0E3EA2A96D1B90E501F` |

The [capability matrix](CAPABILITY-MATRIX.md) links each documented capability to source and tests in the signed tag. The [wheel receipts](WHEEL-RECEIPTS.json) record the isolated install and executed example outputs. See [the SDK examples](../SDK.md) for reproduction. Both outputs matched the documented JSON byte for byte. The installed-wheel run exercised 61 contract, prediction and lexical grounding tests. The targeted source suite passed 133 tests with the RDF and MCP extras.

The read-only public verifier checked the signed tag, ZIP, manifest, wheel and source distribution. The GitHub and SourceForge archives and detached ZIP signatures matched byte for byte. [Published kit verification](https://github.com/sev7enITA/OntoGraph/actions/runs/53130906824)

## Local release-page previews

| Language | Desktop at 1440 px | Mobile at 390 px |
| --- | --- | --- |
| English | [API section](screenshots/en-desktop-apis.png) | [API section](screenshots/en-mobile-apis.png) |
| Italiano | [Sezione API](screenshots/it-desktop-apis.png) | [Sezione API](screenshots/it-mobile-apis.png) |
| 简体中文 | [API 区域](screenshots/zh-desktop-apis.png) | [API 区域](screenshots/zh-mobile-apis.png) |

These are local previews of the proposed release pages. Playwright checked two API cards, eight workflow steps, separate contract and ranking links, the BIRD classification, the example downloads and responsive width in each language.

## Historical BIRD-Interact evidence

The historical results are **author-run, Result-Only (Unverified)**. The film’s 85/410 Phase 1 result and its 6-of-26 comparison refer to the earlier configuration. The comparison was the authors’ estimate, not an official leaderboard placement. The Zion examples only illustrate API behavior with supplied synthetic data. [BIRD-Interact discussion](https://github.com/bird-bench/BIRD-Interact/issues/21)

## Owner review gate

The source changes are for a documentation-only Draft PR. The live website and separate Wiki are subject to final owner review before any publication.
