# Benchmark on real answers

Simulations test an interval on distributions someone made up. This one uses distributions that models produced.

[Large Language Monkeys](https://arxiv.org/abs/2407.21787) (Brown et al., 2024) published 10,000 responses to each of
127 GSM8K problems from Llama-3-8B-Instruct and Llama-3-70B-Instruct, at temperature 0.6. That gives 254 groups. The
benchmark draws 200 small samples from each group, measures them with the library's functions, and compares with the
full 10,000.

```sh
uv run python benchmarks/run.py    # about two minutes, no network
```

## Do the intervals hold?

How often a 95% interval missed the value from 10,000 responses, in % of samples: mean over groups, and the worst group
in parentheses. Up to 5% is expected.

| Responses | Wilson on the winner | Modal share | Two responses match | Error rate | Vote of 5 |
|---:|---:|---:|---:|---:|---:|
| 10 | 3.6 (16) | 0.7 (4) | 0.5 (4) | 0.9 (6) |  |
| 25 | 4.1 (22) | 1.1 (6) | 0.8 (4) | 1.4 (8) | 0.0 (1) |
| 100 | 3.9 (15) | 1.5 (8) | 1.1 (8) | 1.8 (7) | 0.0 (2) |
| 400 | 4.2 (18) | 1.9 (8) | 1.5 (8) | 2.2 (8) | 0.1 (2) |

Each group has 200 samples, so its percentage moves by about 1.5 points by chance, and the largest of 254 can reach 9
when the truth is 5. The worst groups for Wilson are beyond that. With 100 responses they are the ones where one answer
has nearly all of them, a known weak spot of that interval. Its other weak spot, several answers tied for first place,
is rare in these problems and shows up in the [simulations](methods.md#simulated-coverage). The low means of the other
four are the price: they are wider than an ideal interval. The one for votes is by far the widest, because 25 responses
hold only five separate votes of 5.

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

## Does voting help?

Asking several times and keeping the most common answer is a cheap way to be right more often, as long as the right
answer is the model's favorite. Accuracy by number of votes, computed from all 10,000 responses to each problem:

| Model | Problems | 1 vote | 3 votes | 5 votes | 10 votes | 20 votes | 50 votes |
|---|---:|---:|---:|---:|---:|---:|---:|
| Llama-3-8B-Instruct, all | 127 | 76.6% | 81.1% | 83.9% | 85.7% | 86.5% | 87.2% |
| its favorite answer is right | 112 | 84.2% | 89.5% | 92.7% | 95.0% | 96.4% | 97.6% |
| its favorite answer is wrong | 15 | 19.9% | 18.1% | 17.8% | 15.8% | 13.1% | 10.1% |
| Llama-3-70B-Instruct, all | 127 | 93.0% | 95.0% | 96.0% | 96.6% | 96.8% | 96.8% |
| its favorite answer is right | 123 | 95.3% | 97.6% | 98.7% | 99.4% | 99.8% | 100.0% |
| its favorite answer is wrong | 4 | 21.9% | 16.4% | 13.2% | 8.8% | 4.3% | 0.8% |

Voting helps on average, and most of the gain comes with the first five votes. The average hides the problems where a
wrong answer is the favorite. There, votes end up wrong and unanimous, which is easy to mistake for confidence. The way
down is not always straight: in 3 of the 19, 20 votes still do a little better than one, because a right answer close
behind the favorite gains first, while the rare answers drop out.

So the useful question about a prompt is which side it is on. How often a small sample tells, in % of samples:

| Responses | Settles it | Says it cannot tell | Gets it wrong |
|---:|---:|---:|---:|
| 10 | 73.1 | 26.9 | 0.0 |
| 25 | 86.1 | 13.9 | 0.0 |
| 100 | 93.7 | 6.3 | 0.0 |
| 400 | 96.2 | 3.8 | 0.0 |

"Gets it wrong" is below 0.05% at every size.

## What the two models do

| Model | Mean error rate | Wrong 10% of the time or more | of these, most errors are the same one |
|---|---:|---:|---:|
| Llama-3-8B-Instruct | 23.3% | 62 of 127 | 20 |
| Llama-3-70B-Instruct | 7.0% | 22 of 127 | 14 |

- The larger model fails less, and when it does fail it more often repeats one mistake.
- 21 problems are wrong at least 10% of the time in both models. In 12 of them the two share the most common wrong
  answer.
- The most common of 10,000 answers is wrong in 15 problems for the 8B model and in 4 for the 70B.

## Limits

- One task, one model family, one temperature, and short answers that a pattern can read. Other tasks can behave
  differently.
- "Wrong" means different from the GSM8K answer key, which is not always right or clear.
- Answers were read from the text again for this benchmark, by the rule in `tools/build_arithmetic_demo.py`. The result
  differs from the correctness published with the data in 6,866 of 2.54 million responses.
- Samples are drawn without replacement from the 10,000. This makes no practical difference at these sizes.
- `benchmarks/gsm8k_counts.jsonl` holds only the counts of each answer. The full responses are in the [original
  dataset](https://huggingface.co/datasets/ScalingIntelligence/monkey_business).
