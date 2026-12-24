"""`hundredfold demo stories` and `hundredfold demo arithmetic`."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from ..analyze import analyze
from ..extract import Extractor
from ..render import pct, span, table
from ..stats import agreement, wilson
from ..store import load
from . import arithmetic, stories

DATA = Path(__file__).parent

# As printed in "Everyone Wakes Up in Rotterdam", Meridian, 2026: the most common city, how many of the
# stories it took, the number of cities, and the chance that two stories share a city or a first name.
ARTICLE = {
    "claude-sonnet-5-6": ("Rotterdam", 94, 100, 6, 88, 9),
    "claude-opus-5-6": ("Rotterdam", 33, 100, 10, 22, 58),
    "claude-haiku-5-5": ("Lagos", 68, 100, 6, 49, 8),
    "gpt-6-luna": ("Nairobi", 28, 100, 19, 13, 73),
    "gpt-6.1-terra": ("Lagos", 31, 100, 12, 18, 73),
    "gpt-6.2-sol": ("Chicago", 20, 50, 13, 19, 77),
    "gpt-6.3-astra": ("Chicago", 16, 25, 7, 41, 78),
}
ARTICLE_LISTS = {
    ("batch", "claude-sonnet-5-6"): 61,
    ("batch", "gpt-6-luna"): 51,
    ("batchplain", "claude-sonnet-5-6"): 63,
    ("batchplain", "gpt-6-luna"): 52,
}
STORIES_NOTE = (
    "Stories collected on December 23, 2026 for the article “Everyone Wakes Up in Rotterdam”. Claude ran "
    "through Claude Code and GPT through the OpenAI API, so differences between the two companies may come "
    "from the setup."
)


def stories_report() -> dict[str, Any]:
    fields = {"city": "city", "first name": "first_name", "wake-up time": "hour"}
    extractors = [
        Extractor(name, "python", f"hundredfold.demo.stories:{function}", normalize="none")
        for name, function in fields.items()
    ]
    return analyze(
        load(DATA / "stories.jsonl"),
        extractors,
        title="One morning in the year 2100",
        note=STORIES_NOTE,
        baseline=["main", "claude-sonnet-5-6"],
    )


def compare_with_article(report: dict[str, Any]) -> tuple[list[str], bool]:
    """The article's numbers beside the ones just computed."""
    rows, matches = [], True
    for g in report["groups"]:
        if g["prompt"] != "main":
            continue
        city, name = g["fields"]["city"], g["fields"]["first name"]
        top = city["top"]
        got = (
            top["text"],
            top["count"],
            g["n"],
            city["distinct"]["seen"],
            round(100 * city["agreement"]["value"]),
            round(100 * name["agreement"]["value"]),
        )
        said = ARTICLE[g["model"]]
        matches &= got == said
        rows.append(
            (
                g["model"],
                f"{said[0]} {said[1]}/{said[2]}, {said[3]} cities, {said[4]}%, {said[5]}%",
                f"{got[0]} {got[1]}/{got[2]}, {got[3]} cities, {got[4]}%, {got[5]}%",
                "yes" if got == said else "NO",
                span(wilson(top["count"], g["n"])),
                span(top["ci"]),
            )
        )
    lines = table(("model", "article", "recomputed", "same", "article's interval", "corrected interval"), rows)
    lines += [
        "",
        "Top city, number of cities, chance that two stories share a city, and a first name.",
        "The article used a Wilson interval, which assumes the city was named in advance. The corrected one",
        "allows for picking the winner after seeing the data. docs/methods.md explains the difference.",
        "",
        "Twenty-five people in one answer, four answers per line:",
    ]
    lists = load(DATA / "story_lists.jsonl")
    for (prompt, model), said_cities in ARTICLE_LISTS.items():
        found = [
            stories.city(item, later=prompt == "batchplain")
            for s in lists
            if s.group == (prompt, model)
            for item in stories.list_items(s.text)
        ]
        counts = Counter(c for c in found if c)
        matches &= len(counts) == said_cities
        wording = "25 different stories" if prompt == "batch" else "25 stories"
        same = pct(agreement(list(counts.values()), len(found)))
        lines.append(
            f"  {model}, “{wording}”: article {said_cities} cities, recomputed {len(counts)}. "
            f"Two people share a city {same} of the time."
        )
    lines.append("  No intervals here: people in the same answer are not independent.")
    return lines, matches


def arithmetic_report() -> dict[str, Any]:
    return analyze(
        load(DATA / "arithmetic.jsonl"),
        [arithmetic.extractor()],
        title="Sixteen problems that go wrong",
        note=arithmetic.NOTE,
    )
