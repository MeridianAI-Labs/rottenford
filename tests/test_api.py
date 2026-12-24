"""The package used from Python: the path a notebook takes, and the flat table it ends in."""

import csv
import io

import hundredfold as hf


def test_from_a_list_of_texts_to_a_report():
    samples = hf.from_texts(["so 80"] * 80 + ["so 40"] * 20, prompt="legs", model="small", expect="40")
    samples += hf.from_texts([""] * 5, prompt="legs", model="silent")
    report = hf.analyze(samples, [hf.Extractor("answer", "regex", r"(\d+)$", normalize="number")])
    loud, silent = csv.DictReader(io.StringIO(hf.csv_text(report)))
    assert (loud["top_answer"], loud["wrong"], loud["error_kind"]) == ("80", "80", "systematic")
    assert float(loud["error_low"]) < float(loud["error_rate"]) == 0.8 < float(loud["error_high"])
    assert (silent["responses"], silent["answered"], silent["top_share"]) == ("5", "0", "")
    assert "legs · small" in hf.terminal(report) and hf.html(report).startswith("<!doctype html>")
