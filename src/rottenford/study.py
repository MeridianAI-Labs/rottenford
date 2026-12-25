"""The study file: which prompts, which models, how many responses, what to extract."""

from __future__ import annotations

import csv
import dataclasses
import hashlib
import json
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .extract import KINDS, Extractor
from .judge import Judge
from .store import DataError, as_expected, read_rows

# Address and the environment variable with the key. All but "anthropic" speak OpenAI chat completions.
PROVIDERS: dict[str, tuple[str, str | None]] = {
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY"),
    "anthropic": ("https://api.anthropic.com/v1", "ANTHROPIC_API_KEY"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY"),
    "mistral": ("https://api.mistral.ai/v1", "MISTRAL_API_KEY"),
    "deepseek": ("https://api.deepseek.com/v1", "DEEPSEEK_API_KEY"),
    "xai": ("https://api.x.ai/v1", "XAI_API_KEY"),
    "together": ("https://api.together.xyz/v1", "TOGETHER_API_KEY"),
    "fireworks": ("https://api.fireworks.ai/inference/v1", "FIREWORKS_API_KEY"),
    "ollama": ("http://localhost:11434/v1", None),
}
OUTPUT_CAPS = ("max_completion_tokens", "max_tokens", "max_output_tokens")


@dataclass(frozen=True)
class Prompt:
    id: str
    text: str
    system: str | None = None
    expect: tuple[str, ...] = ()
    verify: str | None = None


@dataclass(frozen=True)
class Model:
    id: str
    provider: str
    model: str
    base_url: str
    api_key_env: str | None
    params: dict[str, Any] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)
    price: tuple[float, float] | None = None
    """Dollars per million tokens, input and output. None when the study does not say."""
    concurrency: int = 8
    timeout: float = 120
    reader_only: bool = False
    """Reads the answers of the others for an extractor, and gets no prompt of its own."""

    @property
    def output_cap(self) -> int | None:
        for name in OUTPUT_CAPS:
            if isinstance(self.params.get(name), int):
                return int(self.params[name])
        return None

    def cost(self, input_tokens: float, output_tokens: float) -> float:
        rate_in, rate_out = self.price or (0.0, 0.0)
        return (input_tokens * rate_in + output_tokens * rate_out) / 1e6


@dataclass
class Study:
    name: str
    samples: int
    prompts: list[Prompt]
    models: list[Model]
    extractors: list[Extractor]
    max_usd: float | None = None
    baseline: list[str] = field(default_factory=list)
    note: str | None = None
    """Shown at the top of the report. The place to say that data is synthetic, for example."""

    def judges(self) -> dict[str, Judge]:
        """How to tell right from wrong, by prompt id. Judges read the first extractor's answer."""
        first = self.extractors[0]
        return {p.id: Judge(first, p.expect, p.verify) for p in self.prompts if p.expect or p.verify}

    def model(self, model_id: str) -> Model:
        return next(m for m in self.models if m.id == model_id)


def read_env(file: Path) -> dict[str, str]:
    """NAME=value lines from a .env file, or nothing when there is no file."""
    if not file.is_file():
        return {}
    found = {}
    for line in file.read_text(encoding="utf-8").splitlines():
        name, equals, value = line.strip().removeprefix("export ").partition("=")
        if equals and not name.startswith("#"):
            value = value.strip()
            if quoted := re.match(r"""(["'])(.*?)\1""", value):
                value = quoted[2]
            else:
                value = re.split(r"(?:^|\s)#", value)[0].strip()
            if value:
                found[name.strip()] = value
    return found


def fingerprint(prompt: Prompt, model: Model) -> str:
    """Identifies what was asked. Concurrency, price and timeout do not change the question."""
    asked = [prompt.text, prompt.system, model.provider, model.base_url, model.model, model.params]
    return hashlib.sha256(json.dumps(asked, sort_keys=True).encode()).hexdigest()[:12]


def _take(table: dict[str, Any], where: str, allowed: dict[str, type | tuple[type, ...]]) -> dict[str, Any]:
    for name, value in table.items():
        if name not in allowed:
            raise DataError(f"{where}: unknown setting {name!r}. Known: {', '.join(allowed)}")
        if not isinstance(value, allowed[name]) or (isinstance(value, bool) and allowed[name] is not bool):
            raise DataError(f"{where}: {name} has the wrong type ({type(value).__name__})")
    return table


def load_study(path: Path) -> Study:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise DataError(f"{path}: no such file") from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise DataError(f"{path}: {e}") from None
    number = (int, float)
    _take(
        data,
        str(path),
        {
            "name": str,
            "samples": int,
            "max_usd": number,
            "baseline": (str, list),
            "note": str,
            "refusal": str,
            "system": str,
            "prompts": str,
            "prompt": list,
            "model": list,
            "extract": list,
        },
    )
    prompts = []
    for i, t in enumerate(data.get("prompt", []), 1):
        prompts.append(_prompt(t, i, f"prompt {i}", path.parent))
    if "prompts" in data:
        file = path.parent / data["prompts"]
        for i, t in _prompt_rows(file):
            prompts.append(_prompt(t, len(prompts) + 1, f"{file}, prompt {i}", path.parent))
    if "system" in data:  # For the prompts that do not bring their own.
        prompts = [p if p.system else dataclasses.replace(p, system=data["system"]) for p in prompts]
    models = [_model(t, i) for i, t in enumerate(data.get("model", []), 1)]
    base = path.parent
    extractors = [_extractor(t, i, base) for i, t in enumerate(data.get("extract", []), 1)]
    extractors = extractors or [Extractor("answer", "whole")]
    if "refusal" in data:
        try:
            pattern = re.compile(data["refusal"])
        except re.error as e:
            raise DataError(f"{path}: bad refusal pattern: {e}") from None
        for extractor in extractors:
            extractor.refusal = pattern
    baseline = data.get("baseline", [])
    study = Study(
        name=data.get("name", path.stem),
        samples=data.get("samples", 100),
        prompts=prompts,
        models=models,
        extractors=extractors,
        max_usd=data.get("max_usd"),
        baseline=[baseline] if isinstance(baseline, str) else baseline,
        note=data.get("note"),
    )
    if not prompts or all(m.reader_only for m in models):
        raise DataError(f"{path}: needs at least one [[prompt]] and one [[model]] that answers")
    if study.samples < 2:
        raise DataError(f"{path}: samples must be at least 2")
    for what, ids in (
        ("prompt", [p.id for p in prompts]),
        ("model", [m.id for m in models]),
        ("extract", [x.name for x in study.extractors]),
    ):
        if len(set(ids)) != len(ids):
            raise DataError(f"{path}: two [[{what}]] tables share a name")
    for x in study.extractors:
        if x.kind == "model" and x.model not in {m.id for m in models}:
            raise DataError(f"extractor {x.name!r}: reader must be the id of a [[model]] in this file")
    study.judges()  # Reports a bad verifier now, before any money is spent.
    return study


