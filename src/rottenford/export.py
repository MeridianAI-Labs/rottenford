"""One flat row per group and field, for pandas, R or a spreadsheet."""

from __future__ import annotations

import csv
import io
from typing import Any

COLUMNS = (
    "prompt",
    "model",
    "field",
    "level",
    "responses",
    "answered",
    "top_answer",
    "top_count",
    "top_share",
    "top_low",
    "top_high",
    "match",
    "match_low",
    "match_high",
    "effective_answers",
    "distinct",
    "judged",
    "wrong",
    "error_rate",
    "error_low",
    "error_high",
    "error_kind",
    "top_wrong_answer",
    "top_wrong_count",
    "favorite",
    "vote_of_5",
    "vote_of_5_low",
    "vote_of_5_high",
)


def rows(report: dict[str, Any]) -> list[dict[str, Any]]:
    """Shares are between 0 and 1. A measure that could not be computed is None."""
    return [
        _row(group, name, field, report["level"])
        for group in report["groups"]
        for name, field in group["fields"].items()
    ]


def csv_text(report: dict[str, Any]) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows(report))
    return out.getvalue()


def _row(group: dict[str, Any], name: str, field: dict[str, Any], level: float) -> dict[str, Any]:
    row: dict[str, Any] = dict.fromkeys(COLUMNS)
    row |= {
        "prompt": group["prompt"],
        "model": group["model"],
        "field": name,
        "level": level,
        "responses": field["n"],
        "answered": field["answered"],
        "distinct": field["distinct"]["seen"],
    }
    if top := field["top"]:
        row |= {"top_answer": top["text"], "top_count": top["count"], "top_share": top["share"]}
        row["top_low"], row["top_high"] = top["ci"]
    if match := field["agreement"]:
        row["match"] = match["value"]
        row["match_low"], row["match_high"] = match["ci"]
    if effective := field["effective"]:
        row["effective_answers"] = effective["value"]
    if errors := field.get("errors"):
        row |= {"judged": errors["wrong"] + errors["right"], "wrong": errors["wrong"], "error_kind": errors["kind"]}
        if rate := errors["rate"]:
            row["error_rate"] = rate["value"]
            row["error_low"], row["error_high"] = rate["ci"]
        if worst := next(iter(errors["wrong_answers"]), None):
            row |= {"top_wrong_answer": worst["text"], "top_wrong_count": worst["count"]}
        row["favorite"] = errors["vote"]["favorite"]
        if five := next((c for c in errors["vote"]["curve"] if c["votes"] == 5), None):
            row["vote_of_5"] = five["value"]
            row["vote_of_5_low"], row["vote_of_5_high"] = five["ci"]
    return row
