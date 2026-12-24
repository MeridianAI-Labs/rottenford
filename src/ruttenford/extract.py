"""From a response to the answer being compared. What has no answer is counted by reason, never dropped."""

from __future__ import annotations

import importlib
import importlib.util
import json
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Context, Decimal
from pathlib import Path
from typing import Any

from .store import REFUSED, TRUNCATED, DataError, Sample

KINDS = ("whole", "regex", "json", "python", "model")
MISSING = ("refused", "empty", "cut off", "wrong format", "not labeled")
# "$1,200 per month" is 1200. "3 million", "3 and a half", "10 pm" and "6 to 8" stay whole, because the words matter.
_WITH_UNIT = re.compile(
    r"[$€£]?\s*([-−+]?\s*[$€£]?\s*\d[\d,]*(?:\.\d+)?)\s?%?(?![\d/:^*+×x=–-])(?=\W|$)"
    r"(?!.*\d)(?!.*\b(?:hundred|thousand|million|billion|trillion|dozen|k|m|bn|half|quarter|thirds?|[ap]\.?m)\b).{0,60}",
    re.I | re.S,
)
_THOUSANDS = re.compile(r"(?<=\d)[, \u00a0\u202f](?=(?:\d{2,3}[, \u00a0\u202f])*\d{3}(?!\d))")
_EDGE = " \t\"'“”‘’`*_.,;:!"


@dataclass(frozen=True)
class Value:
    """The outcome for one response: an answer, or the reason there is none (see MISSING)."""

    key: str | None = None
    """What is compared. Two responses agree when their keys are equal."""
    raw: str | None = None
    """The answer as written in the response."""
    missing: str | None = None


@dataclass
class Extractor:
    name: str
    kind: str
    spec: str = ""
    """The pattern, the dotted JSON path, "file.py:function", or the instructions for a model."""
    normalize: str = "basic"
    """"basic" ignores case, spacing and surrounding punctuation. "number" also reads 1,200.0 and
    "$1,200 per month" as 1200, so 5 km and 5 miles are the same answer.
    "none" compares exact text."""
    aliases: dict[str, str] = field(default_factory=dict)
    model: str | None = None
    """For kind "model": the id of the model in the study that reads the answers."""
    allow_cut_off: bool = False
    """Accept answers from responses that hit the output limit."""
    refusal: re.Pattern[str] | None = None
    """Text that marks a refusal, for refusals the API does not flag."""
    labels: dict[tuple[str, str, int], Sample] | None = None
    """For kind "model": its outputs, by the key of the response they describe."""

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise DataError(f"extractor {self.name!r}: unknown kind {self.kind!r}, use {', '.join(KINDS)}")
        if self.normalize not in ("basic", "number", "none"):
            raise DataError(f'extractor {self.name!r}: normalize must be "basic", "number" or "none"')
        if self.kind != "whole" and not self.spec:
            raise DataError(f"extractor {self.name!r}: kind {self.kind!r} needs a value")
        self._aliases = {self.fold(k): v for k, v in self.aliases.items()}
        self._pattern: re.Pattern[str] | None = None
        self._function: Callable[[str], Any] | None = None
        if self.kind == "regex":
            try:
                self._pattern = re.compile(self.spec)
            except re.error as e:
                raise DataError(f"extractor {self.name!r}: bad pattern: {e}") from None
            if self._pattern.groups > 1 and "value" not in self._pattern.groupindex:
                raise DataError(f"extractor {self.name!r}: with several groups, name the one to use (?P<value>...)")
        if self.kind == "python":
            self._function = import_function(self.spec)

    def __call__(self, sample: Sample) -> Value:
        text = sample.text
        if sample.stop_reason in REFUSED or (self.refusal and self.refusal.search(text)):
            return Value(missing="refused")
        if not text.strip():
            return Value(missing="empty")
        if sample.stop_reason in TRUNCATED and not self.allow_cut_off:
            return Value(missing="cut off")
        if self.kind == "model":
            label = (self.labels or {}).get(sample.key)
            if label is None or label.status != "ok" or label.stop_reason in REFUSED | TRUNCATED:
                return Value(missing="not labeled")
            text = label.text
        raw = self._read(text)
        if raw is None or not raw.strip():
            return Value(missing="wrong format")
        folded = self.fold(raw)
        if folded in self._aliases:
            return Value(key=self.key(raw), raw=self._aliases[folded])
        return Value(key=folded or raw, raw=raw.strip())

    def key(self, value: str) -> str:
        """What an answer is compared by, after normalization and aliases. Expected answers go through it too."""
        folded = self.fold(value)
        return self.fold(self._aliases[folded]) if folded in self._aliases else folded

    def fold(self, value: str) -> str:
        """The normalized form, before aliases."""
        if self.normalize == "none":
            return value
        if self.normalize == "number":
            unit = _WITH_UNIT.fullmatch(re.sub(r"[*`]{2,}|`", "", value).strip(_EDGE))
            number = _number(unit[1] if unit else value)
            if number is not None:
                return number
        value = " ".join(unicodedata.normalize("NFC", value).split())
        return value.strip(_EDGE).casefold()

    def _read(self, text: str) -> str | None:
        if self.kind == "whole":
            return text
        if self.kind == "model":
            return None if text.strip().strip(_EDGE).upper() == "NONE" else text
        if self._pattern:
            found = self._pattern.search(text)
            if not found:
                return None
            if "value" in self._pattern.groupindex:
                return found.group("value")
            return found.group(1 if self._pattern.groups else 0)
        if self._function:
            value = self._function(text)
            return None if value is None else str(value)
        return _json_field(text, self.spec)


