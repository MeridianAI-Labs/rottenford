# Methods

Every formula in the report, what it assumes and where it fails. The code is in
[stats.py](../src/rottenford/stats.py) and [patterns.py](../src/rottenford/patterns.py), in the same order.

## The model

A group is one prompt sent to one model with one set of parameters. Its $n$ responses are treated as independent draws
from one fixed distribution over answers, where answer $i$ has probability $p_i$ and appears $k_i$ times.

A response with no readable answer stays in $n$ and never matches anything, not even another missing one. So
$\sum k_i \le n$, and the shares describe all responses. The report also says what the
top share would be if every missing response had agreed with it. The share among answered responses is in the JSON.

Independence fails when one response contains several items, when all requests share a seed, or when a proxy caches
replies. No interval here is valid then.

## Share of the most common answer

The estimate is $\hat m = k_{\max}/n$ for $m = \max_i p_i$. It is biased upward: the winner is partly chosen by luck.

**Lower limit.** Suppose the true maximum is $p$, and write $f(q) = P(\text{Bin}(n,q) \ge k)$. By the union bound, the
chance that any answer reaches $k$ is at most $\sum_i f(p_i)$. The derivative of $f$ is proportional to
$q^{k-1}(1-q)^{n-k}$, which increases up to $q = (k-1)/(n-1)$. So $f$ is convex on that range, and since $f(0)=0$, the
ratio $f(q)/q$ does not decrease there. For $p \le (k-1)/(n-1)$:

$$\sum_i f(p_i) \;\le\; \sum_i p_i \frac{f(p)}{p} \;\le\; \frac{f(p)}{p}.$$

The lower limit is the $p$ where $f(p)/p = \alpha/2$. If the true maximum is above $(k-1)/(n-1)$ the limit is below it
anyway, because the search stops there. The number of possible answers never enters, so it need not be known.

**Upper limit.** Clopper-Pearson on $k_{\max}$. The true favorite is seen at most $k_{\max}$ times, so a limit that is
valid for the favorite's own count is valid for the larger one.

Together the coverage is at least the stated level for every distribution and every $n$. This is proved, and also
checked by exact enumeration for small cases in `tests/test_stats.py`. The price is width: the interval is conservative,
mostly on the upper side when many answers share the lead.

**Named in advance.** For an answer passed with `--target`, and for error rates, there was no selection, and the
Clopper-Pearson interval is used. It is exact: it never misses more often than stated, and it is a little wider than
Wilson's, which can.

## Two responses match, and effective answers

$$\hat\lambda = \frac{\sum_i k_i(k_i-1)}{n(n-1)}$$

is the share of response pairs that agree. It is an unbiased estimate of $\lambda = \sum p_i^2$, known as Simpson's
index. Effective answers is $1/\hat\lambda$, the Hill number of order 2: the number of equally likely answers that would
match this often. It inherits the interval through the same transformation, and it is not itself unbiased.

**Interval.** $\hat\lambda$ is a U-statistic with exact variance

$$\text{Var}(\hat\lambda) = \frac{2}{n(n-1)}\Big[2(n-2)\big(\textstyle\sum p_i^3 - \lambda^2\big) + \lambda - \lambda^2\Big].$$

$\sum p_i^3$ can never exceed $\lambda^{3/2}$, and it gets there when a single answer has all the repeats and the rest
never come up twice. So for a given $\lambda$ that is the case with the largest variance. In it, $\lambda = p^2$ where
$p$ is the share of that answer, and an exact interval for $p$ is known.

The interval used for every shape is that one. Find the count $k$ that alone would give as many matching pairs,
$k(k-1) = \sum k_i(k_i-1)$, take the Clopper-Pearson limits for $k$ of $n$, and square them. $k$ may be fractional, and
the limits are then computed with the incomplete beta function.

For one dominant answer this is exact up to rare repeats among the others. For other shapes the largest variance
suggests that it is conservative, but that is not a proof. The simulations below agree. With several leading answers it
is wider than necessary.

## Simulated coverage

Output of `uv run python tools/coverage.py`, which draws 4,000 samples per row and calls the library's functions. A 95%
interval should miss at most 2.5% of the time on each side. Read "54.7 / 0.0" as: the interval was entirely above the
true value in 54.7% of samples and entirely below it in none. Simulation error is about ±0.5 points near 2.5%.

