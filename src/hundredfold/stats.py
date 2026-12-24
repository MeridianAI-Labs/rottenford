"""The statistics. Pure Python, no dependencies. docs/methods.md derives every formula.

Everything here takes *counts*: how many responses gave each distinct answer. `n` is always the
number of responses, which can be larger than sum(counts) when some answers could not be
extracted. Those responses stay in the denominator and never match anything.

The model behind every interval: responses are independent draws from one fixed distribution.
"""

from __future__ import annotations

import math
import random
from collections import Counter
from collections.abc import Callable, Hashable, Mapping, Sequence
from statistics import NormalDist

Interval = tuple[float, float]


def _bisect(f: Callable[[float], bool], lo: float, hi: float) -> float:
    """Where f switches from False to True on [lo, hi]."""
    for _ in range(80):
        mid = (lo + hi) / 2
        if f(mid):
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def _incomplete_beta(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta function, by Lentz's continued fraction."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    if x > (a + 1) / (a + b + 2):
        return 1.0 - _incomplete_beta(b, a, 1 - x)
    log_front = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x)
    tiny = 1e-300
    c, d = 1.0, 1 - (a + b) * x / (a + 1)
    d = 1 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 10_000):
        for step in (
            m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
            -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1)),
        ):
            d = 1 + step * d
            d = 1 / (d if abs(d) > tiny else tiny)
            c = 1 + step / c
            c = c if abs(c) > tiny else tiny
            h *= d * c
        if abs(d * c - 1) < 1e-14:
            break
    return math.exp(log_front) * h / a


def binomial_tail(k: int, n: int, p: float) -> float:
    """P(X >= k) for X ~ Binomial(n, p)."""
    if k <= 0:
        return 1.0
    if k > n:
        return 0.0
    return _incomplete_beta(k, n - k + 1, p)


def _check(k: int, n: int, level: float) -> None:
    if n < 1 or not 0 <= k <= n:
        raise ValueError(f"need 0 <= k <= n and n >= 1, got k={k}, n={n}")
    if not 0 < level < 1:
        raise ValueError(f"confidence level must be between 0 and 1, got {level}")


