"""Collection: many independent requests, a hard spending cap, and a file that can be resumed."""

from __future__ import annotations

import asyncio
import json
import os
import random
import signal
import time
from collections import Counter, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from .extract import Extractor
from .providers import parse, request
from .store import Appender, DataError, Sample, load, spent
from .study import Model, Prompt, Study, fingerprint

TIMED_OUT = (504, 524)
"""A gateway stopped waiting. The model behind it may have finished, and billed."""
OVERHEAD_TOKENS = 200


def passing(code: object) -> bool:
    """Whether an HTTP status is worth another try: busy, timed out or broken for now."""
    return isinstance(code, int) and (code in (408, 409, 425, 429) or (code >= 500 and code not in (501, 505)))


@dataclass(frozen=True)
class Job:
    prompt: Prompt
    model: Model
    index: int
    prompt_id: str
    model_id: str

    @property
    def key(self) -> tuple[str, str, int]:
        return self.prompt_id, self.model_id, self.index

    @property
    def worst_usd(self) -> float:
        """A ceiling for one attempt. A token is at least one byte, and output is capped by the API.

        The whole body counts, because tool definitions and schemas in the parameters are input too.
        """
        size = len(json.dumps(request(self.model, self.prompt, None)[2], ensure_ascii=False).encode(errors="replace"))
        return self.model.cost(size + OVERHEAD_TOKENS, self.model.output_cap or 0)


@dataclass
class Plan:
    jobs: list[Job]
    already: int
    spent_usd: float

    def summary(self, cap: float | None) -> str:
        lines = []
        groups = Counter((j.prompt_id, j.model_id) for j in self.jobs)
        first = {(j.prompt_id, j.model_id): j for j in reversed(self.jobs)}
        likely = worst = 0.0
        for group, n in groups.items():
            job, m = first[group], first[group].model
            tokens_in = len(job.prompt.text + (job.prompt.system or "")) / 4
            line = f"  {group[0]} · {group[1]}: {n} requests"
            if m.price is None:
                line += ", price unknown"
            elif m.price != (0, 0):
                low, high = n * m.cost(tokens_in, (m.output_cap or 0) / 4), n * job.worst_usd
                likely, worst = likely + low, worst + high
                line += f", at most ${high:.4f}"
            lines.append(line)
        lines.append(f"{len(self.jobs)} requests to send, {self.already} already in the file.")
        lines.append(
            f"Estimated cost ${likely:.4f} if replies use a quarter of the output cap, "
            f"${worst:.4f} if every reply uses all of it."
        )
        if self.spent_usd:
            lines.append(f"Already spent according to the file: ${self.spent_usd:.4f}.")
        if cap is not None:
            lines.append(f"Spending cap: ${cap:.2f}, counting what the file already spent.")
        return "\n".join(lines)


def plan(study: Study, out: Path) -> Plan:
    """What still has to be asked. Refuses to add to a group whose question has changed."""
    rows = load(out) if out.exists() else []
    done = {s.key for s in rows if s.status == "ok"}
    configs = {s.group: s.config for s in rows}
    jobs = []
    # By index first, so that every group is spread over the same stretch of time.
    for i in range(study.samples):
        for p in study.prompts:
            for m in study.models:
                if m.reader_only:
                    continue
                old = configs.get((p.id, m.id), "new")
                if old not in ("new", fingerprint(p, m)):
                    raise DataError(
                        f"{out} has responses for {p.id} · {m.id} that came from a different prompt, model or "
                        "parameters. Give the changed one a new id, or write to another file."
                    )
                jobs.append(Job(p, m, i, p.id, m.id))
    todo = [j for j in jobs if j.key not in done]
    return Plan(todo, len(jobs) - len(todo), spent(out))


LABEL_PROMPT = """{instructions}

Reply with the value only, on one line. If the text has no such value, reply NONE.

<text>
{text}
</text>"""


def plan_labels(study: Study, extractor: Extractor, samples: list[Sample], out: Path) -> Plan:
    """The same machinery, asking a model to read each response once."""
    reader = study.model(extractor.model or "")
    rows = load(out) if out.exists() else []
    done = {s.key: s.config for s in rows if s.status == "ok"}
    todo, already = [], 0
    for s in samples:
        if s.status != "ok" or not s.text.strip():
            continue
        text = LABEL_PROMPT.format(instructions=extractor.spec, text=s.text)
        job = Job(Prompt(extractor.name, text), reader, s.index, s.prompt_id, s.model_id)
        if s.key not in done:
            todo.append(job)
        elif done[s.key] != fingerprint(job.prompt, reader):
            raise DataError(
                f"{out} holds labels made with other instructions, another reader or other responses. "
                f"Rename the extractor {extractor.name!r} or move that file."
            )
        else:
            already += 1
    return Plan(todo, already, spent(out))