| True distribution | n | Wilson on the winner | Modal interval | width | Agreement interval | width |
|---|---:|---:|---:|---:|---:|---:|
| one answer at 98%, rest rare | 25 | 0.0 / 9.4 | 0.0 / 1.3 | 18 | 0.0 / 1.3 | 31 |
| one answer at 90%, rest rare | 25 | 0.0 / 2.8 | 0.0 / 0.9 | 27 | 0.0 / 0.9 | 43 |
| one answer at 50%, rest rare | 25 | 2.3 / 2.1 | 0.7 / 2.1 | 45 | 2.3 / 2.1 | 40 |
| one answer at 10%, rest rare | 25 | 3.3 / 0.0 | 0.1 / 0.0 | 29 | 0.9 / 0.0 | 9 |
| two answers at 50% | 25 | 3.5 / 0.0 | 0.9 / 0.0 | 44 | 0.0 / 0.0 | 51 |
| five answers at 20% | 25 | 23.2 / 0.0 | 1.0 / 0.0 | 43 | 0.0 / 0.0 | 38 |
| twenty answers at 5% | 25 | 54.7 / 0.0 | 2.1 / 0.0 | 33 | 0.0 / 0.0 | 19 |
| a hundred answers at 1% | 25 | 96.4 / 0.0 | 1.1 / 0.0 | 27 | 0.0 / 0.0 | 9 |
| 33, 31, 12, 8%, rest rare | 25 | 5.4 / 0.0 | 0.7 / 0.0 | 44 | 0.0 / 0.0 | 39 |
| Zipf over 200 answers | 25 | 4.3 / 0.0 | 0.2 / 0.0 | 36 | 0.5 / 0.1 | 18 |
| one answer at 98%, rest rare | 100 | 0.0 / 5.4 | 0.0 / 1.5 | 7 | 0.0 / 1.5 | 13 |
| one answer at 90%, rest rare | 100 | 1.9 / 3.9 | 0.7 / 2.1 | 13 | 1.9 / 2.1 | 22 |
| one answer at 50%, rest rare | 100 | 2.6 / 2.5 | 1.2 / 1.2 | 22 | 1.8 / 1.2 | 20 |
| one answer at 10%, rest rare | 100 | 3.9 / 2.3 | 0.2 / 2.3 | 14 | 1.0 / 0.1 | 3 |
| two answers at 50% | 100 | 5.5 / 0.0 | 2.2 / 0.0 | 22 | 0.0 / 0.0 | 26 |
| five answers at 20% | 100 | 17.5 / 0.0 | 1.7 / 0.0 | 20 | 0.0 / 0.0 | 18 |
| twenty answers at 5% | 100 | 45.9 / 0.0 | 0.8 / 0.0 | 14 | 0.0 / 0.0 | 8 |
| a hundred answers at 1% | 100 | 100.0 / 0.0 | 0.5 / 0.0 | 10 | 0.0 / 0.0 | 3 |
| 33, 31, 12, 8%, rest rare | 100 | 2.8 / 0.0 | 1.1 / 0.0 | 22 | 0.0 / 0.0 | 19 |
| Zipf over 200 answers | 100 | 2.6 / 0.8 | 0.6 / 0.8 | 18 | 0.4 / 0.1 | 8 |
| one answer at 98%, rest rare | 400 | 1.1 / 3.3 | 1.1 / 1.8 | 3 | 1.1 / 1.8 | 6 |
| one answer at 90%, rest rare | 400 | 2.4 / 3.3 | 1.7 / 2.2 | 6 | 2.4 / 2.2 | 11 |
| one answer at 50%, rest rare | 400 | 2.4 / 2.6 | 1.1 / 1.9 | 11 | 1.9 / 1.9 | 10 |
| one answer at 10%, rest rare | 400 | 2.8 / 2.6 | 0.2 / 2.6 | 7 | 1.1 / 0.9 | 1 |
| two answers at 50% | 400 | 5.0 / 0.0 | 2.0 / 0.0 | 11 | 0.0 / 0.0 | 13 |
| five answers at 20% | 400 | 13.9 / 0.0 | 1.9 / 0.0 | 10 | 0.0 / 0.0 | 9 |
| twenty answers at 5% | 400 | 50.0 / 0.0 | 1.8 / 0.0 | 6 | 0.0 / 0.0 | 4 |
| a hundred answers at 1% | 400 | 99.8 / 0.0 | 2.4 / 0.0 | 4 | 0.0 / 0.0 | 1 |
| 33, 31, 12, 8%, rest rare | 400 | 3.0 / 0.1 | 0.8 / 0.1 | 11 | 0.0 / 0.0 | 10 |
| Zipf over 200 answers | 400 | 3.1 / 2.5 | 0.5 / 2.5 | 9 | 0.3 / 0.1 | 4 |

