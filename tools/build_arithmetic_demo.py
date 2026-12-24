"""Builds the arithmetic example and the benchmark counts from a public dataset.

    mkdir data && cd data
    BASE=https://huggingface.co/datasets/ScalingIntelligence/monkey_business/resolve/refs%2Fconvert%2Fparquet
    curl -L -o 8B.parquet  $BASE/GSM8K_Llama-3-8B-Instruct/test/0000.parquet
    curl -L -o 70B.parquet $BASE/GSM8K_Llama-3-70B-Instruct/test/0000.parquet
    cd .. && uv run --with pyarrow python tools/build_arithmetic_demo.py data

The files are about 145 MB together. Their license and origin are in src/hundredfold/demo/DATA.md.
"""

import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from hundredfold.demo.arithmetic import extractor
from hundredfold.store import Sample, write_new

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = 100
MODELS = {"8B": "Llama-3-8B-Instruct", "70B": "Llama-3-70B-Instruct"}
# The 16 of 127 problems that Llama-3-8B-Instruct gets wrong most often over 10,000 attempts, from the most to
# the least. main() checks that the list follows that rule.
NAMES = {
    796: "payroll",
    205: "sixth-test",
    580: "oven",
    752: "roommates",
    724: "pizza",
    958: "audience",
    953: "sleepwalk",
    812: "petals",
    64: "road-trip",
    1047: "tennis",
    564: "reading",
    1267: "farm-legs",
    392: "streaming",
    951: "paper",
    1124: "stickers",
    997: "charity",
}


def read(path: Path) -> tuple[dict[int, dict[str, Any]], list[Sample]]:
    """Answer counts for every problem, and the first responses to the chosen ones."""
    read_answer = extractor()
    model = MODELS[path.stem]
    counts, samples = {}, []
    for row in pq.read_table(path).to_pylist():
        problem = row["orig_dset_idx"]
        answers = [read_answer(Sample("", "", 0, text=t)).key for t in row["samples"]]
        found = Counter(a for a in answers if a is not None)
        expect = read_answer(Sample("", "", 0, text=row["gt_answer"])).key
        counts[problem] = {
            "problem": problem,
            "model": model,
            "expect": expect,
            "n": len(answers),
            "answers": dict(found.most_common()),
        }
        if problem in NAMES:
            samples += [
                Sample(
                    prompt_id=NAMES[problem],
                    model_id=model,
                    index=i,
                    text=text.strip(),
                    prompt=row["question"],
                    expect=[expect],
                    model_requested=model,
                    params={"temperature": 0.6, "max_tokens": 512, "few_shot": 5},
                )
                for i, text in enumerate(row["samples"][:SAMPLES])
            ]
    return counts, samples


def main() -> None:
    paths = [Path(sys.argv[1]) / f"{size}.parquet" for size in MODELS]
    with ProcessPoolExecutor() as pool:
        (small, small_samples), (large, large_samples) = pool.map(read, paths)

    def error_rate(problem: int) -> float:
        row = small[problem]
        return 1 - row["answers"].get(row["expect"], 0) / sum(row["answers"].values())

    worst = sorted(small, key=error_rate, reverse=True)[: len(NAMES)]
    if worst != list(NAMES):
        sys.exit(f"the problems in NAMES do not follow the rule: {worst}")

    order = list(NAMES.values())
    samples = sorted(small_samples + large_samples, key=lambda s: order.index(s.prompt_id))
    demo = ROOT / "src/hundredfold/demo/arithmetic.jsonl"
    demo.unlink(missing_ok=True)
    write_new(demo, samples)
    rows = [json.dumps(groups[p], ensure_ascii=False) for p in sorted(small) for groups in (small, large)]
    (ROOT / "benchmarks/gsm8k_counts.jsonl").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print(f"Wrote {len(samples)} responses and {len(rows)} groups of counts.")


if __name__ == "__main__":
    main()
