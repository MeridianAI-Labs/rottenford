"""The bundled answers against the counts from all 10,000 attempts per problem."""

import json
from pathlib import Path

from hundredfold.demo.run import arithmetic_report

COUNTS = Path(__file__).parent.parent / "benchmarks" / "gsm8k_counts.jsonl"


def test_a_hundred_answers_agree_with_ten_thousand():
    report = arithmetic_report()
    truth = {}
    for line in COUNTS.open(encoding="utf-8"):
        row = json.loads(line)
        truth[row["problem"], row["model"]] = 1 - row["answers"].get(row["expect"], 0) / sum(row["answers"].values())
    rates = {(g["prompt"], g["model"]): g["fields"]["answer"]["errors"] for g in report["groups"]}
    assert len(rates) == 32
    farm = {model: rates["farm-legs", f"Llama-3-{model}-Instruct"] for model in ("8B", "70B")}
    for model, errors in farm.items():
        lo, hi = errors["rate"]["ci"]
        assert lo <= truth[1267, f"Llama-3-{model}-Instruct"] <= hi
        assert errors["kind"] == "systematic" and errors["wrong_answers"][0]["text"] == "80"
