# OnToGraPh 1.0.0rc9

[简体中文](README.zh-Hans.md)

RC9 extends first-SQL language observation to English, Italian, French, Spanish and German. The `request-lexical-v2` profile emits a language, a mixed verdict with supported spans, or an uncertain verdict. It records distinct grammatical cues, their offsets and heuristic confidence. Technical term spans are separate from sentence evidence, and shared cues such as Italian and Spanish `del` stay neutral.

The observer is active in shadow mode on the typed-intent and response-contract paths. It leaves SQL, prompts, tool actions, budget and authorized bindings unchanged. Spanish and German are qualified here for language identification. The paired SQL checks use supplied plans and therefore establish controller compatibility, not autonomous semantic parsing in those languages.

## Offline qualification

The fresh, authored language fixtures include ten requests in each language, ten mixed-language requests and fifteen neutral or out-of-profile controls. An error is a wrong language label or an incorrect set of languages in a mixed verdict. Uncertainty is counted separately. The first-SQL checks replay the same supplied typed plans on a new local database against the preceding shadow-observer build `22c6522`.

| Input group | Language correct | Language errors | Uncertain | SQL passes lost |
| --- | ---: | ---: | ---: | ---: |
| English | 9/10 | 0 | 1 | 0/3 |
| Italian | 9/10 | 0 | 1 | 0/3 |
| French | 9/10 | 0 | 1 | 0/3 |
| Spanish | 9/10 | 0 | 1 | 0/3 |
| German | 9/10 | 0 | 1 | 0/3 |
| Mixed | 10/10 | 0 | 0 | 0/3 |

All 15 neutral and out-of-profile inputs remained uncertain. All 18 paired SQL checks preserved the prompt digest, first submitted SQL, action sequence, result and coin balance. On the existing 72 development utterances, every previously correct language identification was retained. The independent Tencent pilot remains pinned to `6c80c9a`.

## Test the candidate

Clone [the release branch](https://github.com/sev7enITA/OntoGraph/tree/release/1.0.0rc9) or check out the immutable `v1.0.0rc9` tag. The first-SQL adapter is in the source checkout under `examples/sql_benchmark`. The wheel provides the versioned reference engine.

```sh
git clone --branch release/1.0.0rc9 --single-branch https://github.com/sev7enITA/OntoGraph.git
cd OntoGraph
uv sync --group quality
uv run --offline --group quality python -m unittest discover -s tests -p 'test_bird_language_observer*.py'
```

[Observer contract and prior verification](../../research/REQUEST-LANGUAGE-EVIDENCE.md) · [RC9 qualification cases](../../../tests/test_bird_language_observer_rc9.py)
