"""Rename the project everywhere: package folder, command, metadata and docs.

    python tools/rename.py newname

The name must be a valid Python module name. Run it on a clean working tree, then run the tests.
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP = {".git", ".venv", "dist", "results", "__pycache__"}
TEXT = {".py", ".toml", ".md", ".yml", ".html", ".cff", ".lock", ".json", ".jsonl", ".js", ".css"}


def main() -> None:
    old = re.search(r'^name = "(.+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M)[1]
    new = sys.argv[1] if len(sys.argv) == 2 else ""
    if not re.fullmatch(r"[a-z][a-z0-9_]*", new):
        sys.exit("usage: python tools/rename.py newname   (lowercase letters, digits and underscores)")
    for path in ROOT.rglob("*"):
        if path.suffix in TEXT and not SKIP & set(path.relative_to(ROOT).parts):
            text = path.read_text(encoding="utf-8")
            if old in text:
                path.write_text(text.replace(old, new), encoding="utf-8")
    (ROOT / "src" / old).rename(ROOT / "src" / new)
    print(f"Renamed {old} to {new}. The images in docs/images/ still show the old name.")
    subprocess.run(["uv", "sync"], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
