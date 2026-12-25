"""Known cases, checks against scipy, and exact coverage computed by enumeration."""

import itertools
import math
from collections import Counter

import pytest
from scipy import stats as sp

from rottenford import stats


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


@pytest.mark.parametrize("k,n", [(0, 10), (1, 50), (7, 10), (50, 50)])
def test_exact_interval_matches_scipy(k, n):
    theirs = sp.binomtest(k, n).proportion_ci(method="exact")
    assert stats.exact_interval(k, n) == pytest.approx((theirs.low, theirs.high))


def test_exact_interval_holds_for_rare_errors_where_wilson_does_not():
    """A true error rate of 5% and ten responses, the case that made the CI check fail good models."""
    chance = [math.comb(10, k) * 0.05**k * 0.95 ** (10 - k) for k in range(11)]

    def misses(interval):
        return sum(c for k, c in enumerate(chance) if interval(k, 10)[0] > 0.05)

    assert misses(stats.wilson) > 0.08 and misses(stats.exact_interval) <= 0.025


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


@pytest.mark.parametrize("n", [25, 100])
@pytest.mark.parametrize("level", [0.95, 0.995])
def test_agreement_interval_when_one_answer_dominates(n, level):
    """Exact misses with one common answer and a tail that never repeats."""
    intervals = [stats.agreement_interval([k], n, level) for k in range(n + 1)]
    for p in (0.1, 0.3, 0.5, 0.8, 0.9, 0.95, 0.98):
        chance = [sp.binom.pmf(k, n, p) for k in range(n + 1)]
        below = sum(c for c, (lo, _) in zip(chance, intervals, strict=True) if lo > p * p)
        above = sum(c for c, (_, hi) in zip(chance, intervals, strict=True) if hi < p * p)
        assert max(below, above) <= (1 - level) / 2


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


def test_modal_difference_holds_when_one_side_is_diverse():
    """98% against a hundred equal answers: the winner's bias differs between the sides."""
    import numpy as np

    rng, n, runs = np.random.default_rng(2), 25, 1000
    a = rng.multinomial(n, [0.98, *[0.0001] * 200], size=runs).max(axis=1)
    b = rng.multinomial(n, [0.01] * 100, size=runs).max(axis=1)
    ci = [stats.modal_interval(k, n) for k in range(n + 1)]
    inside = [lo <= 0.97 <= hi for lo, hi in (stats.modal_difference(ci[x], ci[y]) for x, y in zip(a, b, strict=True))]
    assert np.mean(inside) >= 0.95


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


def test_mean_error_rate_pools_equal_prompts():
    pooled = sp.binomtest(30, 100).proportion_ci(method="exact")
    assert stats.mean_share_interval(0.3, [50, 50]) == pytest.approx((pooled.low, pooled.high))
    assert stats.mean_share_interval(0.3, [50, 500]) == stats.mean_share_interval(0.3, [50, 50])


@pytest.mark.parametrize("p,n", [([0.05] * 20, 25), ([0.5, 0.5], 100), ([0.9, *[0.01] * 10], 25), ([0.02] * 50, 25)])
def test_means_over_prompts_hold(p, n):
    """Twenty prompts with the same truth. The bias of the winner must not survive averaging."""
    import numpy as np

    prompts, runs = 20, 400
    draws = np.random.default_rng(5).multinomial(n, p, size=(runs, prompts))
    lower = [stats.modal_interval(k, n)[0] for k in range(n + 1)]
    missed_top = missed_agreement = 0
    for run in draws:
        tops = run.max(axis=1)
        lo, hi = stats.mean_modal_interval([k / n for k in tops], [lower[k] for k in tops], [n] * prompts, 0.95)
        missed_top += not lo <= max(p) <= hi
        mean = float((run * (run - 1)).sum() / (n * (n - 1) * prompts))
        lo, hi = stats.mean_agreement_interval(mean, [n] * prompts)
        missed_agreement += not lo <= sum(q * q for q in p) <= hi
    assert missed_top / runs <= 0.05 and missed_agreement / runs <= 0.07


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


