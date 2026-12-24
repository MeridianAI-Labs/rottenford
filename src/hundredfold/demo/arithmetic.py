"""Real answers to school arithmetic problems. See DATA.md for where they come from."""

from ..extract import Extractor

NOTE = (
    "Real answers from Llama 3 to 16 of the 127 GSM8K problems in Large Language Monkeys (Brown et al., 2024). "
    "They were picked because the 8B model fails them most, so these rates say nothing about GSM8K as a whole. "
    "One of the questions, payroll, can be read in two ways."
)


def extractor() -> Extractor:
    """The last number after ####, which is how these answers were asked to end."""
    return Extractor("answer", "regex", r"####.*?(-?[\d,]*\.?\d+)\D*$", normalize="number")
