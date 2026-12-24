"""Known cases, checks against scipy, and exact coverage computed by enumeration."""

import itertools
import math

import pytest
from scipy import stats as sp

from hundredfold import stats


@pytest.mark.parametrize("n", [2, 25, 100, 3000])
@pytest.mark.parametrize("p", [0.001, 0.2, 0.5, 0.93])
def test_binomial_tail_matches_scipy(n, p):
    for k in {0, 1, 2, n // 3, n // 2, n - 1, n}:
        assert stats.binomial_tail(k, n, p) == pytest.approx(sp.binom.sf(k - 1, n, p), rel=1e-9, abs=1e-300)


@pytest.mark.parametrize("df", [1, 9, 50])
@pytest.mark.parametrize("p", [0.9, 0.975, 0.999])
def test_t_quantile_matches_scipy(df, p):
    assert stats.student_t_quantile(p, df) == pytest.approx(sp.t.ppf(p, df), rel=1e-8)


@pytest.mark.parametrize("k,n", [(0, 10), (7, 10), (94, 100), (10, 10), (1, 1)])
def test_wilson_matches_scipy(k, n):
    ours, theirs = stats.wilson(k, n), sp.binomtest(k, n).proportion_ci(method="wilson")
    assert ours == pytest.approx((theirs.low, theirs.high), abs=1e-12)


def test_modal_interval_upper_limit_is_clopper_pearson():
    for k, n in [(1, 20), (28, 100), (94, 100)]:
        exact = sp.binomtest(k, n).proportion_ci(method="exact")
        lo, hi = stats.modal_interval(k, n)
        assert hi == pytest.approx(exact.high)
        assert lo < exact.low, "choosing the winner afterwards has to cost something"


def test_modal_interval_edges():
    assert stats.modal_interval(1, 50)[0] == 0, "fifty different answers show no habit"
    lo, hi = stats.modal_interval(100, 100)
    assert (lo, hi) == (pytest.approx(0.025 ** (1 / 99)), 1.0)
    assert stats.modal_interval(1, 1) == (0.0, 1.0)


def exact_modal_miss(p, n):
    """Chance that each side of the interval misses, summed over every possible sample."""
    below = above = 0.0
    truth = max(p)
    for counts in itertools.product(range(n + 1), repeat=len(p) - 1):
        last = n - sum(counts)
        if last < 0:
            continue
        counts = (*counts, last)
        chance = math.factorial(n) * math.prod(q**c / math.factorial(c) for q, c in zip(p, counts, strict=True))
        lo, hi = INTERVALS[n][max(counts)]
        below += chance * (lo > truth)
        above += chance * (hi < truth)
    return below, above


INTERVALS = {n: [stats.modal_interval(k, n) for k in range(n + 1)] for n in (12, 30)}


@pytest.mark.parametrize("n", [12, 30])
@pytest.mark.parametrize(
    "p", [(0.5, 0.5), (1 / 3, 1 / 3, 1 / 3), (0.25,) * 4, (0.9, 0.1), (0.4, 0.35, 0.25), (0.97, 0.02, 0.01)]
)
def test_modal_interval_coverage_is_exact(p, n):
    below, above = exact_modal_miss(p, n)
    assert below <= 0.025 and above <= 0.025


def test_wilson_on_the_winner_would_not_be_valid():
    """The reason modal_interval exists: ten equally likely answers, twenty responses."""
    import numpy as np

    top = np.random.default_rng(1).multinomial(20, [0.1] * 10, size=4000).max(axis=1)
    naive = np.mean([stats.wilson(int(k), 20)[0] > 0.1 for k in top])
    corrected = np.mean([stats.modal_interval(int(k), 20)[0] > 0.1 for k in top])
    assert naive > 0.2 and corrected <= 0.025


def test_agreement_counts_pairs():
    answers = [*"aaabbc", None, None]  # Two responses without an answer match nothing.
    pairs = [(x, y) for x, y in itertools.permutations(range(8), 2)]
    by_hand = sum(answers[x] == answers[y] and answers[x] is not None for x, y in pairs) / len(pairs)
    assert stats.agreement([3, 2, 1], 8) == pytest.approx(by_hand)


def test_agreement_is_unbiased():
    p, n = (0.5, 0.3, 0.2), 6
    mean = 0.0
    for a in range(n + 1):
        for b in range(n + 1 - a):
            c = n - a - b
            chance = math.factorial(n) / math.prod(map(math.factorial, (a, b, c))) * p[0] ** a * p[1] ** b * p[2] ** c
            mean += chance * stats.agreement([a, b, c], n)
    assert mean == pytest.approx(sum(q * q for q in p))


def test_agreement_interval_edges():
    lo, hi = stats.agreement_interval([1] * 40, 40)
    assert lo == 0 and 0 < hi < 0.1
    lo, hi = stats.agreement_interval([40], 40)
    assert 0.75 < lo < 0.9 and hi == 1
    lo, hi = stats.agreement_interval([20, 20], 40)
    assert lo < stats.agreement([20, 20], 40) < hi


def test_rarefaction_against_every_subset():
    answers = "aaaabbbccd"
    for m in (0, 1, 4, 10):
        subsets = list(itertools.combinations(answers, m))
        by_hand = sum(len(set(s)) for s in subsets) / len(subsets)
        assert stats.expected_distinct([4, 3, 2, 1], 10, m) == pytest.approx(by_hand)


def test_rarefaction_counts_missing_answers_in_the_sample_size():
    assert stats.expected_distinct([1], 4, 2) == pytest.approx(0.5)


def test_good_turing_coverage():
    assert stats.coverage([5, 3, 1, 1]) == pytest.approx(0.8)
    assert stats.coverage([]) is None


def test_newcombe_published_example():
    """Newcombe (1998), method 10: 56/70 against 48/80 gives 0.0524 to 0.3339."""
    d, ci = stats.difference(56 / 70, stats.wilson(56, 70), 48 / 80, stats.wilson(48, 80))
    assert d == pytest.approx(0.2)
    assert ci == (pytest.approx(0.0524, abs=5e-5), pytest.approx(0.3339, abs=5e-5))


def test_cross_agreement():
    assert stats.cross_agreement({"x": 3, "y": 1}, 4, {"x": 1, "z": 1}, 2) == pytest.approx(3 / 8)


def test_permutation_test():
    a, b = ["x"] * 30, ["y"] * 30
    assert stats.same_distribution_p(a, b) == pytest.approx(1 / 1000)
    assert stats.same_distribution_p(a, a) == 1
    missing = [object() for _ in range(30)]
    assert stats.same_distribution_p(missing, [object() for _ in range(30)]) == 1


def test_permutation_test_is_calibrated():
    import random

    rng = random.Random(3)
    ps = []
    for i in range(200):
        draw = [[rng.choice("aabcde") for _ in range(30)] for _ in range(2)]
        ps.append(stats.same_distribution_p(*draw, permutations=99, seed=i))
    assert sum(p <= 0.05 for p in ps) / len(ps) < 0.1


def test_benjamini_hochberg_matches_scipy():
    ps = [0.001, 0.04, 0.03, 0.9, 0.2]
    assert stats.benjamini_hochberg(ps) == pytest.approx(list(sp.false_discovery_control(ps)))
    assert stats.benjamini_hochberg([]) == []


def test_mean_over_prompts():
    value, ci = stats.mean_these([0.2, 0.4], [(0.1, 0.3), (0.3, 0.6)])
    assert value == pytest.approx(0.3)
    assert ci == (pytest.approx(0.3 - math.hypot(0.1, 0.1) / 2), pytest.approx(0.3 + math.hypot(0.1, 0.2) / 2))


def test_mean_over_similar_prompts_is_the_usual_t_interval():
    x = [0.1, 0.2, 0.3, 0.2, 0.5, 0.4, 0.1, 0.0, 0.3, 0.2]
    theirs = sp.ttest_1samp(x, 0).confidence_interval()
    assert stats.mean_like_these(x) == pytest.approx((max(0, theirs.low), theirs.high))
    assert stats.mean_like_these(x[:9]) is None
    assert stats.mean_like_these([0.0] * 20) is None


def test_samples_to_settle():
    size = stats.samples_to_settle(55, 100, 0.5)
    lo, _ = stats.modal_interval(round(0.55 * size), size)
    assert size > 100 and lo > 0.5
    assert stats.samples_to_settle(50, 100, 0.5, most=1000) is None


def test_counts_input_is_checked():
    for call in (lambda: stats.wilson(5, 4), lambda: stats.agreement([1], 1), lambda: stats.wilson(1, 2, 95)):
        with pytest.raises(ValueError):
            call()
