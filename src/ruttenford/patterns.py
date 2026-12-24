"""Exploratory search for wording that many responses share, without saying what to look for.

Looking at thousands of phrases and reporting the most frequent ones overstates them: the winners
are partly lucky. So the responses are split at random. One half proposes candidates. The other
half, which played no part in choosing them, measures them. Intervals are widened for the number
of patterns reported in the group (Bonferroni).
"""

from __future__ import annotations

import functools
import random
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from typing import Any

from .stats import exact_interval

MIN_RESPONSES = 20
KINDS = {"opening": 5, "name": 10, "phrase": 10, "word": 10}
LONGEST = 8
_TOKEN = re.compile(r"\d+(?:[:.,]\d+)*|[^\W\d_]+(?:['’ʻ-][^\W\d_]+)*")

# Function words, so that "of the" is not a finding. English, Portuguese, Spanish, French, German.
_COMMON = frozenset(
    """a about after all also am an and any are as at be because been before being but by can could did do
    does down each even every for from had has have he her here hers him his how i if in into is it its
    just like may me more most my no not now of off on once one only or other our out over own s same
    she should so some such t than that the their them then there these they this those through to too
    under until up us very was we were what when where which while who why will with would you your à ao
    aos até com como da das de dela dele dos e é ela ele em entre era essa esse esta este eu foi há isso
    já mais mas na nas não nos o os ou para pela pelo por que quem se sem ser seu sua suas são também um
    uma al con del el ella en es la las lo los más muy pero sin sobre su sus una unos y ya au aux avec
    ce ces dans des du elle est et il ils je le les leur ne nous pas plus pour qui sa ses son sont sur
    un une vous aber als auch auf aus bei bin dem den der die durch ein eine einem einen einer er für
    hat ich ihr im ist mit nach nicht noch nur oder sich sie sind und uns vom von vor war wie wir zu zum
    zur""".split()
)

Tokens = tuple[str, ...]
Gram = tuple[str, ...]


@functools.lru_cache(maxsize=100_000)
def _tokens(text: str) -> tuple[str, ...]:
    return tuple(t.replace("’", "'").casefold() for t in _TOKEN.findall(text))


def _starts_sentence(text: str, at: int) -> bool:
    while at > 0 and text[at - 1] in " \t\"'“”‘’*_#>(":
        at -= 1
    return at == 0 or text[at - 1] in ".!?:…\n"


@functools.lru_cache(maxsize=100_000)
def _names(text: str) -> dict[str, str]:
    """Runs of capitalized words, from comparison form to the way they were written.

    A single capitalized word counts only inside a sentence.
    """
    found: dict[str, str] = {}
    run: list[re.Match[str]] = []

    def close() -> None:
        while run and run[0][0].casefold() in _COMMON:
            run.pop(0)
        if len(run) > 1 or (run and not _starts_sentence(text, run[0].start())):
            written = " ".join(m[0] for m in run)
            found.setdefault(written.casefold(), written)
        run.clear()

    for m in _TOKEN.finditer(text):
        if run and text[run[-1].end() : m.start()] != " ":
            close()
        if m[0][0].isupper() and m[0] != "I":
            run.append(m)
        else:
            close()
    close()
    return found


def _frequent_grams(documents: Sequence[Tokens], least: int) -> dict[Gram, set[int]]:
    """Every run of 1 to 8 words found in at least `least` documents, with those documents.

    A run can only be frequent if both of its shorter halves are, so rare ones are never expanded.
    """
    frequent: dict[Gram, set[int]] = {}
    previous: dict[Gram, set[int]] = {(): set()}
    for size in range(1, LONGEST + 1):
        where: dict[Gram, set[int]] = {}
        for d, tokens in enumerate(documents):
            for i in range(len(tokens) - size + 1):
                gram = tuple(tokens[i : i + size])
                if gram[1:] in previous and gram[:-1] in previous:
                    where.setdefault(gram, set()).add(d)
        previous = {g: docs for g, docs in where.items() if len(docs) >= least}
        if not previous:
            break
        frequent |= previous
    return frequent


def _contains(outer: Sequence[str], inner: Sequence[str]) -> bool:
    size = len(inner)
    return any(tuple(outer[i : i + size]) == tuple(inner) for i in range(len(outer) - size + 1))


def _same_responses(a: set[int], b: set[int]) -> bool:
    return len(a & b) >= 0.8 * len(a | b)


def _not_repeating(
    listed: Sequence[tuple[Gram, set[int]]], candidates: Iterable[tuple[Gram, set[int]]]
) -> list[tuple[Gram, set[int]]]:
    """Leave out what an entry already listed says about nearly the same responses."""
    return [
        (gram, docs)
        for gram, docs in candidates
        if not any(
            (_contains(other, gram) or _contains(gram, other)) and _same_responses(docs, where)
            for other, where in listed
        )
    ]


