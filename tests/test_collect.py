"""Collection against a fake endpoint. No test touches the network."""

import asyncio
import json

import httpx
import pytest

from rottenford.collect import Job, check_ready, collect, plan, plan_labels
from rottenford.extract import Extractor
from rottenford.providers import parse, request
from rottenford.store import DataError, load, spent
from rottenford.study import Model, Prompt, Study

PAID = {"price": (1.0, 10.0), "params": {"max_tokens": 100}}


def model(id="m", provider="openai", **more):
    more = {"params": {}, "price": (0.0, 0.0), **more}
    return Model(id, provider, "real-name", "http://fake/v1", None, **more)


def study(n=10, models=None, prompts=None):
    return Study("s", n, prompts or [Prompt("p", "Name a city.")], models or [model()], [Extractor("a", "whole")])


def reply(text="Oslo", tokens=(5, 2), **more):
    usage = {"prompt_tokens": tokens[0], "completion_tokens": tokens[1]}
    choice = {"message": {"content": text}, "finish_reason": "stop"}
    return httpx.Response(200, json={"model": "real-name-0101", "choices": [choice], "usage": usage, **more})


def go(work, out, handler, cap=None, **more):
    transport = httpx.MockTransport(handler)
    return asyncio.run(collect(work.jobs, out, cap, work.spent_usd, transport=transport, backoff=0, **more))


def test_collects_and_records_everything(tmp_path):
    out = tmp_path / "r.jsonl"
    s = study(5, [model(price=(1.0, 10.0), params={"max_tokens": 100, "temperature": 0.7})])
    result = go(plan(s, out), out, lambda r: reply(), cap=1)
    assert (result.ok, result.failed, result.sent) == (5, 0, 5)
    row = load(out)[0]
    assert (row.model_requested, row.model_returned) == ("real-name", "real-name-0101")
    assert row.params == {"max_tokens": 100, "temperature": 0.7} and row.prompt == "Name a city."
    assert row.cost_usd == pytest.approx((5 * 1 + 2 * 10) / 1e6) and row.at and row.config
    assert result.usd == pytest.approx(5 * row.cost_usd) == pytest.approx(spent(out))


def test_resume_sends_only_what_is_missing(tmp_path):
    out, calls = tmp_path / "r.jsonl", []

    def handler(r):
        calls.append(r)
        return reply()

    go(plan(study(4), out), out, handler)
    again = plan(study(10), out)
    assert (len(again.jobs), again.already) == (6, 4)
    go(again, out, handler)
    assert len(calls) == 10 and len(load(out)) == 10
    assert plan(study(10), out).jobs == []


def test_a_changed_question_is_not_mixed_in(tmp_path):
    out = tmp_path / "r.jsonl"
    go(plan(study(2), out), out, lambda r: reply())
    with pytest.raises(DataError, match="new id"):
        plan(study(4, prompts=[Prompt("p", "Name another city.")]), out)
    with pytest.raises(DataError, match="new id"):
        plan(study(4, [model(params={"temperature": 0})]), out)


@pytest.mark.parametrize("failure", [429, 500, 520, 522, 529, httpx.ConnectError("refused"), httpx.ReadTimeout("slow")])
def test_retries_transient_failures(tmp_path, failure):
    out, calls = tmp_path / "r.jsonl", []

    def handler(r):
        calls.append(r)
        if len(calls) < 3:
            if isinstance(failure, Exception):
                raise failure
            return httpx.Response(failure, headers={"retry-after": "0"})
        return reply()

    result = go(plan(study(2, [model(concurrency=1)]), out), out, handler)
    assert (result.ok, result.sent) == (2, 4)
    assert load(out)[0].attempts == 3 and load(out)[0].error is None


def test_an_odd_answer_is_never_asked_again(tmp_path):
    """Retrying on content would bias the sample toward whatever the retry condition likes."""
    out = tmp_path / "r.jsonl"
    result = go(plan(study(3), out), out, lambda r: reply(""))
    assert (result.sent, result.ok) == (3, 3) and [s.text for s in load(out)] == ["", "", ""]


