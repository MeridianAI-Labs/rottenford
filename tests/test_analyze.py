import json
import random
import re
from importlib.resources import files

import pytest

from rottenford.analyze import analyze, error_kind
from rottenford.extract import Extractor
from rottenford.gate import FAIL, PASS, UNSETTLED, check
from rottenford.judge import Judge
from rottenford.patterns import find_patterns
from rottenford.render import html, pct, terminal
from rottenford.stats import exact_interval, modal_interval
from rottenford.store import DataError, Sample

WHOLE = Extractor("answer", "whole")


def only(report):
    return report["groups"][0]["fields"]["answer"]


def test_missing_answers_stay_in_the_denominator(make):
    f = only(analyze(make(["a"] * 6 + ["b"] * 2 + ["", ("a", "length")]), [WHOLE]))
    assert f["missing"] == {"empty": 1, "cut off": 1} and f["answered"] == 8
    assert f["top"]["share"] == 0.6 and f["top"]["share_of_answered"] == 0.75
    assert f["top"]["share_if_missing_agree"] == 0.8
    assert f["top"]["ci"] == modal_interval(6, 10)
    assert f["agreement"]["value"] == pytest.approx((30 + 2) / 90)


def test_errors_are_kept_apart_from_non_answers(make):
    texts = ["3"] * 10 + ["2"] * 20 + ["7", "8"] + ["", ("2", "length"), ("no", "refusal")]
    g = analyze(make(texts, expect=["3"]), [WHOLE])["groups"][0]
    e = g["fields"]["answer"]["errors"]
    assert (e["right"], e["wrong"], e["no_answer"]) == (10, 22, 3)
    assert e["rate"]["value"] == pytest.approx(22 / 32) and e["rate"]["ci"] == exact_interval(22, 32)
    assert e["right_of_all"]["value"] == pytest.approx(10 / 35)
    assert [(w["text"], w["count"]) for w in e["wrong_answers"]] == [("2", 20), ("7", 1), ("8", 1)]
    assert e["repeated"] == 20 and e["kind"] == "systematic" and e["top_is_wrong"]
    assert (g["cut_off"], g["refused"]) == (1, 1)


def test_a_group_where_every_request_failed(make):
    lost = make([""] * 6, prompt="lost", expect=["3"], status="error")
    report = analyze(lost + make(["3"] * 20, prompt="fine", expect=["3"]), [WHOLE])
    assert report["groups"][0]["fields"]["answer"]["errors"]["vote"]["curve"] == []
    (overall,) = report["overall"]
    assert overall["vote"]["prompts"] == 1 and overall["vote"]["curve"][-1]["value"] == 1
    assert "none judged" in terminal(report)


def test_nothing_judged_gives_no_vote(make):
    report = analyze(make([("no", "refusal")] * 20, expect=["3"]), [WHOLE])
    assert "Right answers when" not in terminal(report)


def test_kinds_of_error():
    def kind(counts):
        return error_kind(*modal_interval(max(counts), sum(counts)))

    assert kind([40, 2, 1]) == "systematic"
    assert kind([34, 33, 33]) == "recurring", "three errors that keep coming back are not scattered"
    assert kind([2] + [1] * 60) == "scattered"
    assert kind([2, 1]) == "unsettled"


def test_top_is_wrong_needs_a_clear_winner(make):
    e = only(analyze(make(["2", "2", "3", "3"], expect=["3"]), [WHOLE]))["errors"]
    assert not e["top_is_wrong"]


def test_comparisons_use_the_right_baseline(make):
    samples = []
    for prompt in ("x", "y"):
        for model, answer in (("m1", "a"), ("m2", "b")):
            samples += make([answer] * 30, prompt, model)
    r = analyze(samples, [WHOLE], permutations=99)
    names = [
        tuple((r["groups"][c[k]]["prompt"], r["groups"][c[k]]["model"]) for k in ("baseline", "group"))
        for c in r["comparisons"]
    ]
    assert names == [(("x", "m1"), ("x", "m2")), (("y", "m1"), ("y", "m2"))]
    c = r["comparisons"][0]
    assert c["cross_agreement"] == 0 and c["p"] == 0.01 and c["top"]["difference"] == 0
    r = analyze(samples, [WHOLE], baseline=["x"], permutations=9)
    assert len(r["comparisons"]) == 2
    with pytest.raises(DataError, match="baseline"):
        analyze(samples, [WHOLE], baseline=["nope"])


def test_distinct_answers_are_compared_at_one_size(make):
    r = analyze(make(list("abcdefghij") * 5, model="big") + make(list("abcdefghij"), model="small"), [WHOLE])
    big, small = (g["fields"]["answer"]["distinct"] for g in r["groups"])
    assert big["at_common_size"]["m"] == small["at_common_size"]["m"] == 10
    assert big["at_common_size"]["expected"] < big["seen"] == small["at_common_size"]["expected"] == 10