@dataclass
class Outcome:
    sent: int = 0
    ok: int = 0
    failed: int = 0
    usd: float = 0.0
    stopped: str | None = None
    errors: Counter[str] = field(default_factory=Counter)


class _Budget:
    """Reserves the worst case before each attempt, so requests in flight cannot pass the cap."""

    def __init__(self, cap: float | None, already: float) -> None:
        self.cap, self.used, self.reserved = cap, already, 0.0
        self.changed = asyncio.Condition()

    async def reserve(self, amount: float) -> bool:
        async with self.changed:
            while self.cap is not None and self.used + self.reserved + amount > self.cap + 1e-12:
                if self.reserved <= 1e-12:
                    return False
                await self.changed.wait()
            self.reserved += amount
            return True

    async def settle(self, amount: float, actual: float) -> None:
        async with self.changed:
            self.reserved -= amount
            self.used += actual
            self.changed.notify_all()


class _Rejected(Exception):
    """Sending the same request again would fail the same way."""

    def __init__(self, message: str, whole_model: bool) -> None:
        super().__init__(message)
        self.whole_model = whole_model


class _OutOfBudget(Exception):
    pass


def check_ready(jobs: list[Job], cap: float | None) -> dict[str, str | None]:
    """Fail before the first request: missing keys, unknown prices, uncapped output."""
    keys: dict[str, str | None] = {}
    for m in {j.model.id: j.model for j in jobs}.values():
        key = keys[m.id] = os.environ.get(m.api_key_env, "").strip() if m.api_key_env else None
        if m.api_key_env and not key:
            raise DataError(f"model {m.id}: set {m.api_key_env} in the environment or in a .env file by the study")
        if key and not (key.isascii() and key.isprintable()):  # It would not fit in a header.
            raise DataError(
                f"model {m.id}: {m.api_key_env} has line breaks or odd characters inside. Copy the key again"
            )
        if m.price is None:
            raise DataError(
                f"model {m.id}: add price = {{ input = ..., output = ... }} in dollars per million tokens, "
                "or zeros if it costs nothing. Without it the spending cap cannot work."
            )
        if m.price != (0, 0):
            if cap is None:
                raise DataError("set max_usd in the study, or pass --max-usd, before calling a paid model")
            if m.output_cap is None:
                raise DataError(f"model {m.id}: set an output limit in params, such as max_tokens")
    return keys


