# Benchmark strategy audit

28 December 2026 · Edition 1

59 OnToGraPh experiments and checks, from 0.3.0 to 1.0.0rc5. What changed, how it was tested and where it worked.

[Interactive English edition](https://openontograph.org/research/strategy-audit/) · [简体中文](https://openontograph.org/zh/research/strategy-audit/)

## RC5 outcome

- **0/12 ON · 0/12 OFF.** 12 complete pairs with fresh generations and USD 0.60794 available per arm. Zero added recoveries, zero lost passes. USD 1.91 billed against a USD 15 cap.
- **1/12 zero-shot.** Qwen 27B in LM Studio on the same 12 questions. Four execution errors and seven result mismatches. All 12 used generated SQL. USD 0 billed.

P1 is the initial BIRD-Interact task, including permitted recovery. Strict zero-shot scores the first SQL after the three initial metadata reads, before any clarification or probe. The historical 0.3.0 full run scored 85/410 P1 and 27/410 strict first SQL.

## Semantic diagnosis and revision

| # | Strategy | Evidence | Result |
| ---: | --- | --- | --- |
| [01](https://openontograph.org/research/strategy-audit/#strategy-01) | Extend generation to 10,000 tokens | Live run | In 0.3.2 the extended allowance triggered in 88 episodes. A SQL submission followed in 84. No phase passed at or after the extension. |
| [02](https://openontograph.org/research/strategy-audit/#strategy-02) | Carry the rejected plan into retries | Live run | Grain, output and measure were carried forward. None of the 25 candidate episodes repeating the same measure wording passed P1. The release bundled other changes. |
| [03](https://openontograph.org/research/strategy-audit/#strategy-03) | Give generic JOIN advice | Live run | Among 84 episodes exposed to the advice, recoveries fell from 9 to 4 versus 0.3.0. Exposure depended on the generated SQL, so this is descriptive. |
| [04](https://openontograph.org/research/strategy-audit/#strategy-04) | Diagnose the first SQL at six levels | Trace audit | The intent, concept, mapping, measure, grain and evidence checks flagged 71/322 rejected and 11/55 accepted statements in the corrected pass. |
| [05](https://openontograph.org/research/strategy-audit/#strategy-05) | Track obligations as confirmed, contradicted or unresolved | Trace audit | On 19 archived SQL pairs the rule preferred the historical repair in 6 cases from initial evidence and 12 with later replies. No wrong preference was recorded for the three-state rule. |
| [06](https://openontograph.org/research/strategy-audit/#strategy-06) | Trace fields through joins and subqueries | Trace audit | On the same 19 available SQL pairs, aligned preferences rose from 6 to 8 from initial evidence and from 12 to 14 with later clarifications and probes. |
| [07](https://openontograph.org/research/strategy-audit/#strategy-07) | Rephrase a clarification around the deciding fact | Trace audit | A retrospective review covered five unresolved ambiguities. A targeted question was possible before the first SQL in three of them. |
| [08](https://openontograph.org/research/strategy-audit/#strategy-08) | Review one assumption after the first rejection | Archived replay | The replay changed 540 of 2,237 logical prompts across 312 episodes. The prompts of 55 first-SQL passes and 9 immediate numeric recoveries were preserved. |
| [09](https://openontograph.org/research/strategy-audit/#strategy-09) | Check a separate reasoning cap for retries | Preflight | The historical Baidu FP8 route showed reasoning.effort=low. Support for a separate reasoning-token cap remained unverified on that route. |
| [10](https://openontograph.org/research/strategy-audit/#strategy-10) | Target semantic revision using a result sample | Controlled fixture, Local generation | Qwen 27B stayed at 11/11 across the PostgreSQL fixture arms. The intervention improved the clarity of some revisions while the pass count held steady. |
| [11](https://openontograph.org/research/strategy-audit/#strategy-11) | Require a source, clause and before/after SQL | Controlled fixture, Local generation | With Qwen 27B, verifiable revision records increased from 11/22 to 19/22. All 22 correct repairs were preserved in the fixture. |
| [12](https://openontograph.org/research/strategy-audit/#strategy-12) | Check collateral SQL edits during a retry | Controlled fixture, Local generation | The follow-up audit confirmed 11 of 19 replacements and abstained on 8. Five of the 11 confirmations included additional SQL edits. |

[Benchmark methodology](https://openontograph.org/research/#methodology)

## SQL correctness and validation

| # | Strategy | Evidence | Result |
| ---: | --- | --- | --- |
| [13](https://openontograph.org/research/strategy-audit/#strategy-13) | Isolate the SHACL message cache per validation | Controlled fixture, Archived replay | A forced collision reproduced the error. After isolation, neither 0.3.0 nor dev showed the error in 30 synthetic trials each. All 410 archived BIRD digests matched on the separate controller replay. |
| [14](https://openontograph.org/research/strategy-audit/#strategy-14) | Measure JOIN cardinality with actual rows | Controlled fixture | The JevSQL-inspired observer detected 12/12 altered aggregates. It produced zero alerts in 26 correct synthetic executions, including six abstentions. Fixtures included duplicates, equal amounts and NULLs. |
| [15](https://openontograph.org/research/strategy-audit/#strategy-15) | Feed confirmed fan-out back to the model | Controlled fixture, Local generation | The first prompt formulation dropped from 9/9 to 7/9, with two regressions. |
| [16](https://openontograph.org/research/strategy-audit/#strategy-16) | Rephrase fan-out feedback at two grains | Controlled fixture, Local generation | The revised formulation went 8/9 in both arms. No gains or losses were recorded. |
| [17](https://openontograph.org/research/strategy-audit/#strategy-17) | Use a contribution grain for each aggregate | Controlled fixture, Local generation | The order-and-tag trials went from 1/4 to 4/4. The final synthetic panel went from 4/8 to 8/8. |
| [18](https://openontograph.org/research/strategy-audit/#strategy-18) | Select between the standard and per-aggregate retry | Controlled fixture, Local generation, Archived replay | The selector matched the per-aggregate arm at 8/8. It added four completions and 16 local reads in the final panel, with zero incremental passes. |
| [19](https://openontograph.org/research/strategy-audit/#strategy-19) | Validate tabular output in PostgreSQL before submission | Controlled fixture | Checks for names, types, keys and ordering improved six fixtures from 3/6 to 6/6 without losing passes. The optional database reader stayed outside the 410-case controller replay. |
| [20](https://openontograph.org/research/strategy-audit/#strategy-20) | Apply an executable contract to ten P1 failures | Controlled fixture, Archived replay, Trace audit | For the crypto-trading case it fixed a type error while the mid-price versus mark-price choice stayed open. Robot join paths and virtual-idol member grain and denominator were verified in fixtures. |
| [21](https://openontograph.org/research/strategy-audit/#strategy-21) | Test schema, flat metadata, catalogue and verified catalogue | Archived replay, Local generation | With available candidates and archived verdicts, the verified catalogue arm went 1/8 → 3/8 in BIRD and 3/6 → 5/6 in DataAgentBench. The two BIRD gains differed from the reference in raw PostgreSQL output. |
| [22](https://openontograph.org/research/strategy-audit/#strategy-22) | Generate population, grain and coverage attestations automatically | Local generation, Archived replay | In the new local selection sample, BIRD stayed at 5/6. DataAgentBench fell from 2/3 to 1/3 due to one false block. |
| [23](https://openontograph.org/research/strategy-audit/#strategy-23) | Run attestation guards in shadow mode | Controlled fixture, Archived replay | After fixing false conflicts, BIRD stayed at 6/7 and DataAgentBench at 2/3. Diagnostic probes left the primary submission route unchanged. |

[Reference experiments](https://openontograph.org/research/#methodology)

## Clarification and P1 recovery

| # | Strategy | Evidence | Result |
| ---: | --- | --- | --- |
| [24](https://openontograph.org/research/strategy-audit/#strategy-24) | Reserve coins for a clarification | Archived replay, Live run | On the disaster-relief replay the reserve left 5 rather than 4 coins, making an ASK available. In the live trigger pilot, the combined reserve and structured revision package scored 0/6 in both arms. |
| [25](https://openontograph.org/research/strategy-audit/#strategy-25) | Flatten the result sample for semantic revision | Archived replay, Live run | On the Hulu case the flattened sample triggered a structured revision at the same coin balance. The case remained unrecovered in the live comparison. |
| [26](https://openontograph.org/research/strategy-audit/#strategy-26) | Recover a missing action after two empty responses | Controlled fixture, Local generation | With empty responses injected and one extra compact completion, 0/3 went to 3/3. Across the combined local protection screen, 5/9 went to 9/9. |
| [27](https://openontograph.org/research/strategy-audit/#strategy-27) | Bind enum filters to the field and the actual reply | Controlled fixture, Local generation | On drafts with deliberately expanded filters, 0/3 went to 3/3 in a separate local test. |
| [28](https://openontograph.org/research/strategy-audit/#strategy-28) | Ask for the meaning of an undefined output | Controlled fixture, Local generation | One local variant recovered a custom label while keeping parent rows without children and NULL labels. |
| [29](https://openontograph.org/research/strategy-audit/#strategy-29) | Retry compactly after the first truncated, actionless turn | Preflight, Live run | Across 10 scored live pairs there were zero P1 passes in either arm. Valid actions fell from 10 to 9. The preregistered gate failed. |
| [30](https://openontograph.org/research/strategy-audit/#strategy-30) | Guard against retries without new evidence | Trace audit, Archived replay | The rule flagged 446 historical retries as blind. Thirteen had passed. Shadow mode preserved the recorded actions. |
| [31](https://openontograph.org/research/strategy-audit/#strategy-31) | Prioritize unresolved obligations, ASK or a relevant probe | Archived replay, Live run | Four trajectories were reconstructed offline. In the completed DeepInfra comparison P1 moved from 0/4 to 1/4 on disaster_relief_12. |
| [32](https://openontograph.org/research/strategy-audit/#strategy-32) | Reject incomplete replies and reserve a value probe | Archived replay, Live run | The scripted controller scored 4/4. With fresh Pearl Research generations the combined patch again went 0/4 → 1/4 on disaster_relief_12. |
| [33](https://openontograph.org/research/strategy-audit/#strategy-33) | Compile a compact recovery plan with a probe slot | Archived replay, Live run | The live comparison ended at 0/4 in both arms. Actor truncations fell from 13/18 to 3/13. The treatment produced no second submission. |
| [34](https://openontograph.org/research/strategy-audit/#strategy-34) | Give rejected JOIN plans a separate repair turn | Controlled fixture, Local generation, Live run | Among 20 prepared scenarios, 16 compiled and 14 gave exact PostgreSQL results. The live comparison was 0/4 in both arms, with zero repair activations. |
| [35](https://openontograph.org/research/strategy-audit/#strategy-35) | Record and resolve typed obligations in a ledger | Controlled fixture, Archived replay | Offline replay reproduced 16/16 transitions and preserved 7/7 P1 controls. The RC4 Full driver exposed a delivery problem between simulator and controller. |
| [36](https://openontograph.org/research/strategy-audit/#strategy-36) | Carry clarification status through the runner | Controlled fixture, Preflight | The RC5 bridge was checked on the local HTTP path. Both live RC5 arms shared the bridge. The paired test varied only the obligation ledger. |
| [37](https://openontograph.org/research/strategy-audit/#strategy-37) | Isolate the obligation ledger in RC5 | Live run | All 12 pairs completed. ON 0/12, OFF 0/12, zero gains and zero lost passes. ON made no second submission. OFF made one, rejected. Total billed USD 1.906796616. |

[RC4 recovery design and evidence](https://openontograph.org/research/p1-recovery/)

## First SQL and planning

| # | Strategy | Evidence | Result |
| ---: | --- | --- | --- |
| [38](https://openontograph.org/research/strategy-audit/#strategy-38) | Give first SQL a structured semantic contract | Archived replay, Local generation | The replay preserved 20/20 drafts, including four correct drafts. With new local generations both arms achieved 0/20 correct first SQL statements. |
| [39](https://openontograph.org/research/strategy-audit/#strategy-39) | Expand grounding with more metadata links | Local generation | Both local arms remained at 0/20 correct. Executable SQL fell from 4/20 to 0/20 under expanded grounding. |
| [40](https://openontograph.org/research/strategy-audit/#strategy-40) | Activate grounding only when references are verifiable | Local generation | Seventeen of 20 prompts were identical. The three changed pairs delivered no recoveries. |
| [41](https://openontograph.org/research/strategy-audit/#strategy-41) | Prevent alias rewriting when lineage is unclear | Archived replay | The 410-episode qualification preserved 139 accepted statements byte for byte, including 55 first SQL passes and 27 strict zero-shot passes. |
| [42](https://openontograph.org/research/strategy-audit/#strategy-42) | Verify the ADVT formula and venue projection | Archived replay | The corrected SQL tree was structurally equivalent to a later historical accepted retry. |
| [43](https://openontograph.org/research/strategy-audit/#strategy-43) | Verify PHRS grain and NULL treatment | Controlled fixture, Archived replay | Twelve of 20 operations had missing injured-person counts. A lower-bound check confirmed 10 operations versus seven evaluable with complete components only. |
| [44](https://openontograph.org/research/strategy-audit/#strategy-44) | Use only documented Hulu JSON keys and bands | Controlled fixture, Archived replay | User_Score was verified on 1,000 shows. The individual rating band remained NULL because thresholds lacked support in metadata. |
| [45](https://openontograph.org/research/strategy-audit/#strategy-45) | Verify total ischemia and a shared EGS cohort | Controlled fixture, Archived replay | The draft averaged over 77 matches. Requiring both durations and EGS for the same cohort left 59 and changed the top transport method. |
| [46](https://openontograph.org/research/strategy-audit/#strategy-46) | Compile a dynamically constructed plan | Controlled fixture, Local generation | Two supplied plans matched independent PostgreSQL references. The local actor made zero compilable plans on five original requests. |
| [47](https://openontograph.org/research/strategy-audit/#strategy-47) | Resolve measure, population and grain deterministically | Controlled fixture | The resolver scored 0/5 on ambiguous originals and 10/10 on explicit variants. |
| [48](https://openontograph.org/research/strategy-audit/#strategy-48) | Use a governed local prediction buffer | Controlled fixture, Archived replay | With an empty buffer on the historical cohort, deterministic SQL remained 0/410 and decisions matched. Median catalogue indexing improved from 6.60 ms to 1.10 ms. |
| [49](https://openontograph.org/research/strategy-audit/#strategy-49) | Fall back to generated SQL when the deterministic plan stays open | Archived replay, Live run | The fallback handled 72/72 RC3 episodes and 9/9 RC4 episodes. P1 was 16/72 versus 19/72 for the historical baseline in the RC3 comparison, and 1/9 versus 4/9 in RC4. |
| [50](https://openontograph.org/research/strategy-audit/#strategy-50) | Restart the same 12 RC5 cases from their initial prompts | Local generation | Qwen 27B in LM Studio scored 1/12 strict first SQL at USD 0. Four queries failed during execution and seven returned a different result. All 12 used generated SQL. The scored rerun used reasoning disabled after an initial timeout. |

[Plan-first design and prediction buffer](https://openontograph.org/research/semantic-planning/)

## Serving and other benchmarks

| # | Strategy | Evidence | Result |
| ---: | --- | --- | --- |
| [51](https://openontograph.org/research/strategy-audit/#strategy-51) | Switch serving from Baidu FP8 to DeepInfra FP8 | Live run | The 8-case comparison on DeepInfra was 2/8 first SQL and 0/8 strict zero-shot for both 0.3.0 and 0.3.3-rc1. P1 went from 3/8 to 2/8. Later DeepInfra campaigns also encountered HTTP 429. |
| [52](https://openontograph.org/research/strategy-audit/#strategy-52) | Switch recovery serving to Pearl Research FP8 | Live run | The route allowed stalled pilots to complete and the guided bundle reproduced its one gain on disaster_relief_12. The comparison does not isolate a provider effect on score. |
| [53](https://openontograph.org/research/strategy-audit/#strategy-53) | Use ontology for table retrieval on BIRD Mini-Dev | Local generation | Top-3 complete table coverage was 309/500 versus 300/500 for the NVIDIA ranking. In a separate execution comparison, OnToGraPh scored 31/500 versus 33/500 with flat descriptions and 34/500 with native NVIDIA. |
| [54](https://openontograph.org/research/strategy-audit/#strategy-54) | Add the catalogue to Qwen4 on DataAgentBench | Local generation | Dataset-macro Pass@1 rose from 24.39% to 27.12%. The 270 pairs contained 17 gains and 13 losses. |
| [55](https://openontograph.org/research/strategy-audit/#strategy-55) | Add the catalogue to Qwen2.5 7B on DataAgentBench | Local generation | Dataset-macro Pass@1 fell from 3.33% to 0.56%. The catalogue configuration and model backbones differed across the two studies. |
| [56](https://openontograph.org/research/strategy-audit/#strategy-56) | Normalize MongoDB arguments | Controlled fixture, Local generation | The isolated paired test scored 4/4 in both arms. |
| [57](https://openontograph.org/research/strategy-audit/#strategy-57) | Batch cross-store reference lookups | Controlled fixture, Local generation | The isolated test scored 4/4 in both arms. The combined candidate with MongoDB normalization fell from 27.12% to 25.52% macro on DataAgentBench. |
| [58](https://openontograph.org/research/strategy-audit/#strategy-58) | Shorten the glossary and retry after a compilation error on Spider | Local generation | Results went from 39/60 to 43/60 with 59.8% fewer prompt tokens. The uncertainty interval for the accuracy change included zero. |
| [59](https://openontograph.org/research/strategy-audit/#strategy-59) | Add explicit JOIN and count instructions on Spider | Local generation | Both arms scored 29/39, with two gains, two losses and 25.3% more tokens. |

[DataAgentBench studies](https://openontograph.org/research/dataagentbench/)

## Scope and supervision

These results include historical traces, controlled fixtures, fresh local generation and live comparisons. The 12 RC5 cases had been seen during development. The planned holdout enrolled 0 of 8 unseen database families. The 350/410 strict first-SQL promotion target remains unverified. Fabrizio Degni made the experimental and publication decisions and directly supervised each phase.
