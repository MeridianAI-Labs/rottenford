"""What people read: a summary for the terminal and one self-contained HTML page."""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Sequence
from importlib.resources import files
from typing import Any


def pct(x: float) -> str:
    """A percentage that never rounds a near miss to 0% or 100%."""
    if 0 < x < 0.01:
        return "<1%"
    if 0.99 < x < 1:
        return ">99%"
    return f"{int(100 * x + 0.5)}%"  # Halves round up, as in the page.


def span(ci: Sequence[float]) -> str:
    return f"{pct(ci[0])} to {pct(ci[1])}"


def number(x: float) -> str:
    return f"{x:.1f}" if x < 100 else f"{x:.0f}"


def effective(e: dict[str, Any]) -> str:
    lo, hi = e["ci"]
    if e["value"] is None:
        return f"at least {number(lo)}"
    return f"{number(e['value'])} ({number(lo)} to {number(hi) if hi else 'no limit'})"


def shorten(text: str, width: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= width else text[: width - 1] + "…"


def table(head: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    widths = [max(len(r[i]) for r in (head, *rows)) for i in range(len(head))]
    lines = ["  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)).rstrip() for r in (head, *rows)]
    return [lines[0], "  ".join("-" * w for w in widths), *lines[1:]]


def terminal(report: dict[str, Any]) -> str:
    groups = report["groups"]
    out = [report["title"], "=" * len(report["title"])]
    if report["note"]:
        out += [f"NOTE: {report['note']}", ""]
    level = f"{100 * report['level']:g}%"
    out.append(f"{len(report['responses'])} responses, {len(groups)} groups. Brackets are {level} intervals.")
    names = [f"{g['prompt']} · {g['model']}" for g in groups]
    for f in report["fields"]:
        by = f", read by the model {f['by_model']}" if f["by_model"] else ""
        out += ["", f"What repeats: {f['name']} ({f['kind']}{by})"]
        rows = []
        for name, g in zip(names, groups, strict=True):
            x = g["fields"][f["name"]]
            top = x["top"]
            share = f"{pct(top['share'])} [{span(top['ci'])}]" if top else "none"
            rows.append(
                (
                    name,
                    str(x["n"]),
                    shorten(top["text"], 28) + (" (tied)" if top["tied"] > 1 else "") if top else "",
                    share,
                    effective(x["effective"]) if x["effective"] else "",
                    str(x["distinct"]["seen"]),
                    str(x["n"] - x["answered"]),
                )
            )
        head = ("group", "n", "most common", "share", "effective answers", "distinct", "no answer")
        out += table(head, rows)
    judged = [(n, g) for n, g in zip(names, groups, strict=True) if "errors" in _first(report, g)]
    if judged:
        out += ["", "What goes wrong"]
        wrong: list[tuple[str, ...]] = []
        for name, g in judged:
            x = _first(report, g)
            e = x["errors"]
            worst = e["wrong_answers"][0] if e["wrong_answers"] else None
            missing = ", ".join(f"{k} {v}" for k, v in x["missing"].items())
            wrong.append(
                (
                    name,
                    f"{pct(e['rate']['value'])} [{span(e['rate']['ci'])}]" if e["rate"] else "none judged",
                    e["kind"] if e["wrong"] else "",
                    f"{shorten(worst['text'], 20)} ({worst['count']} of {e['wrong']})" if worst else "",
                    missing,
                )
            )
        out += table(("group", "error rate", "errors are", "most repeated error", "gave no answer"), wrong)
    if report["overall"]:
        out += ["", "By model, every prompt weighing the same"]
        means = [
            (
                o["model"],
                o["field"],
                str(o["prompts"]),
                f"{pct(o['top']['value'])} [{span(o['top']['ci'])}]" if o["top"] else "",
                f"{pct(o['error_rate']['value'])} [{span(o['error_rate']['ci'])}]" if o["error_rate"] else "",
            )
            for o in report["overall"]
        ]
        out += table(("model", "answer", "prompts", "mean top share", "mean error rate"), means)
    out += _votes(report)
    warnings = [f"{name}: {note}" for name, g in zip(names, groups, strict=True) for note in g["notes"]]
    if warnings:
        out += ["", "Check these", *(f"  {w}" for w in warnings[:12])]
        if len(warnings) > 12:
            out.append(f"  and {len(warnings) - 12} more in the report")
    return "\n".join(out)


def _votes(report: dict[str, Any]) -> list[str]:
    """Right answers if only the most common of k responses were kept. One line per model."""
    name = report["fields"][0]["name"]
    found = {o["model"]: o["vote"] for o in report["overall"] if o["field"] == name and o["vote"]}
    for g in report["groups"]:
        e = g["fields"][name].get("errors")
        if g["model"] not in found and e and e["right"] + e["wrong"]:
            vote = e["vote"]
            found[g["model"]] = {"curve": vote["curve"], "favorites": {vote["favorite"]: 1}}
    sizes = sorted({c["votes"] for v in found.values() for c in v["curve"]})
    if len(sizes) < 2:
        return []
    rows = []
    for model, vote in found.items():
        by_size = {c["votes"]: pct(c["value"]) for c in vote["curve"]}
        ends = [str(vote["favorites"].get(kind, 0)) for kind in ("right", "wrong", "unsettled")]
        rows.append((model, *(by_size.get(k, "") for k in sizes), *ends))
    head = ("model", *(str(k) for k in sizes), "favorite is right", "wrong", "unsettled")
    return ["", "Right answers when you keep the most common of this many responses", *table(head, rows)]


def _first(report: dict[str, Any], group: dict[str, Any]) -> dict[str, Any]:
    field: dict[str, Any] = group["fields"][report["fields"][0]["name"]]
    return field


def html(report: dict[str, Any]) -> str:
    """The page carries its own data, styles, fonts and script, and loads nothing from the network."""
    page = files("rottenford") / "page"
    fonts = "".join(
        f'@font-face{{font-family:"{family}";font-weight:{weight};font-display:block;src:url(data:font/woff2;base64,'
        f'{base64.b64encode((page / file).read_bytes()).decode()}) format("woff2")}}'
        for family, weight, file in (
            ("Hanken Grotesk", "400 700", "hanken-grotesk.woff2"),
            ("Literata", "400", "literata.woff2"),
        )
    )
    mark = (page / "mark.svg").read_text(encoding="utf-8")
    # "<" cannot appear in the data, so no response can close the script element or open a tag.
    data = json.dumps(report, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    parts = {
        "TITLE": report["title"].replace("&", "&amp;").replace("<", "&lt;"),
        "STYLE": fonts + (page / "style.css").read_text(encoding="utf-8"),
        "MARK": re.sub(r"^<svg[^>]*>|</svg>\s*$", "", mark),
        "ICON": base64.b64encode(mark.replace("#141413", "#87867f").encode()).decode(),
        "LIBRARY": (page / "d3.min.js").read_text(encoding="utf-8"),
        "SCRIPT": "".join((page / name).read_text(encoding="utf-8") for name in ("dots.js", "script.js")),
        "DATA": data.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"),
    }
    template = (page / "page.html").read_text(encoding="utf-8")
    # One pass, so that a response containing a placeholder stays as it is.
    return re.sub(r"__([A-Z]+)__", lambda m: parts[m[1]], template)