def vote_by_hand(answers, n, k):
    """Every subset of k responses, with ties split evenly."""
    ballots = [i for i, (c, _) in enumerate(answers) for _ in range(c)]
    ballots += [None] * (n - len(ballots))
    total = 0.0
    subsets = list(itertools.combinations(ballots, k))
    for subset in subsets:
        votes = Counter(b for b in subset if b is not None)
        if votes:
            tied = [b for b, v in votes.items() if v == max(votes.values())]
            total += sum(answers[b][1] / answers[b][0] for b in tied) / len(tied)
    return total / len(subsets)


@pytest.mark.parametrize(
    "answers,n",
    [
        ([(5, 5), (4, 0), (1, 0)], 12),  # Two responses gave no answer.
        ([(3, 0), (3, 3), (3, 0)], 9),
        ([(1, 1), *[(1, 0)] * 8], 9),
        ([(6, 2), (3, 0), (2, 2)], 11),  # A verifier accepted the first answer twice in six.
        ([(8, 0)], 8),
    ],
)
def test_vote_accuracy_against_every_subset(answers, n):
    for k in range(1, n + 1):
        assert stats.vote_accuracy(answers, n, k) == pytest.approx(vote_by_hand(answers, n, k)), k


def test_one_vote_is_the_share_that_is_right():
    assert stats.vote_accuracy([(60, 60), (30, 0)], 100, 1) == pytest.approx(0.6)
    assert stats.vote_accuracy([], 10, 3) == 0


def test_vote_accuracy_with_two_answers_is_a_binomial_tail():
    """From very many responses, a vote among 21 is right when 11 or more of them are."""
    n = 200_000
    got = stats.vote_accuracy([(int(0.6 * n), int(0.6 * n)), (int(0.4 * n), 0)], n, 21)
    assert got == pytest.approx(sp.binom.sf(10, 21, 0.6), abs=1e-4)


def test_vote_input_is_checked():
    for answers, n, k in (([(3, 3)], 3, 4), ([(3, 3)], 3, 0), ([(3, 4)], 5, 2), ([(3, 0), (3, 0)], 5, 2)):
        with pytest.raises(ValueError):
            stats.vote_accuracy(answers, n, k)


@pytest.mark.parametrize("p,k", [((0.55, 0.45), 5), ((0.4, 0.35, 0.25), 9), ((0.9, 0.1), 3), ((0.3, 0.7), 5)])
def test_vote_interval_holds(p, k):
    import numpy as np

    n, runs = 50, 600
    size = 200_000
    big = [round(q * size) for q in p]
    truth = stats.vote_accuracy([(big[0], big[0]), *((c, 0) for c in big[1:])], size, k)
    missed = 0
    for counts in np.random.default_rng(7).multinomial(n, p, size=runs):
        first, *rest = map(int, counts)
        answers = [(c, r) for c, r in ((first, first), *((c, 0) for c in rest)) if c]
        lo, hi = stats.vote_interval(stats.vote_accuracy(answers, n, k), n, k)
        missed += not lo <= truth <= hi
    assert missed / runs <= 0.05


def test_favorite():
    assert stats.favorite([(80, 80), (20, 0)], 100) == "right"
    assert stats.favorite([(20, 20), (80, 0)], 100) == "wrong"
    assert stats.favorite([(52, 52), (48, 0)], 100) == "unsettled"
    assert stats.favorite([(50, 0), (50, 50)], 100) == "unsettled"
    assert stats.favorite([(80, 40), (20, 0)], 100) == "unsettled"
    assert stats.favorite([], 10) == "unsettled"
    assert stats.favorite([(1, 1)], 1) == "unsettled"


@pytest.mark.parametrize("p", [(0.5, 0.5), (0.34, 0.33, 0.33), (0.51, 0.49)])
def test_favorite_is_rarely_named_wrong(p):
    import numpy as np

    n, runs, named = 100, 2000, 0
    draws = np.random.default_rng(11).multinomial(n, p, size=runs)
    for (first, *rest), times in Counter(tuple(map(int, d)) for d in draws).items():
        named += times * (stats.favorite([(first, first), *((max(rest), 0),)], n) == "wrong")
    assert named / runs <= 0.05
