# Decisions

What was considered, what was chosen, and why. December 2026.

## Does this need to exist?

Partly. Collecting, scoring and viewing are solved by Inspect, promptfoo and lm-evaluation-harness, and measuring
variety in meaning is the subject of NoveltyBench and Artificial Hivemind. What was missing in the tools read for this
project: take any prompt set, or responses already collected, and say which answers and which errors come back, with
uncertainty that accounts for picking the winner after seeing the data, and with the raw text one click away.

An Inspect extension was the main alternative. It would inherit a mature runner but reach only Inspect users, and the
part that matters here is the analysis. Reading Inspect's logs keeps that door open. The `.eval` format is a zip with
Zstandard inside, which Python reads by itself from 3.14 on, so older versions need an optional extra.

## Name

`rottenford`, after the finding that started it: asked for a morning in the year 2100, one model put 94 of 100 people in
Rotterdam. It also has "rotten" in it, which suits a tool that looks for what went bad.
Neither PyPI nor GitHub had the name on December 23, 2026.
`python tools/rename.py newname` changes it everywhere.

## Statistics

**A purpose-built interval for the most common answer.** Wilson and Clopper-Pearson assume the answer was fixed in
advance. The bootstrap is also poor for a maximum, most of all when several answers are tied. A Bonferroni correction
over the observed answers ignores the unseen ones. The union bound with convexity needs no count of possible answers and
has a proof. It costs some width.

**Agreement borrows the exact interval of its hardest case.** Plugging in the estimated variance missed on one side up
to about 31% of the time in trial simulations. A normal approximation with the largest possible variance still missed up
to 9% near 100% agreement. For a given agreement the estimate varies most when a single answer has all the repeats, and
that case has an exact interval, so it is used for all. It missed at most 2.4% on either side in the published table. It
is wider than needed when several answers share the lead.

**Exact intervals for error rates.** Wilson is narrower and right on average, but it can miss too often near 0% and
100%, which is where error rates live and where a CI check would raise false alarms. Clopper-Pearson never does. Wilson
stays in the library to compare with published results.

**No total number of answers.** Chao1 and similar estimators are lower bounds. In a report they would be read as totals.
Good-Turing answers a question the data can support: how likely is the next answer to be new?

**Missing answers stay in the denominator.** Dropping them makes a model that refuses half the time look as consistent
as one that never does.

**Three outcomes in CI.** Pass or fail on a point estimate makes builds flicker. Exit code 3 is annoying on purpose.

**Four kinds of error instead of a score.** Entropy over wrong answers was considered. "Most errors are the same error"
can be explained to someone in one sentence and checked by reading the texts.

**Votes from every subset, not from drawn ones.** Self-consistency is usually measured by sampling a few votes again and
again, which adds noise and a seed to a number the data already fix. The exact average takes milliseconds. Its interval
counts only votes that share no response. It is wide on purpose: 100 responses are little evidence about votes of 20.

**The favorite is right, wrong or unsettled.** The curve invites the reader to believe its last point. What decides
whether voting helps is which answer is the favorite, and that can be settled with far fewer responses than the curve.

**Split halves for patterns.** Testing every phrase with a correction for thousands of tests answers whether a phrase is
frequent, which is not in doubt. The problem is that the winners' shares are inflated, and measuring them on other
responses fixes that.

## Matching by text, not by meaning

Embeddings and language model judges find answers that mean the same. They also need a threshold or a judge whose errors
enter every number, and they change with the model behind them. For a first version, exact matching after a visible
normalization is something the reader can verify. A model can still extract the answer: that is off by default, costs
money, and is marked in the report.

## Collection

**Plain HTTP instead of the provider SDKs.** The recommended way to call these APIs is the official SDK. Here the exact
number of attempts, their cost and what a timeout means are part of the measurement, SDK retries are hidden by default,
and most users need one format that works with local servers too. The cost is that new API features must be added by
hand.

**No retry on content.** It would bias the sample. An empty answer is a result.

**Reserving the worst case.** Checking the spent total after each reply lets fifty parallel requests pass the cap
together. Input is bounded by its bytes, output by the token limit, and a timeout is charged as if it had been billed.

**Prices come from the user.** A bundled table goes stale silently, and a wrong price makes the cap wrong.

**Interleaved groups.** If one model were asked in the morning and another in the evening, a change in the service would
look like a difference between them.

**TOML for studies,** because Python reads it without a dependency. `httpx` is the only dependency.

**JSONL.** Appending a line survives a crash, and any tool can read it.

## Report

**One HTML file** with the data, fonts and script inside, no server and no external request, so it can be archived and
opened years later. The cost is size: it holds every response. Text from models is inserted as text and never as HTML.

**It opens with a finding, not with a score.** One sentence built from the numbers, with the count behind it. Under an
answer key it is about the model whose errors repeat most, once at least 20 are wrong. Without one it is about the group
that most comparisons use as their baseline, or else the answer that came back most.

**Every response is a dot.** A bar shows a share, and the reader has to trust it. Here the 82 equal answers are 82 dots in
one mass, mistakes that never repeat are dust, and each dot opens its text. Dots have the same size in every group, so a small
sample looks small. Above 12,000 responses a dot stands for several, picked at regular steps, and the page says so. The
labels are real buttons, and the bars and tables hold the same numbers for whoever cannot use the picture.

**D3, inside the file.** Packing thousands of dots, finding the nearest one and moving them is work a known library does
better. It adds 280 KB to a file that already carries every response. A chart library with ready-made charts was left out
because none has this one, and a CDN because the file has to open offline years later.

**Type and color carry meaning.** The serif is for text to be read: the finding, questions and responses. Red
is the repeated or wrong answer, a softer red the other mistakes, blue is correct, everything else is gray. They were checked for the common kinds of
color blindness on both backgrounds, and right and wrong also differ by symbol and by word.

**Keys come from the environment or a `.env` file.** The tool never writes one, never prints one, and never sends one to
an address other than the provider it belongs to, unless the study says so.

**The mark** is the report's bar inside a circle: one wide band for the answer that repeats, thinner ones for the rest.
Two colors, no gradient, and it has to read at 16 pixels. The name is set in Hanken Grotesk Bold.

## Examples

The stories reproduce a published article, and a test compares each extracted field with the output of the article's
original script. The arithmetic example uses published answers from Llama 3, under the MIT license. The 16 problems were
picked because they go wrong, and the report says so: a random sample would mostly show correct answers. An earlier
version used simulated answers. They now live in the tests, where known error rates are useful, because a reader should
not have to wonder which findings are real.

## Left out of the first version

- Judging correctness with a model, and grouping answers by meaning.
- Batch APIs and the OpenAI Responses API. Batches would be cheaper for large samples.
- Conversations with several turns, tools and images.
- Power analysis before collecting, beyond the hint in `check`.
