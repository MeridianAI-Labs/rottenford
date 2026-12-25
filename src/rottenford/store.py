"""Responses on disk: one JSON object per line, appended as each call finishes."""

from __future__ import annotations

import json
import sys
import zlib
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

DAMAGED: tuple[type[Exception], ...] = (zlib.error, EOFError)
try:  # The standard library learned to read Zstandard in 3.14.
    if sys.version_info >= (3, 14):
        import zipfile

        from compression.zstd import ZstdError
    else:
        from backports.zstd import ZstdError, zipfile
    DAMAGED += (ZstdError,)
except ImportError:
    import zipfile
DAMAGED += (zipfile.BadZipFile,)

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

# Stop reasons, as the APIs and Inspect spell them.
TRUNCATED = {"length", "max_tokens", "model_context_window_exceeded", "model_length"}
REFUSED = {"refusal", "content_filter"}


class DataError(Exception):
    """The input file or configuration cannot be used as it is. The message is for the user."""


@dataclass
class Sample:
    """One request and what came back. A failed request is kept too, with `status` "error"."""

    prompt_id: str
    model_id: str
    index: int
    status: str = "ok"
    text: str = ""
    prompt: str | None = None
    system: str | None = None
    expect: list[str] = field(default_factory=list)
    """Accepted answers, when the prompt has a known one."""
    model_requested: str | None = None
    model_returned: str | None = None
    params: dict[str, Any] = field(default_factory=dict)
    at: str | None = None
    stop_reason: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None
    """Everything this row may have cost, including attempts that timed out and may have been billed."""
    attempts: int = 1
    error: str | None = None
    config: str | None = None
    """Fingerprint of the prompt, model and parameters. Resuming refuses to mix two of them."""

    @property
    def group(self) -> tuple[str, str]:
        return self.prompt_id, self.model_id

    @property
    def key(self) -> tuple[str, str, int]:
        return self.prompt_id, self.model_id, self.index

    def to_json(self) -> str:
        row = {k: v for k, v in asdict(self).items() if v is not None and v != {} and v != []}
        return json.dumps(row, ensure_ascii=False)


_FIELDS = {f.name for f in fields(Sample)}


def read_rows(path: Path, may_be_cut_off: bool = False) -> Iterator[tuple[int, dict[str, Any]]]:
    """Yield (line number, object). In our own files, a last line cut off by a crash is skipped."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise DataError(f"{path}: no such file") from None
    except OSError as e:
        raise DataError(f"{path}: {e.strerror}") from None
    except UnicodeDecodeError as e:
        raise DataError(f"{path}: not UTF-8 text ({e.reason})") from None
    lines, complete = text.split("\n"), text.endswith("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as e:
            if may_be_cut_off and number == len(lines) and not complete:
                return
            raise DataError(f"{path}:{number}: not valid JSON ({e.msg})") from None
        if not isinstance(row, dict):
            raise DataError(f"{path}:{number}: expected a JSON object")
        yield number, row


def load(path: Path) -> list[Sample]:
    """Read a rottenford file. One row per key: a success replaces an earlier error."""
    kept: dict[tuple[str, str, int], Sample] = {}
    for number, row in read_rows(path, may_be_cut_off=True):
        missing = {name for name in ("prompt_id", "model_id", "index") if row.get(name) is None}
        if missing:
            raise DataError(
                f"{path}:{number}: missing {', '.join(sorted(missing))}. "
                "If this file came from another tool, run `rottenford import` on it first."
            )
        sample = Sample(**{k: v for k, v in row.items() if k in _FIELDS and v is not None})
        for name, kind in (("prompt_id", str), ("model_id", str), ("index", int), ("text", str)):
            if not isinstance(getattr(sample, name), kind):
                raise DataError(f"{path}:{number}: {name} must be {'a whole number' if kind is int else 'a string'}")
        old = kept.get(sample.key)
        if old is None or old.status != "ok":
            kept[sample.key] = sample
    return list(kept.values())


def from_texts(
    texts: Iterable[str], prompt: str = "prompt", model: str = "model", expect: str | Sequence[str] = ()
) -> list[Sample]:
    """Responses held in memory, all from one prompt and one model. Add lists to analyze several groups."""
    accepted = [expect] if isinstance(expect, str) else list(expect)
    return [Sample(prompt, model, i, text=text, expect=accepted) for i, text in enumerate(texts)]


def spent(path: Path) -> float:
    """Dollars recorded in the file, over every row, including failures."""
    return sum(float(row.get("cost_usd") or 0) for _, row in read_rows(path, True)) if path.exists() else 0.0


class Appender:
    """Appends rows and flushes each one, so a crash loses only the calls in flight."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            _drop_torn_tail(path)
        self._file = path.open("a", encoding="utf-8", errors="replace")  # Replies can hold half an emoji.

    def write(self, sample: Sample) -> None:
        self._file.write(sample.to_json() + "\n")
        self._file.flush()

    def close(self) -> None:
        self._file.close()


