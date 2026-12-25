import json
import zipfile
from pathlib import Path

import pytest

from rottenford.cli import main
from rottenford.store import Appender, DataError, Sample, import_inspect, import_jsonl, load, only_run, spent, write_new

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


def test_import_inspect_eval_file(tmp_path):
    """The same for the binary format: two questions, three epochs."""
    log = DATA / "inspect_log.eval"
    samples = import_inspect(log)
    assert [(s.prompt_id, s.index, s.text) for s in samples] == [
        ("cap", 0, "80"),
        ("cap", 1, "Paris"),
        ("cap", 2, "Lyon"),
        ("farm", 0, "40"),
        ("farm", 1, "80"),
        ("farm", 2, "Paris"),
    ]
    assert samples[3].expect == ["40"] and samples[3].prompt == "How many pairs of legs?"
    assert main(["import", str(log), "-o", str(tmp_path / "out.jsonl")]) == 0  # The suffix is enough.
    assert load(tmp_path / "out.jsonl") == samples


def test_import_inspect_run_that_was_cut_short(tmp_path):
    """Without a header the start record says which model it was."""
    log = tmp_path / "x.eval"
    messages = [
        {"role": "system", "content": "Be brief"},
        {"role": "user", "content": [{"type": "text", "text": "Hi"}]},
    ]
    sample = {"id": 1, "epoch": 1, "input": messages, "output": {"completion": "Hello"}}
    with zipfile.ZipFile(log, "w") as z:
        z.writestr("_journal/start.json", json.dumps({"eval": {"model": "m"}}))
        z.writestr("samples/1_epoch_1.json", json.dumps(sample))
    [one] = import_inspect(log)
    assert (one.model_id, one.prompt, one.text) == ("m", "Hi", "Hello")


@pytest.mark.parametrize("name", ["missing.eval", "text.eval", "missing.json"])
def test_import_inspect_reports_a_bad_file(tmp_path, name):
    if name == "text.eval":
        (tmp_path / name).write_text("not a zip")
    with pytest.raises(DataError, match="no such file" if "missing" in name else "not an Inspect log"):
        import_inspect(tmp_path / name)


def test_damaged_input_is_explained(tmp_path):
    whole = (DATA / "inspect_log.eval").read_bytes()
    middle = whole.index(b"samples/") + 40
    damaged, odd, folder = tmp_path / "d.eval", tmp_path / "o.json", tmp_path / "f.jsonl"
    damaged.write_bytes(whole[:middle] + b"\0" * 40 + whole[middle + 40 :])
    odd.write_text(json.dumps({"eval": {"model": "m"}, "samples": [{"output": "text"}]}))
    folder.mkdir()
    for read, file, message in (
        (import_inspect, damaged, "damaged"),
        (import_inspect, odd, "not an Inspect log"),
        (import_jsonl, folder, "directory|denied"),
        (load, folder, "directory|denied"),
    ):
        with pytest.raises(DataError, match=f"(?i){message}"):
            read(file)


def test_a_row_edited_by_hand(tmp_path):
    file = tmp_path / "x.jsonl"
    file.write_text('{"prompt_id": "p", "model_id": "m", "index": 0, "text": null, "expect": null}\n')
    assert load(file) == [Sample("p", "m", 0)]
    file.write_text('{"prompt_id": "p", "model_id": "m", "index": 0, "text": 7}\n')
    with pytest.raises(DataError, match=r"x\.jsonl:1: text must be a string"):
        load(file)


def test_foreign_file_gets_a_hint(tmp_path):
    file = tmp_path / "x.jsonl"
    file.write_text('{"text": "a"}\n')
    with pytest.raises(DataError, match="rottenford import"):
        load(file)


def test_import_refuses_two_questions_under_one_id(tmp_path):
    source = tmp_path / "in.jsonl"
    source.write_text('{"text": "4", "q": 1, "gold": 4}\n{"text": "5", "q": 2, "gold": 5}\n')
    with pytest.raises(DataError, match="--prompt-field"):
        import_jsonl(source, expect="gold")
    assert len({s.prompt_id for s in import_jsonl(source, prompt="q", expect="gold")}) == 2


def test_import_notices_a_mistyped_field_and_a_broken_line(tmp_path):
    source = tmp_path / "in.jsonl"
    source.write_text('{"out": {"text": "4"}, "gold": ""}\n')
    for wrong in ({"text": "out.txt"}, {"text": "out.text", "expect": "glod"}, {"text": "out.text", "stop": "why"}):
        with pytest.raises(DataError, match="no field"):
            import_jsonl(source, **wrong)
    assert import_jsonl(source, "out.text", expect="gold")[0].expect == [], "an empty key is no key"
    source.write_text('{"text": "4"}\n{"text": "5"')
    with pytest.raises(DataError, match="not valid JSON"):
        import_jsonl(source)


def test_half_an_emoji_does_not_lose_the_file(tmp_path):
    source = tmp_path / "in.jsonl"
    source.write_text('{"text": "ok \\ud83d"}\n')
    write_new(tmp_path / "out.jsonl", import_jsonl(source))
    assert load(tmp_path / "out.jsonl")[0].text == "ok ?"


def test_one_run_at_a_time(tmp_path):
    out = tmp_path / "r.jsonl"
    with only_run(out), pytest.raises(DataError, match="another run"), only_run(out):
        pass
    with only_run(out):
        pass
