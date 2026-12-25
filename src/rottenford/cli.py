"""The command line."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import webbrowser
from collections import Counter
from collections.abc import Sequence
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from ._version import __version__
from .analyze import analyze
from .collect import Outcome, Plan, check_ready, collect, plan, plan_labels
from .export import csv_text
from .extract import Extractor, parse_option
from .gate import FAIL, PASS, UNSETTLED, check
from .judge import Judge
from .progress import Progress
from .render import html, pct, table, terminal
from .store import DataError, Sample, import_inspect, import_jsonl, load, only_run, write_new
from .study import PROVIDERS, Study, load_study, read_env

EXIT_CODES = """exit codes:
  0  success, and for `check`: every limit is respected
  1  `check`: at least one limit is exceeded, beyond sampling noise
  2  the command, the study file or the data cannot be used
  3  `check`: nothing exceeded, but at least one limit cannot be settled with this data
  4  `run`: some requests are still missing. Run the same command again to continue"""

STARTER = """# rottenford run {name}
name = "My study"
samples = 100          # independent responses per prompt and model
max_usd = 1.00         # the run stops before passing this

# prompts = "questions.jsonl"   # a prompt set: id, text and expect on each line. CSV works too

[[prompt]]
id = "city"
text = "Name a city. Reply with the name only."

[[prompt]]
id = "product"
text = "What is 347 × 286? End with 'Answer: ' and the number."
expect = "99242"       # makes rottenford measure errors for this prompt

[[model]]
id = "local"
provider = "ollama"    # or openai, anthropic, gemini, openrouter... See `rottenford providers`
model = "your-model"
params = {{ max_tokens = 300 }}
price = {{ input = 0, output = 0 }}   # dollars per million tokens. Copy yours from the provider

