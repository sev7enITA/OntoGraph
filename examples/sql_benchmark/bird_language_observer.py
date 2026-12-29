# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Observe the language of a database request with versioned lexical evidence."""

from collections import Counter
from dataclasses import dataclass
import re
import unicodedata

from ontograph.model import digest

from .bird_intent_language import _QUOTED


# Cue lists describe ordinary query phrasing. Schema terms and values do not belong here.
_WORD_CUES = {
    "en": frozenset("after already among and are assign before between both count each every excluding "
                    "for has have how include is keep list missing not of only return rows show sorted "
                    "the then was were what where which whose with without".split()),
    "it": frozenset("accanto aggiorna aggiungi ancora assegnati attualmente calcola ciascun ciascuna "
                    "ciascuno confronta dalla dalle dallo dal dei degli del della delle dello dopo elenca "
                    "escludendo gli includi incluso mancanti mostra negli nel nella nelle nello ogni oppure "
                    "per quali quale quante quanti restituisci rimangono senza siano soltanto tutte tutti".split()),
    "fr": frozenset("affichez après auprès aucun aux avant avec ayant chaque combien comparez dans depuis "
                    "des donnez dont du énumérez et gardez incluez lesquels listez montrez où pour puis "
                    "quelles quels restent sans seulement soit sont toutes triez uniquement veuillez".split()),
    "es": frozenset("además agrega agrupa antes cuántas cuántos cuáles cuantos cuantas cuales cuenta del "
                    "después devuelve devuélveme enumera excluye filtra incluye incluyendo muestra "
                    "muéstrame muestrame ordena resultan según siguen sin solicita".split()),
    "de": frozenset("alle aus ausschließlich ausgegeben ausgenommen aufsteigend absteigend bis davon der "
                    "des dessen danach dazu diese dokumentiere für geben gehören gib jeweils "
                    "mindestens nach nenne ohne seit sortiere sollen und vergleiche vor während welche "
                    "welcher welches wenn wobei wurden zähle zaehle zeig zeige zum zur zusammen".split()),
}
_PHRASE_CUES = {
    "en": ("as of", "for each", "how many", "on or after", "out of", "the number of", "together with",
           "count the", "list the", "return the", "show the"),
    "it": ("a partire", "il numero di", "in base a", "numero di", "per ogni", "quanto vale",
           "mostra il", "mostra la", "elenca le", "prima del", "prima della", "quali sono", "restituisci il"),
    "fr": ("à partir", "en fonction de", "est ce que", "le nombre de", "par rapport", "pour chaque",
           "affichez le", "comparez le", "comparez les", "donnez le", "donnez la", "donnez les",
           "gardez les", "ignorez les", "montrez le", "pour la", "pour le", "pour les"),
    "es": ("a partir del", "al menos", "cuántos hay", "dame el", "de los cuales", "devuelve el",
           "devuelve las", "devuelve los", "el número de", "muestra el", "muestra los", "sin contar"),
    "de": ("aus der", "für jeden", "für jede", "geben sie", "gib die", "gib mir", "in der", "mit den",
           "mit dem", "wie viele", "zum zeitpunkt", "zeige alle", "zeige die"),
}
# Terms are observable but deliberately contribute no sentence-level evidence.
_TERM_CUES = {
    "en": ("created date", "delivery date", "gross revenue", "net revenue", "shipping region"),
    "it": ("data di consegna", "regione di spedizione", "regione di residenza", "ricavi lordi", "ricavi netti"),
    "fr": ("chiffre d’affaires", "date de livraison", "région de livraison", "région de résidence"),
    "es": ("fecha de creación", "fecha de entrega", "ingresos netos", "minutos facturables", "región de envío"),
    "de": ("erstellungsdatum", "lieferdatum", "nettoumsatz", "versandregion", "abrechenbare minuten"),
}
_PROFILE = "request-lexical-v2"
_MAX_CHARS = 32_768
_MIN_WORDS = 3
_MIN_DISTINCT_CUES = 2
_MIN_MARGIN = 2
_MIN_COVERAGE_DENOMINATOR = 6
_MAX_SINGLE_PHRASE_WORDS = 9
_MAX_SEGMENT_GAP = 3
_HIGH_CONFIDENCE_CUES = 4
_UNPROFILED_SCRIPT_LETTERS = 3
_WORD_WEIGHT = 1
_PHRASE_WEIGHT = 3
_WORD = re.compile(r"[^\W\d_]+(?:[\u0300-\u036f]+[^\W\d_]*)*")
_JOINER = re.compile(r"[\s'’\-]+\Z")
_PROTECTED = re.compile(
    r"(?:" + _QUOTED.pattern + r")|`+[^`\n]*`+|"
    r"(?:https?://|www\.)[^\s<>]+|"
    r"(?<![\w@])[\w.+-]+@[\w.-]+\.[\w-]+|"
    r"\b[0-9A-Fa-f]{8}-(?:[0-9A-Fa-f]{4}-){3}[0-9A-Fa-f]{12}\b|"
    r"\b[A-Za-z][\w-]*:[\w.-]+|"
    r"\b(?:[a-z]+[A-Z][A-Za-z0-9]*|[A-Z][a-z]+[A-Z][A-Za-z0-9]*)\b|"
    r"\b\w+(?:[._]\w+)+\b|\b[A-Z]{1,8}[-/]\d[\w/-]*\b|"
    r"(?<!\w)[+-]?\d+(?:[.,:/-]\d+)*(?!\w)|"
    r"""(?<!\w)['‘][\s\S]*\Z|["«“`][\s\S]*\Z"""
)


