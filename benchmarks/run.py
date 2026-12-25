"""Checks the measures on real models, where 10,000 responses per group stand in for the truth.

    uv run python benchmarks/run.py

For each of 254 groups (127 GSM8K problems, two Llama 3 models), draws small samples from the
10,000 answers, measures them as the report would, and compares with the full set. The tables in
docs/benchmark.md are the output of this script. It takes about two minutes.
"""

from __future__ import annotations

import functools
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np

from rottenford.analyze import error_kind
from rottenford.stats import (
    agreement_interval,
    exact_interval,
    favorite,
    modal_interval,
    vote_accuracy,
    vote_interval,
    wilson,
)

DRAWS = 200
SIZES = (10, 25, 100, 400)
GROUPS = [json.loads(line) for line in Path(__file__).with_name("gsm8k_counts.jsonl").open(encoding="utf-8")]
MISSES = ("Wilson on the winner", "Modal share", "Two responses match", "Error rate", "Vote of 5")
VOTES = (1, 3, 5, 10, 20, 50)

wilson, modal_interval, exact_interval = map(functools.cache, (wilson, modal_interval, exact_interval))


vote_interval, favorite = map(functools.cache, (vote_interval, favorite))


@functools.cache
def vote_of_5(answers: tuple[tuple[int, int], ...], n: int) -> tuple[float, float]:
    """Rounded to a tenth of a point, so that one interval serves many samples."""
    return vote_interval(round(vote_accuracy(answers, n, 5), 3), n, 5)


def ballots(counts: np.ndarray, right: np.ndarray) -> tuple[tuple[int, int], ...]:
    """(times seen, times right) for each answer, sorted so that equal samples are computed once."""
    return tuple(sorted((int(c), int(c) if r else 0) for c, r in zip(counts, right, strict=True) if c))


def true_kind(wrong: np.ndarray) -> str:
    share = wrong.max() / wrong.sum()
    return "systematic" if share > 0.5 else "scattered" if share < 0.2 else "recurring"


def measure(job: tuple[int, int]) -> dict[str, Any]:
    index, n = job
    group = GROUPS[index]
    counts = np.array([*group["answers"].values(), group["n"] - sum(group["answers"].values())])
    right = np.array([a == group["expect"] for a in group["answers"]] + [False])
    answered = np.array([True] * len(group["answers"]) + [False])
    total = group["n"]
    share = counts[answered].max() / total
    agree = float((counts[answered] * (counts[answered] - 1.0)).sum() / (total * (total - 1.0)))
    wrong = counts[answered & ~right]
    rate = wrong.sum() / counts[answered].sum()
    everyone = ballots(counts[answered], right[answered])
    voted = vote_accuracy(everyone, total, 5)
    truly = "right" if counts[right].sum() == counts[answered].max() else "wrong"

    out: dict[str, Any] = {"n": n, "missed": Counter(), "top_found": 0, "kinds": Counter(), "judged_kind": rate >= 0.1}
    out["favorites"] = Counter()
    draws = np.random.default_rng([index, n]).multivariate_hypergeometric(counts, n, size=DRAWS)
    for draw in draws:
        kept, bad = draw[answered], int(draw[answered & ~right].sum())
        top = int(kept.max())
        found = {
            "Wilson on the winner": (wilson(top, n), share),
            "Modal share": (modal_interval(top, n), share),
            "Two responses match": (agreement_interval([int(k) for k in kept if k > 1], n), agree),
            "Error rate": (exact_interval(bad, int(kept.sum())), rate),
        }
        sample = ballots(kept, right[answered])
        if n >= 25:
            found["Vote of 5"] = (vote_of_5(sample, n), voted)
        best, worst = max(r for _, r in (*sample, (0, 0))), max(c - r for c, r in (*sample, (0, 0)))
        named = favorite(((best, best), (worst, 0)), n)  # Only the leader of each kind matters.
        out["favorites"][named if named == "unsettled" else "right" if named == truly else "wrong"] += 1
        out["missed"].update(name for name, ((lo, hi), truth) in found.items() if not lo <= truth <= hi)
        out["top_found"] += counts[answered][kept.argmax()] == counts[answered].max()
        if out["judged_kind"]:
            verdict = error_kind(*modal_interval(int(draw[answered & ~right].max()), bad)) if bad else "unsettled"
            verdict = verdict if verdict == "unsettled" else "right" if verdict == true_kind(wrong) else "wrong"
            out["kinds"][verdict] += 1
    return out


