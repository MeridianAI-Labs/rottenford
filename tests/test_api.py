"""The package used from Python: the path a notebook takes, and the flat table it ends in."""

import csv
import io

import rottenford as rf


def test_from_a_list_of_texts_to_a_report():
    samples = rf.from_texts(["so 80"] * 80 + ["so 40"] * 20, prompt="legs", model="small", expect="40")
    samples += rf.from_texts([""] * 5, prompt="legs", model="silent")
    report = rf.analyze(samples, [rf.Extractor("answer", "regex", r"(\d+)$", normalize="number")])
    loud, silent = csv.DictReader(io.StringIO(rf.csv_text(report)))
    assert (loud["top_answer"], loud["wrong"], loud["error_kind"]) == ("80", "80", "systematic")
    assert float(loud["error_low"]) < float(loud["error_rate"]) == 0.8 < float(loud["error_high"])
    assert (silent["responses"], silent["answered"], silent["top_share"]) == ("5", "0", "")
    assert "legs · small" in rf.terminal(report) and rf.html(report).startswith("<!doctype html>")