def _fold(word):
    return unicodedata.normalize("NFC", word.casefold())


@dataclass(frozen=True)
class _Cue:
    language: str
    phrase: tuple[str, ...]
    weight: int


@dataclass(frozen=True)
class _Hit:
    cue: _Cue
    start: int
    end: int
    token_start: int
    token_end: int


def _index(word_cues, phrase_cues):
    definitions = {}
    for language, terms in phrase_cues.items():
        words = word_cues.get(language, ())
        phrases = {(_fold(word),) for word in words}
        phrases.update(tuple(_fold(token) for token in _WORD.findall(phrase))
                       for phrase in terms)
        for phrase in phrases:
            definitions.setdefault(phrase, []).append(language)
    index = {}
    for phrase, languages in definitions.items():
        if len(languages) == 1:
            weight = _WORD_WEIGHT if len(phrase) == 1 else _PHRASE_WEIGHT
            index.setdefault(phrase[0], []).append(_Cue(languages[0], phrase, weight))
    return {start: sorted(cues, key=lambda cue: (-len(cue.phrase), cue.phrase)) for start, cues in index.items()}


_CUES = _index(_WORD_CUES, _PHRASE_CUES)
_TERMS = _index({}, _TERM_CUES)
_PROFILE_SHA256 = digest({"id": _PROFILE, "unicode_version": unicodedata.unidata_version,
                          "word_cues": {tag: sorted(words) for tag, words in _WORD_CUES.items()},
                          "phrase_cues": _PHRASE_CUES, "term_cues": _TERM_CUES, "weights": [_WORD_WEIGHT, _PHRASE_WEIGHT],
                          "thresholds": [_MAX_CHARS, _MIN_WORDS, _MIN_DISTINCT_CUES, _MIN_MARGIN,
                                         _MIN_COVERAGE_DENOMINATOR, _MAX_SINGLE_PHRASE_WORDS, _MAX_SEGMENT_GAP,
                                         _HIGH_CONFIDENCE_CUES, _UNPROFILED_SCRIPT_LETTERS],
                          "protected": _PROTECTED.pattern, "tokenizer": _WORD.pattern, "joiner": _JOINER.pattern})


def _unprotected_tokens(text):
    protected = iter(_PROTECTED.finditer(text))
    current = next(protected, None)
    for token in _WORD.finditer(text):
        while current is not None and current.end() <= token.start():
            current = next(protected, None)
        if current is None or token.end() <= current.start():
            yield token


def _hits(text, tokens, index):
    words = tuple(_fold(token[0]) for token in tokens)
    start = 0
    while start < len(words):
        for cue in index.get(words[start], ()):
            end = start + len(cue.phrase)
            if (words[start:end] == cue.phrase
                    and all(_JOINER.fullmatch(text[tokens[i - 1].end():tokens[i].start()])
                            for i in range(start + 1, end))):
                yield _Hit(cue, tokens[start].start(), tokens[end - 1].end(), start, end)
                start = end
                break
        else:
            start += 1


