<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
  <img src="docs/images/logo-light.svg" alt="rottenford" width="380">
</picture>

[![PyPI](https://img.shields.io/pypi/v/rottenford)](https://pypi.org/project/rottenford/)
[![CI](https://github.com/MeridianAI-Labs/rottenford/actions/workflows/ci.yml/badge.svg)](https://github.com/MeridianAI-Labs/rottenford/actions/workflows/ci.yml)

One answer shows what a language model can say. A hundred answers to the same prompt show what it tends to say.

rottenford sends the same prompts many times, or reads the responses you already have, and answers two questions:

- **What repeats?** The most common answer, how often two responses match, how many answers there really are, and
  openings, names and phrases that keep coming back without you naming them first.
- **What goes wrong?** The error rate, whether the errors are one mistake made again and again or a different one each
  time, whether asking again would help, and the text behind every one of them.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/report-dark.png">
  <img src="docs/images/report-light.png" alt="The report. Its first line says that when Llama 3 70B is wrong, 79 percent of the time it is the same mistake again. Below, 3,200 responses as dots, grouped by problem and by equal answers: large red masses are one mistake repeated, scattered dots are mistakes that never repeat, and blue is correct.">
</picture>

## What an average hides

Llama 3 was asked this [GSM8K](https://github.com/openai/grade-school-math) problem 100 times:

> A farm has 10 2-legged animals and 15 4-legged animals. If all animals are healthy, how many pairs of animal legs in
> total are on the farm?

The answer is 40. The 8B model got it wrong 82 times and the 70B model 78 times, and all 160 wrong answers were 80. Both
count the legs and skip the word "pairs". Taking the most common answer would not help: it is the wrong one.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/responses-dark.png">
  <img src="docs/images/responses-light.png" alt="The farm problem in the report: 78 percent wrong with its interval, the answers 80 and 40 with their counts, and the full text of the responses that said 80.">
</picture>

Other problems fail differently. In the picture below, a wide red block is one wrong answer that kept coming back,
and a comb of thin ones is a new mistake nearly every time.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/groups-dark.png">
  <img src="docs/images/groups-light.png" alt="One bar per problem and model. Correct answers are blue. Wrong ones are red, with one block for each distinct answer.">
</picture>

A repeated error is not always the model's fault. In `payroll`, 95 of 100 answers from the 70B model give one month's
payroll where the answer key adds up three months, and the question can be read both ways. The report puts the question
next to the answers so that you can decide.

## Would asking again help?

Asking several times and keeping the most common answer usually makes a model better. When its favorite answer is wrong,
enough votes make it wrong every time, and more consistent. The report draws one line per problem:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/voting-dark.png">
  <img src="docs/images/voting-light.png" alt="Accuracy with 1 to 20 votes. Llama 3 70B goes from 70 to 82 percent: thirteen problems climb towards 100 and three end near zero. Llama 3 8B goes from 15 to 17 percent: ten problems end near zero and six are too close to call.">
</picture>

These 16 problems were picked because they go wrong. Over all 127 problems in [the benchmark](docs/benchmark.md#does-voting-help),
20 votes take the 8B model from 77% to 87% and the 70B from 93% to 97%. In 15 and in 4 of them the favorite answer is
wrong, and 20 votes do worse than one in 16 of those 19. A hundred responses were enough to tell which side a problem is
on in 94% of the samples.

## Try it without a key

You need Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).

```sh
uv tool install rottenford
rottenford demo arithmetic    # 3,200 real answers from two Llama 3 models: what goes wrong
rottenford demo stories       # 1,325 real stories from seven models: what repeats
```

Each command prints a summary and writes one HTML file that works offline, in light and dark. Every response
is a dot in its overview: select one to read it, or save the picture for a paper. No key and no request to
any model. Without uv, use `pip install rottenford` in a
virtual environment.

The arithmetic answers come from [Large Language Monkeys](https://arxiv.org/abs/2407.21787) (Brown et al., 2024). The
stories come from the article "Everyone Wakes Up in Rotterdam" ([Meridian](https://meridianpapers.com), 2026), and the
command prints the article's numbers beside the recomputed ones. Sources and licenses are in
[DATA.md](src/rottenford/demo/DATA.md).

## Use it on your own model

```sh
rottenford init study.toml              # a commented file to start from
rottenford run study.toml --dry-run     # what would be sent and what it could cost
rottenford run study.toml               # collect, then report
```

A study is a TOML file. This one asks six questions a hundred times each
([examples/quiz.toml](examples/quiz.toml)):

```toml
name = "Short quiz"
samples = 100
max_usd = 2.00
prompts = "questions.jsonl"      # one {"id", "text", "expect"} per line. CSV works too
system = "Think as long as you need. End with a line that says 'Answer: ' and only the answer."

[[model]]
id = "local"
provider = "ollama"              # or openai, anthropic, gemini, openrouter... see below
model = "your-model"
params = { max_tokens = 1000 }
price = { input = 0, output = 0 }   # dollars per million tokens

[[extract]]
name = "answer"
regex = 'Answer:\s*(.+)'
normalize = "number"
```

**Keys.** Name a provider and put its key in the environment, or in a `.env` file next to the study:

```sh
echo "OPENAI_API_KEY=sk-..." >> .env     # keep this file out of git
rottenford providers                    # lists all of them and which keys were found
```

OpenAI, Anthropic, Gemini, OpenRouter, Groq, Mistral, DeepSeek, xAI, Together, Fireworks and Ollama are built in. For
any other OpenAI-compatible address, use `provider = "openai"` with its `base_url` and `api_key_env`. A key is only sent
to its own provider, and never appears in the results or the report.

- **While it runs.** The terminal shows a bar per model, the money spent and the time left. At the end it opens the
  report in your browser, unless you pass `--no-open`, work over ssh or run it from a script.
- **Stopping and resuming.** Every response is written as it arrives. Run the same command again and it asks only
  for what is missing. If you changed the prompt or the parameters, it refuses to mix old and new responses.
- **Spending.** Before each attempt the tool reserves the most that attempt could cost, so parallel requests cannot
  pass `max_usd` together. The limit depends on the prices you enter: they are never guessed. Tools that
  the provider runs itself, such as web search, are the exception: what they add to the bill is not reserved.
- **Retries.** Network failures, rate limits and server errors are retried. A model that uses up every attempt without
  answering once is given up. A strange, empty or refused answer is never asked again, because retrying until the answer
  looks right changes what is being measured.

### Reading the answer out of the text

| In the study file | On the command line | What it does |
|---|---|---|
| `whole = true` | `whole` | the full response is the answer |
| `regex = 'Answer: (.+)'` | `answer=regex:Answer: (.+)` | the group named `value`, or the only group |
| `json = "city.name"` | `city=json:city.name` | a path in the first JSON value found in the text |
| `python = "mine.py:read"` | `x=python:mine.py:read` | your function, from text to answer or `None` |
| `model = "Which city?"` | not available | a second model reads each response. Billed, and marked in the report. With `reader_only = true` that model gets no prompts of its own |

A response with no readable answer stays in the count as refused, empty, cut off or wrong format. It is never
dropped, and it is never called an error.

With `normalize = "number"`, "$1,200 per month" and "1200" are the same answer. "3 million" and "6 to 8" stay as text. When
answers marked wrong contain the accepted one, the report says so, because the reading is a more likely culprit than the
model.

To judge answers, give `expect` (one accepted answer or a list) or `verify` (`"regex:..."`, or
`"python:mine.py:is_right"` for a function that receives the answer and the text).

### Responses you already have

```sh
rottenford import raw.jsonl -o responses.jsonl \
  --text-field output.text --model-field model --prompt-field question_id --expect-field gold
rottenford report responses.jsonl --extract 'answer=regex:Answer: (.+)' --json everything.json --csv numbers.csv
```

Each value in the prompt field is one question. If two responses to one question have different answer keys, the import
stops, because they are probably two questions. An [Inspect](https://inspect.aisi.org.uk) log needs no
field names, and each epoch becomes a response:

```sh
rottenford import logs/my-eval.eval -o inspect.jsonl    # before Python 3.14: install rottenford[inspect]
rottenford report inspect.jsonl --extract 'answer=regex:ANSWER: (.+)'
```

### From Python

```python
from pathlib import Path

import rottenford as rf

samples = rf.from_texts(answers, prompt="farm", model="mine", expect="40")  # any list of strings
report = rf.analyze(samples, [rf.Extractor("answer", "regex", r"(\d[\d,.]*)\D*$", normalize="number")])

print(rf.terminal(report))
Path("report.html").write_text(rf.html(report), encoding="utf-8")
Path("numbers.csv").write_text(rf.csv_text(report), encoding="utf-8")  # one row per group, for pandas or R
```

`report` is a plain dictionary with every number. The intervals are ordinary functions in `rottenford.stats`.

### In CI

```sh
rottenford check results/quiz.jsonl --study quiz.toml --max-error-rate 0.2 --max-share 0.9
```

The check compares each limit with the whole interval, not with the estimate, so there are three results. It exits
with 0 when every interval is within its limit, 1 when at least one is entirely beyond it, and 3 when nothing was
exceeded but the data cannot settle everything. With many groups the intervals widen so that the confidence level
holds for all of them at once. `--overall` checks the mean over a prompt set instead of each prompt.
[examples/github-actions.yml](examples/github-actions.yml) is a complete job.

## The same prompt in several models

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/answers-dark.png">
  <img src="docs/images/answers-light.png" alt="Table of cities by model, darker where a model picks a city more often. One model says Rotterdam in 94 percent of its stories, another says Lagos in 68 percent.">
</picture>

Seven models were asked for a story about a morning in the year 2100, in any city. Each has its own favorite.

## Patterns you did not ask about

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/patterns-dark.png">
  <img src="docs/images/patterns-light.png" alt="Wording that repeats in the stories of one model: Rotterdam in 96 percent, 6:40 in 64 percent, with intervals and the share in other models.">
</picture>

Search thousands of phrases for the most frequent and some will look frequent by luck. So one random half of the
responses proposes the patterns and the other half measures them, with intervals widened for the number of patterns
listed. The search knew nothing about cities or times here. It is still exploration: confirm a surprise with a new
sample.

## How far to trust the numbers

The usual interval for a proportion assumes that you named the answer before seeing the data. The most common answer is
chosen afterwards, because it is the most common. rottenford uses an interval that allows for that, with [a
proof](docs/methods.md#share-of-the-most-common-answer).

To check the measures on real models, [a benchmark](docs/benchmark.md) draws small samples from 2.54 million graded
responses: 10,000 from each of two Llama 3 models to each of 127 problems. The full 10,000 stand in for the truth. With
100 responses:

| | Misses the truth, mean over 254 groups | Worst group |
|---|---:|---:|
| Usual interval (Wilson) around the most common answer | 3.9% | 15% |
| The one used here | 1.5% | 8% |

A 95% interval may miss 5% of the time, and each group was sampled 200 times, so a worst group near 8% is within
sampling noise. 15% is not. Those groups are the ones where nearly every response is the same. When many answers are
close to a tie, which is rare in this benchmark, the usual interval does worse: it missed 46% of the time in a
[simulation](docs/methods.md#simulated-coverage) with twenty equally likely answers, against 0.8%.

The same benchmark shows what a hundred responses cannot do. They find the model's true favorite answer 99% of the time,
but settle whether errors are mostly the same in only 30% of the samples. In the other 70% the report says that it
cannot tell. It named the wrong kind in fewer than 0.05%.

| Measure | Question | When it misleads |
|---|---|---|
| Share of the most common answer | How strong is the strongest habit? | When extraction merges different answers or splits equal ones |
| Two responses match | How often do two responses agree? | It is driven by common answers and barely notices rare ones |
| Effective answers | How many equally likely answers would be this varied? | Same as above, and each response without an answer counts as a different one |
| Distinct answers at a common size | How many different answers in m responses? | The raw count always grows with the sample, so only the common size is comparable |
| Error rate | How many of the judged answers are wrong? | When many responses gave no answer, or the answer key is wrong |
| Accuracy of a vote | Would the most common of k answers be right? | When equal answers are written in different ways, which splits their votes |
| Kind of error | Is it one mistake or many? | With few errors. Then it says that it cannot tell |

## Other tools

This comparison comes from reading documentation, papers and code in December 2026, not from running the tools side by
side. Corrections are welcome.

| | Good at | Different from this |
|---|---|---|
| [Inspect](https://inspect.aisi.org.uk) | Complete evaluations: agents, tools, sandboxes, scorers, a log viewer. Repeats samples with epochs | Epochs are mostly reduced to one score. No built-in measure of which answers repeat. Its logs can be imported here |
| [promptfoo](https://www.promptfoo.dev) | Comparing prompts and providers with assertions, in CI | `--repeat` gives a pass rate, not a distribution with uncertainty |
| [lm-evaluation-harness](https://github.com/EleutherAI/lm-evaluation-harness) | Standard academic benchmarks on many backends | Repeats feed majority voting and similar filters. No report on the repeated answers |
| [NoveltyBench](https://novelty-bench.github.io) | Judging whether two free-form answers mean the same thing | Compares meaning with a trained classifier, which this tool cannot do. Ten samples per prompt |
| [Artificial Hivemind](https://arxiv.org/abs/2510.22954) | Similarity of open-ended answers within and between models, at large scale | A study based on embeddings. [A later critique](https://arxiv.org/abs/2609.33936) questions its baselines and thresholds |
| [One-Word Census](https://arxiv.org/abs/2607.12796) | Modal answers of 105 models on 96 one-word prompts | A study with its own prompts, 8 samples each |

If you need agents, a large benchmark or a judge of meaning, use one of those. Use this when you have a prompt or a
prompt set, want a large sample of each, and need to know which answers and which errors come back.

## Limits

- **Same text, not same meaning.** "NYC" and "New York" are different answers unless you list them under `aliases`. Long
  free-form answers need an extractor. Without one, almost every response is distinct.
- **Independence is assumed.** Many items inside one response, a fixed seed or a cached reply break it, and the
  intervals become too narrow.
- **One configuration at a time.** Results describe a prompt, a model, its parameters and a date. A model behind an API
  can change. The report shows the model name the API returned.
- **Not every interval is proved.** The ones for the most common answer and for error rates are, for one group. The ones
  for matching responses, for votes and for differences were checked by simulation. [Methods](docs/methods.md) says which is which.
- **Patterns are about wording,** with word lists for English, Portuguese, Spanish, French and German. Languages written
  without spaces are not split into words.
- **Collection was tried on one real API.** On December 23, 2026 it collected 540 replies from two OpenAI models for 7 cents,
  with no failures. Anthropic and the other providers follow their public documentation and have only run against a fake
  server. Try a small `samples` first.
- **The report contains every response.** Do not share the HTML file if the responses are private.

## Contributing and citing

[CONTRIBUTING.md](CONTRIBUTING.md) says where things are and what a new measure needs, [DECISIONS.md](DECISIONS.md) why
they are this way, and [CITATION.cff](CITATION.cff) how to cite. MIT license. The report carries two fonts, [Hanken
Grotesk](src/rottenford/page/OFL-hanken-grotesk.txt) and [Literata](src/rottenford/page/OFL-literata.txt), under the
SIL Open Font License, and [D3](src/rottenford/page/LICENSE-d3.txt), under the ISC license.