def _pick(candidates: Iterable[tuple[Gram, set[int]]], most: int) -> list[Gram]:
    """Most widespread first, longer first on ties, skipping near copies of what was picked."""
    picked: list[tuple[Gram, set[int]]] = []
    for gram, docs in sorted(candidates, key=lambda c: (-len(c[1]), -len(c[0]), c[0])):
        copies = (
            i
            for i, (other, where) in enumerate(picked)
            if set(gram) & set(other) - _COMMON and _same_responses(docs, where)
        )
        twin = next(copies, None)
        if twin is None:
            picked.append((gram, docs))
        elif _contains(gram, picked[twin][0]):
            picked[twin] = (gram, docs)  # The longer form says more and covers nearly the same responses.
        if len(picked) > 4 * most:
            break
    return [gram for gram, _ in picked[:most]]


def find_patterns(texts: Sequence[str], prompt: str = "", level: float = 0.95, seed: int = 0) -> dict[str, Any]:
    """Openings, names, phrases and words shared by many of `texts`, measured on held-out responses."""
    n = len(texts)
    if n < MIN_RESPONSES:
        return {"found": [], "searched": 0, "measured": 0, "too_few": True}
    order = list(range(n))
    random.Random(seed).shuffle(order)
    search, measure = order[: n // 2], order[n // 2 :]
    least = max(3, round(0.1 * len(search)))

    tokens = [_tokens(text) for text in texts]
    names = [_names(text) for text in texts]
    asked = _tokens(prompt)
    asked_text = " ".join(asked)

    grams = _frequent_grams([tokens[i] for i in search], least)
    phrases = [
        (g, docs)
        for g, docs in grams.items()
        if g[0] not in _COMMON and g[-1] not in _COMMON and (len(g) > 1 or len(g[0]) > 3) and not _contains(asked, g)
    ]
    openings: dict[Gram, set[int]] = {}
    for d, i in enumerate(search):
        for size in range(3, LONGEST + 1):
            if len(tokens[i]) >= size:
                openings.setdefault(tuple(tokens[i][:size]), set()).add(d)
    openings = {g: docs for g, docs in openings.items() if len(docs) >= least}
    name_docs: dict[Gram, set[int]] = {}
    spelling: Counter[tuple[str, str]] = Counter()
    for d, i in enumerate(search):
        for folded, written in names[i].items():
            spelling[folded, written] += 1
            if folded not in asked_text:
                name_docs.setdefault((folded,), set()).add(d)
    name_docs = {g: docs for g, docs in name_docs.items() if len(docs) >= least}
    chosen_names = _pick(name_docs.items(), KINDS["name"])
    inside_names = {_tokens(g[0]) for g in chosen_names}
    phrases = [(g, d) for g, d in phrases if not any(_contains(name, g) for name in inside_names)]

    chosen_openings = _pick(openings.items(), KINDS["opening"])
    phrases = _not_repeating([(g, openings[g]) for g in chosen_openings], phrases)
    longer = {g: d for g, d in phrases if len(g) > 1}
    chosen_phrases = _pick(longer.items(), KINDS["phrase"])
    words = _not_repeating([(g, longer[g]) for g in chosen_phrases], [(g, d) for g, d in phrases if len(g) == 1])

    chosen = [
        *(("opening", g) for g in chosen_openings),
        *(("name", g) for g in chosen_names),
        *(("phrase", g) for g in chosen_phrases),
        *(("word", g) for g in _pick(words, KINDS["word"])),
    ]
    found: list[dict[str, Any]] = []
    corrected = 1 - (1 - level) / max(1, len(chosen))
    for kind, gram in chosen:
        hits = [i for i in range(n) if _has(kind, gram, tokens[i], names[i])]
        held_out = set(measure)
        k = sum(i in held_out for i in hits)
        written = gram[0] if kind == "name" else " ".join(gram)
        if kind == "name":
            written = max((w for f, w in spelling if f == gram[0]), key=lambda w: spelling[gram[0], w])
        found.append(
            {
                "kind": kind,
                "text": written,
                "count": k,
                "n": len(measure),
                "share": k / len(measure),
                "ci": exact_interval(k, len(measure), corrected),
                "responses": hits,
                "gram": list(gram),
            }
        )
    found.sort(key=lambda f: f["share"], reverse=True)
    return {
        "found": found,
        "searched": len(phrases) + len(openings) + len(name_docs),
        "measured": len(measure),
        "too_few": False,
    }


def _has(kind: str, gram: Gram, tokens: Tokens, names: dict[str, str]) -> bool:
    if kind == "name":
        return gram[0] in names
    if kind == "opening":
        return tuple(tokens[: len(gram)]) == gram
    return _contains(tokens, gram)


def share_elsewhere(pattern: dict[str, Any], texts: Sequence[str]) -> float | None:
    """How often other responses, such as other models on the same prompt, contain the pattern."""
    if not texts:
        return None
    gram = tuple(pattern["gram"])
    hits = 0
    for text in texts:
        hits += _has(pattern["kind"], gram, _tokens(text), _names(text))
    return hits / len(texts)
