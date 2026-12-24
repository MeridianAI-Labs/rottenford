"""The story example against numbers computed by the original experiment's own JavaScript.

tests/data/stories_expected.json was written by running the article's measure.mjs and people.mjs on its
stories.json. Nothing in it was produced by this package.
"""

import json
from collections import Counter
from pathlib import Path

import pytest

from hundredfold import stats
from hundredfold.demo import stories
from hundredfold.demo.run import DATA
from hundredfold.store import load

EXPECTED = json.loads((Path(__file__).parent / "data/stories_expected.json").read_text(encoding="utf-8"))
SAMPLES = load(DATA / "stories.jsonl")
BY_KEY = {s.key: s for s in SAMPLES}


def test_every_story_is_read_the_same_way():
    assert len(EXPECTED["rows"]) == len(SAMPLES) == 1325
    # The article's file lists stories by position; indexes are positions within each group.
    different = []
    for prompt, model, i, city, person, hour in EXPECTED["rows"]:
        text = BY_KEY[prompt, model, i].text
        got = (stories.city(text), stories.person(text), stories.hour(text))
        if got != (city, person, hour):
            different.append((prompt, model, i, got, (city, person, hour)))
    assert different == []


@pytest.mark.parametrize("e", EXPECTED["groups"], ids=lambda e: f"{e['prompt']}-{e['model']}")
def test_group_numbers(e):
    texts = [s.text for s in SAMPLES if s.group == (e["prompt"], e["model"])]
    cities = Counter(c for t in texts if (c := stories.city(t)))
    names = Counter(n for t in texts if (n := stories.first_name(t)))
    hours = Counter(h for t in texts if (h := stories.hour(t)))
    n = len(texts)
    assert n == e["n"]
    assert cities.most_common(1) == [(e["top"], e["count"])]
    assert len(cities) == e["cities"]
    assert stats.wilson(e["count"], n) == pytest.approx(e["wilson"], abs=1e-4)
    assert stats.agreement(list(cities.values()), n) == pytest.approx(e["same_city"])
    assert stats.agreement(list(names.values()), n) == pytest.approx(e["same_first_name"])
    assert (list(hours.most_common(1)[0]) if hours else None) == e["hour"]


@pytest.mark.parametrize("e", EXPECTED["lists"], ids=lambda e: f"{e['prompt']}-{e['model']}")
def test_lists(e):
    rows = sorted(
        (s for s in load(DATA / "story_lists.jsonl") if s.group == (e["prompt"], e["model"])),
        key=lambda s: s.index,
    )
    found = [[stories.city(i, e["prompt"] == "batchplain") for i in stories.list_items(s.text)] for s in rows]
    assert [len(set(f) - {None}) for f in found] == e["within"]
    counts = Counter(c for f in found for c in f if c)
    assert sum(len(f) for f in found) == e["n"]
    assert len(counts) == e["cities"]
    assert max(counts.values()) == e["top"]
    assert stats.agreement(list(counts.values()), e["n"]) == pytest.approx(e["same_city"])