The Wilson column is what happens when an ordinary interval is put around the winner. The other two stay near or below
2.5% on both sides everywhere here. [The benchmark](benchmark.md) repeats the check on answers from real models.

## Distinct answers

The number of distinct answers grows with $n$, so two groups can only be compared at the same size. The expected number
in a random subset of $m$ responses is exact (rarefaction):

$$E[D_m] = \sum_i \left[1 - \binom{n-k_i}{m} \Big/ \binom{n}{m}\right].$$

"Distinct in m" uses the smallest group in the report as $m$. One small group therefore makes the comparison coarse for
all. There is no interval for it.

"The next answer has about a 96% chance of being one of these" is the Good-Turing estimate, one minus the share of
answers seen exactly once. There is no estimate of the total number of possible answers: such estimators are lower
bounds that are easily read as totals.

## Errors

The first extractor's answer is compared with `expect` after normalization, or passed to `verify`.

- **Error rate** is wrong over judged, with a Clopper-Pearson interval. Responses without an answer were not judged.
  They are counted beside it by reason: refused, empty, cut off, wrong format. A model that answers only the easy cases
  gets a low error rate, so read it beside the number of missing answers. The JSON also has
  right answers over all responses, as `right_of_all`.
- **Kind of error** looks only at the $w$ wrong answers and applies the modal interval $(l, h)$ to the most common of
  them.

| Label | Rule | Meaning |
|---|---|---|
| systematic | $l > 1/2$ | most errors are the same error |
| scattered | $h < 1/5$ | no wrong answer makes up a fifth of the errors |
| recurring | $l > 1/5$ and $h < 1/2$ | some errors keep coming back, none is the majority |
| unsettled | otherwise | the data do not separate the cases above |

One half and one fifth are conventions chosen for this tool. Counts and intervals are always shown, so another cut can
be applied. "Systematic" describes repetition and says nothing about the cause: a wrong answer key or an ambiguous
question looks the same. It also depends on how many wrong answers are possible. With two options, all errors are the
same error.

## Votes

A common way to spend more on a question is to ask it $k$ times and keep the most common answer (self-consistency). It
helps in the end when the right answer is the model's favorite, and does harm when a wrong one is. With few votes a right
answer close behind the favorite can still gain. The first extractor's answers and the verdicts under "Errors" are
enough to tell which, without sending anything else.

**Accuracy of a vote.** The estimate is the share of right winners over every subset of $k$ of the $n$ responses, computed
exactly and not by drawing subsets. A subset without replacement has the distribution of independent binomials with a
common rate, given that they add up to $k$. For each number of winning votes $w$, a table over the answers holds the
chance that $t$ of them have exactly $w$ votes and the rest fewer, and how many of those $t$ are right. Ties are broken at
random, so a tie of $t$ answers counts as the share of them that is right. This is a U-statistic, unbiased for a vote
among $k$ new responses.

A response without an answer casts no vote. With one vote, the value is the right answers over *all* responses, so it can
be below one minus the error rate, which leaves out what was not judged.

**Interval.** $n$ responses hold only $\lfloor n/k \rfloor$ votes that share nothing, and the average over all subsets
never has a larger variance than the average of those few (Hoeffding, 1963). The interval is Clopper-Pearson for that many
outcomes. The variance alone does not prove its coverage, so it was checked by simulation, below, where it missed less
often than promised. It is wide when $k$ is large: 100 responses are worth five votes of 20. Sizes with fewer
than five separate votes are not shown. For a prompt set the separate votes add up over prompts, as for error rates.

**The favorite.** As $k$ grows, the vote ends up at the model's most common answer. The report calls it right or wrong when
the lower modal limit for the most common answer is above the Clopper-Pearson upper limit for the most common answer
of the other kind. Each limit fails at most $\alpha/2$ of the time, so a favorite is misnamed at most $\alpha$ of the time.
Otherwise it is unsettled, and so is an answer that a verifier accepted only some of the time.

Output of the same script, 1,000 samples per row:

