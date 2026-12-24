"""Draws the README banners from the mark and the bundled font, with the name as outlines.

    uv run --with fonttools --with brotli python tools/build_logo.py

GitHub does not load fonts inside an image, so the letters have to be shapes.
"""

from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "src/hundredfold/page"
INK, IVORY = "#141413", "#faf9f5"
CLAY = {"light": "#b3301f", "dark": "#e0553f"}
SIZE, BASELINE, LEFT, TRACKING = 62, 63, 104, -1.1


def wordmark(text: str) -> tuple[str, float]:
    font = instantiateVariableFont(TTFont(PAGE / "hanken-grotesk.woff2"), {"wght": 700})
    glyphs, names = font.getGlyphSet(), font.getBestCmap()
    scale, x, path = SIZE / font["head"].unitsPerEm, float(LEFT), ""
    for letter in text:
        glyph = glyphs[names[ord(letter)]]
        pen = SVGPathPen(glyphs, ntos=lambda v: f"{v:.1f}".rstrip("0").rstrip("."))
        glyph.draw(TransformPen(pen, (scale, 0, 0, -scale, x, BASELINE)))
        path += pen.getCommands()
        x += glyph.width * scale + TRACKING
    return path, x


def main() -> None:
    mark = (PAGE / "mark.svg").read_text(encoding="utf-8")
    shapes = mark[mark.index(">") + 1 : mark.rindex("</svg>")]
    path, right = wordmark("hundredfold")
    for theme, ink in (("light", INK), ("dark", IVORY)):
        drawn = shapes.replace(CLAY["light"], CLAY[theme]).replace(INK, ink)
        box = f"0 0 {right + 6:.0f} 88"
        (ROOT / f"docs/images/logo-{theme}.svg").write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}" role="img" aria-label="hundredfold">'
            f'<g transform="scale(2.75)">{drawn}</g><path fill="{ink}" d="{path}"/></svg>\n',
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
