"""Real answers to school arithmetic problems. See DATA.md for where they come from."""

from ..extract import Extractor

NOTE = (
    "Real answers from Llama 3 to 16 of the 127 GSM8K problems in Large Language Monkeys (Brown et al., 2024): "
    "the ones the 8B model gets wrong most often. They were chosen because they go wrong, so these error rates "
    "say nothing about GSM8K as a whole."
)


def extractor() -> Extractor:
    """The last number after ####, which is how these answers were asked to end."""
    return Extractor("answer", "regex", r"####.*?(-?[\d,]*\.?\d+)\D*$", normalize="number")
