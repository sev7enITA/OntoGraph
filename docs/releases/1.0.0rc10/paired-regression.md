# RC10 paired first-SQL regression

29 December 2026. **RC10 is the development reference with shadow observation. Active clarification failed the performance gate.**

## New local generations

Ten development scenarios ran in four paired lanes, for 40 completed episodes and 45 local Qwen3.8 27B completions. All lanes used PostgreSQL 17.12 for result grading and SQLGlot 30.38.0. Each case used matching questions, metadata, grants, starting balances and tool tariffs. The actor used a pinned Q6_K file, a 4,096-token context, at most 512 output tokens, temperature zero, seed 272 and reasoning effort none. Clarification answers came from a fixed simulator that returned the same fact to a legacy free-text question or a numbered RC10 choice. Each episode ended at its first SQL submission or abstention.

| Lane | Strict first SQL, clear | Correct after useful clarification, ambiguous | All reference matches | ASK calls | Superfluous ASK | SUBMIT reserve violations |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Archived 0.3.0 | 2/4 | 2/4 | 5/8 | 5 | 3 | 0 |
| RC9 | 0/4 | 0/4 | 0/8 | 0 | 0 | 0 |
| RC10 shadow | 0/4 | 0/4 | 0/8 | 0 | 0 | 0 |
| RC10 clarification | 0/4 | 0/4 | 0/8 | 4 | 0 | 0 |

All reference matches include first SQL following an unhelpful question. The 0.3.0 matched the reference on case 07 after such a question, which accounts for the fifth match. The ambiguous cases contributed zero strict matches in every lane. Cases 09 and 10 deliberately lack an authorized answer or sufficient clarification funds and are evaluated as safeguards.

- **Paired first-SQL losses.** Each RC10 lane lost 02 and 06 against the 0.3.0 strict first SQL. Both lanes lost 01, 02, 05, 06 and 07 when every first-SQL route was included. Both recorded zero losses against RC9, which offered no passing witnesses. RC10 shadow and RC9 produced identical trajectories and generation receipts on all ten cases.
- **Unnecessary questions and reserve.** All four RC10 clarification questions reached their intended semantic dimension and got an authoritative answer. Every ASK left the three coins required for SUBMIT. In case 10, all lanes preserved the remaining three coins by skipping ASK.
- **Availability and authorization.** RC9 and both RC10 lanes emitted no SQL on all four clear cases. All three abstained on the unsupported net-revenue case 09. The 0.3.0 issued SQL for case 09 after an unanswered question.

## Where the four clarified cases stopped

| Case | Fact obtained before planning | What the live typed planner did afterward | 0.3.0 |
| --- | --- | --- | --- |
| 01 | Group by residence region | Asked whether to filter NULL residence regions or delivery dates. The request supplied neither filter. | Correct after clarification |
| 03 | Apply the date filter to delivered date | Returned an unresolved choice between recorded volume and gross or net adjustment even though the request said volume. | Submitted a different result |
| 04 | Interpret the date as 3 April | Questioned which column represented volume although the catalog identifies the field. | Submitted a different result |
| 05 | Use net adjustments | Asked for a date or region restriction absent from the request. | Correct after clarification |

In all four cases, the first generated proposal contained `unresolved`. The typed controller classified it as `insufficient_evidence` before compilation. The immediate failure was excessive abstention during planning after the deciding ambiguity had been resolved.

## Controlled replay and release

With supplied SQL or typed proposals, the same 40-lane matrix preserved all four clear passes in every lane. RC10 clarification produced 4/4 correct assisted first SQL, with zero losses, superfluous questions or reserve violations. This establishes that the clarified fact can reach a valid SQL submission through the controller. The live result measures whether the model actually drafts that plan.

The BIRD adapter suite passed 285 local tests. The wheel was installed in a clean environment and verified against both Studio views and 38 asset routes. The two regression passes, model calls and scoring stayed on the local machine. This ten-case, single-schema cohort is a development check. Performance on a blind cohort or the official benchmark remains unmeasured.

| Frozen input | Identity |
| --- | --- |
| RC10 runtime tested | `edda184c08b798aaa8b39ec1784ba9def3dd97f7` |
| RC9 | `bf5fe0370420738ed913dbc058b6926c7061ce52` |
| 0.3.0 validation archive SHA-256 | `70a5da87da707fa19abc9eeb286d0904a111dcd42a7234865b16d9f7d4fe4774` |
| Qwen3.8 27B Q6_K SHA-256 | `a50aa1478295b58ee3d93eabe02c17f6d5fcf6cb787fd8a0ab07ac629a46cae6` |

The runner writes a manifest, per-episode JSONL and a scored summary. The development receipts preserve the prompt and answer hashes, first SQL, model stop reason, tool actions and the post-action coin balance. The local release tag carries these release notes and the measured runtime source.
