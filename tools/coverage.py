"""How often the intervals miss the truth, by simulation with the library's own functions.

    uv run python tools/coverage.py

Draws samples from distributions whose true values are known and counts misses on each side. A 95%
interval should miss at most 2.5% of the time on each side. The tables in docs/methods.md are the
output of this script. It takes about a minute.
"""

from __future__ import annotations

import functools
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from rottenford.stats import agreement_interval, favorite, modal_interval, vote_accuracy, vote_interval, wilson

SAMPLES = 4000
SIZES = (25, 100, 400)


def with_tail(*heads: float, tail: int) -> list[float]:
    """A few common answers, and `tail` equally rare ones sharing what is left."""
    return [*heads, *[(1 - sum(heads)) / tail] * tail]


DISTRIBUTIONS = {
    "one answer at 98%, rest rare": with_tail(0.98, tail=500),
    "one answer at 90%, rest rare": with_tail(0.90, tail=500),
    "one answer at 50%, rest rare": with_tail(0.50, tail=500),
    "one answer at 10%, rest rare": with_tail(0.10, tail=500),
    "two answers at 50%": [0.5] * 2,
    "five answers at 20%": [0.2] * 5,
    "twenty answers at 5%": [0.05] * 20,
    "a hundred answers at 1%": [0.01] * 100,
    "33, 31, 12, 8%, rest rare": with_tail(0.33, 0.31, 0.12, 0.08, tail=100),
    "Zipf over 200 answers": [1 / (i * sum(1 / j for j in range(1, 201))) for i in range(1, 201)],
}


# The first answer is the right one.
VOTED = {
    "right 90%, wrong 10%": [0.9, 0.1],
    "right 60%, wrong 40%": [0.6, 0.4],
    "right 50%, wrong 50%": [0.5, 0.5],
    "right 40%, wrong 60%": [0.4, 0.6],
    "right 30%, rest rare": with_tail(0.30, tail=100),
    "right 30%, wrong 35, 35%": [0.30, 0.35, 0.35],
    "right 10%, rest rare": with_tail(0.10, tail=100),
}
VOTES = (3, 5, 10, 20)
VOTE_SAMPLES = 1000


def misses(job: tuple[str, int]) -> tuple[str, int, list[float]]:
    name, n = job
    p = np.array(DISTRIBUTIONS[name])
    draws = np.random.default_rng([n, list(DISTRIBUTIONS).index(name)]).multinomial(n, p / p.sum(), size=SAMPLES)
    top, pairs = draws.max(axis=1), (draws * (draws - 1)).sum(axis=1)
    # The agreement interval depends on the counts only through the number of matching pairs, and is
    # computed once for each value that came up.
    agree = functools.cache(lambda same: _agreement_from_pairs(same, n))
    modal = functools.cache(lambda k: modal_interval(k, n))
    naive = functools.cache(lambda k: wilson(k, n))
    out = []
    for values, interval, truth in (
        (top, naive, p.max()),
        (top, modal, p.max()),
        (pairs, agree, float((p**2).sum())),
    ):
        found = np.array([interval(int(v)) for v in values])
        out += [100 * np.mean(found[:, 0] > truth), 100 * np.mean(found[:, 1] < truth)]
        out.append(100 * np.mean(found[:, 1] - found[:, 0]))
    return name, n, out


def vote_misses(job: tuple[str, int]) -> tuple[str, int, list[str]]:
    """The same for the accuracy of a vote. The truth is a vote among draws from the distribution itself."""
    name, n = job
    p = VOTED[name]
    draws = np.random.default_rng([n, list(VOTED).index(name)]).multinomial(n, p, size=VOTE_SAMPLES)
    samples = [[(int(c), int(c) if i == 0 else 0) for i, c in enumerate(d) if c] for d in draws]
    endless = 10**8
    population = [(round(q * endless), round(q * endless) if i == 0 else 0) for i, q in enumerate(p)]
    population = [(c, r) for c, r in population if c]
    size = sum(c for c, _ in population)
    interval = functools.cache(lambda value, k: vote_interval(value, n, k))
    cells = []
    for k in VOTES:
        if 5 * k > n:
            cells.append("")
            continue
        truth = vote_accuracy(population, size, k)
        found = np.array([interval(round(vote_accuracy(s, n, k), 12), k) for s in samples])
        below, above = 100 * np.mean(found[:, 0] > truth), 100 * np.mean(found[:, 1] < truth)
        cells.append(f"{below:.1f} / {above:.1f}")
    named = [favorite(s, n) for s in samples]
    cells += [f"{100 * named.count(kind) / len(named):.1f}" for kind in ("right", "wrong", "unsettled")]
    return name, n, cells


def _agreement_from_pairs(same: int, n: int) -> tuple[float, float]:
    """agreement_interval for any counts with this many ordered matching pairs."""
    counts = []
    while same:  # Greedy: the largest c with c * (c - 1) <= same. The remainder is always even.
        c = int((1 + (1 + 4 * same) ** 0.5) / 2)
        counts.append(c)
        same -= c * (c - 1)
    return agreement_interval(counts, n)


def main() -> None:
    jobs = [(name, n) for n in SIZES for name in DISTRIBUTIONS]
    print(f"{SAMPLES} samples per row. Misses in %: true value below the interval / above it. Width in points.\n")
    print("| True distribution | n | Wilson on the winner | Modal interval | width | Agreement interval | width |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    with ProcessPoolExecutor() as pool:
        for name, n, (a, b, _, c, d, w, e, f, v) in pool.map(misses, jobs):
            print(f"| {name} | {n} | {a:.1f} / {b:.1f} | {c:.1f} / {d:.1f} | {w:.0f} | {e:.1f} / {f:.1f} | {v:.0f} |")
        print(
            f"\nVotes, {VOTE_SAMPLES} samples per row. The last three columns say what the report calls the favorite.\n"
        )
        head = ["True distribution", "n", *(f"vote of {k}" for k in VOTES), "right", "wrong", "unsettled"]
        print("| " + " | ".join(head) + " |\n|---|" + "---:|" * (len(head) - 1))
        for name, n, cells in pool.map(vote_misses, [(name, n) for n in (25, 100, 400) for name in VOTED]):
            print(f"| {name} | {n} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    main()