def test_gives_up_and_retries_on_the_next_run(tmp_path):
    out = tmp_path / "r.jsonl"
    result = go(plan(study(2), out), out, lambda r: httpx.Response(503, text="busy"), max_attempts=3)
    assert (result.failed, result.sent) == (2, 6) and "503" in load(out)[0].error
    assert len(plan(study(2), out).jobs) == 2
    go(plan(study(2), out), out, lambda r: reply())
    assert all(s.status == "ok" for s in load(out))


def test_rejection_stops_the_model_but_not_the_others(tmp_path):
    out = tmp_path / "r.jsonl"
    models = [model("bad", concurrency=2, headers={"x-who": "bad"}), model("good")]
    result = go(
        plan(study(50, models), out),
        out,
        lambda r: httpx.Response(401, text="no key") if r.headers.get("x-who") else reply(),
    )
    assert result.ok == 50 and result.failed <= 2 and result.stopped == "rejected"


def test_a_model_that_never_answers_is_given_up(tmp_path):
    out = tmp_path / "r.jsonl"

    def handler(r):
        if r.headers.get("x-who"):
            raise httpx.ConnectError("refused")
        return reply()

    work = plan(study(50, [model("down", concurrency=2, headers={"x-who": "down"}), model("up")]), out)
    result = go(work, out, handler, max_attempts=3)
    assert (result.ok, result.failed, result.stopped) == (50, 2, "silent")


def test_a_model_that_answered_once_is_not_given_up(tmp_path):
    out, calls = tmp_path / "r.jsonl", []

    def handler(r):
        calls.append(r)
        return httpx.Response(503) if 2 <= len(calls) <= 4 else reply()

    result = go(plan(study(9, [model(concurrency=1)]), out), out, handler, max_attempts=3)
    assert (result.ok, result.failed, result.stopped) == (8, 1, None)


def test_a_rejected_prompt_does_not_stop_the_set(tmp_path):
    out = tmp_path / "r.jsonl"
    prompts = [Prompt("fine", "Hi"), Prompt("banned", "BAD")]
    s = study(20, [model(concurrency=2)], prompts)
    result = go(plan(s, out), out, lambda r: httpx.Response(400, text="no") if b"BAD" in r.content else reply())
    assert result.ok == 20 and result.failed <= 2


def test_keys_never_reach_the_file(tmp_path, monkeypatch):
    monkeypatch.setenv("MY_KEY", "sk-very-secret")
    out = tmp_path / "r.jsonl"
    m = Model("m", "openai", "x", "http://fake/v1", "MY_KEY", price=(0, 0))

    def handler(r):
        assert r.headers["authorization"] == "Bearer sk-very-secret"
        return httpx.Response(401, text="bad key sk-very-secret")

    go(plan(study(2, [m]), out), out, handler)
    assert "sk-very-secret" not in out.read_text() and "[key]" in out.read_text()


def test_a_key_with_a_line_break_is_trimmed_or_refused(tmp_path, monkeypatch):
    m = Model("m", "openai", "x", "http://fake/v1", "MY_KEY", price=(0, 0))
    work = plan(study(1, [m]), tmp_path / "r.jsonl")
    monkeypatch.setenv("MY_KEY", " sk-very-secret\n")
    assert check_ready(work.jobs, None) == {"m": "sk-very-secret"}
    monkeypatch.setenv("MY_KEY", "sk-very\nsecret")
    with pytest.raises(DataError, match="MY_KEY") as e:
        check_ready(work.jobs, None)
    assert "secret" not in str(e.value)


@pytest.mark.parametrize("error", [httpx.LocalProtocolError("Illegal header value b'sk'"), httpx.InvalidURL("odd")])
def test_a_request_that_cannot_be_sent_costs_nothing(tmp_path, error):
    out = tmp_path / "r.jsonl"

    def handler(r):
        raise error

    result = go(plan(study(9, [model(concurrency=1, **PAID)]), out), out, handler, cap=1)
    assert (result.sent, result.usd, result.stopped) == (1, 0, "rejected")
    assert "sk" not in load(out)[0].error


