"""Builds the bundled story data from the original experiment's files. Kept to show where it came from.

    python tools/build_stories_demo.py ORIGINAL_FOLDER

ORIGINAL_FOLDER holds collect.py and data/runs-*.jsonl. Texts are copied unchanged.
"""

import json
import re
import sys
from pathlib import Path

source = Path(sys.argv[1])
target = Path(__file__).parent.parent / "src/hundredfold/demo"

# The prompt table of collect.py, from `A=` up to the line that reads the command line.
code = (source / "collect.py").read_text(encoding="utf-8")
prompts: dict = {}
exec(code[code.index("\nA=") : code.index("\ng=sys.argv")], prompts)

SETUP = {
    "claude": {"via": "Claude Code", "system": "You are a helpful assistant."},
    "gpt": {"via": "OpenAI Responses API", "reasoning": {"effort": "low"}, "max_output_tokens": 900},
}
stories, lists = [], []
for file in sorted((source / "data").glob("runs-*.jsonl")):
    for line in file.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        params = dict(SETUP["claude" if r["model"].startswith("claude") else "gpt"])
        if r["arm"] == "effort":
            params["effort"] = "high"
        if r["arm"].startswith("batch"):
            params = {k: v for k, v in params.items() if k != "max_output_tokens"}
        row = {
            "prompt_id": r["arm"],
            "model_id": r["model"],
            "index": r["i"],
            "status": "ok",
            "text": r["text"],
            "prompt": prompts["V"][r["arm"]],
            "model_requested": r["model"],
            "model_returned": r.get("model_returned"),
            "params": params,
            "at": r["at"],
            "output_tokens": r.get("out"),
            "cost_usd": r.get("usd"),
        }
        is_list = r["arm"].startswith("batch")
        (lists if is_list else stories).append({k: v for k, v in row.items() if v is not None})
order = ["main", "single", "today", "y2050", "y2075", "y2200", "nocity", "portuguese", "unlikely"]
order += ["effort", "folder"]
models = ["claude-sonnet-5-6", "claude-opus-5-6", "claude-haiku-5-5"]
models += ["gpt-6-luna", "gpt-6.1-terra", "gpt-6.2-sol", "gpt-6.3-astra"]
stories.sort(key=lambda r: (order.index(r["prompt_id"]), models.index(r["model_id"]), r["index"]))
for name, rows in (("stories.jsonl", stories), ("story_lists.jsonl", lists)):
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    assert not re.search(r"[\w.]+@[\w.]+|/Users/", text), "private text in the data"
    (target / name).write_text(text, encoding="utf-8")
    print(name, len(rows))
