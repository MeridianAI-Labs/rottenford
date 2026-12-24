"""Takes the README pictures from the two example reports, in both themes.

    uv run --with playwright python tools/build_pictures.py

Needs a browser once: uv run --with playwright playwright install chromium
"""

import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from playwright.sync_api import sync_playwright

from hundredfold.demo.run import arithmetic_report, stories_report
from hundredfold.render import html

IMAGES = Path(__file__).resolve().parent.parent / "docs/images"

# Picture: report, section to scroll to, row to select first, height in pixels.
PICTURES = {
    "report": ("arithmetic", None, None, 960),
    "groups": ("arithmetic", "groups", None, 1000),
    "responses": ("arithmetic", "responses", "farm-legs Llama-3-70B-Instruct", 900),
    "patterns": ("stories", "patterns", None, 820),
}


def take(theme: str, folder: Path) -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, (report, section, row, height) in PICTURES.items():
            size = {"width": 1280, "height": height}
            page = browser.new_page(viewport=size, color_scheme=theme, device_scale_factor=1.5)
            page.goto((folder / f"{report}.html").as_uri())
            if row:
                prompt, model = row.split()
                page.locator(".row", has_text=prompt).filter(has_text=model).click()
            if section:
                page.evaluate("id => document.getElementById(id).scrollIntoView()", section)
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
