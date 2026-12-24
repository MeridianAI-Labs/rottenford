import json
from pathlib import Path

import pytest

from hundredfold.store import Appender, DataError, Sample, import_inspect, import_jsonl, load, spent, write_new

DATA = Path(__file__).parent / "data"


def test_round_trip_and_crash_recovery(tmp_path):
    file = tmp_path / "r.jsonl"
    out = Appender(file)
    out.write(Sample("p", "m", 0, text="olá\u2028", cost_usd=0.5))
    out.write(Sample("p", "m", 1, status="error", error="boom", cost_usd=0.25))
    out.close()
    with file.open("a") as f:
        f.write('{"prompt_id": "p", "model_')  # The process died here.
    assert [s.text for s in load(file)] == ["olá\u2028", ""]
    out = Appender(file)
    out.write(Sample("p", "m", 1, text="second try", cost_usd=0.25))
    out.close()
    assert [(s.index, s.status, s.text) for s in load(file)] == [(0, "ok", "olá\u2028"), (1, "ok", "second try")]
    assert spent(file) == 1.0, "failed attempts still count as money"


def test_a_complete_last_line_without_newline_is_kept(tmp_path):
    file = tmp_path / "r.jsonl"
    file.write_text(Sample("p", "m", 0, text="a").to_json())
    out = Appender(file)
    out.write(Sample("p", "m", 1, text="b"))
    out.close()
    assert [s.text for s in load(file)] == ["a", "b"]


def test_corruption_in_the_middle_is_an_error(tmp_path):
    file = tmp_path / "r.jsonl"
    file.write_text('{"broken\n' + Sample("p", "m", 0).to_json() + "\n")
    with pytest.raises(DataError, match=r"r\.jsonl:1"):
        load(file)
    file.write_text('{"broken\n')
    with pytest.raises(DataError):
        load(file)


def test_a_success_is_never_replaced(tmp_path):
    file = tmp_path / "r.jsonl"
    rows = [Sample("p", "m", 0, text="first"), Sample("p", "m", 0, text="again"), Sample("p", "m", 0, status="error")]
    file.write_text("".join(r.to_json() + "\n" for r in rows))
    assert [s.text for s in load(file)] == ["first"]


def test_import_jsonl(tmp_path):
    source = tmp_path / "in.jsonl"
    rows = [
        {"out": {"text": "3"}, "llm": "a", "q": 7, "gold": 3, "why": "stop"},
        {"out": {"text": "2"}, "llm": "a", "q": 7, "gold": 3, "why": "length"},
        {"out": {"text": None}, "llm": "b", "q": 7, "gold": 3, "why": "stop"},
    ]
    source.write_text("\n".join(map(json.dumps, rows)))
    samples = import_jsonl(source, "out.text", "llm", "q", "gold", "why")
    assert [s.key for s in samples] == [("7", "a", 0), ("7", "a", 1), ("7", "b", 0)]
    assert samples[0].expect == ["3"] and samples[1].stop_reason == "length" and samples[2].text == ""
    with pytest.raises(DataError, match="no field 'text'"):
        import_jsonl(source)
    with pytest.raises(DataError, match="--model-field"):
        import_jsonl(source, "out.text", "nope")
    write_new(tmp_path / "new.jsonl", samples)
    assert load(tmp_path / "new.jsonl") == samples
    with pytest.raises(DataError, match="already exists"):
        write_new(tmp_path / "new.jsonl", samples)


def test_import_inspect_log():
    """The fixture is a real log, written by Inspect with its offline mock model."""
    samples = import_inspect(DATA / "inspect_log.json")
    assert len(samples) == 12 and {s.group for s in samples} == {("a", "mockllm/model"), ("b", "mockllm/model")}
    assert sorted({s.text for s in samples}) == ["City 0", "City 1", "City 2"]
    assert samples[0].prompt == "Name a city" and samples[0].expect == ["City"] and samples[0].stop_reason == "stop"
    with pytest.raises(DataError, match="Inspect"):
        import_inspect(DATA / "stories_expected.json")


def test_foreign_file_gets_a_hint(tmp_path):
    file = tmp_path / "x.jsonl"
    file.write_text('{"text": "a"}\n')
    with pytest.raises(DataError, match="hundredfold import"):
        load(file)
