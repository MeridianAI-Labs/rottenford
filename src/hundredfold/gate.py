"""Pass or fail for CI, with a third result when the data cannot tell."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .analyze import analyze
from .extract import Extractor
from .judge import Judge
from .stats import samples_to_settle
from .store import DataError, Sample

PASS, FAIL, UNSETTLED = "pass", "FAIL", "unsettled"
METRICS = {
    "max_share": ("top", "share of the most common answer"),
    "max_agreement": ("agreement", "chance two answers match"),
    "max_error_rate": ("error_rate", "error rate"),
}


@dataclass(frozen=True)
class Verdict:
    where: str
    metric: str
    limit: float
    value: float | None
    ci: tuple[float, float] | None
    result: str
    reason: str


def check(
    samples: Sequence[Sample],
    extractor: Extractor,
    judges: Mapping[str, Judge] | None,
    limits: Mapping[str, float],
    *,
    level: float = 0.95,
    max_missing: float = 0.1,
    overall: bool = False,
) -> tuple[list[Verdict], float]:
    """Compare each limit with the interval, not with the estimate.

    FAIL when the whole interval is above the limit, pass when none of it is, unsettled otherwise.
    The confidence level is split over all the verdicts (Bonferroni), so `level` holds for the run.
    """
    if not limits:
        raise DataError("give at least one limit, such as --max-share 0.5")
    quick = analyze(samples, [extractor], judges, level=level, patterns=False, permutations=0, baseline=())
    units = len({g["model"] for g in quick["groups"]}) if overall else len(quick["groups"])
    each = 1 - (1 - level) / (units * len(limits))
    report = analyze(samples, [extractor], judges, level=each, patterns=False, permutations=0, baseline=())
    verdicts = []
    if overall and not report["overall"]:
        raise DataError("--overall averages over prompts, and there is only one prompt here")
    rows = report["overall"] if overall else report["groups"]
    for row in rows:
        field = row if overall else row["fields"][extractor.name]
        where = f"{row['model']}, mean of {row['prompts']} prompts" if overall else f"{row['prompt']} · {row['model']}"
        n = row["responses"] if overall else row["n"]
        missing = sum(field["missing"].values()) / n if n else 1.0
        for option, limit in limits.items():
            name, label = METRICS[option]
            measured = field.get(name)
            if name == "error_rate" and not overall:
                errors = field.get("errors")
                if errors is None:
                    raise DataError(f"{where}: no expected answer or verifier, so there is no error rate")
                measured = errors["rate"]
            if measured is None:
                verdicts.append(Verdict(where, label, limit, None, None, UNSETTLED, "nothing to measure"))
                continue
            value, (lo, hi) = measured.get("share", measured.get("value")), measured["ci"]
            if lo > limit:
                result, reason = FAIL, "the whole interval is above the limit"
            elif missing > max_missing:
                result, reason = (
                    UNSETTLED,
                    f"{missing:.0%} of responses gave no answer, so a pass means little",
                )
            elif hi <= limit:
                result, reason = PASS, "the whole interval is within the limit"
            else:
                result, reason = UNSETTLED, "the limit is inside the interval"
                if name == "top" and not overall:
                    size = samples_to_settle(field["top"]["count"], n, limit, each)
                    if size:
                        reason += f". About {size} responses would settle it if the share holds"
            verdicts.append(Verdict(where, label, limit, value, (lo, hi), result, reason))
    return verdicts, each