def _number(text: str) -> str | None:
    """One spelling per value, exact at any length. None for "0,05", where the comma may be a decimal point."""
    text = text.strip().replace("−", "-")
    if not re.match(r"\D*0,", text):
        text = _THOUSANDS.sub("", text)
    try:
        number = Decimal(re.sub(r"[$€£%]|(?<!\d)\s+|\s+(?!\d)|(?<=\d)\.$", "", text))
    except ArithmeticError:
        return None
    if not number.is_finite() or abs(number.adjusted()) > 100:
        return None
    return "0" if number == 0 else format(number.normalize(Context(prec=1000)), "f")


def parse_option(option: str, normalize: str = "basic") -> Extractor:
    """Command line form: NAME=KIND:SPEC, KIND:SPEC, or just "whole"."""
    head = re.match(r"([A-Za-z_][\w-]*)=(?=(?:whole|regex|json|python)\b)", option)
    name, rest = (head[1], option[head.end() :]) if head else ("answer", option)
    kind, _, spec = rest.partition(":")
    if kind == "model":
        raise DataError("extraction by a model spends money, so it is set up in the study file")
    return Extractor(name, kind, spec, normalize)


def _json_field(text: str, dotted: str) -> str | None:
    """The field in the first JSON object or array found in the text."""
    decoder = json.JSONDecoder()
    for start in (i for i, ch in enumerate(text) if ch in "{["):
        try:
            value, _ = decoder.raw_decode(text, start)
        except ValueError:
            continue
        for part in dotted.split("."):
            if isinstance(value, dict) and part in value:
                value = value[part]
            elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
                value = value[int(part)]
            else:
                return None
        if value is None:
            return None
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)
    return None


def import_function(spec: str) -> Callable[[str], Any]:
    where, _, name = spec.rpartition(":")
    if not where:
        raise DataError(f"python extractor {spec!r}: write it as file.py:function or module:function")
    try:
        if where.endswith(".py"):
            loader = importlib.util.spec_from_file_location(Path(where).stem, where)
            assert loader and loader.loader
            module = importlib.util.module_from_spec(loader)
            loader.loader.exec_module(module)
        else:
            module = importlib.import_module(where)
        function = getattr(module, name)
    except (ImportError, OSError, AttributeError) as e:
        raise DataError(f"python extractor {spec!r}: {e}") from None
    if not callable(function):
        raise DataError(f"python extractor {spec!r}: {name} is not a function")
    return function  # type: ignore[no-any-return]