def main() -> None:
    jobs = [(i, n) for n in SIZES for i in range(len(GROUPS))]
    with ProcessPoolExecutor() as pool:
        curves = pool.map(curve, range(len(GROUPS)), chunksize=4)
        rows = list(pool.map(measure, jobs, chunksize=4))

    print("Intervals that miss the value from 10,000 responses, in % of samples: mean over groups (worst group)\n")
    print("| Responses | " + " | ".join(MISSES) + " |\n|---:|" + "---:|" * len(MISSES))
    for n in SIZES:
        cells = []
        for name in MISSES:
            missed = [100 * r["missed"][name] / DRAWS for r in rows if r["n"] == n]
            cells.append("" if name == "Vote of 5" and n < 25 else f"{np.mean(missed):.1f} ({max(missed):.0f})")
        print(f"| {n} | " + " | ".join(cells) + " |")

    print("\nWhat a sample of each size gets right, in % of samples\n")
    print(
        "| Responses | Finds the most common answer | Names the kind of error | Says it cannot tell | Names it wrong |"
    )
    print("|---:|---:|---:|---:|---:|")
    for n in SIZES:
        mine = [r for r in rows if r["n"] == n]
        kinds = sum((r["kinds"] for r in mine), Counter())
        parts = [100 * kinds[k] / kinds.total() for k in ("right", "unsettled", "wrong")]
        top = 100 * np.mean([r["top_found"] for r in mine]) / DRAWS
        print(f"| {n} | {top:.1f} | " + " | ".join(f"{p:.1f}" for p in parts) + " |")

    print("\nWhether the model's favorite answer is right or wrong, in % of samples\n")
    print("| Responses | Settles it | Says it cannot tell | Gets it wrong |\n|---:|---:|---:|---:|")
    for n in SIZES:
        named = sum((r["favorites"] for r in rows if r["n"] == n), Counter())
        parts = [100 * named[k] / named.total() for k in ("right", "unsettled", "wrong")]
        print(f"| {n} | " + " | ".join(f"{p:.1f}" for p in parts) + " |")

    summary()
    votes(list(curves))


def curve(index: int) -> list[float]:
    g = GROUPS[index]
    answers = [(c, c if a == g["expect"] else 0) for a, c in g["answers"].items()]
    return [vote_accuracy(answers, g["n"], k) for k in VOTES]


def votes(curves: list[list[float]]) -> None:
    """What voting does to accuracy, from all 10,000 responses to each problem."""
    print("\n| Model | Problems | " + " | ".join(f"{k} vote{'s' * (k > 1)}" for k in VOTES) + " |")
    print("|---|---:|" + "---:|" * len(VOTES))
    for model in dict.fromkeys(g["model"] for g in GROUPS):
        mine = [
            (max(g["answers"], key=g["answers"].get) == g["expect"], c)
            for g, c in zip(GROUPS, curves, strict=True)
            if g["model"] == model
        ]
        for name, kinds in (
            (f"{model}, all", (True, False)),
            ("its favorite answer is right", (True,)),
            ("its favorite answer is wrong", (False,)),
        ):
            found = [c for kind, c in mine if kind in kinds]
            print(f"| {name} | {len(found)} | " + " | ".join(f"{100 * v:.1f}%" for v in np.mean(found, axis=0)) + " |")


def summary() -> None:
    """What the full counts say about the two models."""
    by_model: dict[str, dict[int, dict[str, Any]]] = {}
    for g in GROUPS:
        wrong = {a: c for a, c in g["answers"].items() if a != g["expect"]}
        bad, judged = sum(wrong.values()), sum(g["answers"].values())
        top = max(wrong, key=lambda a: wrong[a]) if wrong else None
        by_model.setdefault(g["model"], {})[g["problem"]] = {
            "rate": bad / judged,
            "top": top,
            "share": wrong[top] / bad if top else 0.0,
            "majority_wrong": max(g["answers"], key=lambda a: g["answers"][a]) != g["expect"],
        }
    print("\n| Model | Mean error rate | Wrong 10% of the time or more | of these, most errors are the same one |")
    print("|---|---:|---:|---:|")
    for model, problems in by_model.items():
        hard = [p for p in problems.values() if p["rate"] >= 0.1]
        same = sum(p["share"] > 0.5 for p in hard)
        rate = np.mean([p["rate"] for p in problems.values()])
        print(f"| {model} | {100 * rate:.1f}% | {len(hard)} of {len(problems)} | {same} |")
    small, large = by_model.values()
    both = [p for p in small if min(small[p]["rate"], large[p]["rate"]) >= 0.1]
    shared = [p for p in both if small[p]["top"] == large[p]["top"]]
    print(f"\nProblems both models get wrong 10% of the time or more: {len(both)}.")
    print(f"In {len(shared)} of them the two models share the most common wrong answer.")
    for model, problems in by_model.items():
        print(f"{model}: the most common answer is wrong in {sum(p['majority_wrong'] for p in problems.values())}.")


if __name__ == "__main__":
    main()
