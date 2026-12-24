"""Collect many responses to the same prompt and measure what repeats and what goes wrong.

import hundredfold as hf

samples = hf.from_texts(answers, expect="40")
report = hf.analyze(samples, [hf.Extractor("answer", "regex", r"(\\d+)$", normalize="number")])
print(hf.terminal(report))
"""

from ._version import __version__
from .analyze import analyze
from .export import csv_text
from .extract import Extractor
from .judge import Judge
from .render import html, terminal
from .store import DataError, Sample, from_texts, import_inspect, import_jsonl, load

__all__ = [
    "DataError",
    "Extractor",
    "Judge",
    "Sample",
    "__version__",
    "analyze",
    "csv_text",
    "from_texts",
    "html",
    "import_inspect",
    "import_jsonl",
    "load",
    "terminal",
]