def test_cap_holds_with_many_requests_in_flight(tmp_path):
    """Every reply costs the most it can, and 50 requests run at once."""
    out = tmp_path / "r.jsonl"
    s = study(500, [model(concurrency=50, **PAID)])
    work = plan(s, out)
    worst = work.jobs[0].worst_usd
    cap = 20.5 * worst
    tokens_in = round(worst * 1e6 - 100 * 10)

    async def handler(r):
        await asyncio.sleep(0.001)
        return reply(tokens=(tokens_in, 100))

    result = go(work, out, handler, cap=cap)
    assert result.stopped == "budget" and result.ok == 20
    assert spent(out) <= cap
    more = go(plan(s, out), out, handler, cap=cap)
    assert more.sent == 0, "the cap counts what earlier runs spent"


def test_cheap_replies_free_the_reservation(tmp_path):
    out = tmp_path / "r.jsonl"
    work = plan(study(100, [model(concurrency=50, **PAID)]), out)
    result = go(work, out, lambda r: reply(tokens=(12, 1)), cap=5 * work.jobs[0].worst_usd)
    assert result.ok == 100 and result.stopped is None


def test_a_timeout_counts_as_possibly_billed(tmp_path):
    out = tmp_path / "r.jsonl"
    work = plan(study(2, [model(concurrency=1, **PAID)]), out)

    def handler(r):
        raise httpx.ReadTimeout("slow")

    go(work, out, handler, cap=1, max_attempts=2)
    assert spent(out) == pytest.approx(4 * work.jobs[0].worst_usd)


@pytest.mark.parametrize("code,billed", [(503, 0), (504, 4), (524, 4)])
def test_a_gateway_timeout_counts_as_possibly_billed(tmp_path, code, billed):
    out = tmp_path / "r.jsonl"
    work = plan(study(2, [model(concurrency=2, **PAID)]), out)
    go(work, out, lambda r: httpx.Response(code), cap=1, max_attempts=2)
    assert spent(out) == pytest.approx(billed * work.jobs[0].worst_usd)


def test_a_method_the_server_lacks_is_not_retried(tmp_path):
    out = tmp_path / "r.jsonl"
    assert go(plan(study(9, [model(concurrency=1)]), out), out, lambda r: httpx.Response(501)).sent == 1


def test_refuses_to_start_without_price_cap_or_limit(tmp_path, monkeypatch):
    out = tmp_path / "r.jsonl"
    monkeypatch.delenv("NOT_SET", raising=False)
    cases = [
        (model(price=None), 1.0, "price"),
        (model(**PAID), None, "max_usd"),
        (model(price=(1.0, 1.0)), 1.0, "output limit"),
        (Model("m", "openai", "x", "http://f", "NOT_SET", price=(0, 0)), 1.0, "NOT_SET"),
    ]
    for m, cap, message in cases:
        with pytest.raises(DataError, match=message):
            check_ready(plan(study(2, [m]), out).jobs, cap)


def test_groups_are_interleaved(tmp_path):
    work = plan(study(3, [model("a"), model("b")]), tmp_path / "r.jsonl")
    assert [(j.model_id, j.index) for j in work.jobs[:4]] == [("a", 0), ("b", 0), ("a", 1), ("b", 1)]


def test_wire_formats():
    p = Prompt("p", "Hi", system="Be brief.")
    url, headers, body = request(model(params={"max_tokens": 9}), p, "k")
    assert url == "http://fake/v1/chat/completions" and headers["authorization"] == "Bearer k"
    assert body["messages"][0] == {"role": "system", "content": "Be brief."} and body["max_tokens"] == 9
    m = model(provider="anthropic", params={"max_tokens": 9})
    url, headers, body = request(m, p, "k")
    assert url == "http://fake/v1/messages" and headers["x-api-key"] == "k" and headers["anthropic-version"]
    assert body["system"] == "Be brief." and body["messages"] == [{"role": "user", "content": "Hi"}]
    content = [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "Os"}, {"type": "text", "text": "lo"}]
    data = {
        "content": content,
        "model": "x",
        "stop_reason": "max_tokens",
        "usage": {"input_tokens": 1, "output_tokens": 2},
    }
    got = parse(m, data)
    assert (got.text, got.stop_reason, got.input_tokens, got.output_tokens) == ("Oslo", "max_tokens", 1, 2)
    refused = {"choices": [{"message": {"content": None, "refusal": "No."}, "finish_reason": "stop"}]}
    assert parse(model(), refused).stop_reason == "refusal"


