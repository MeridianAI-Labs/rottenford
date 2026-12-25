"""Takes the README pictures from the two example reports, in both themes.

    uv run --with playwright python tools/build_pictures.py

Needs a browser once: uv run --with playwright playwright install chromium
"""

import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from playwright.sync_api import sync_playwright

from rottenford.demo.run import arithmetic_report, stories_report
from rottenford.render import html

IMAGES = Path(__file__).resolve().parent.parent / "docs/images"

# Picture: report, group to open (prompt and model), section to scroll to, height in pixels.
PICTURES = {
    "report": ("arithmetic", None, None, 1180),
    "voting": ("arithmetic", None, "voting", 690),
    "groups": ("arithmetic", None, "groups", 800),
    "responses": ("arithmetic", ("farm-legs", "Llama-3-70B-Instruct"), None, 960),
    "answers": ("stories", None, "answers", 600),
    "patterns": ("stories", ("main", "claude-sonnet-5-6"), "patterns", 460),
}


def take(theme: str, folder: Path) -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, (report, group, section, height) in PICTURES.items():
            size = {"width": 1280, "height": height}
            page = browser.new_page(viewport=size, color_scheme=theme, device_scale_factor=1.5, reduced_motion="reduce")
            page.goto((folder / f"{report}.html").as_uri())
            if group:
                page.locator(".cell").first.click()
                page.get_by_label("Prompt").select_option(group[0])
                page.get_by_label("Model").select_option(group[1])
            if section:
                page.evaluate("id => document.getElementById(id).scrollIntoView()", section)
            page.mouse.move(0, 0)
            page.screenshot(path=IMAGES / f"{name}-{theme}.png")
        browser.close()


def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        for name, build in (("arithmetic", arithmetic_report), ("stories", stories_report)):
            (Path(folder) / f"{name}.html").write_text(html(build()), encoding="utf-8")
        with ThreadPoolExecutor() as pool:
            list(pool.map(lambda theme: take(theme, Path(folder)), ("light", "dark")))


if __name__ == "__main__":
    main()
