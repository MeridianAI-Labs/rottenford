"""The simulated quiz has known error rates, so the report can be marked."""

import pytest

from hundredfold.demo.errors import PLANTED, QUESTIONS, Plan, simulate
from hundredfold.demo.run import errors_report


@pytest.fixture(scope="module")
def report():
    return errors_report()


def fields(report):
    for g in report["groups"]:
        yield g, g["fields"]["answer"], PLANTED[g["model"]].get(g["prompt"], Plan())


def test_intervals_hold_the_planted_error_rates(report):
    missed = []
    for g, f, plan in fields(report):
        none = plan.wrong_format + plan.refused + plan.empty + plan.cut_off
        truth = ((plan.habit or ("", 0))[1] + plan.scattered) / (1 - none)
        lo, hi = f["errors"]["rate"]["ci"]
        if not lo <= truth <= hi:
            missed.append((g["prompt"], g["model"], truth, (lo, hi)))
    assert len(missed) <= 3, missed  # 24 intervals at 95% miss about one on average.


def test_habits_and_scatter_are_told_apart(report):
    kinds = {(g["prompt"], g["model"]): f["errors"]["kind"] for g, f, _ in fields(report)}
    assert kinds["letters", "simulated-a"] == "systematic" and kinds["primes", "simulated-b"] == "systematic"
    assert kinds["product", "simulated-a"] == "scattered" and kinds["product", "simulated-b"] == "scattered"
    assert kinds["capital", "simulated-a"] == "none"
    for _, f, plan in fields(report):
        if plan.habit and f["errors"]["kind"] == "systematic":
            assert f["errors"]["wrong_answers"][0]["text"] == plan.habit[0]


def test_non_answers_are_not_errors(report):
    by = {(g["prompt"], g["model"]): f for g, f, _ in fields(report)}
    capital = by["capital", "simulated-b"]
    assert set(capital["missing"]) == {"wrong format"} and capital["errors"]["wrong"] == 0
    assert set(by["product", "simulated-b"]["missing"]) == {"cut off"}


def test_the_report_says_the_data_is_synthetic(report):
    assert report["note"].startswith("Synthetic data.")


def test_simulation_is_reproducible():
    assert simulate(5) == simulate(5) and len(simulate(5)) == 5 * 2 * len(QUESTIONS)
