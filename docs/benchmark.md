# Benchmark on real answers

Simulations test an interval on distributions someone made up. This one uses distributions that models produced.

[Large Language Monkeys](https://arxiv.org/abs/2407.21787) (Brown et al., 2024) published 10,000 responses to each of
127 GSM8K problems from Llama-3-8B-Instruct and Llama-3-70B-Instruct, at temperature 0.6. That gives 254 groups. The
benchmark draws 200 small samples from each group, measures them with the library's functions, and compares with the
full 10,000.

```sh
uv run python benchmarks/run.py    # under a minute, no network
```

## Do the intervals hold?

How often a 95% interval missed the value from 10,000 responses, in % of samples: mean over groups, and the worst group
in parentheses. Up to 5% is expected.

| Responses | Wilson on the winner | Modal share | Two responses match | Error rate |
|---:|---:|---:|---:|---:|
| 10 | 3.6 (16) | 0.7 (4) | 0.5 (4) | 0.9 (6) |
| 25 | 4.1 (22) | 1.1 (6) | 0.8 (4) | 1.4 (8) |
| 100 | 3.9 (15) | 1.5 (8) | 1.1 (8) | 1.8 (7) |
| 400 | 4.2 (18) | 1.9 (8) | 1.5 (8) | 2.2 (8) |

Each group has 200 samples, so its percentage moves by about 1.5 points by chance, and the largest of 254 can reach 9
when the truth is 5. The
worst groups for Wilson are beyond that. With 100 responses they are the ones where one answer has nearly all of them, a
known weak spot of that interval. Its other weak spot, several answers tied for first place, is rare in these problems
and shows up in the [simulations](methods.md#simulated-coverage). The low means of the other three are the price: they are wider than an ideal interval.

## What can a sample tell?

In % of samples. The last three columns use the groups with at least 10% wrong answers.

| Responses | Finds the most common answer | Names the kind of error | Says it cannot tell | Names it wrong |
|---:|---:|---:|---:|---:|
| 10 | 97.1 | 5.8 | 94.2 | 0.0 |
| 25 | 97.9 | 15.8 | 84.2 | 0.0 |
| 100 | 98.8 | 30.1 | 69.8 | 0.0 |
| 400 | 99.4 | 52.4 | 47.6 | 0.0 |

Ten responses are enough to see the favorite answer on this benchmark, where most problems have a clear one. They are
not enough to say what kind of errors a model makes. With 10% errors, a hundred responses contain about ten wrong ones,
and that is the sample that matters.

## What the two models do

| Model | Mean error rate | Wrong 10% of the time or more | of these, most errors are the same one |
|---|---:|---:|---:|
| Llama-3-8B-Instruct | 23.3% | 62 of 127 | 20 |
| Llama-3-70B-Instruct | 7.0% | 22 of 127 | 14 |

- The larger model fails less, and when it does fail it more often repeats one mistake.
- 21 problems are wrong at least 10% of the time in both models. In 12 of them the two share the most common wrong
  answer.
- The most common of 10,000 answers is wrong in 15 problems for the 8B model and in 4 for the 70B. No amount of voting
  fixes those.

## Limits

- One task, one model family, one temperature, and short answers that a pattern can read. Other tasks can behave
  differently.
- "Wrong" means different from the GSM8K answer key, which is not always right or clear.
- Answers were read from the text again for this benchmark, by the rule in `tools/build_arithmetic_demo.py`. The result
  differs from the correctness published with the data in 6,866 of 2.54 million responses.
- Samples are drawn without replacement from the 10,000. This makes no practical difference at these sizes.
- `benchmarks/gsm8k_counts.jsonl` holds only the counts of each answer. The full responses are in the [original
  dataset](https://huggingface.co/datasets/ScalingIntelligence/monkey_business).