| True distribution | n | vote of 3 | vote of 5 | vote of 10 | vote of 20 | right | wrong | unsettled |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| right 90%, wrong 10% | 25 | 0.0 / 0.1 | 0.0 / 0.1 |  |  | 99.0 | 0.0 | 1.0 |
| right 60%, wrong 40% | 25 | 0.0 / 0.4 | 0.0 / 0.2 |  |  | 9.1 | 0.0 | 90.9 |
| right 50%, wrong 50% | 25 | 0.3 / 0.1 | 0.0 / 0.0 |  |  | 0.5 | 0.6 | 98.9 |
| right 40%, wrong 60% | 25 | 0.3 / 0.0 | 0.2 / 0.0 |  |  | 0.1 | 8.7 | 91.2 |
| right 30%, rest rare | 25 | 0.0 / 0.0 | 0.0 / 0.0 |  |  | 3.7 | 0.0 | 96.3 |
| right 30%, wrong 35, 35% | 25 | 0.4 / 0.0 | 0.0 / 0.0 |  |  | 0.0 | 1.0 | 99.0 |
| right 10%, rest rare | 25 | 0.0 / 0.0 | 0.2 / 0.0 |  |  | 0.0 | 0.0 | 100.0 |
| right 90%, wrong 10% | 100 | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 / 0.0 | 100.0 | 0.0 | 0.0 |
| right 60%, wrong 40% | 100 | 0.6 / 0.4 | 0.0 / 0.4 | 0.0 / 0.0 | 0.0 / 0.0 | 44.1 | 0.0 | 55.9 |
| right 50%, wrong 50% | 100 | 0.5 / 0.4 | 0.3 / 0.2 | 0.2 / 0.1 | 0.0 / 0.0 | 1.6 | 1.3 | 97.1 |
| right 40%, wrong 60% | 100 | 0.8 / 0.4 | 0.8 / 0.1 | 0.5 / 0.0 | 0.5 / 0.0 | 0.0 | 46.3 | 53.7 |
| right 30%, rest rare | 100 | 0.0 / 0.0 | 0.0 / 0.2 | 0.0 / 0.1 | 0.0 / 0.0 | 98.8 | 0.0 | 1.2 |
| right 30%, wrong 35, 35% | 100 | 0.1 / 0.0 | 0.1 / 0.0 | 0.1 / 0.0 | 0.0 / 0.0 | 0.0 | 3.3 | 96.7 |
| right 10%, rest rare | 100 | 0.2 / 0.0 | 0.2 / 0.0 | 0.2 / 0.0 | 0.0 / 0.0 | 0.2 | 0.0 | 99.8 |
| right 90%, wrong 10% | 400 | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 / 0.0 | 100.0 | 0.0 | 0.0 |
| right 60%, wrong 40% | 400 | 0.3 / 0.9 | 0.2 / 0.7 | 0.0 / 0.5 | 0.0 / 0.5 | 96.2 | 0.0 | 3.8 |
| right 50%, wrong 50% | 400 | 1.2 / 1.4 | 0.9 / 1.3 | 0.4 / 0.9 | 0.4 / 0.6 | 1.7 | 1.7 | 96.6 |
| right 40%, wrong 60% | 400 | 0.7 / 0.9 | 0.6 / 0.3 | 0.4 / 0.1 | 0.4 / 0.0 | 0.0 | 97.1 | 2.9 |
| right 30%, rest rare | 400 | 0.3 / 0.2 | 0.3 / 0.3 | 0.0 / 0.0 | 0.0 / 0.0 | 100.0 | 0.0 | 0.0 |
| right 30%, wrong 35, 35% | 400 | 0.2 / 0.1 | 0.0 / 0.1 | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 | 12.9 | 87.1 |
| right 10%, rest rare | 400 | 0.0 / 0.0 | 0.1 / 0.0 | 0.5 / 0.1 | 0.0 / 0.1 | 91.5 | 0.0 | 8.5 |

**When it misleads.** Votes compare text, so equal answers written in two ways split their votes. The curve assumes
independent responses at the same settings. It says nothing about a vote weighted by a judge, or about picking the best
of $k$.

## Patterns

1. The responses are split at random, with a fixed seed.
2. In one half, find every run of one to eight words, every opening of three to eight words, and every capitalized name
   present in at least 10% of the responses and in at least three. Leave out wording from the prompt and runs that begin
   or end with a function word.
3. Rank by the number of responses, merge candidates that cover nearly the same responses, and keep up to 5 openings, 10
   names, 10 phrases and 10 words.
4. Count the kept patterns in the other half. That half played no part in the choice, so its shares are not inflated.
5. Give each a Clopper-Pearson interval at level $1 - \alpha/r$, where $r$ is the number of patterns kept in that group
   (Bonferroni).

The table puts first what differs most from the other models. Being first is a selection too, so the top gap is partly
luck.

The correction covers one group. Reading the patterns of twenty groups and picking the most striking is a new selection
that it does not cover. The split also costs power: a pattern in under 10% of responses is usually missed. Below 20
responses there is no search.

