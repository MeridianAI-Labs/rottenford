"""Collect many responses to the same prompt and measure what repeats and what goes wrong."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("hundredfold")
except PackageNotFoundError:  # Running from a source tree that was never installed.
    __version__ = "0+unknown"
