# Request language evidence for the first SQL

The first-SQL dev profile records `p1_language_evidence` in the episode audit state before generation when the typed intent or response-contract profile is used. It runs locally with the Python standard library. The audit never supplies a language to the planner, changes the question or prompt, filters schema fields, spends coins or decides whether to submit SQL.

## Evidence contract

- `identified` names a supported sentence language with enough distinct grammatical cues, minimum coverage and a margin over competing cues. A short query with a distinctive grammatical phrase can also qualify.
- `mixed` (`mul`) records distinct regions of the original request when each has sufficient grammatical evidence for a different supported language. Region bounds enclose the cues. They do not assign a language to every intervening word.
- `uncertain` (`und`) covers short terms, conflicts, low support and out-of-profile text. Unsupported languages may return low or no evidence. The RC9 profile (`request-lexical-v2`) covers Italian, English, French, Spanish and German.
- `term_spans` records separately recognized technical phrases. For example, “Donnez le volume par shipping region” can yield a French sentence and an English term span. An isolated “shipping region” leaves the sentence language uncertain. Neither result authorizes a field by itself.
- Candidate scores, the leading margin and the ordinal confidence band are heuristic. They are not calibrated probabilities. Cues contribute once per distinct form. The profile ID and digest record the dictionaries, normalization patterns and scoring thresholds. Evidence uses half-open Python character offsets into the original request.
- Quoted values, code spans, qualified identifiers, structured codes and numeric literals contribute no language cues. Unclosed quotes protect text through the end of the request. Separate language evidence from data conventions, including decimal separators and the order of day and month.

Semantic interpretation still uses the original spans, scoped catalog bindings and the response contract. A language guess cannot override an exact code or choose between two plausible measures, populations or grains. This patch makes no automatic changes to locale handling, retrieval priority or clarification.

## Comparative design notes

Fable 5.2 High reviewed neutral catalog terms, de-duplication, protected spans, abstention and an exact differential gate. Gemini Carbon High compared lexical schemes, term retrieval and sentence parsing. Its distinction between language evidence and typed mapping informs the next step. Any future resolution must preserve exact values and demonstrate that a proposed mapping satisfies the schema and changes the intended relational operation.

| Reference | What the interface establishes |
| --- | --- |
| [W3C SKOS lexical labels](https://www.w3.org/TR/skos-reference/#labels) | Preferred and alternative terms can carry explicit language tags on a concept. This makes label lookup language-aware. |
| [Wikibase API](https://www.mediawiki.org/wiki/Wikibase/API) | Entity search uses labels and aliases, with a caller-provided language. This parameter is distinct from inferring language from the query. |
| [RDF4J Lucene SAIL](https://rdf4j.org/documentation/programming/lucene/#language-filtering) | The index can be scoped to literals already tagged with configured languages. |
| [QAnswer SPARQL endpoint](https://doc.qanswer.ai/en/docs/users/ai-assistants/ai-task/sparql-endpoint) | A separate natural-language assistant translates the question to SPARQL. Label language and vocabulary retrieval affect the mapping. |
| [MultiSpider](https://arxiv.org/abs/2212.13492) | Multilingual text-to-SQL is evaluated directly on seven languages, including lexical and structural schema-linking challenges. |

The tests use authored local examples and previously exposed development proposals. They establish the stated deterministic contract and compatibility with the same first-SQL decisions. They provide no independent estimate of language coverage on user traffic or evidence for additional languages.

### Original three-language verification

Using the pinned recorded proposals, the control at `6c80c9a` and the observer branch matched the first prompt and response schema, SQL dispatch, actions and coin balance on all 72 development cases. Local PostgreSQL reproduced 52/54 determinate passes with zero passes lost and zero determinate cases without SQL. The 18 ambiguous cases still yielded six SQL submissions and twelve non-emissions. The observer identified 68/72 of these exposed phrases and returned uncertainty for four.

The new synthetic matrix checks 18 monolingual requests, six mixed requests, 19 uncertain inputs and ten cases with protected content. Five new first-SQL controls also verify dispatch, duplicates, NULLs and the original budget. These examples verify implementation behavior and do not estimate traffic accuracy.

The [RC9 qualification](../releases/1.0.0rc9/README.md) records the new five-language checks and paired SQL results.