def test_overall_weighs_prompts_equally(make):
    samples = make(["3"] * 90 + ["2"] * 10, "x", expect=["3"]) + make(["3"] * 5 + ["2"] * 5, "y", expect=["3"])
    (o,) = analyze(samples, [WHOLE])["overall"]
    assert o["prompts"] == 2 and o["error_rate"]["value"] == pytest.approx(0.3)
    assert o["error_rate"]["ci_like_these"] is None


def test_notes_flag_unusual_groups(make):
    samples = make(["a"] * 40, params={"temperature": 0, "seed": 1})
    samples[0].model_returned, samples[1].model_returned = "v1", "v2"
    samples[2].status = "error"
    notes = " ".join(analyze(samples, [WHOLE])["groups"][0]["notes"])
    for word in ("more than one model", "Temperature was 0", "same seed", "1 requests failed"):
        assert word in notes


def test_patterns_find_what_was_planted_and_measure_it_elsewhere():
    rng = random.Random(5)
    words = [f"{a}{b}" for a in "bdfgklmnprst" for b in ("alo", "eri", "umi", "oda", "ist")]

    def text(i):
        body = " ".join(rng.choices(words, k=25))
        return f"{body.capitalize()}. " + ("Then the silver heron landed near Marta Vale. " if i % 2 else "")

    texts = [text(i) for i in range(200)]
    found = find_patterns(texts, "Tell me about a bird")
    best = {f["text"]: f for f in found["found"]}
    assert "silver heron landed near marta vale" in best or "silver heron landed" in " ".join(best)
    name = best["Marta Vale"]
    assert name["kind"] == "name" and name["n"] == 100 and name["ci"][0] < 0.5 < name["ci"][1]
    truth = sum("Marta Vale" in t for t in texts)
    assert len(name["responses"]) == truth == 100


def test_one_habit_is_listed_once():
    texts = [f"Let me check this carefully. The answer has {i} parts" for i in range(60)]
    found = [f["text"] for f in find_patterns(texts)["found"] if "carefully" in f["text"]]
    assert len(found) == 1


def test_patterns_leave_out_the_prompt_and_need_a_sample():
    texts = [f"In the year 2100 there was item{i} and thing{i}" for i in range(60)]
    found = find_patterns(texts, "Write about the year 2100")["found"]
    assert all(f["text"] not in ("year", "2100", "year 2100") for f in found)
    assert find_patterns(texts[:19])["too_few"]


def test_patterns_do_not_overstate_noise():
    """No phrase is planted. The held-out share of what the search picked must not be inflated."""
    rng = random.Random(9)
    words = [f"word{chr(97 + i)}{chr(97 + j)}" for i in range(20) for j in range(20)]
    texts = [" ".join(rng.sample(words, 60)) for _ in range(200)]  # Every word has a true share of 15%.
    found = [f for f in find_patterns(texts)["found"] if f["kind"] == "word"]
    assert len(found) == 10
    assert sum(f["share"] for f in found) / len(found) == pytest.approx(0.15, abs=0.04)
    assert all(f["ci"][0] <= 0.15 <= f["ci"][1] for f in found)


def verdicts(samples, limits, **more):
    return [v.result for v in check(samples, WHOLE, {}, limits, **more)[0]]


def test_gate_has_three_results(make):
    assert verdicts(make(["a"] * 90 + ["b"] * 10), {"max_share": 0.5}) == [FAIL]
    assert verdicts(make(["a"] * 55 + ["b"] * 45), {"max_share": 0.5}) == [UNSETTLED]
    assert verdicts(make(list("abcdefghij") * 10), {"max_share": 0.5}) == [PASS]
    assert verdicts(make(["2"] * 30 + ["3"] * 70, expect=["3"]), {"max_error_rate": 0.1}) == [FAIL]
    assert verdicts(make(["a"] * 90 + ["b"] * 10), {"max_agreement": 0.5}) == [FAIL]


def test_missing_answers_cannot_buy_a_pass(make):
    assert verdicts(make(list("abcdefghij") * 5 + [""] * 50), {"max_share": 0.5}) == [UNSETTLED]
    assert verdicts(make(list("abcdefghij") * 5 + [""] * 50), {"max_share": 0.5}, max_missing=0.6) == [PASS]


def test_gate_splits_the_confidence_level(make):
    samples = make(["a"] * 62 + ["b"] * 38, model="m0")
    assert verdicts(samples, {"max_share": 0.5}) == [FAIL]
    for i in range(1, 20):
        samples += make(list("abcdefghij") * 10, model=f"m{i}")
    found, level = check(samples, WHOLE, {}, {"max_share": 0.5})
    assert level == pytest.approx(1 - 0.1 / 20)
    assert found[0].result == UNSETTLED, "one group in twenty must clear a higher bar"


