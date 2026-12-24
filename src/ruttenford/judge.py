"""Right or wrong, for prompts with a known answer or a verifier."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Any

from .extract import Extractor, Value, import_function
from .store import DataError, Sample


class Judge:
    """Compares an answer with the accepted ones, or asks a verifier.

    `verify` is "regex:PATTERN", searched in the whole response, or "python:file.py:function",
    called with the extracted answer and the whole response. With both, either can accept.
    """

    def __init__(self, extractor: Extractor, expect: Sequence[str] = (), verify: str | None = None) -> None:
        self.expect = tuple(expect)
        self.verify = verify
        self._keys = {extractor.fold(e) for e in expect}
        self._pattern: re.Pattern[str] | None = None
        self._function: Callable[..., Any] | None = None
        kind, _, spec = (verify or "").partition(":")
        if kind == "regex" and spec:
            try:
                self._pattern = re.compile(spec)
            except re.error as e:
                raise DataError(f"verify {verify!r}: bad pattern: {e}") from None
        elif kind == "python" and spec:
            self._function = import_function(spec)
        elif verify:
            raise DataError(f'verify {verify!r}: write it as "regex:PATTERN" or "python:file.py:function"')

    def __call__(self, value: Value, sample: Sample) -> bool | None:
        """True, False, or None when the response has no answer to judge."""
        if value.key is None:
            return None
        if value.key in self._keys:
            return True
        if self._pattern:
            return bool(self._pattern.search(sample.text))
        if self._function:
            return bool(self._function(value.raw, sample.text))
        return False