async def collect(
    jobs: list[Job],
    out: Path,
    cap: float | None = None,
    already_usd: float = 0.0,
    max_attempts: int = 6,
    backoff: float = 1.0,
    transport: httpx.AsyncBaseTransport | None = None,
    progress: Callable[[Outcome, str, bool], None] | None = None,
    say: Callable[[str], None] = print,
) -> Outcome:
    keys = check_ready(jobs, cap)
    loop = asyncio.get_running_loop()
    budget, result = _Budget(cap, already_usd), Outcome()
    stop = asyncio.Event()
    # Where requests are pointless: (model, None) for the whole model, (model, prompt) for one prompt.
    dead: set[tuple[str, str | None]] = set()
    answered: set[tuple[str, str]] = set()
    silent: set[str] = set()  # Models that used up every attempt of a request before answering any.
    writer = Appender(out)
    by_model: dict[str, deque[Job]] = {}
    for job in jobs:
        by_model.setdefault(job.model.id, deque()).append(job)

    def interrupted() -> None:
        result.stopped = "interrupted"
        stop.set()
        loop.remove_signal_handler(signal.SIGINT)
        say("Stopping after the replies in flight. Press Ctrl-C again to leave them.")

    async def attempt(client: httpx.AsyncClient, job: Job, sample: Sample) -> float | None:
        """One HTTP call. Returns None when finished, or the seconds to wait before another try."""
        url, headers, body = request(job.model, job.prompt, keys[job.model.id])
        worst, actual = job.worst_usd, 0.0
        if not await budget.reserve(worst):
            result.stopped = result.stopped or "budget"
            stop.set()
            raise _OutOfBudget
        sample.attempts += 1
        result.sent += 1
        try:
            response = await client.post(url, headers=headers, json=body, timeout=job.model.timeout)
            if passing(response.status_code):
                actual = worst if response.status_code in TIMED_OUT else 0.0
                sample.error = f"HTTP {response.status_code}: {response.text[:200]}"
                try:
                    return max(0.0, float(response.headers.get("retry-after", "")))
                except ValueError:
                    return 0.0
            if response.status_code != 200:
                wrong_setup = response.status_code in (401, 402, 403, 404)
                raise _Rejected(f"HTTP {response.status_code}: {response.text[:200]}", wrong_setup)
            data = response.json()
            if isinstance(data, dict) and (error := data.get("error")):  # Some gateways send errors with status 200.
                code = error.get("code") if isinstance(error, dict) else None
                sample.error = f"error {code or ''} in a 200 reply: {json.dumps(error, ensure_ascii=False)[:200]}"
                if passing(code):
                    actual = worst if code in TIMED_OUT else 0.0
                    return 0.0
                raise _Rejected(sample.error, code in (401, 402, 403, 404))
            actual = worst  # From here on the call was billed. Replaced once the usage is known.
            reply = parse(job.model, data)
            if reply.input_tokens is not None and reply.output_tokens is not None:
                actual = job.model.cost(reply.input_tokens, reply.output_tokens)
            sample.status, sample.error, sample.text = "ok", None, reply.text
            sample.model_returned, sample.stop_reason = reply.model, reply.stop_reason
            sample.input_tokens, sample.output_tokens = reply.input_tokens, reply.output_tokens
            return None
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as e:
            sample.error = f"{type(e).__name__}: {e}"
            return 0.0
        except (httpx.LocalProtocolError, httpx.UnsupportedProtocol, httpx.InvalidURL) as e:
            # Nothing was sent. The message can quote a header, so it stays out of the file.
            raise _Rejected(
                f"{type(e).__name__}: the request is not valid HTTP. Check base_url and headers", True
            ) from None
        except httpx.RequestError as e:
            actual = worst  # The server may have finished and billed a reply that never arrived.
            sample.error = f"{type(e).__name__}: {e}"
            return 0.0
        except (KeyError, IndexError, TypeError, ValueError, AttributeError) as e:
            raise _Rejected(f"unexpected response format ({type(e).__name__}: {e})", False) from None
        finally:
            sample.cost_usd = (sample.cost_usd or 0.0) + actual
            await budget.settle(worst, actual)

    async def run(client: httpx.AsyncClient, job: Job) -> None:
        m = job.model
        sample = Sample(
            prompt_id=job.prompt_id,
            model_id=job.model_id,
            index=job.index,
            status="error",
            prompt=job.prompt.text,
            system=job.prompt.system,
            expect=list(job.prompt.expect),
            model_requested=m.model,
            params=m.params,
            attempts=0,
            config=fingerprint(job.prompt, m),
        )
        try:
            for tries in range(max_attempts):
                wait = await attempt(client, job, sample)
                if wait is None:
                    break
                if tries + 1 == max_attempts and not any(model_id == m.id for model_id, _ in answered):
                    silent.add(m.id)
                    dead.add((m.id, None))
                if tries + 1 == max_attempts or stop.is_set():
                    break
                pause = max(wait, min(60.0, backoff * 2**tries) * random.uniform(0.5, 1))
                try:
                    await asyncio.wait_for(stop.wait(), pause)
                    break
                except TimeoutError:
                    pass
        except _Rejected as e:
            sample.error = str(e)
            if e.whole_model:
                dead.add((m.id, None))
            elif (m.id, job.prompt_id) not in answered:
                dead.add((m.id, job.prompt_id))
        except _OutOfBudget:
            if not sample.attempts:
                return
        key = keys[m.id]
        if sample.error and key:
            sample.error = sample.error.replace(key, "[key]")
        sample.at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        writer.write(sample)
        if sample.status == "ok":
            result.ok += 1
            answered.add((m.id, job.prompt_id))
        else:
            result.failed += 1
            result.errors[f"{m.id}: {sample.error}"] += 1
        result.usd = budget.used - already_usd
        if progress:
            progress(result, m.id, sample.status == "ok")

    async def worker(client: httpx.AsyncClient, queue: deque[Job]) -> None:
        while queue and not stop.is_set():
            job = queue.popleft()
            if (job.model.id, None) not in dead and (job.model.id, job.prompt_id) not in dead:
                await run(client, job)

    try:
        loop.add_signal_handler(signal.SIGINT, interrupted)
    except (NotImplementedError, RuntimeError, ValueError):
        pass  # Windows, or not the main thread. Ctrl-C then ends the run without waiting for replies.
    limits = httpx.Limits(max_connections=None, max_keepalive_connections=100)
    try:
        async with httpx.AsyncClient(transport=transport, limits=limits) as client:
            await asyncio.gather(
                *(
                    worker(client, queue)
                    for queue in by_model.values()
                    for _ in range(min(queue[0].model.concurrency, len(queue)))
                )
            )
    finally:
        writer.close()
        try:
            loop.remove_signal_handler(signal.SIGINT)
        except (NotImplementedError, RuntimeError, ValueError):
            pass
    if dead and not result.stopped:
        result.stopped = "silent" if dead == {(m, None) for m in silent} else "rejected"
    return result
