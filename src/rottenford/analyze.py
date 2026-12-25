"""Turns responses into one plain dictionary. The terminal, the HTML page and the JSON file show it."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

from . import stats
from ._version import __version__
from .extract import Extractor, Value
from .judge import Judge
from .patterns import find_patterns, share_elsewhere
from .store import REFUSED, TRUNCATED, DataError, Sample, one_answer_key

SCHEMA = 1
VOTES = (1, 3, 5, 10, 20, 50)
Group = tuple[str, str]


def analyze(
    samples: Sequence[Sample],
    extractors: Sequence[Extractor],
    judges: Mapping[str, Judge] | None = None,
    *,
    title: str = "Responses",
    note: str | None = None,
    baseline: Sequence[str] = (),
    targets: Mapping[str, str] | None = None,
    level: float = 0.95,
    patterns: bool = True,
    permutations: int | None = None,
) -> dict[str, Any]:
    """Measure every (prompt, model) group. `judges` override the answers stored with the samples."""
    if not samples:
        raise DataError("there are no responses to analyze")
    by_group: dict[Group, list[Sample]] = defaultdict(list)
    for s in samples:
        by_group[s.group].append(s)
    if not judges:
        one_answer_key(samples)
    judges = dict(judges or {})
    for (prompt_id, _), rows in by_group.items():
        expected = next((s.expect for s in rows if s.expect), None)
        if prompt_id not in judges and expected:
            judges[prompt_id] = Judge(extractors[0], expected)
    for name in targets or {}:
        if name not in {e.name for e in extractors}:
            raise DataError(f"target for {name!r}, but there is no extractor with that name")

    groups: list[dict[str, Any]] = []
    responses: list[dict[str, Any]] = []
    for g, (group, rows) in enumerate(by_group.items()):
        rows.sort(key=lambda s: s.index)
        ok = [s for s in rows if s.status == "ok"]
        info = _describe(group, rows, ok)
        info["fields"] = {}
        verdicts: list[bool | None] = [None] * len(ok)
        values_by_field: dict[str, list[Value]] = {}
        for position, extractor in enumerate(extractors):
            values = [extractor(s) for s in ok]
            values_by_field[extractor.name] = values
            field = _measure(values, extractor, (targets or {}).get(extractor.name), level)
            judge = judges.get(group[0]) if position == 0 else None
            if judge:
                verdicts = [judge(v, s) for v, s in zip(values, ok, strict=True)]
                field["errors"] = _errors(values, verdicts, judge, field, level)
                if warning := _near_misses(field["errors"], extractor):
                    info["notes"].append(warning)
            info["fields"][extractor.name] = field
        first_response = len(responses)
        for i, s in enumerate(ok):
            responses.append(
                {
                    "group": g,
                    "index": s.index,
                    "text": s.text,
                    "right": verdicts[i],
                    "answers": {
                        name: {"key": v[i].key, "raw": v[i].raw, "missing": v[i].missing}
                        for name, v in values_by_field.items()
                    },
                }
            )
        info["responses"] = [first_response, len(responses)]
        groups.append(info)

    families = _comparisons(groups, responses, extractors, baseline, level, permutations)
    if patterns:
        _add_patterns(groups, responses, level)
    _common_size(groups, extractors)
    return {
        "schema": SCHEMA,
        "tool": f"rottenford {__version__}",
        "title": title,
        "note": note,
        "level": level,
        "fields": [
            {
                "name": e.name,
                "kind": e.kind,
                "spec": e.spec,
                "normalize": e.normalize,
                "by_model": e.model if e.kind == "model" else None,
            }
            for e in extractors
        ],
        "groups": groups,
        "overall": _overall(groups, extractors, level),
        "comparisons": families,
        "responses": responses,
    }


def _describe(group: Group, rows: list[Sample], ok: list[Sample]) -> dict[str, Any]:
    returned = Counter(s.model_returned for s in ok if s.model_returned)
    prompts = {s.prompt for s in rows if s.prompt}
    dates = sorted(s.at for s in rows if s.at)
    params = [s.params for s in ok if s.params]
    notes = []
    if len(prompts) > 1:
        notes.append("Responses in this group come from different prompt texts.")
    if len(returned) > 1:
        names = ", ".join(f"{m} ({n})" for m, n in returned.most_common())
        notes.append(f"The API reported more than one model: {names}.")
    if any(p != params[0] for p in params):
        notes.append("Responses in this group used different parameters.")
    if params and params[0].get("temperature") == 0:
        notes.append("Temperature was 0, so repetition is expected and says little about habits.")
    if params and "seed" in params[0]:
        notes.append("Every request sent the same seed, so responses may not be independent.")
    if len(ok) < 30:
        notes.append(f"Only {len(ok)} responses. The intervals are wide and patterns are unreliable.")
    failed = len(rows) - len(ok)
    if failed:
        notes.append(f"{failed} requests failed and are not counted. Run the study again to retry them.")
    return {
        "prompt": group[0],
        "model": group[1],
        "text": next(iter(prompts), None),
        "system": next((s.system for s in rows if s.system), None),
        "params": params[0] if params else {},
        "model_requested": next((s.model_requested for s in rows if s.model_requested), None),
        "model_returned": dict(returned),
        "from": dates[0] if dates else None,
        "to": dates[-1] if dates else None,
        "n": len(ok),
        "failed_requests": failed,
        "cost_usd": sum(s.cost_usd or 0 for s in rows),
        "cut_off": sum(s.stop_reason in TRUNCATED for s in ok),
        "refused": sum(s.stop_reason in REFUSED for s in ok),
        "notes": notes,
    }


def _written(values: Sequence[Value]) -> dict[str, str]:
    """The most common spelling of each answer."""
    spellings: dict[str, Counter[str]] = defaultdict(Counter)
    for v in values:
        if v.key is not None:
            spellings[v.key][v.raw or v.key] += 1
    return {key: c.most_common(1)[0][0] for key, c in spellings.items()}


def _measure(values: list[Value], extractor: Extractor, target: str | None, level: float) -> dict[str, Any]:
    n = len(values)
    counts = Counter(v.key for v in values if v.key is not None)
    written = _written(values)
    ranked = counts.most_common()
    sizes = [c for _, c in ranked]
    answered = sum(sizes)
    out: dict[str, Any] = {
        "n": n,
        "answered": answered,
        "missing": dict(Counter(v.missing for v in values if v.missing)),
        "answers": [{"key": k, "text": written[k], "count": c} for k, c in ranked],
        "distinct": {
            "seen": len(sizes),
            "once": sizes.count(1),
            "next_is_known": stats.coverage(sizes),
            "curve": _curve(sizes, n),
        },
        "top": None,
        "agreement": None,
        "effective": None,
        "target": None,
    }
    if sizes:
        top = sizes[0]
        out["top"] = {
            "key": ranked[0][0],
            "text": written[ranked[0][0]],
            "count": top,
            "share": top / n,
            "ci": stats.modal_interval(top, n, level),
            "tied": sizes.count(top),
            "share_of_answered": top / answered,
            "share_if_missing_agree": (top + n - answered) / n,
        }
    if n >= 2:
        value, (lo, hi) = stats.agreement(sizes, n), stats.agreement_interval(sizes, n, level)
        out["agreement"] = {"value": value, "ci": (lo, hi)}
        out["effective"] = {"value": 1 / value if value else None, "ci": (1 / hi, 1 / lo if lo else None)}
    if target is not None and n:
        k = counts.get(extractor.key(target), 0)
        out["target"] = {"text": target, "count": k, "share": k / n, "ci": stats.exact_interval(k, n, level)}
    return out


def _curve(sizes: list[int], n: int) -> list[tuple[int, float]]:
    points = sorted({round(1 + (n - 1) * i / 30) for i in range(31)}) if n else []
    return [(m, round(stats.expected_distinct(sizes, n, m), 3)) for m in points]


def _errors(
    values: list[Value], verdicts: list[bool | None], judge: Judge, field: dict[str, Any], level: float
) -> dict[str, Any]:
    """Wrong answers, kept apart from responses that gave no answer to judge."""
    right = Counter(v.key for v, ok in zip(values, verdicts, strict=True) if ok)
    wrong = Counter(v.key for v, ok in zip(values, verdicts, strict=True) if ok is False and v.key is not None)
    written = _written(values)
    k, judged, n = sum(wrong.values()), sum(wrong.values()) + sum(right.values()), len(values)
    out: dict[str, Any] = {
        "expect": list(judge.expect),
        "verify": judge.verify,
        "right": judged - k,
        "wrong": k,
        "no_answer": n - judged,
        "rate": _share(k, judged, level),
        "right_of_all": _share(judged - k, n, level),
        "wrong_answers": [
            {"key": key, "text": written[key], "count": c, "share_of_wrong": c / k} for key, c in wrong.most_common()
        ],
        "repeated": sum(c for c in wrong.values() if c > 1),
        "top_is_wrong": bool(
            field["top"] and field["top"]["tied"] == 1 and wrong[field["top"]["key"]] == field["top"]["count"]
        ),
        "dominant": None,
        "kind": "none",
        "vote": _vote(values, verdicts, level),
    }
    if k:
        top = wrong.most_common(1)[0][1]
        lo, hi = stats.modal_interval(top, k, level)
        out["dominant"] = {"share": top / k, "ci": (lo, hi)}
        out["kind"] = error_kind(lo, hi)
    return out


def _vote(values: list[Value], verdicts: list[bool | None], level: float) -> dict[str, Any]:
    """What would happen if only the most common of k responses were kept."""
    seen: Counter[str] = Counter()
    right: Counter[str] = Counter()
    for v, ok in zip(values, verdicts, strict=True):
        if v.key is not None:
            seen[v.key] += 1
            right[v.key] += ok is True
    n, answers = len(values), [(c, right[key]) for key, c in seen.items()]
    curve = []
    for k in VOTES:
        if n and (k == 1 or 5 * k <= n):  # Fewer than five separate votes say nothing about the next one.
            value = stats.vote_accuracy(answers, n, k)
            curve.append({"votes": k, "value": value, "ci": stats.vote_interval(value, n, k, level)})
    return {"favorite": stats.favorite(answers, n, level), "curve": curve}


def _near_misses(errors: dict[str, Any], extractor: Extractor) -> str | None:
    """Wrong answers with the accepted one inside, such as "40 pairs" for 40, are often reading mistakes."""
    accepted = [re.escape(key) for e in errors["expect"] if (key := extractor.key(e))]
    if not accepted:
        return None
    inside = re.compile(rf"(?<![\w.])(?:{'|'.join(accepted)})(?!\w|\.\d)", re.I)
    found = [a for a in errors["wrong_answers"] if inside.search(a["key"].replace(",", ""))]
    if not found:
        return None
    count = sum(a["count"] for a in found)
    return (
        f"{count} of {errors['wrong']} answers marked wrong contain the accepted answer, such as "
        f'"{found[0]["text"][:60]}". Read them: the extractor may be wrong, not the model.'
    )


def _share(k: int, n: int, level: float) -> dict[str, Any] | None:
    return {"value": k / n, "ci": stats.exact_interval(k, n, level)} if n else None


def error_kind(lo: float, hi: float) -> str:
    """Names the interval for the largest share any single wrong answer has among the wrong ones.

    The cuts at a half and a fifth are conventions, stated in docs/methods.md and in the report.
    """
    if lo > 0.5:
        return "systematic"  # Most errors are the same error.
    if hi < 0.2:
        return "scattered"  # No wrong answer accounts for a fifth of the errors.
    if lo > 0.2 and hi < 0.5:
        return "recurring"  # Some wrong answers keep coming back, and none is the majority.
    return "unsettled"


def _error_answers(field: dict[str, Any]) -> tuple[float, stats.Interval] | None:
    rate = field.get("errors", {}).get("rate")
    return (rate["value"], rate["ci"]) if rate else None


def _comparisons(
    groups: list[dict[str, Any]],
    responses: list[dict[str, Any]],
    extractors: Sequence[Extractor],
    baseline: Sequence[str],
    level: float,
    permutations: int | None,
) -> list[dict[str, Any]]:
    """Baseline model against the others on the same prompt, and baseline prompt on the same model."""
    models = list(dict.fromkeys(g["model"] for g in groups))
    prompts = list(dict.fromkeys(g["prompt"] for g in groups))
    judged = any("errors" in f for g in groups for f in g["fields"].values())
    if not baseline:
        if len(models) > 1:
            baseline = [models[0]]
        elif len(prompts) > 1 and not judged:
            baseline = [prompts[0]]
    for b in baseline:
        if b not in models and b not in prompts:
            raise DataError(f"baseline {b!r} is neither a prompt nor a model here")
    index = {(g["prompt"], g["model"]): i for i, g in enumerate(groups)}
    pairs = []
    for i, g in enumerate(groups):
        for b in baseline:
            for reference in ((g["prompt"], b), (b, g["model"])):
                j = index.get(reference)
                if j is not None and j != i and (j, i) not in pairs:
                    pairs.append((j, i))
    if permutations is None:
        # Enough for one real difference to stand out after adjusting for all the pairs.
        permutations = max(999, 20 * len(pairs))
    out = []
    for e in extractors:
        family = []
        for a, b in pairs:
            fa, fb = groups[a]["fields"][e.name], groups[b]["fields"][e.name]
            if not (fa["top"] and fb["top"] and fa["agreement"] and fb["agreement"]):
                continue
            row: dict[str, Any] = {"field": e.name, "baseline": a, "group": b}
            row["top"] = {
                "difference": fb["top"]["share"] - fa["top"]["share"],
                "ci": stats.modal_difference(fb["top"]["ci"], fa["top"]["ci"]),
            }
            x, y = fb["agreement"], fa["agreement"]
            d, ci = stats.difference(x["value"], x["ci"], y["value"], y["ci"])
            row["agreement"] = {"difference": d, "ci": ci}
            ea, eb = _error_answers(fa), _error_answers(fb)
            if ea and eb:
                d, ci = stats.difference(*eb, *ea)
                row["error_rate"] = {"difference": d, "ci": ci}
            keys = [_keys(groups[i], responses, e.name) for i in (a, b)]
            row["cross_agreement"] = stats.cross_agreement(
                Counter(keys[0]), len(keys[0]), Counter(keys[1]), len(keys[1])
            )
            row["p"] = stats.same_distribution_p(keys[0], keys[1], permutations)
            family.append(row)
        for row, q in zip(family, stats.benjamini_hochberg([r["p"] for r in family]), strict=True):
            row["q"] = q
        out += family
    return out


def _keys(group: dict[str, Any], responses: list[dict[str, Any]], field: str) -> list[Any]:
    start, end = group["responses"]
    found = (r["answers"][field]["key"] for r in responses[start:end])
    return [object() if k is None else k for k in found]


def _common_size(groups: list[dict[str, Any]], extractors: Sequence[Extractor]) -> None:
    """Distinct answers at one shared sample size, the only fair way to compare that number."""
    sizes = [g["n"] for g in groups if g["n"]]
    m = min(sizes) if sizes else 0
    for g in groups:
        for e in extractors:
            f = g["fields"][e.name]
            counts = [a["count"] for a in f["answers"]]
            value = stats.expected_distinct(counts, g["n"], m) if g["n"] else None
            f["distinct"]["at_common_size"] = {"m": m, "expected": value}


def _add_patterns(groups: list[dict[str, Any]], responses: list[dict[str, Any]], level: float) -> None:
    texts = [[r["text"] for r in responses[slice(*g["responses"])]] for g in groups]
    for i, g in enumerate(groups):
        found = find_patterns(texts[i], g["text"] or "", level)
        elsewhere = [t for j, h in enumerate(groups) if j != i and h["prompt"] == g["prompt"] for t in texts[j]]
        for pattern in found["found"]:
            pattern["elsewhere"] = share_elsewhere(pattern, elsewhere)
            del pattern["gram"]
        g["patterns"] = found


def _overall(groups: list[dict[str, Any]], extractors: Sequence[Extractor], level: float) -> list[dict[str, Any]]:
    """One line per model across prompts. Every prompt weighs the same."""
    out = []
    for model in dict.fromkeys(g["model"] for g in groups):
        mine = [g for g in groups if g["model"] == model]
        if len(mine) < 2:
            continue
        for e in extractors:
            fields = [g["fields"][e.name] for g in mine]
            row: dict[str, Any] = {
                "model": model,
                "field": e.name,
                "prompts": len(mine),
                "responses": sum(g["n"] for g in mine),
            }
            row |= {"top": _mean_top(fields, level), "agreement": _mean_agreement(fields, level)}
            row["error_rate"] = _mean_error_rate(fields, level)
            kinds = Counter(f["errors"]["kind"] for f in fields if "errors" in f)
            row["error_kinds"] = dict(kinds)
            row["vote"] = _mean_vote(fields, level)
            row["missing"] = dict(sum((Counter(f["missing"]) for f in fields), Counter()))
            out.append(row)
    return out


def _mean_top(fields: list[dict[str, Any]], level: float) -> dict[str, Any] | None:
    found = [f for f in fields if f["top"]]
    if not found:
        return None
    shares, lower = [f["top"]["share"] for f in found], [f["top"]["ci"][0] for f in found]
    return {
        "value": sum(shares) / len(shares),
        "ci": stats.mean_modal_interval(shares, lower, [f["n"] for f in found], level),
        "ci_like_these": stats.mean_like_these(shares, level, lower),
        "prompts": len(found),
    }


def _mean_agreement(fields: list[dict[str, Any]], level: float) -> dict[str, Any] | None:
    found = [f for f in fields if f["agreement"]]
    if not found:
        return None
    values = [f["agreement"]["value"] for f in found]
    mean = sum(values) / len(values)
    return {
        "value": mean,
        "ci": stats.mean_agreement_interval(mean, [f["n"] for f in found], level),
        "ci_like_these": stats.mean_like_these(values, level),
        "prompts": len(found),
    }


def _mean_error_rate(fields: list[dict[str, Any]], level: float) -> dict[str, Any] | None:
    found = [e for f in fields if (e := f.get("errors")) and e["rate"]]
    if not found:
        return None
    rates = [e["rate"]["value"] for e in found]
    mean = sum(rates) / len(rates)
    return {
        "value": mean,
        "ci": stats.mean_share_interval(mean, [e["right"] + e["wrong"] for e in found], level),
        "ci_like_these": stats.mean_like_these(rates, level),
        "prompts": len(found),
    }


def _mean_vote(fields: list[dict[str, Any]], level: float) -> dict[str, Any] | None:
    """The vote curve over a fixed set of prompts, at the sizes that every prompt has."""
    judged = [f for f in fields if "errors" in f and f["n"]]
    if not any(f["errors"]["right"] + f["errors"]["wrong"] for f in judged):
        return None
    curve = []
    for points in zip(*(f["errors"]["vote"]["curve"] for f in judged), strict=False):
        k, mean = points[0]["votes"], sum(p["value"] for p in points) / len(points)
        ci = stats.mean_share_interval(mean, [f["n"] // k for f in judged], level)
        curve.append({"votes": k, "value": mean, "ci": ci})
    favorites = Counter(f["errors"]["vote"]["favorite"] for f in judged)
    return {"prompts": len(judged), "favorites": dict(favorites), "curve": curve}
