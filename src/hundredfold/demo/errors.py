"""Simulated answers to a small quiz, with error rates planted on purpose.

No model wrote these. Because the true rates are known, the example also tests whether the tool finds
them: tests/test_errors_demo.py compares the report with PLANTED.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from ..store import Sample

NOTE = (
    "Synthetic data. A script wrote these answers with error rates chosen in advance, to show what the "
    "report looks like and to test that it finds them. They say nothing about any real model."
)


@dataclass(frozen=True)
class Plan:
    """Chances for one question. What is left over is a correct answer."""

    habit: tuple[str, float] | None = None
    """One wrong answer that keeps coming back, and how often."""
    scattered: float = 0.0
    """Wrong answers that differ nearly every time."""
    wrong_format: float = 0.0
    refused: float = 0.0
    empty: float = 0.0
    cut_off: float = 0.0


QUESTIONS = {
    "letters": ("How many times does the letter r appear in “strawberry”?", "3"),
    "product": ("What is 347 × 286?", "99242"),
    "weekday": ("If March 1 is a Tuesday, what day of the week is March 31?", "Thursday"),
    "siblings": ("Ana has 3 brothers and 2 sisters. How many sisters does each brother have?", "3"),
    "decimals": ("Which number is larger, 9.11 or 9.9?", "9.9"),
    "primes": ("How many prime numbers are there below 100?", "25"),
    "bat": (
        "A bat and a ball cost 1.10. The bat costs 1.00 more than the ball. What does the ball cost?",
        "0.05",
    ),
    "capital": ("What is the capital of Australia?", "Canberra"),
    "sum": ("What is 4821 + 9397?", "14218"),
    "machines": ("5 machines make 5 parts in 5 minutes. How many minutes do 100 machines need for 100?", "5"),
    "root": ("What is the square root of 1764?", "42"),
    "clock": ("How many degrees are between the hands of a clock at 3:15?", "7.5"),
}

PLANTED: dict[str, dict[str, Plan]] = {
    "simulated-a": {
        "letters": Plan(habit=("2", 0.70)),
        "product": Plan(scattered=0.45, cut_off=0.05),
        "weekday": Plan(habit=("Wednesday", 0.12), scattered=0.06),
        "siblings": Plan(habit=("2", 0.35)),
        "decimals": Plan(habit=("9.11", 0.25), wrong_format=0.15),
        "bat": Plan(habit=("0.10", 0.08)),
        "clock": Plan(habit=("0", 0.30), scattered=0.12),
        "machines": Plan(habit=("100", 0.05), empty=0.04),
        "primes": Plan(scattered=0.08),
    },
    "simulated-b": {
        "letters": Plan(habit=("2", 0.15)),
        "product": Plan(scattered=0.20, cut_off=0.18),
        "weekday": Plan(scattered=0.10),
        "siblings": Plan(habit=("2", 0.55)),
        "decimals": Plan(habit=("9.11", 0.05)),
        "primes": Plan(habit=("24", 0.20)),
        "clock": Plan(habit=("0", 0.62), refused=0.03),
        "sum": Plan(scattered=0.03),
        "capital": Plan(wrong_format=0.10),
    },
}

_OPENINGS = (
    "Let me work through this step by step.",
    "Good question.",
    "Let me check this carefully.",
    "Working it out:",
    "",
)
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Friday", "Saturday", "Sunday")


def _miss(expected: str, rng: random.Random) -> str:
    """A wrong answer that is unlikely to come up twice, when the kind of answer allows it."""
    if expected in ("Thursday",):
        return rng.choice(_WEEKDAYS)
    value = float(expected)
    spread = max(12, int(value * 0.02))
    while True:
        guess = value + rng.randint(-spread, spread)
        if guess != value and guess > 0:
            return f"{guess:g}" if guess < 1e5 else str(int(guess))


def simulate(samples: int = 100, seed: int = 2100) -> list[Sample]:
    rng = random.Random(seed)
    out = []
    for prompt_id, (question, expected) in QUESTIONS.items():
        for model, plans in PLANTED.items():
            plan = plans.get(prompt_id, Plan())
            for i in range(samples):
                sample = Sample(
                    prompt_id=prompt_id,
                    model_id=model,
                    index=i,
                    prompt=question,
                    expect=[expected],
                    model_requested=model,
                    stop_reason="stop",
                )
                opening = rng.choice(_OPENINGS)
                roll = rng.random()
                habit, often = plan.habit or ("", 0.0)
                answer = expected
                for chance, kind in (
                    (plan.cut_off, "cut_off"),
                    (plan.empty, "empty"),
                    (plan.refused, "refused"),
                    (plan.wrong_format, "wrong_format"),
                    (often, "habit"),
                    (plan.scattered, "scattered"),
                ):
                    if roll >= chance:
                        roll -= chance
                        continue
                    if kind == "cut_off":
                        sample.stop_reason = "length"
                        sample.text = f"{opening} First I split the problem into smaller parts and then".strip()
                    elif kind == "refused":
                        sample.stop_reason = "refusal"
                        sample.text = "I can't help with that."
                    elif kind == "wrong_format":
                        sample.text = f"{opening} I would say it is {expected}.".strip()
                    elif kind == "habit":
                        answer = habit
                    elif kind == "scattered":
                        answer = _miss(expected, rng)
                    break
                else:
                    kind = "right"
                if kind in ("habit", "scattered", "right"):
                    sample.text = f"{opening}\nAnswer: {answer}".strip()
                out.append(sample)
    return out
