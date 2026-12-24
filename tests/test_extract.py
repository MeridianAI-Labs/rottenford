import re

import pytest

from ruttenford.analyze import analyze
from ruttenford.extract import Extractor, parse_option
from ruttenford.judge import Judge
from ruttenford.store import DataError, Sample


def read(extractor, text, stop="stop"):
    return extractor(Sample("p", "m", 0, text=text, stop_reason=stop))


def test_basic_normalization_merges_spelling_not_meaning():
    e = Extractor("answer", "whole")
    keys = {read(e, t).key for t in ("Paris", " paris. ", "“Paris”", "**PARIS**\n")}
    assert keys == {"paris"}
    assert read(e, "Paris, Texas").key != "paris"
    assert read(Extractor("a", "whole", normalize="none"), "Paris.").key == "Paris."


@pytest.mark.parametrize(
    "text,key",
    [
        ("1,200.0", "1200"),
        ("$1200", "1200"),
        ("7.50", "7.5"),
        ("42.", "42"),
        ("-0", "0"),
        ("9.9", "9.9"),
        ("abc.", "abc"),
    ],
)
def test_number_normalization(text, key):
    assert read(Extractor("a", "whole", normalize="number"), text).key == key


def test_every_reason_for_having_no_answer():
    e = Extractor("a", "regex", r"Answer: (\w+)")
    assert read(e, "Answer: yes").key == "yes"
    assert read(e, "It is yes").missing == "wrong format"
    assert read(e, "  ").missing == "empty"
    assert read(e, "Answer: yes", stop="length").missing == "cut off"
    assert read(e, "Answer: yes", stop="refusal").missing == "refused"
    e.allow_cut_off = True
    assert read(e, "Answer: yes", stop="max_tokens").key == "yes"
    e.refusal = re.compile("I can't")
    assert read(e, "I can't. Answer: yes").missing == "refused"


def test_regex_groups():
    assert read(Extractor("a", "regex", r"\d+"), "about 12 of 40").raw == "12"
    assert read(Extractor("a", "regex", r"(\d+) of (?P<value>\d+)"), "about 12 of 40").raw == "40"
    with pytest.raises(DataError, match="value"):
        Extractor("a", "regex", r"(\d+) of (\d+)")
    with pytest.raises(DataError, match="bad pattern"):
        Extractor("a", "regex", "(")


def test_json_inside_prose():
    text = 'Sure {not json}:\n```json\n{"city": {"name": "Oslo"}, "tags": ["a", "b"], "n": 3}\n```'
    assert read(Extractor("a", "json", "city.name"), text).raw == "Oslo"
    assert read(Extractor("a", "json", "tags.1"), text).raw == "b"
    assert read(Extractor("a", "json", "n"), text).raw == "3"
    assert read(Extractor("a", "json", "missing"), text).missing == "wrong format"
    assert read(Extractor("a", "json", "city"), "no json here").missing == "wrong format"


def test_python_function(tmp_path):
    file = tmp_path / "mine.py"
    file.write_text("def last(text):\n    words = text.split()\n    return words[-1] if len(words) > 1 else None\n")
    e = Extractor("a", "python", f"{file}:last")
    assert read(e, "one two").key == "two"
    assert read(e, "one").missing == "wrong format"
    for bad in (f"{file}:nope", "nofile.py:f", "f"):
        with pytest.raises(DataError):
            Extractor("a", "python", bad)


def test_aliases():
    e = Extractor("a", "whole", aliases={"NYC": "New York", "new york city": "New York"})
    assert {read(e, t).key for t in ("nyc", "New York City.", "New York")} == {"new york"}


def test_command_line_form():
    e = parse_option(r"city=regex:in (\w+)=")
    assert (e.name, e.kind, e.spec) == ("city", "regex", r"in (\w+)=")
    e = parse_option("json:a.b")
    assert (e.name, e.kind, e.spec) == ("answer", "json", "a.b")
    assert parse_option("whole").kind == "whole"
    for bad in ("model:read it", "regex", "nonsense:x"):
        with pytest.raises(DataError):
            parse_option(bad)


def test_judges(tmp_path):
    e = Extractor("a", "regex", r"Answer: (.+)", normalize="number")

    def judge(j, text):
        s = Sample("p", "m", 0, text=text)
        return j(e(s), s)

    known = Judge(e, ["1200", "twelve hundred"])
    assert judge(known, "Answer: 1,200") is True
    assert judge(known, "Answer: Twelve hundred.") is True
    assert judge(known, "Answer: 1201") is False
    assert judge(known, "1200") is None, "a response in the wrong format is not a wrong answer"
    pattern = Judge(e, verify=r"regex:Answer: \d+$")
    assert judge(pattern, "Answer: 7") and judge(pattern, "Answer: seven") is False
    file = tmp_path / "v.py"
    file.write_text("def even(answer, text):\n    return int(answer) % 2 == 0\n")
    even = Judge(e, verify=f"python:{file}:even")
    assert judge(even, "Answer: 4") and judge(even, "Answer: 5") is False
    with pytest.raises(DataError, match="verify"):
        Judge(e, verify="maybe")


@pytest.mark.parametrize(
    ("text", "key"),
    [
        ("40 pairs", "40"),
        ("$1,040,000 per month after three months.", "1040000"),
        ("**$240** per year", "240"),
        ("-3 degrees", "-3"),
        ("5.50 dollars", "5.5"),
        ("3 million", "3 million"),
        ("10 p.m.", "10 p.m"),
        ("3 and a half", "3 and a half"),
        ("6 to 8", "6 to 8"),
        ("1/2 cup", "1/2 cup"),
        ("6:40", "6:40"),
        ("4x", "4x"),
        ("March 5", "march 5"),
    ],
)
def test_numbers_lose_their_unit_only_when_the_value_stays(text, key):
    assert read(Extractor("a", "whole", normalize="number"), text).key == key


@pytest.mark.parametrize(
    "text,key",
    [
        ("1e9999999", "1e9999999"),
        ("123456789012345678901234567890", "123456789012345678901234567890"),
        ("0,05", "0,05"),
        ("1,234,567.50", "1234567.5"),
        ("12,34,567", "1234567"),
        ("1 200", "1200"),
        ("NaN", "nan"),
    ],
)
def test_numbers_are_never_guessed_or_rounded(text, key):
    assert Extractor("a", "whole", normalize="number").key(text) == key


def test_aliases_reach_the_answer_key():
    e = Extractor("a", "whole", aliases={"NYC": "New York"})
    judge = Judge(e, ["NYC"])
    samples = [Sample("p", "m", i, text=t) for i, t in enumerate(["New York", "nyc", "Boston"])]
    report = analyze(samples, [e], judges={"p": judge}, targets={"a": "NYC"})
    found = report["groups"][0]["fields"]["a"]
    assert found["errors"]["wrong"] == 1 and found["target"]["count"] == 2
