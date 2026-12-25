from pathlib import Path

import pytest

from rottenford.cli import STARTER
from rottenford.collect import plan
from rottenford.store import DataError, Sample
from rottenford.study import PROVIDERS, fingerprint, load_study, read_env

MODEL = '[[model]]\nid = "m"\nmodel = "x"\n'
PROMPT = '[[prompt]]\nid = "p"\ntext = "Hi"\n'


def study(tmp_path, text, name="s.toml"):
    file = tmp_path / name
    file.write_text(text, encoding="utf-8")
    return load_study(file)


def test_starter_file_is_valid(tmp_path):
    s = study(tmp_path, STARTER.format(name="s.toml"))
    assert [p.id for p in s.prompts] == ["city", "product"] and s.prompts[1].expect == ("99242",)
    assert s.extractors[0]._read("347 × 286 is easy.\nAnswer: 99242") == "99242"
    assert s.extractors[0]._read("Oslo") == "Oslo"
    assert s.extractors[0]._read("Let me think.\n\nOslo\n") == "Oslo"
    for text in (
        "**Answer: 99242**",
        "**Answer:** 99242",
        "So it is easy. Answer: 99,242",
        "Sure.\n\nAnswer: 99242.",
        "Answer: 99242\n\nLet me know if you want the steps.",
        "Answer: 99,000 at first sight.\nFinal answer:\n99242\n",
    ):
        assert s.extractors[0](Sample("p", "m", 0, text=text)).key == "99242", text


def test_prompt_sets_from_jsonl_and_csv(tmp_path):
    (tmp_path / "q.jsonl").write_text('{"id": "a", "text": "A?", "expect": [1, "one"]}\n{"text": "B?"}\n')
    s = study(tmp_path, 'prompts = "q.jsonl"\n' + PROMPT + MODEL)
    assert [(p.id, p.expect) for p in s.prompts] == [("p", ()), ("a", ("1", "one")), ("prompt-3", ())]
    assert list(s.judges()) == ["a"]
    (tmp_path / "q.csv").write_text('id,text,expect\na,"A, really?",1\nb,B?,\n')
    s = study(tmp_path, 'prompts = "q.csv"\n' + MODEL)
    assert [(p.text, p.expect) for p in s.prompts] == [("A, really?", ("1",)), ("B?", ())]


@pytest.mark.parametrize(
    "text,message",
    [
        (PROMPT, "at least one"),
        (MODEL + PROMPT + PROMPT, "share a name"),
        (MODEL + PROMPT + "sampels = 3", "unknown setting"),
        ('samples = "3"\n' + MODEL + PROMPT, "wrong type"),
        ("samples = 1\n" + MODEL + PROMPT, "at least 2"),
        (MODEL + 'provider = "anthropic"\n' + PROMPT, "max_tokens"),
        (MODEL + "price = { input = 1 }\n" + PROMPT, "input and output"),
        (MODEL + "params = { n = 5 }\n" + PROMPT, "cannot set n"),
        (MODEL + "params = { max_tokens = -5 }\n" + PROMPT, "max_tokens must be"),
        (MODEL + "params = { max_tokens = true }\n" + PROMPT, "max_tokens must be"),
        (MODEL + PROMPT + '[[extract]]\nregex = "a"\njson = "b"\n', "exactly one"),
        (MODEL + PROMPT + '[[extract]]\nmodel = "Which city?"\nreader = "z"\n', "reader"),
        (MODEL + PROMPT + 'verify = "regex:("\n', "bad pattern"),
        ("not toml", "s.toml"),
    ],
)
def test_mistakes_are_explained(tmp_path, text, message):
    with pytest.raises(DataError, match=message):
        study(tmp_path, text)


def test_a_custom_endpoint_never_gets_the_default_key(tmp_path):
    s = study(tmp_path, MODEL + 'base_url = "http://localhost:1/v1/"\n' + PROMPT)
    assert s.models[0].api_key_env is None and s.models[0].base_url == "http://localhost:1/v1"
    assert study(tmp_path, MODEL + PROMPT).models[0].api_key_env == "OPENAI_API_KEY"


def test_named_providers_need_no_address(tmp_path):
    for name, (url, key) in PROVIDERS.items():
        m = study(tmp_path, MODEL + f'provider = "{name}"\nparams = {{ max_tokens = 9 }}\n' + PROMPT).models[0]
        assert (m.base_url, m.api_key_env) == (url, key)


def test_env_file(tmp_path):
    (tmp_path / ".env").write_text("# mine\nexport A_KEY='one=1'\n\nB_KEY = two\n#C_KEY=no\n")
    assert read_env(tmp_path / ".env") == {"A_KEY": "one=1", "B_KEY": "two"} and read_env(tmp_path / "x") == {}
    (tmp_path / ".env").write_text("A=one # mine\nB='a # b' # mine\nC=\nD= # none\nE=a#b\n")
    assert read_env(tmp_path / ".env") == {"A": "one", "B": "a # b", "E": "a#b"}


def test_fingerprint_follows_the_question_only(tmp_path):
    def of(text):
        s = study(tmp_path, text)
        return fingerprint(s.prompts[0], s.models[0])

    same = of(MODEL + PROMPT)
    assert of(MODEL + "concurrency = 2\nprice = { input = 1, output = 2 }\n" + PROMPT) == same
    assert of(MODEL + PROMPT + 'expect = "x"\n') == same
    assert of(MODEL + "params = { max_tokens = 5 }\n" + PROMPT) != same
    assert of(MODEL + PROMPT + 'system = "Be brief."\n') != same


def test_a_shared_system_prompt_fills_the_gaps(tmp_path):
    own = '[[prompt]]\nid = "own"\ntext = "Hi"\nsystem = "Mine."\n'
    s = study(tmp_path, 'system = "Shared."\n' + PROMPT + own + MODEL)
    assert [p.system for p in s.prompts] == ["Shared.", "Mine."]


@pytest.mark.parametrize("name", ["quiz.toml", "open_question.toml"])
def test_examples_are_valid(name):
    s = load_study(Path(__file__).parent.parent / "examples" / name)
    assert s.prompts and s.models and s.max_usd


def test_a_reader_is_not_asked_the_prompts(tmp_path):
    reader = MODEL.replace('id = "m"', 'id = "reader"\nreader_only = true')
    s = study(tmp_path, MODEL + reader + PROMPT + '[[extract]]\nmodel = "Which city?"\nreader = "reader"\n')
    assert {j.model_id for j in plan(s, tmp_path / "r.jsonl").jobs} == {s.models[0].id}
    with pytest.raises(DataError, match="that answers"):
        study(tmp_path, reader + PROMPT)