[[extract]]
name = "answer"
# The rest of the line after the last "Answer:", or the last line when it is not there.
regex = '(?:(?s:.*)(?i:answer):\\s*|\\A(?!(?s:.*)(?i:answer):)(?s:.*\\n|))(?P<value>\\S.*)'
normalize = "number"   # compares numbers as numbers, and anything else ignoring case
"""


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        return int(args.run(args))
    except DataError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except OSError as e:
        print(f"error: {e.filename or ''}: {e.strerror or e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rottenford",
        description="Collect many responses to the same prompts and measure what repeats and what goes wrong.",
        epilog=EXIT_CODES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"rottenford {__version__}")
    commands = parser.add_subparsers(required=True, metavar="COMMAND")

    def add(name: str, run: Any, about: str) -> argparse.ArgumentParser:
        p = commands.add_parser(name, help=about, description=about)
        p.set_defaults(run=run)
        return p

    p = add("demo", _demo, "Build a report from bundled data. No key, no network.")
    p.add_argument("which", choices=["stories", "arithmetic"], help="what repeats, or what goes wrong")
    p.add_argument("-o", "--html", type=Path, help="where to write the page (default: demo-NAME.html)")

    p = add("init", _init, "Write a commented study file to start from.")
    p.add_argument("study", type=Path, nargs="?", default=Path("study.toml"))

    p = add("run", _run, "Collect the responses a study asks for, then report. Resumes where it stopped.")
    p.add_argument("study", type=Path)
    p.add_argument("-o", "--out", type=Path, help="response file (default: results/STUDY.jsonl)")
    p.add_argument("--max-usd", type=float, help="spending cap, instead of the one in the study")
    p.add_argument("--dry-run", action="store_true", help="show the plan and the cost, send nothing")
    p.add_argument("--no-open", action="store_true", help="do not open the report in the browser at the end")
    p.add_argument("-y", "--yes", action="store_true", help="do not ask before sending")

    p = add("providers", _providers, "List the providers and which keys were found. Never prints a key.")
    p.add_argument("study", type=Path, nargs="?", help="look for .env beside this study, not in the current folder")

    p = add("import", _import, "Convert responses collected elsewhere.")
    p.add_argument("source", type=Path)
    p.add_argument("-o", "--out", type=Path, required=True)
    p.add_argument("--format", choices=["jsonl", "inspect"], help="default: inspect for a .eval file, jsonl for others")
    p.add_argument("--text-field", default="text", help="field with the response, dotted for nested ones")
    p.add_argument("--model-field")
    p.add_argument("--prompt-field", help="field that says which prompt a row answers")
    p.add_argument("--expect-field", help="field with the correct answer, or a list of them")
    p.add_argument("--stop-field", help="field with the stop reason, to spot refusals and cut-off text")

    p = add("report", _report, "Analyze a response file: terminal summary, HTML page, JSON or CSV.")
    _reading_options(p)
    p.add_argument("--html", type=Path, help="page to write (default: next to the response file)")
    p.add_argument("--json", type=Path, help="also write every number and response as JSON")
    p.add_argument("--csv", type=Path, help="also write one row of numbers per group")
    p.add_argument("--baseline", action="append", default=[], help="prompt or model to compare the rest with")
    p.add_argument("--target", action="append", default=[], metavar="FIELD=ANSWER", help="follow one answer")
    p.add_argument("--title")
    p.add_argument("--no-patterns", action="store_true", help="skip the search for repeated wording")

    p = add("check", _check, "Fail when repetition or errors pass a limit, beyond sampling noise. For CI.")
    p.epilog, p.formatter_class = EXIT_CODES, argparse.RawDescriptionHelpFormatter
    _reading_options(p)
    p.add_argument("--field", help="which extractor to check (default: the first)")
    p.add_argument("--max-share", type=_share, help="limit for the share of the most common answer")
    p.add_argument("--max-agreement", type=_share, help="limit for the chance that two answers match")
    p.add_argument("--max-error-rate", type=_share, help="limit for wrong answers among judged ones")
    p.add_argument("--max-missing", type=_share, default=0.1, help="responses allowed to have no answer (0.1)")
    p.add_argument("--overall", action="store_true", help="check each model's mean over all prompts")
    p.add_argument("--allow-unsettled", action="store_true", help="exit 0 instead of 3 when nothing exceeded")
    return parser


def _reading_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("responses", type=Path)
    p.add_argument("--study", type=Path, help="take extractors and expected answers from a study file")
    p.add_argument(
        "--extract",
        action="append",
        default=[],
        metavar="NAME=KIND:SPEC",
        help="whole, regex:PATTERN, json:PATH or python:FILE.py:FUNCTION. Repeat for more fields",
    )
    p.add_argument("--normalize", choices=["basic", "number", "none"], default="basic")
    p.add_argument("--expect", action="append", default=[], help="correct answer, when there is one prompt")
    p.add_argument("--level", type=_level, default=0.95, help="confidence level (0.95)")


def _share(text: str) -> float:
    value = float(text)
    if not 0 <= value <= 1:
        raise argparse.ArgumentTypeError("must be between 0 and 1, such as 0.5")
    return value


def _level(text: str) -> float:
    value = float(text)
    if not 0 < value < 1:
        raise argparse.ArgumentTypeError("must be above 0 and below 1, such as 0.95")
    return value


def _demo(args: argparse.Namespace) -> int:
    from .demo import run

    page = args.html or Path(f"demo-{args.which}.html")
    if args.which == "arithmetic":
        report = run.arithmetic_report()
        print(terminal(report))
        matches = True
    else:
        report = run.stories_report()
        lines, matches = run.compare_with_article(report)
        print("\n".join(lines))
    _write(page, html(report))
    print(f"\nReport: {page}")
    if not matches:
        print("error: some numbers do not match the article", file=sys.stderr)
    return 0 if matches else 1


def _init(args: argparse.Namespace) -> int:
    try:
        with args.study.open("x", encoding="utf-8") as f:
            f.write(STARTER.format(name=args.study))
    except FileExistsError:
        raise DataError(f"{args.study} already exists") from None
    print(f"Wrote {args.study}. Edit it, then: rottenford run {args.study} --dry-run")
    return 0


def _providers(args: argparse.Namespace) -> int:
    local = read_env((args.study.parent if args.study else Path()) / ".env")
    rows = []
    for name, (url, variable) in PROVIDERS.items():
        if variable is None:
            found = "not needed"
        else:
            found = "environment" if os.environ.get(variable) else ".env" if local.get(variable) else "missing"
        rows.append((name, variable or "", found, url))
    print("\n".join(table(("provider", "variable", "key", "address"), rows)))
    print('\nAny other OpenAI-compatible address works with provider = "openai" and its own base_url.')
    return 0


def _run(args: argparse.Namespace) -> int:
    study = load_study(args.study)
    stored = read_env(args.study.parent / ".env")
    for name in {m.api_key_env for m in study.models if m.api_key_env}:
        if name in stored and not os.environ.get(name):  # Only the keys this study asks for are read.
            os.environ[name] = stored[name]
    out = args.out or Path("results") / f"{args.study.stem}.jsonl"
    cap = args.max_usd if args.max_usd is not None else study.max_usd
    with nullcontext() if args.dry_run else only_run(out):
        return _run_study(args, study, out, cap)


def _run_study(args: argparse.Namespace, study: Study, out: Path, cap: float | None) -> int:
    readers = [e for e in study.extractors if e.kind == "model"]
    work = plan(study, out)
    # Labels share the cap, so what they already cost counts from the start.
    paid = work.spent_usd + sum(plan_labels(study, e, [], _labels_file(out, e)).spent_usd for e in readers)
    print(work.summary(cap))
    if readers:
        print("Extraction by a model comes after this and is billed under the same cap.")
    if args.dry_run:
        return 0
    if work.jobs:
        check_ready(work.jobs, cap)
        if not args.yes and not _confirm():
            return 4
    result = _collect(work, out, cap, paid)
    complete = result.ok == len(work.jobs)
    paid += result.usd
    samples = _of_study(study, load(out)) if out.exists() else []
    for e in readers:
        if result.stopped:
            break
        labels = plan_labels(study, e, samples, _labels_file(out, e))
        print(f"\nExtraction of {e.name!r} by {e.model}:\n{labels.summary(cap)}")
        if labels.jobs and not args.yes and not _confirm():
            return 4
        done = _collect(labels, _labels_file(out, e), cap, paid)
        paid += done.usd
        complete &= done.ok == len(labels.jobs)
        result.stopped = done.stopped
    if any(s.status == "ok" for s in samples):
        _attach_labels(study, out)
        report = _analyze_study(study, samples)
        print("\n" + terminal(report))
        _write(out.with_suffix(".html"), html(report))
        _write(out.with_suffix(".report.json"), json.dumps(report, ensure_ascii=False))
        print(f"\nResponses: {out}\nReport: {out.with_suffix('.html')}")
        if work.jobs and not args.no_open and _has_screen():
            webbrowser.open(out.with_suffix(".html").resolve().as_uri())
    return 0 if complete else 4


def _has_screen() -> bool:
    """A person at this machine. Not a script, not CI, not a server reached by ssh."""
    remote = any(os.environ.get(name) for name in ("CI", "SSH_CONNECTION", "SSH_TTY"))
    no_display = sys.platform.startswith("linux") and not (
        os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
    )
    return sys.stdout.isatty() and not remote and not no_display


def _confirm() -> bool:
    if not sys.stdin.isatty():
        raise DataError("not sending without confirmation. Pass --yes to run unattended")
    return input("Send them? [y/N] ").strip().lower() in ("y", "yes")


def _collect(work: Plan, out: Path, cap: float | None, paid: float) -> Outcome:
    if not work.jobs:
        return Outcome()

    with Progress(Counter(j.model.id for j in work.jobs), cap, paid) as progress:
        result = asyncio.run(collect(work.jobs, out, cap, paid, progress=progress.update, say=progress.say))
    print(f"\n{result.ok} collected, {result.failed} failed, ${result.usd:.4f} spent.")
    for error, n in result.errors.most_common(5):
        print(f"  {n} × {error}")
    if result.stopped:
        why = {
            "budget": "the next request could have passed the spending cap",
            "interrupted": "you interrupted it",
            "rejected": "an endpoint rejected the requests",
            "silent": "a model failed every attempt before giving a single answer. Check that its address is up",
        }[result.stopped]
        then = "Raise max_usd, or pass --max-usd," if result.stopped == "budget" else "Run the same command"
        print(f"Stopped early: {why}. {then} to continue.")
    return result


def _labels_file(out: Path, e: Extractor) -> Path:
    safe = "".join(c if c.isalnum() else "-" for c in e.name)
    return out.with_name(f"{out.stem}.labels-{safe}.jsonl")


def _attach_labels(study: Study, out: Path) -> None:
    for e in study.extractors:
        if e.kind == "model":
            file = _labels_file(out, e)
            e.labels = {s.key: s for s in load(file)} if file.exists() else {}


def _of_study(study: Study, samples: list[Sample]) -> list[Sample]:
    """Leave out what a run collected for prompts or models that are no longer in the study."""
    prompts, models = {p.id for p in study.prompts}, {m.id for m in study.models if not m.reader_only}
    kept = [s for s in samples if s.config is None or (s.prompt_id in prompts and s.model_id in models)]
    if left := len(samples) - len(kept):
        print(f"Left out {left} responses in the file: their prompt or model is not in the study.", file=sys.stderr)
    return kept


def _analyze_study(study: Study, samples: list[Sample], **options: Any) -> dict[str, Any]:
    settings: dict[str, Any] = {"title": study.name, "note": study.note, "baseline": study.baseline}
    settings |= options
    prompts = {p.id: i for i, p in enumerate(study.prompts)}  # Replies arrive in any order. Reports follow the study.
    models = {m.id: i for i, m in enumerate(study.models)}
    samples = sorted(
        samples, key=lambda s: (prompts.get(s.prompt_id, len(prompts)), models.get(s.model_id, len(models)))
    )
    return analyze(samples, study.extractors, study.judges(), **settings)


def _import(args: argparse.Namespace) -> int:
    if (args.format or ("inspect" if args.source.suffix == ".eval" else "jsonl")) == "inspect":
        samples = import_inspect(args.source)
    else:
        samples = import_jsonl(
            args.source,
            args.text_field,
            args.model_field,
            args.prompt_field,
            args.expect_field,
            args.stop_field,
        )
    if not samples:
        raise DataError(f"{args.source}: no responses found")
    write_new(args.out, samples)
    groups = len({s.group for s in samples})
    print(f"Wrote {len(samples)} responses in {groups} groups to {args.out}")
    return 0


def _reading(
    args: argparse.Namespace,
) -> tuple[list[Sample], Study | None, list[Extractor], dict[str, Judge]]:
    samples = load(args.responses)
    if not any(s.status == "ok" for s in samples):
        raise DataError(f"{args.responses}: no successful responses")
    if args.study:
        if args.extract or args.expect or args.normalize != "basic":
            raise DataError("--study already sets extraction and expected answers. Drop the other options")
        study = load_study(args.study)
        _attach_labels(study, args.responses)
        return _of_study(study, samples), study, study.extractors, study.judges()
    extractors = [parse_option(o, args.normalize) for o in args.extract or ["whole"]]
    if len({e.name for e in extractors}) != len(extractors):
        raise DataError("two --extract options share a name. Write them as NAME=KIND:SPEC")
    prompts = {s.prompt_id for s in samples}
    if args.expect and len(prompts) > 1:
        raise DataError("--expect needs a single prompt. For several, use --study or --expect-field on import")
    judges = {p: Judge(extractors[0], args.expect) for p in prompts} if args.expect else {}
    return samples, None, extractors, judges


def _report(args: argparse.Namespace) -> int:
    samples, study, extractors, judges = _reading(args)
    targets = {}
    for t in args.target:
        field, equals, answer = t.partition("=")
        if not equals:
            field, answer = extractors[0].name, t
        targets[field] = answer
    options: dict[str, Any] = {"level": args.level, "targets": targets, "patterns": not args.no_patterns}
    if args.baseline:
        options["baseline"] = args.baseline
    if args.title:
        options["title"] = args.title
    if study:
        report = _analyze_study(study, samples, **options)
    else:
        report = analyze(samples, extractors, judges, **({"title": args.responses.stem} | options))
    print(terminal(report))
    page = args.html or args.responses.with_suffix(".html")
    _write(page, html(report))
    if args.json:
        _write(args.json, json.dumps(report, ensure_ascii=False))
    if args.csv:
        _write(args.csv, csv_text(report))
    print(f"\nReport: {page}")
    return 0


def _check(args: argparse.Namespace) -> int:
    samples, _, extractors, judges = _reading(args)
    names = [e.name for e in extractors]
    if args.field and args.field not in names:
        raise DataError(f"no extractor named {args.field!r}. Here: {', '.join(names)}")
    chosen = extractors[names.index(args.field)] if args.field else extractors[0]
    if chosen is not extractors[0]:
        if args.max_error_rate is not None:
            raise DataError(f"errors are judged on the first extractor, {names[0]!r}, not on {args.field!r}")
        judges = {}
    limits = {k: v for k in ("max_share", "max_agreement", "max_error_rate") if (v := getattr(args, k)) is not None}
    verdicts, each = check(
        samples,
        chosen,
        judges,
        limits,
        level=args.level,
        max_missing=args.max_missing,
        overall=args.overall,
    )
    rows = [
        (
            v.result,
            v.where,
            f"{v.metric} {pct(v.value)}" if v.value is not None else v.metric,
            f"[{100 * v.ci[0]:.1f}% to {100 * v.ci[1]:.1f}%]" if v.ci else "",
            f"limit {pct(v.limit)}",
            v.reason,
        )
        for v in verdicts
    ]
    print("\n".join(table(("result", "group", "measured", "interval", "limit", "why"), rows)))
    if len(verdicts) > 1:
        print(
            f"\nEach interval is at {100 * each:.2f}%, so that the chance of any wrong verdict in these "
            f"{len(verdicts)} stays near {1 - args.level:.0%} or below."
        )
    results = {v.result for v in verdicts}
    if FAIL in results:
        return 1
    if UNSETTLED in results:
        return 0 if args.allow_unsettled else 3
    assert results == {PASS}
    return 0


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", errors="replace")


if __name__ == "__main__":
    sys.exit(main())