def _distinct_hits(hits):
    return tuple({hit.cue.phrase: hit for hit in reversed(hits)}.values())


def _segments(hits):
    runs = []
    for hit in hits:
        if (not runs or runs[-1][-1].cue.language != hit.cue.language
                or hit.token_start - runs[-1][-1].token_end > _MAX_SEGMENT_GAP):
            runs.append([])
        runs[-1].append(hit)
    segments = []
    for run in runs:
        distinct = _distinct_hits(run)
        if len(distinct) >= _MIN_DISTINCT_CUES or any(hit.cue.weight == _PHRASE_WEIGHT for hit in distinct):
            segments.append({"language": run[0].cue.language, "span": [run[0].start, run[-1].end],
                             "score": sum(hit.cue.weight for hit in distinct), "distinct_cues": len(distinct)})
    return segments


def observe_request_language(text):
    """Report lexical confidence; the score is not a calibrated probability.

    Spans are offsets in the original Python string. They bound the evidence,
    without assigning a language to every token between matching cues.
    """
    observation = {"profile": _PROFILE, "profile_sha256": _PROFILE_SHA256, "mode": "shadow",
                   "language": "und", "status": "uncertain", "confidence": "low",
                   "score_kind": "heuristic", "candidates": [], "segments": [], "term_spans": [],
                   "evidence": [], "margin": 0}
    if len(text) > _MAX_CHARS:
        return {**observation, "reason": "input_too_long"}
    tokens = tuple(_unprotected_tokens(text))
    word_count = len(tokens)
    hits = tuple(_hits(text, tokens, _CUES))
    term_spans = [{"language": hit.cue.language, "span": [hit.start, hit.end]}
                  for hit in _hits(text, tokens, _TERMS)]
    distinct = sorted(_distinct_hits(hits), key=lambda hit: hit.start)
    scores = Counter()
    coverage = Counter()
    for hit in distinct:
        scores[hit.cue.language] += hit.cue.weight
    for hit in hits:
        coverage[hit.cue.language] += hit.token_end - hit.token_start
    ranking = sorted(scores, key=lambda language: (-scores[language], language))
    segments = _segments(hits)
    observation.update(words=word_count, segments=segments, term_spans=term_spans,
                       candidates=[{"language": language, "score": scores[language],
                                    "matched_words": coverage[language]} for language in ranking],
                       evidence=[{"language": hit.cue.language, "span": [hit.start, hit.end],
                                  "kind": "phrase" if hit.cue.weight == _PHRASE_WEIGHT else "word",
                                  "weight": hit.cue.weight} for hit in distinct])
    if not ranking or word_count < _MIN_WORDS:
        return {**observation, "reason": "insufficient_text" if word_count < _MIN_WORDS else "no_supported_cues"}

    leader = ranking[0]
    margin = scores[leader] - (scores[ranking[1]] if len(ranking) > 1 else 0)
    observation["margin"] = margin
    languages = {segment["language"] for segment in segments}
    if len(languages) > 1:
        return {**observation, "status": "mixed", "language": "mul", "confidence": "medium",
                "reason": "distinct_language_segments"}

    foreign_letters = sum(char.isalpha() and "LATIN" not in unicodedata.name(char, "")
                          for token in tokens for char in token[0])
    distinct_leader = sum(hit.cue.language == leader for hit in distinct)
    strong_phrase = (word_count <= _MAX_SINGLE_PHRASE_WORDS and len(ranking) == 1
                     and any(hit.cue.weight == _PHRASE_WEIGHT for hit in distinct))
    enough_markers = distinct_leader >= _MIN_DISTINCT_CUES or strong_phrase
    if foreign_letters >= _UNPROFILED_SCRIPT_LETTERS:
        reason = "unprofiled_script"
    elif margin < _MIN_MARGIN and len(ranking) > 1:
        reason = "competing_evidence"
    elif not enough_markers or coverage[leader] * _MIN_COVERAGE_DENOMINATOR < word_count:
        reason = "insufficient_support"
    else:
        return {**observation, "language": leader, "status": "identified",
                "confidence": "high" if distinct_leader >= _HIGH_CONFIDENCE_CUES and margin >= _HIGH_CONFIDENCE_CUES else "medium",
                "reason": "consistent_lexical_evidence"}
    return {**observation, "reason": reason}