def _prompt_rows(file: Path) -> list[tuple[int, dict[str, Any]]]:
    """A prompt set: JSONL or CSV with the columns of a [[prompt]] table."""
    if file.suffix.lower() != ".csv":
        return list(read_rows(file))
    try:
        with file.open(encoding="utf-8-sig", newline="") as f:
            return [(i, {k: v for k, v in row.items() if v}) for i, row in enumerate(csv.DictReader(f), 1)]
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        raise DataError(f"{file}: {e}") from None


def _prompt(t: dict[str, Any], i: int, where: str, base: Path) -> Prompt:
    t = {**t, "expect": as_expected(t.get("expect"))}
    _take(t, where, {"id": str, "text": str, "system": str, "expect": list, "verify": str})
    if not t.get("text"):
        raise DataError(f"{where}: needs text")
    verify = t.get("verify")
    if verify and verify.startswith("python:") and verify.rpartition(":")[0].endswith(".py"):
        file, _, function = verify.removeprefix("python:").rpartition(":")
        verify = f"python:{base / file}:{function}"
    return Prompt(t.get("id", f"prompt-{i}"), t["text"], t.get("system"), tuple(t["expect"]), verify)


def _model(t: dict[str, Any], i: int) -> Model:
    where = f"model {i}"
    _take(
        t,
        where,
        {
            "id": str,
            "provider": str,
            "model": str,
            "base_url": str,
            "api_key_env": str,
            "params": dict,
            "headers": dict,
            "price": dict,
            "concurrency": int,
            "timeout": (int, float),
            "reader_only": bool,
        },
    )
    if not t.get("model"):
        raise DataError(f"{where}: needs model, the name sent to the API")
    provider = t.get("provider", "openai")
    if provider not in PROVIDERS:
        raise DataError(f"{where}: provider must be one of {', '.join(PROVIDERS)}")
    url, key = PROVIDERS[provider]
    price = t.get("price")
    if price is not None:
        _take(price, f"{where} price", {"input": (int, float), "output": (int, float)})
        if set(price) != {"input", "output"} or min(price.values()) < 0:
            raise DataError(f"{where}: price needs input and output, in dollars per million tokens")
    params = t.get("params", {})
    if clash := {"model", "messages", "system", "stream", "n"} & params.keys():
        raise DataError(f"{where}: params cannot set {', '.join(sorted(clash))}")
    if provider == "anthropic" and "max_tokens" not in params:
        raise DataError(f"{where}: the Anthropic API requires params.max_tokens")
    for name in OUTPUT_CAPS:  # A negative limit would lower the estimate that the spending cap relies on.
        if name in params and (type(params[name]) is not int or params[name] < 1):
            raise DataError(f"{where}: params.{name} must be a whole number of at least 1")
    if t.get("concurrency", 8) < 1:
        raise DataError(f"{where}: concurrency must be at least 1")
    return Model(
        id=t.get("id", t["model"]),
        provider=provider,
        model=t["model"],
        base_url=t.get("base_url", url).rstrip("/"),
        # A custom endpoint never receives the default provider's key unless the study names it.
        api_key_env=t.get("api_key_env", None if "base_url" in t else key),
        params=params,
        headers=t.get("headers", {}),
        price=None if price is None else (float(price["input"]), float(price["output"])),
        concurrency=t.get("concurrency", 8),
        timeout=float(t.get("timeout", 120)),
        reader_only=t.get("reader_only", False),
    )


def _extractor(t: dict[str, Any], i: int, base: Path) -> Extractor:
    where = f"extract {i}"
    given = [k for k in KINDS if k in t]
    if t.get("whole") is True:
        t = {**t, "whole": "yes"}
    if len(given) != 1:
        raise DataError(f"{where}: set exactly one of {', '.join(KINDS)}")
    kind = given[0]
    _take(
        t,
        where,
        {"name": str, kind: str, "normalize": str, "aliases": dict, "reader": str, "allow_cut_off": bool},
    )
    spec = "" if kind == "whole" else t[kind]
    file, _, function = spec.rpartition(":")
    if kind == "python" and file.endswith(".py"):
        spec = f"{base / file}:{function}"
    return Extractor(
        name=t.get("name", "answer" if i == 1 else f"answer-{i}"),
        kind=kind,
        spec=spec,
        normalize=t.get("normalize", "basic"),
        aliases=t.get("aliases", {}),
        model=t.get("reader"),
        allow_cut_off=t.get("allow_cut_off", False),
    )