def wilson(k: int, n: int, level: float = 0.95) -> Interval:
    """Wilson interval for the share of ONE answer that was named before looking at the data."""
    _check(k, n, level)
    z = NormalDist().inv_cdf(0.5 + level / 2)
    p, denom = k / n, 1 + z * z / n
    mid = p + z * z / (2 * n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    lo = 0.0 if k == 0 else (mid - half) / denom
    hi = 1.0 if k == n else (mid + half) / denom
    return lo, hi


def modal_interval(k: int, n: int, level: float = 0.95) -> Interval:
    """Interval for the share of the most common answer, whichever answer that is.

    `k` is the largest count. Choosing the winner after seeing the data inflates its share, so an
    ordinary binomial interval starts too high. If no answer has true share above p, then

        P(some answer is seen k or more times) <= P(Binomial(n, p) >= k) / p,

    a union bound sharpened by convexity. The lower limit is the p where that equals alpha / 2.
    The upper limit is Clopper-Pearson, which stays valid because the true favorite can never be
    seen more often than the observed winner. Coverage is at least `level` for every distribution.
    """
    _check(k, n, level)
    tail = (1 - level) / 2
    if k == 0:
        lo = 0.0
    elif k == n:
        lo = 0.0 if n == 1 else tail ** (1 / (n - 1))
    elif k == 1:
        lo = 0.0
    else:
        lo = _bisect(lambda p: binomial_tail(k, n, p) >= tail * p, 0.0, (k - 1) / (n - 1))
    hi = 1.0 if k == n else _bisect(lambda p: 1 - binomial_tail(k + 1, n, p) <= tail, 0.0, 1.0)
    return lo, hi


def agreement(counts: Sequence[int], n: int) -> float:
    """Chance that two different responses give the same answer. Unbiased for sum(p_i ** 2)."""
    if n < 2:
        raise ValueError("agreement needs at least two responses")
    return sum(c * (c - 1) for c in counts) / (n * (n - 1))


def agreement_interval(counts: Sequence[int], n: int, level: float = 0.95) -> Interval:
    """Approximate interval for agreement: a score interval with the worst-case variance.

    The variance of the estimate depends on sum(p ** 3), which is unknown but never larger than
    agreement ** 1.5. Using that ceiling needs no tuning and is wider than necessary when many
    answers share the lead. Coverage was simulated, not proved: see docs/methods.md.
    """
    estimate = agreement(counts, n)
    z = NormalDist().inv_cdf(0.5 + level / 2)
    pairs = n * (n - 1) / 2

    def rejected(lam: float) -> bool:
        variance: float = (2 * (n - 2) * (lam**1.5 - lam * lam) + (lam - lam * lam)) / pairs
        return (estimate - lam) ** 2 > z * z * variance

    lo = 0.0 if estimate == 0 else _bisect(lambda x: not rejected(x), 0.0, estimate)
    hi = 1.0 if estimate == 1 else _bisect(rejected, estimate, 1.0)
    return lo, hi


def expected_distinct(counts: Sequence[int], n: int, m: int) -> float:
    """Distinct answers expected in a random subset of m of the n responses (rarefaction)."""
    if not 0 <= m <= n:
        raise ValueError(f"cannot rarefy {n} responses to {m}")
    total = 0.0
    log_all = math.lgamma(n - m + 1) - math.lgamma(n + 1)
    for c in counts:
        if n - c < m:
            total += 1
        else:
            log_miss = math.lgamma(n - c + 1) - math.lgamma(n - c - m + 1) + log_all
            total += -math.expm1(log_miss)
    return total


def coverage(counts: Sequence[int]) -> float | None:
    """Good-Turing estimate of the chance that the next answer is one already seen."""
    seen = sum(counts)
    return None if seen == 0 else 1 - sum(1 for c in counts if c == 1) / seen


def difference(a: float, a_ci: Interval, b: float, b_ci: Interval) -> tuple[float, Interval]:
    """a - b, with an interval built from the two separate intervals (Newcombe / MOVER)."""
    d = a - b
    lo = d - math.hypot(a - a_ci[0], b_ci[1] - b)
    hi = d + math.hypot(a_ci[1] - a, b - b_ci[0])
    return d, (max(-1.0, lo), min(1.0, hi))


def cross_agreement(a: Mapping[Hashable, int], n_a: int, b: Mapping[Hashable, int], n_b: int) -> float:
    """Chance that one response from each group gives the same answer."""
    return sum(c * b.get(answer, 0) for answer, c in a.items()) / (n_a * n_b)


def same_distribution_p(a: Sequence[Hashable], b: Sequence[Hashable], permutations: int = 999, seed: int = 0) -> float:
    """Permutation test of "both groups answer from the same distribution".

    The statistic is agreement within a, plus within b, minus twice the agreement between them.
    Pass a unique object for a response that must match nothing.
    """
    n_a, n_b = len(a), len(b)
    if n_a < 2 or n_b < 2:
        raise ValueError("the test needs at least two responses per group")
    pool = [*a, *b]
    total = Counter(pool)
    repeated = {answer: c for answer, c in total.items() if c > 1}

    def statistic(first: Counter[Hashable]) -> float:
        aa = bb = ab = 0
        for answer, c in repeated.items():
            x = first.get(answer, 0)
            y = c - x
            aa += x * (x - 1)
            bb += y * (y - 1)
            ab += x * y
        return aa / (n_a * (n_a - 1)) + bb / (n_b * (n_b - 1)) - 2 * ab / (n_a * n_b)

    observed = statistic(Counter(a))
    rng = random.Random(seed)
    as_extreme = sum(statistic(Counter(rng.sample(pool, n_a))) >= observed - 1e-12 for _ in range(permutations))
    return (as_extreme + 1) / (permutations + 1)


def samples_to_settle(k: int, n: int, limit: float, level: float = 0.95, most: int = 100_000) -> int | None:
    """Roughly how many responses would put the modal interval on one side of `limit`,
    if the observed share stayed the same. None if more than `most`."""
    size = n
    while size <= most:
        lo, hi = modal_interval(round(k / n * size), size, level)
        if lo > limit or hi <= limit:
            return size
        size = math.ceil(size * 1.25)
    return None


def student_t_quantile(p: float, df: int) -> float:
    """Quantile of Student's t, for p >= 0.5."""
    if p <= 0.5:
        return 0.0
    x = _bisect(lambda x: _incomplete_beta(df / 2, 0.5, x) >= 2 * (1 - p), 0.0, 1.0)
    return math.sqrt(df * (1 - x) / x)


def mean_these(estimates: Sequence[float], intervals: Sequence[Interval]) -> tuple[float, Interval]:
    """Mean over a fixed set of prompts. The interval covers only the noise of sampling responses."""
    n = len(estimates)
    mean = sum(estimates) / n
    below = math.sqrt(sum((e - lo) ** 2 for e, (lo, _) in zip(estimates, intervals, strict=True))) / n
    above = math.sqrt(sum((hi - e) ** 2 for e, (_, hi) in zip(estimates, intervals, strict=True))) / n
    return mean, (max(0.0, mean - below), min(1.0, mean + above))


def mean_like_these(estimates: Sequence[float], level: float = 0.95) -> Interval | None:
    """t interval for the mean over prompts *like* these, treating them as a random sample.

    None below 10 prompts, or when every prompt gave the same value and the spread is unknown.
    """
    n = len(estimates)
    if n < 10 or max(estimates) == min(estimates):
        return None
    mean = sum(estimates) / n
    sd = math.sqrt(sum((e - mean) ** 2 for e in estimates) / (n - 1))
    half = student_t_quantile(0.5 + level / 2, n - 1) * sd / math.sqrt(n)
    return max(0.0, mean - half), min(1.0, mean + half)


def benjamini_hochberg(p_values: Sequence[float]) -> list[float]:
    """Adjusted p-values that control the false discovery rate over one family of tests."""
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i], reverse=True)
    adjusted, smallest = [0.0] * m, 1.0
    for position, i in enumerate(order):
        smallest = min(smallest, p_values[i] * m / (m - position))
        adjusted[i] = smallest
    return adjusted
