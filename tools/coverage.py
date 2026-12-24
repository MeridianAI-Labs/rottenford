"""How often the intervals miss the truth, by simulation with the library's own functions.

    uv run python tools/coverage.py

Draws samples from distributions whose true values are known and counts misses on each side. A 95%
interval should miss at most 2.5% of the time on each side. The tables in docs/methods.md are the
output of this script. It takes under a minute.
"""

from __future__ import annotations

import functools
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from hundredfold.stats import agreement_interval, modal_interval, wilson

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


if __name__ == "__main__":
    main()
