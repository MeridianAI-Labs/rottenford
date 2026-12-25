# Contributing

```sh
uv sync
uv run pytest -q
uv run ruff check . && uv run ruff format --check . && uv run mypy
```

The tests make no request outside your machine and need no key. The ones that open the report in a browser are skipped
until you install one:

```sh
uv run --group browser playwright install chromium
uv run --group browser pytest -q tests/test_page.py
```

## Where things are

| File | Job |
|---|---|
| `stats.py` | every formula, no dependencies |
| `patterns.py` | the search for repeated wording |
| `extract.py`, `judge.py` | from text to answer, from answer to right or wrong |
| `study.py`, `collect.py`, `providers.py`, `progress.py` | the study file, sending requests, the two API formats, the bars while it runs |
| `store.py` | the response file and importers |
| `analyze.py` | builds one dictionary with every number |
| `render.py`, `page/`, `export.py` | show that dictionary: terminal, HTML page, CSV |
| `gate.py`, `cli.py` | the CI check and the commands |
| `demo/` | the two bundled examples |

Outside the package: `benchmarks/` checks the measures on real answers, `tools/coverage.py` checks the intervals by
simulation, and `tools/build_*.py` rebuild the example data, the logo and the README pictures.

## Rules

- **A new measure** needs a section in `docs/methods.md` with its formula and the cases where it misleads, and a test
  against an independent result: a published example, scipy, enumeration or simulation. If it changes an interval, add
  it to `tools/coverage.py` and `benchmarks/run.py` and update both tables.
- **A response that could not be read** must show up in the report. Nothing disappears.
- **Collection** never retries because of what an answer says, and never sends without a reservation in the budget.
- **The page** has no build step. `script.js` builds the views, `dots.js` draws the responses as dots, and `d3.min.js` is the
  official D3 7.9.0 file, unchanged. Edit `page/`, run a demo and open the file. Text from a response enters through text
  nodes only. The browser tests catch script errors, requests to the network and a page wider than its window. They do
  not see an ugly one, so look at both themes and a narrow window, then run `tools/build_pictures.py`.
- **Numbers in the docs** come from a command that a reader can run.
- Keep dependencies at `httpx`, unless there is a strong reason.
- Never commit keys or responses that contain personal data.

Useful first contributions: other languages for the function word list in `patterns.py`, an importer for another
evaluation tool, or a proof, or a tighter version, of the interval for agreement.