def test_extraction_by_a_model(tmp_path):
    out, labels = tmp_path / "r.jsonl", tmp_path / "l.jsonl"
    s = study(3)
    e = Extractor("city", "model", "Which city?", model="m")
    go(plan(s, out), out, lambda r: reply("She lived in Oslo."))
    seen = []

    def reader(r):
        seen.append(json.loads(r.content)["messages"][0]["content"])
        return reply("Oslo" if len(seen) < 3 else "NONE")

    go(plan_labels(s, e, load(out), labels), labels, reader)
    assert "Which city?" in seen[0] and "She lived in Oslo." in seen[0]
    assert plan_labels(s, e, load(out), labels).jobs == []
    assert e(load(out)[0]).missing == "not labeled"
    e.labels = {x.key: x for x in load(labels)}
    assert sorted(e(x).key or e(x).missing for x in load(out)) == ["oslo", "oslo", "wrong format"]
    changed = Extractor("city", "model", "Which town?", model="m")
    with pytest.raises(DataError, match="other instructions"):
        plan_labels(s, changed, load(out), labels)


def test_anthropic_end_to_end(tmp_path):
    def handler(r):
        assert r.url.path == "/v1/messages" and json.loads(r.content)["max_tokens"] == 100
        usage = {"input_tokens": 5, "output_tokens": 2}
        content = [{"type": "text", "text": "Oslo"}]
        return httpx.Response(200, json={"model": "x", "content": content, "stop_reason": "end_turn", "usage": usage})

    out = tmp_path / "r.jsonl"
    result = go(plan(study(3, [model(provider="anthropic", **PAID)]), out), out, handler, cap=1)
    assert result.ok == 3 and result.usd == pytest.approx(3 * (5 * 1 + 2 * 10) / 1e6)
    assert [s.text for s in load(out)] == ["Oslo"] * 3


def test_the_ceiling_counts_tools_and_schemas():
    small, big = {"max_tokens": 9}, {"max_tokens": 9, "tools": [{"type": "function", "text": "x" * 5000}]}
    jobs = [Job(Prompt("p", "Hi"), model(price=(1.0, 1.0), params=x), 0, "p", "m") for x in (small, big)]
    assert jobs[1].worst_usd - jobs[0].worst_usd >= 5000 / 1e6


def test_replies_in_parts_and_replies_that_are_not_text(tmp_path):
    parts = [{"type": "thinking", "thinking": []}, {"type": "text", "text": "Os"}, {"type": "text", "text": "lo"}]
    out = tmp_path / "r.jsonl"
    go(plan(study(2), out), out, lambda r: reply(parts))
    assert [s.text for s in load(out)] == ["Oslo", "Oslo"]
    other = tmp_path / "o.jsonl"
    result = go(plan(study(2), other), other, lambda r: reply(7))
    assert result.ok == 0 and "unexpected response format" in load(other)[0].error


def test_an_error_inside_a_200_reply(tmp_path):
    out, calls = tmp_path / "r.jsonl", []

    def handler(r):
        calls.append(r)
        return httpx.Response(200, json={"error": {"code": 429, "message": "slow down"}}) if len(calls) < 3 else reply()

    s = study(2, [model(concurrency=1, **PAID)])
    result = go(plan(s, out), out, handler, cap=1)
    assert result.ok == 2 and result.usd == pytest.approx(2 * (5 * 1 + 2 * 10) / 1e6), "failures were not billed"
    other = tmp_path / "o.jsonl"
    go(plan(s, other), other, lambda r: httpx.Response(200, json={"error": {"code": 402, "message": "no credit"}}), 1)
    assert "no credit" in load(other)[0].error


def test_odd_bytes_do_not_stop_a_run(tmp_path):
    out, calls = tmp_path / "r.jsonl", []

    def handler(r):
        calls.append(r)
        if len(calls) == 1:
            raise httpx.DecodingError("bad gzip")
        body = {"choices": [{"message": {"content": "half \ud83d"}}]}
        return httpx.Response(200, content=json.dumps(body))

    result = go(plan(study(3, [model(concurrency=1)]), out), out, handler)
    assert result.ok == 3 and load(out)[0].text == "half ?"
