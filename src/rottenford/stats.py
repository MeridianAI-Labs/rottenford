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
from statistics import NormalDist, fmean, stdev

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


def binomial_tail(k: float, n: float, p: float) -> float:
    """P(X >= k) for X ~ Binomial(n, p), continued smoothly between whole numbers."""
    if k <= 0:
        return 1.0
    if k > n:
        return 0.0
    return _incomplete_beta(k, n - k + 1, p)


def _check(k: float, n: float, level: float) -> None:
    if n < 1 or not 0 <= k <= n:
        raise ValueError(f"need 0 <= k <= n and n >= 1, got k={k}, n={n}")
    if not 0 < level < 1:
        raise ValueError(f"confidence level must be between 0 and 1, got {level}")


def wilson(k: int, n: int, level: float = 0.95) -> Interval:
    """Wilson interval for a share. Close to the stated level on average, below it for rare events.

    The report uses `exact_interval`. This one is here to compare with results published elsewhere.
    """
    _check(k, n, level)
    z = NormalDist().inv_cdf(0.5 + level / 2)
    p, denom = k / n, 1 + z * z / n
    mid = p + z * z / (2 * n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    lo = 0.0 if k == 0 else (mid - half) / denom
    hi = 1.0 if k == n else (mid + half) / denom
    return lo, hi


def exact_interval(k: float, n: float, level: float = 0.95) -> Interval:
    """Clopper-Pearson interval for the share of an event that was named before looking at the data.

    Each side misses at most (1 - level) / 2 of the time, for every n and every true share. Counts
    may be fractional, which the pooled means below rely on.
    """
    _check(k, n, level)
    tail = (1 - level) / 2
    lo = 0.0 if k <= 0 else _bisect(lambda p: binomial_tail(k, n, p) >= tail, 0.0, 1.0)
    hi = 1.0 if k >= n else _bisect(lambda p: 1 - binomial_tail(k + 1, n, p) <= tail, 0.0, 1.0)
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
    return lo, exact_interval(k, n, level)[1]


def agreement(counts: Sequence[int], n: int) -> float:
    """Chance that two different responses give the same answer. Unbiased for sum(p_i ** 2)."""
    if n < 2:
        raise ValueError("agreement needs at least two responses")
    return sum(c * (c - 1) for c in counts) / (n * (n - 1))


def agreement_interval(counts: Sequence[int], n: int, level: float = 0.95) -> Interval:
    """Interval for agreement, from the case that makes it hardest to estimate.

    For a given agreement, the estimate varies most when one answer has all the repeats and the
    rest never come up twice. There, agreement is that answer's share squared, so the exact
    interval for a share answers the question. For other shapes the coverage was simulated, not
    proved, and the interval is wider than necessary: see docs/methods.md.
    """
    if n < 2:
        raise ValueError("agreement needs at least two responses")
    pairs = sum(c * (c - 1) for c in counts)
    if pairs == 0:
        return 0.0, exact_interval(1, n, level)[1] ** 2
    lo, hi = exact_interval((1 + math.sqrt(1 + 4 * pairs)) / 2, n, level)
    return lo**2, hi**2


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


def _binomial_pmf(c: int, q: float, most: int) -> list[float]:
    """P(Binomial(c, q) = x) for x from 0 to `most`."""
    log_q, log_miss = math.log(q), math.log1p(-q)
    whole = math.lgamma(c + 1)
    return [
        math.exp(whole - math.lgamma(x + 1) - math.lgamma(c - x + 1) + x * log_q + (c - x) * log_miss)
        if x <= c
        else 0.0
        for x in range(most + 1)
    ]


def vote_accuracy(answers: Sequence[tuple[int, int]], n: int, k: int) -> float:
    """Chance that the most common of k responses is right, over every subset of k of the n.

    `answers` holds (times seen, times judged right) for each distinct answer. Ties are broken at
    random. Responses without an answer cast no vote, and a subset without any vote is not right.
    Unbiased for the accuracy of a vote among k new responses.
    """
    if not 1 <= k <= n:
        raise ValueError(f"cannot take a vote of {k} from {n} responses")
    if sum(c for c, _ in answers) > n or any(not 0 <= right <= c for c, right in answers):
        raise ValueError("counts must add up to at most n, with at most as many right as seen")
    if k == n:
        top = max((c for c, _ in answers), default=0)
        tied = [right / c for c, right in answers if c == top and c]
        return sum(tied) / len(tied) if tied else 0.0
    # A subset of size k has the distribution of independent binomials given that they add up to k.
    # Any rate q gives the same answer, and k / n keeps the terms away from underflow.
    q = k / n
    kinds = Counter((c, right / c) for c, right in answers if c)
    total = 0.0
    for won in range(1, min(k, max((c for c, _ in kinds), default=0)) + 1):
        able = [(c, right, times) for (c, right), times in kinds.items() if c >= won]
        most_tied = k // won
        # chance[t][m]: t answers have exactly `won` votes, the others fewer, m votes used in all.
        # credit[t][m]: the same, times how many of those t answers are right.
        chance = [[0.0] * (k + 1) for _ in range(most_tied + 1)]
        credit = [[0.0] * (k + 1) for _ in range(most_tied + 1)]
        chance[0][0] = 1.0
        added = 0
        for c, right, times in able:
            if c == won == 1:  # Answers seen once: how many of them get their vote is one binomial.
                _add_singles(chance, credit, _binomial_pmf(times, q, k), right)
                added += times
                continue
            pmf = _binomial_pmf(c, q, won)
            for _ in range(times):
                _add_answer(chance, credit, pmf, right, added)
                added += 1
        # Everything that cannot reach `won` votes acts as one large answer that never wins.
        rest = _binomial_pmf(n - sum(c * times for c, _, times in able), q, k)
        for t in range(1, most_tied + 1):
            total += sum(credit[t][m] * rest[k - m] for m in range(t * won, k + 1)) / t
    return min(1.0, total / _binomial_pmf(n, q, k)[k])


def _add_answer(
    chance: list[list[float]], credit: list[list[float]], pmf: list[float], right: float, added: int
) -> None:
    """One more answer, with `pmf[x]` its chance of x votes. The last entry is the winning number."""
    won, k = len(pmf) - 1, len(chance[0]) - 1
    for t in range(len(chance) - 1, -1, -1):
        first = t * won
        last = min(k, first + max(0, added + 1 - t) * (won - 1))  # Beyond these every entry is zero.
        new_chance, new_credit = [0.0] * (k + 1), [0.0] * (k + 1)
        for m in range(first, last + 1):
            for x in range(min(won - 1, m) + 1):
                new_chance[m] += pmf[x] * chance[t][m - x]
                new_credit[m] += pmf[x] * credit[t][m - x]
            if t:
                before = chance[t - 1][m - won]
                new_chance[m] += pmf[won] * before
                new_credit[m] += pmf[won] * (credit[t - 1][m - won] + right * before)
        chance[t], credit[t] = new_chance, new_credit


def _add_singles(chance: list[list[float]], credit: list[list[float]], pmf: list[float], right: float) -> None:
    """Many equal answers at once, when one vote is the winning number, so votes used and ties agree."""
    k = len(chance) - 1
    old = [chance[t][t] for t in range(k + 1)], [credit[t][t] for t in range(k + 1)]
    for t in range(k + 1):
        chance[t][t] = sum(pmf[j] * old[0][t - j] for j in range(t + 1))
        credit[t][t] = sum(pmf[j] * (old[1][t - j] + j * right * old[0][t - j]) for j in range(t + 1))


def vote_interval(value: float, n: int, k: int, level: float = 0.95) -> Interval:
    """Interval for the accuracy of a vote among k, from n responses.

    n responses contain n // k votes that share nothing. The average over all subsets never varies
    more than the average of those few (Hoeffding, 1963), so an exact interval for that many yes
    or no outcomes is conservative. docs/methods.md simulates it.
    """
    votes = n // k
    return exact_interval(min(value * votes, votes), votes, level)


def favorite(answers: Sequence[tuple[int, int]], n: int, level: float = 0.95) -> str:
    """Whether the model's most common answer is "right", "wrong" or "unsettled".

    That answer is where a vote ends up as it grows. Settled when the lower limit for the share of
    the most common answer is above the upper limit for any answer of the other kind.
    """
    if not answers:
        return "unsettled"
    top, right = max(answers)
    if right not in (0, top):
        return "unsettled"  # A verifier accepted this answer only some of the time.
    others = [c for c, r in answers if (r < c if right else r > 0)]
    lowest = modal_interval(top, n, level)[0]
    return (
        ("right" if right else "wrong") if lowest > exact_interval(max(others, default=0), n, level)[1] else "unsettled"
    )


def difference(a: float, a_ci: Interval, b: float, b_ci: Interval) -> tuple[float, Interval]:
    """a - b, with an interval built from the two separate intervals (Newcombe / MOVER)."""
    d = a - b
    lo = d - math.hypot(a - a_ci[0], b_ci[1] - b)
    hi = d + math.hypot(a_ci[1] - a, b - b_ci[0])
    return d, (max(-1.0, lo), min(1.0, hi))


def modal_difference(a_ci: Interval, b_ci: Interval) -> Interval:
    """Interval for the difference between two most common shares: every value both intervals allow.

    Combining distances from the estimates, as `difference` does, would trust estimates that are
    too high by an amount that depends on how varied each group is.
    """
    return a_ci[0] - b_ci[1], a_ci[1] - b_ci[0]


def cross_agreement(a: Mapping[Hashable, int], n_a: int, b: Mapping[Hashable, int], n_b: int) -> float:
    """Chance that one response from each group gives the same answer."""
    return sum(c * b.get(answer, 0) for answer, c in a.items()) / (n_a * n_b)


def same_distribution_p(a: Sequence[Hashable], b: Sequence[Hashable], permutations: int = 999, seed: int = 0) -> float:
    """Permutation test of "both groups answer from the same distribution".

    The statistic is agreement within a, plus within b, minus twice the agreement between them.
    Pass a unique object for a response that must match nothing. Stops early once 20 shuffles are
    as extreme as the data, which keeps the p-value valid (Besag and Clifford, 1991).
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
    as_extreme = 0
    for shuffles in range(1, permutations + 1):
        as_extreme += statistic(Counter(rng.sample(pool, n_a))) >= observed - 1e-12
        if as_extreme == 20:
            return as_extreme / shuffles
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


def mean_share_interval(mean: float, sizes: Sequence[int], level: float = 0.95) -> Interval:
    """Interval for the mean of an event's share over a fixed set of prompts, such as an error rate.

    The total count over prompts is a sum of independent yes or no outcomes, whose tails are never
    heavier than those of one binomial with the same mean (Hoeffding, 1956). With unequal sizes
    every prompt counts as much as the smallest one, which is conservative in simulations.
    """
    n = len(sizes) * min(sizes)
    return exact_interval(min(mean * n, n), n, level)


def mean_modal_interval(
    shares: Sequence[float], lower: Sequence[float], sizes: Sequence[int], level: float = 0.95
) -> Interval:
    """Interval for the mean over prompts of the most common answer's share.

    Each observed share is too high on average and averaging does not remove that, so the lower
    limit is the mean of the prompts' own lower limits. The upper one treats each winner as an
    answer named in advance, which can only overstate it.
    """
    mean = sum(shares) / len(shares)
    return sum(lower) / len(lower), mean_share_interval(mean, sizes, level)[1]


def mean_agreement_interval(mean: float, sizes: Sequence[int], level: float = 0.95) -> Interval:
    """Approximate interval for mean agreement over a fixed set of prompts.

    A score interval with the largest variance agreement can have, sum(p ** 3) = agreement ** 1.5.
    """
    z = NormalDist().inv_cdf(0.5 + level / 2)

    def rejected(x: float) -> bool:
        spread = x**1.5 - x * x, x - x * x
        variance = sum((2 * (n - 2) * spread[0] + spread[1]) * 2 / (n * (n - 1)) for n in sizes) / len(sizes) ** 2
        return bool((mean - x) ** 2 > z * z * variance)

    lo = 0.0 if mean <= 0 else _bisect(lambda x: not rejected(x), 0.0, mean)
    hi = 1.0 if mean >= 1 else _bisect(rejected, mean, 1.0)
    return lo, hi


def mean_like_these(
    estimates: Sequence[float], level: float = 0.95, lower: Sequence[float] | None = None
) -> Interval | None:
    """t interval for the mean over prompts *like* these, treating them as a random sample.

    `lower` replaces the estimates in the lower limit when they are biased upward. None below 10
    prompts, or when every prompt gave the same value and the spread is unknown.
    """
    n = len(estimates)
    if n < 10 or max(estimates) == min(estimates):
        return None
    t = student_t_quantile(0.5 + level / 2, n - 1) / math.sqrt(n)
    low = lower if lower is not None else estimates
    return max(0.0, fmean(low) - t * stdev(low)), min(1.0, fmean(estimates) + t * stdev(estimates))


def benjamini_hochberg(p_values: Sequence[float]) -> list[float]:
    """Adjusted p-values that control the false discovery rate over one family of tests."""
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i], reverse=True)
    adjusted, smallest = [0.0] * m, 1.0
    for position, i in enumerate(order):
        smallest = min(smallest, p_values[i] * m / (m - position))
        adjusted[i] = smallest
    return adjusted