"Other models, same prompt" is a plain share over the other groups, without an interval.

## Comparisons

- **Differences** of agreement and error rates combine the two separate intervals (Newcombe's method 10, also called
  MOVER): the lower limit is $d - \sqrt{(\hat a - l_a)^2 + (u_b - \hat b)^2}$, and the upper one is symmetric. This is
  approximate.
- **Differences of top shares** use the full distance between the intervals, $l_a - u_b$ to $u_a - l_b$. The estimates
  themselves are biased upward, by different amounts in the two groups, and MOVER is centered on them. This version is
  wide. The two top answers can be different answers: it compares how strong the habits are, not what they are.
- **Match across the two groups** is $\sum_i k_i k'_i / (n n')$, the chance that one response from each agrees.
- **Same distribution** is a permutation test. The statistic is agreement within the first group plus agreement within
  the second minus twice the agreement between them. Labels are shuffled at least 999 times, and at least 20 times per
  pair in the table so that adjusted values can still be small. The shuffling stops early once 20 of them reach the
  observed value, which keeps $p$ valid (Besag and Clifford). The table shows Benjamini-Hochberg adjusted values over
  all pairs for that field, which control the expected share of false discoveries among the pairs called different. The
  intervals for differences are not adjusted.

A high $p$ is not evidence that two groups are equal.

## Prompt sets

Every prompt weighs the same, whatever its number of responses. There are two intervals because there are two questions:

- **These prompts.** The noise of a rerun of the same prompts.
  - *Error rate.* The total count is a sum of independent yes or no outcomes with different probabilities. Its tails are
    no heavier than those of one binomial with the same mean (Hoeffding), so Clopper-Pearson applies to the pooled
    count. With unequal sizes, every prompt counts as much as the smallest one.
  - *Share of the top answer.* Every prompt's estimate is biased upward, and averaging does not remove a bias. The lower
    limit is the mean of the prompts' own lower limits. The upper one is the pooled limit above.
  - *Agreement.* A score interval with the largest variance. Approximate.
- **Prompts like these.** A $t$ interval over the prompt values, which treats the prompts as a random sample from some
  larger set. Shown from 10 prompts. It is only meaningful if the prompts were in fact sampled from something, which a
  hand-written list was not.

## The CI check

With $c$ comparisons (groups times limits), an error rate of $\alpha/c$ is available for each. A wrong verdict can only
happen on one side of a limit, so each interval is computed at level $1 - 2\alpha/c$, which leaves $\alpha/c$ on each
side. If the whole interval is above the limit the result is FAIL. If it is entirely within the limit the result is
pass, unless more than 10% of responses gave no answer. Everything else is unsettled. Under the assumptions above, the
chance that a run contains any wrong FAIL or wrong pass is about 5% at most.

`--overall` compares each model's mean over the prompts. A model with a single prompt, or prompts that gave nothing to
measure, come out as unsettled, never as a pass.

"About N responses would settle it" assumes that the observed share stays where it is, and even then the chance is about
even.

Running the check again until it passes defeats it.

## References

- Wilson (1927), Probable inference, the law of succession, and statistical inference. JASA 22.
- Clopper and Pearson (1934), The use of confidence or fiducial limits. Biometrika 26.
- Hoeffding (1956), On the distribution of the number of successes in independent trials. Annals of Mathematical
  Statistics 27.
- Hoeffding (1963), Probability inequalities for sums of bounded random variables. JASA 58. Section 5, U-statistics.
- Wang et al. (2023), [Self-consistency improves chain of thought reasoning in language
  models](https://arxiv.org/abs/2203.11171). ICLR.
- Simpson (1949), Measurement of diversity. Nature 163.
- Good (1953), The population frequencies of species and the estimation of population parameters. Biometrika 40.
- Hurlbert (1971), The nonconcept of species diversity. Ecology 52. Rarefaction.
- Hill (1973), Diversity and evenness. Ecology 54.
- Besag and Clifford (1991), Sequential Monte Carlo p-values. Biometrika 78.
- Benjamini and Hochberg (1995), Controlling the false discovery rate. JRSS B 57.
- Newcombe (1998), Interval estimation for the difference between independent proportions. Statistics in Medicine 17.
- Zou and Donner (2008), Construction of confidence limits about effect measures. Statistics in Medicine 27. MOVER.
- Gretton et al. (2012), A kernel two-sample test. JMLR 13. The permutation statistic is this one with an exact-match
  kernel.

The modal interval was derived for this project from the union bound above. Someone has probably published it before,
and a reference would be welcome.