def test_overall_gate(make):
    samples = make(["2"] * 50 + ["3"] * 50, "x", expect=["3"]) + make(["3"] * 100, "y", expect=["3"])
    assert verdicts(samples, {"max_error_rate": 0.4}, overall=True) == [PASS]
    assert verdicts(samples, {"max_error_rate": 0.1}, overall=True) == [FAIL]
    with pytest.raises(DataError, match="only one prompt"):
        verdicts(samples[:100], {"max_error_rate": 0.4}, overall=True)
    with pytest.raises(DataError, match="no expected answer"):
        verdicts(make(["a"] * 9), {"max_error_rate": 0.4})


def test_overall_gate_says_what_it_left_out(make):
    """A model with one prompt, or a prompt with no answers, must not vanish behind a pass."""
    varied = make(list("abcdefghij") * 10, "x", "ok") + make(list("abcdefghij") * 10, "y", "ok")
    lone = make(["a"] * 100, "x", "lone")
    found = {v.where: v.result for v in check(varied + lone, WHOLE, {}, {"max_share": 0.9}, overall=True)[0]}
    assert found["lone"] == UNSETTLED and found["ok, mean of 2 prompts"] == PASS
    samples = [s for i in range(19) for s in make(list("abcdefghij") * 5, f"p{i}")] + make([""] * 50, "silent")
    assert verdicts(samples, {"max_share": 0.9}, overall=True) == [UNSETTLED]


def test_gate_rarely_fails_a_model_that_is_within_the_limit(make):
    rng = random.Random(4)
    wrong = 0
    for _ in range(200):
        samples = make(["2" if rng.random() < 0.05 else "3" for _ in range(10)], expect=["3"])
        wrong += FAIL in verdicts(samples, {"max_error_rate": 0.05})
    assert wrong / 200 <= 0.05


def test_page_survives_hostile_responses(make):
    evil = "</script><script>alert(1)</script><img src=x onerror=alert(1)> __DATA__ \u2028 <!--"
    r = analyze(make([evil] * 3), [WHOLE], title="<b>&")
    page = html(r)
    assert page.count("<script") == 4 and "<img" not in page and "<title>&lt;b>&amp;</title>" in page
    data = re.search(r'id="data">(.*?)</script>', page, re.S)[1]
    assert json.loads(data)["responses"][0]["text"] == evil
    library = (files("rottenford") / "page/d3.min.js").read_text(encoding="utf-8")
    assert library in page
    ours = page.replace(library, "")  # D3 names its own site and the SVG namespaces, and requests neither.
    assert "http://" not in ours.replace("http://www.w3.org/2000/svg", "") and "https://" not in ours


def test_terminal_summary_mentions_what_matters(make):
    text = terminal(analyze(make(["2"] * 30 + ["3"] * 10 + [""], expect=["3"]), [WHOLE], note="Made up."))
    for part in ("NOTE: Made up.", "systematic", "2 (30 of 30)", "empty 1"):
        assert part in text
    assert terminal(analyze(make([""] * 3), [WHOLE]))


def test_percentages_do_not_round_away_the_difference():
    assert [pct(x) for x in (0, 0.004, 0.5, 0.996, 1)] == ["0%", "<1%", "50%", ">99%", "100%"]
    assert [pct(x) for x in (0.125, 0.375, 0.985)] == ["13%", "38%", "99%"], "the page rounds halves up too"


def test_a_wrong_answer_that_contains_the_right_one_is_flagged(make):
    def notes(texts, expect):
        return " ".join(analyze(make(texts * 30, expect=[expect]), [WHOLE])["groups"][0]["notes"])

    assert "30 of 60 answers marked wrong contain the accepted answer" in notes(
        ["Paris, France", "Lyon", "Paris"], "Paris"
    )
    assert "contain" not in notes(["140", "4.0", "40.5", "400"], "40")


def test_a_verifier_can_split_one_answer(make):
    """The same answer, accepted in some responses and not in others, counts only where it was wrong."""
    samples = [Sample("p", "m", i, text=f"{'good' if i < 6 else 'bad'} 4") for i in range(10)]
    e = Extractor("a", "regex", r"(\d)")
    errors = analyze(samples, [e], judges={"p": Judge(e, verify="regex:good")})["groups"][0]["fields"]["a"]["errors"]
    assert (errors["wrong_answers"][0]["count"], errors["right"], errors["top_is_wrong"]) == (4, 6, False)


def test_two_answer_keys_under_one_prompt_are_refused(make):
    samples = [Sample("p", "m", 0, text="4", expect=["4"]), Sample("p", "m", 1, text="5", expect=["5"])]
    with pytest.raises(DataError, match="more than one question"):
        analyze(samples, [WHOLE])