@contextmanager
def only_run(out: Path) -> Iterator[None]:
    """Hold the response file for one process. Two runs at once would each spend the whole cap."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.with_suffix(".lock").open("a+") as f:
        try:
            if sys.platform == "win32":
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise DataError(f"another run is writing to {out}. Wait for it, or pass another file with --out") from None
        yield  # Closing the file releases the lock, also after a crash.


def _drop_torn_tail(path: Path) -> None:
    """Repair a file whose last write was cut off. A complete last line only gains its newline."""
    data = path.read_bytes()
    if not data or data.endswith(b"\n"):
        return
    start = data.rfind(b"\n") + 1
    try:
        json.loads(data[start:])
    except ValueError:
        with path.open("r+b") as f:
            f.truncate(start)
    else:
        with path.open("ab") as f:
            f.write(b"\n")


def one_answer_key(samples: Iterable[Sample]) -> None:
    """Refuse different questions under one prompt id. Their answers would be judged by a single key."""
    keys: dict[str, list[str]] = {}
    for s in samples:
        if s.expect and sorted(keys.setdefault(s.prompt_id, s.expect)) != sorted(s.expect):
            raise DataError(
                f"prompt {s.prompt_id!r} has responses with different correct answers, such as "
                f"{keys[s.prompt_id][0]!r} and {s.expect[0]!r}, so it holds more than one question. "
                "Give each question its own id. In `rottenford import`, --prompt-field names the column that has it."
            )


def _dig(row: Any, dotted: str, default: Any = None) -> Any:
    for part in dotted.split("."):
        if isinstance(row, dict) and part in row:
            row = row[part]
        elif isinstance(row, list) and part.isdigit() and int(part) < len(row):
            row = row[int(part)]
        else:
            return default
    return row


def import_jsonl(
    path: Path,
    text: str = "text",
    model: str | None = None,
    prompt: str | None = None,
    expect: str | None = None,
    stop: str | None = None,
) -> list[Sample]:
    """Any JSONL with one response per row. The other arguments are dotted field paths."""
    out: list[Sample] = []
    rows = list(read_rows(path))
    for option, dotted in (("--text-field", text), ("--expect-field", expect), ("--stop-field", stop)):
        if rows and dotted and all(_dig(row, dotted, _dig) is _dig for _, row in rows):
            raise DataError(f"{path}: no field {dotted!r} (from {option}). Fields here: {', '.join(rows[0][1])}")
    for number, row in rows:
        value = _dig(row, text)
        if value is not None and not isinstance(value, str):
            raise DataError(f"{path}:{number}: field {text!r} is not a string")
        if value is None and text.split(".")[0] not in row:
            raise DataError(f"{path}:{number}: no field {text!r}. Fields here: {', '.join(row)}")
        names = []
        for option, dotted in (("--model-field", model), ("--prompt-field", prompt)):
            name = _dig(row, dotted) if dotted else None
            if dotted and name is None:
                raise DataError(f"{path}:{number}: no field {dotted!r} (from {option})")
            names.append(None if name is None else str(name))
        out.append(
            Sample(
                prompt_id=names[1] or "prompt",
                model_id=names[0] or "model",
                index=0,
                text=value or "",
                model_requested=names[0],
                expect=as_expected(_dig(row, expect)) if expect else [],
                stop_reason=str(_dig(row, stop)) if stop and _dig(row, stop) is not None else None,
            )
        )
    one_answer_key(out)
    return _number(out)


def as_expected(value: Any) -> list[str]:
    """One accepted answer or several, as text."""
    if value is None:
        return []
    items = value if isinstance(value, list) else [value]
    return [t for i in items if (t := i if isinstance(i, str) else json.dumps(i, ensure_ascii=False)).strip()]


def _read_json_log(path: Path) -> tuple[str, list[dict[str, Any]]]:
    log = json.loads(path.read_text(encoding="utf-8"))
    return log["eval"]["model"], log.get("samples") or []


def _read_eval(path: Path) -> tuple[str, list[dict[str, Any]]]:
    """A `.eval` log is a zip with a header and one JSON file per sample and epoch, compressed with Zstandard."""
    if not zipfile.is_zipfile(path):
        path.stat()  # A missing file is reported as missing.
        raise ValueError("not a zip")
    try:
        with zipfile.ZipFile(path) as log:
            names = log.namelist()
            # A run that was cut short has no header yet, and its start record has the same fields.
            header = json.loads(log.read("header.json" if "header.json" in names else "_journal/start.json"))
            rows = [json.loads(log.read(n)) for n in names if n.startswith("samples/") and n.endswith(".json")]
    except NotImplementedError:
        raise DataError(
            f"{path}: this Python cannot read Zstandard. Use Python 3.14, or install the extra: rottenford[inspect]"
        ) from None
    rows.sort(key=lambda row: (str(row["id"]), row.get("epoch") or 0))
    return header["eval"]["model"], rows


def import_inspect(path: Path) -> list[Sample]:
    """An Inspect eval log, `.eval` or JSON. Each epoch of a sample is one response."""
    try:
        model, rows = _read_eval(path) if path.suffix == ".eval" else _read_json_log(path)
        return _number([_from_inspect(model, row) for row in rows])
    except FileNotFoundError:
        raise DataError(f"{path}: no such file") from None
    except OSError as e:
        raise DataError(f"{path}: {e.strerror or e}") from None
    except DAMAGED:
        raise DataError(f"{path}: the file is damaged or incomplete") from None
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise DataError(f"{path}: not an Inspect log") from None


def _from_inspect(model: str, row: dict[str, Any]) -> Sample:
    output = row.get("output") or {}
    choices = output.get("choices") or [{}]
    usage = output.get("usage") or {}
    failure = row.get("error")
    return Sample(
        prompt_id=str(row["id"]),
        model_id=model,
        index=0,
        status="error" if failure else "ok",
        error=str(failure.get("message", failure))[:300] if isinstance(failure, dict) else None,
        text=output.get("completion") or "",
        prompt=_question(row.get("input")),
        expect=as_expected(row.get("target") or None),
        model_requested=model,
        model_returned=output.get("model"),
        stop_reason=choices[0].get("stop_reason"),
        input_tokens=usage.get("input_tokens"),
        output_tokens=usage.get("output_tokens"),
    )


def _question(asked: Any) -> str | None:
    """The text of an Inspect input, which is a string or a list of chat messages."""
    if isinstance(asked, str):
        return asked
    texts = []
    for message in asked if isinstance(asked, list) else []:
        content = message.get("content")
        parts = content if isinstance(content, list) else [{"text": content}]
        if message.get("role") == "user":
            texts += [part["text"] for part in parts if isinstance(part.get("text"), str)]
    return "\n\n".join(texts) or None


def _number(samples: Iterable[Sample]) -> list[Sample]:
    seen: dict[tuple[str, str], int] = {}
    out = []
    for s in samples:
        s.index = seen.get(s.group, 0)
        seen[s.group] = s.index + 1
        out.append(s)
    return out


def write_new(path: Path, samples: Iterable[Sample]) -> None:
    """Write a new file. Never overwrites, because the target may hold paid responses."""
    text = "".join(s.to_json() + "\n" for s in samples)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8", errors="replace") as f:
            f.write(text)
    except FileExistsError:
        raise DataError(f"{path} already exists. Choose another output file.") from None
