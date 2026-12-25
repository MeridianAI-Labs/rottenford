"""Opens the report in a real browser. Skipped where Playwright or its Chromium is not installed.

uv run --group browser playwright install chromium
uv run --group browser pytest -q tests/test_page.py
"""

import os
import re

import pytest

from rottenford import analyze, html
from rottenford.demo.run import arithmetic_report, stories_report
from rottenford.extract import Extractor

if os.environ.get("ROTTENFORD_BROWSER") == "required":  # In CI a missing browser is a failure, not a skip.
    from playwright import sync_api
else:
    sync_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def chromium():
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except sync_api.Error as e:
            if os.environ.get("ROTTENFORD_BROWSER") == "required":
                raise
            pytest.skip(str(e).splitlines()[0])
        yield browser
        browser.close()


@pytest.fixture
def show(chromium, tmp_path):
    """Opens a report and fails the test on any script error or any request to the network."""
    problems, pages = [], []

    def build(report, width=1280, theme="light"):
        file = tmp_path / "report.html"
        file.write_text(html(report), encoding="utf-8")
        page = chromium.new_page(viewport={"width": width, "height": 900}, color_scheme=theme, reduced_motion="reduce")
        page.set_default_timeout(5000)
        page.on("pageerror", lambda e: problems.append(str(e)))
        page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
        page.on("request", lambda r: None if r.url.startswith(("file:", "data:", "blob:")) else problems.append(r.url))
        page.goto(file.as_uri())
        pages.append(page)
        return page

    yield build
    for page in pages:
        page.close()
    assert problems == []


def visit(page):
    """Every view in the menu, one after the other. A report with one group has no overview."""
    links = page.locator("nav a").all()
    assert len(links) >= 3
    for link in links:
        link.click()
        assert page.locator("main").inner_text().strip(), page.url
        yield page.url


def overflow(page):
    return page.evaluate("document.documentElement.scrollWidth - innerWidth")


@pytest.fixture(scope="module")
def reports():
    return {"arithmetic": arithmetic_report(), "stories": stories_report()}


@pytest.mark.parametrize("name", ["arithmetic", "stories"])
@pytest.mark.parametrize("width,theme", [(1280, "light"), (360, "dark")])
def test_every_view_opens_and_fits(show, reports, name, width, theme):
    page = show(reports[name], width, theme)
    for url in visit(page):
        assert overflow(page) <= 0, url


def test_the_headline_and_votes_say_what_the_numbers_say(show, reports):
    page = show(reports["arithmetic"])
    assert "79% of the time it is the same mistake again" in page.locator(".headline").inner_text()
    small, large = page.locator(".vote").all()
    assert "17% with the most common of 20" in small.inner_text()
    assert "82% with the most common of 20" in large.inner_text()
    large.get_by_role("button", name="farm-legs").click()
    assert re.search(r"#responses/\d+$", page.url)
    assert page.get_by_label("Prompt").input_value() == "farm-legs"
    assert "Answered “80”, 78 of 100" in page.locator("main").inner_text()
    page.go_back()
    assert page.locator("#voting").is_visible()


def test_a_dot_opens_its_response(show, reports):
    page = show(reports["arithmetic"])
    canvas = page.locator("#every canvas")
    canvas.scroll_into_view_if_needed()
    cell = page.locator(".dot-cell").first.bounding_box()
    page.mouse.click(cell["x"] + cell["width"] / 2 - 10, cell["y"] - 55)
    assert page.locator(".response.is-picked").count() == 1


def test_model_text_stays_text(show, make):
    evil = "</script><script>window.owned = 1</script><img src=x onerror='window.owned = 1'>"
    page = show(analyze(make([evil] * 5 + ["fine"] * 5), [Extractor("answer", "whole")], title=evil))
    assert list(visit(page))
    assert page.evaluate("window.owned") is None
    assert page.locator("main img").count() == 0


@pytest.mark.parametrize("texts", [["one"], [""], ["a", "b"], [("", "refusal")] * 3])
@pytest.mark.parametrize("expect", [[], ["one"]])
def test_tiny_reports_open(show, make, texts, expect):
    page = show(analyze(make(texts, expect=expect), [Extractor("answer", "whole")]))
    assert list(visit(page))


def test_a_group_without_responses_opens(show, make):
    samples = make(["one", "two"] * 10, "p", "fine", expect=["one"]) + make(
        [""] * 3, "p", "lost", expect=["one"], status="error"
    )
    page = show(analyze(samples, [Extractor("answer", "whole")]))
    page.get_by_role("button", name="By outcome").click()
    assert "NaN" not in page.locator("main").inner_text()
    for _ in visit(page):
        assert "NaN" not in page.locator("main").inner_text()


def test_nothing_judged_is_not_called_right(show, make):
    samples = [s for p in ("a", "b") for s in make([("no", "refusal")] * 20, p, expect=["one"])]
    page = show(analyze(samples, [Extractor("answer", "whole")]))
    assert "No response could be judged" in page.locator(".headline").inner_text()
    assert page.locator("#voting").count() == 0
