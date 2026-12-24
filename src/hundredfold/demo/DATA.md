# Bundled data

`stories.jsonl`, `story_lists.jsonl`: 1,325 story openings and 16 lists of stories written by seven models on
December 23, 2026, collected for "Everyone Wakes Up in Rotterdam" (Meridian, 2026). MIT license.

`arithmetic.jsonl`: the first 100 of 10,000 answers to each of 16 problems from Llama-3-8B-Instruct and
Llama-3-70B-Instruct, taken from [Monkey Business](https://huggingface.co/datasets/ScalingIntelligence/monkey_business),
released under the MIT license with

> Brown, Juravsky, Ehrlich, Clark, Le, Ré, Mirhoseini (2024). Large Language Monkeys: Scaling Inference Compute with
> Repeated Sampling. [arXiv:2407.21787](https://arxiv.org/abs/2407.21787)

The problems and reference answers are from [GSM8K](https://github.com/openai/grade-school-math) (Cobbe et al., 2021),
also under the MIT license. `tools/build_arithmetic_demo.py` rebuilds this file and states how the problems were chosen.
