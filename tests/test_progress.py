"""What a person sees while a run is going."""

import re
from collections import Counter

from rottenford.collect import Outcome
from rottenford.progress import Progress


def test_one_bar_per_model_with_money_and_time():
    p = Progress(Counter({"small": 10, "large-model": 10}), cap=2.0, paid=0.5)
    for i in range(5):
        p.update(Outcome(usd=0.01 * i), "small", ok=i > 0)
    small, large, total = p.lines(seconds=10)
    assert small.count("█") == small.count("░") == 12 and small.endswith("5/10  1 failed")
    assert "█" not in large and large.endswith(" 0/10") and small.index("░") > large.index("░")
    assert "$0.5400 of $2.00" in total and "about 30 s left" in total


def test_time_left_waits_for_evidence_and_ends():
    p = Progress(Counter({"m": 600}), cap=None, paid=0)
    p.update(Outcome(), "m", ok=True)
    assert "left" not in p.lines(1)[-1]
    for _ in range(9):
        p.update(Outcome(), "m", ok=True)
    assert "about 10 min left" in p.lines(10)[-1]
    p.done["m"] = 600
    assert "left" not in p.lines(600)[-1]


def test_many_models_share_a_line():
    p = Progress(Counter({f"m{i}": 5 for i in range(40)}), cap=1, paid=0)
    assert len(p.lines(1)) == 2 and "40 models" in p.lines(1)[0]


def test_a_log_gets_plain_lines(capsys):
    with Progress(Counter({"m": 150}), cap=1, paid=0) as p:
        for _ in range(150):
            p.update(Outcome(), "m", ok=True)
    err = capsys.readouterr().err
    assert re.findall(r"(\d+)/150 done", err) == ["100", "150"] and "\x1b" not in err
