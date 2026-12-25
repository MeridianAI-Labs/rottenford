"""The commands as a user runs them, including a run against a real HTTP server on this machine."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from rottenford.cli import main
from rottenford.store import load, write_new


@pytest.fixture
def server():
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        calls = 0
        sums = 0  # Requests arrive in any order, so each question has its own count.

        def do_POST(self):
            asked = json.loads(self.rfile.read(int(self.headers["content-length"])))
            question = asked["messages"][-1]["content"]
            with lock:
                type(self).calls += 1
                type(self).sums += "2 + 2" in question
                answer = "Answer: 5" if "2 + 2" in question and self.sums % 3 == 0 else "Answer: 4"
            body = json.dumps(
                {
                    "model": asked["model"],
                    "choices": [{"message": {"content": answer}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 9, "completion_tokens": 4},
                }
            ).encode()
            self.send_response(200)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd, Handler
    httpd.shutdown()


@pytest.fixture
def study_file(tmp_path, server, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "q.jsonl").write_text(
        '{"id": "sum", "text": "2 + 2?", "expect": 4}\n{"id": "sub", "text": "9 - 5?", "expect": 4}\n'
    )
    (tmp_path / "quiz.toml").write_text(
        f"""
name = "Quiz"
samples = 30
max_usd = 1
prompts = "q.jsonl"
[[model]]
id = "fake"
model = "fake-1"
base_url = "http://127.0.0.1:{server[0].server_port}/v1"
params = {{ max_tokens = 10 }}
price = {{ input = 1, output = 1 }}
[[extract]]
regex = 'Answer: (.+)'
normalize = "number"
"""
    )
    return tmp_path


def test_run_report_and_check(study_file, server, capsys):
    assert main(["run", "quiz.toml", "--dry-run"]) == 0
    assert server[1].calls == 0 and "60 requests to send" in capsys.readouterr().out
    assert main(["run", "quiz.toml"]) == 2, "no terminal to confirm on, so nothing is sent"
    assert server[1].calls == 0
    capsys.readouterr()
    assert main(["run", "quiz.toml", "--yes"]) == 0
    out = capsys.readouterr().out
    assert "60 collected" in out and "systematic" in out
    assert (study_file / "results/quiz.html").exists()
    assert main(["run", "quiz.toml", "--yes"]) == 0
    assert server[1].calls == 60, "a finished study costs nothing to run again"

    responses = "results/quiz.jsonl"
    assert main(["report", responses, "--study", "quiz.toml", "--json", "r.json", "--csv", "r.csv"]) == 0
    assert Path("r.csv").read_text().startswith("prompt,model,field,")
    report = json.loads((study_file / "r.json").read_text())
    assert report["schema"] == 1 and len(report["groups"]) == 2
    read = ["--extract", "regex:Answer: (.+)"]
    assert main(["check", responses, *read, "--max-error-rate", "0.9"]) == 0, "expect is stored with the responses"
    assert main(["check", responses, "--study", "quiz.toml", "--max-error-rate", "0.05"]) == 1
    assert main(["check", responses, "--study", "quiz.toml", "--max-error-rate", "0.3"]) == 3
    assert main(["check", responses, "--study", "quiz.toml", "--max-error-rate", "0.3", "--allow-unsettled"]) == 0
    assert main(["check", responses, "--study", "quiz.toml"]) == 2


def test_run_stops_at_the_cap_and_says_so(study_file, server, capsys):
    assert main(["run", "quiz.toml", "--yes", "--max-usd", "0.0005"]) == 4
    out = capsys.readouterr().out
    assert "spending cap" in out and "Raise max_usd" in out and server[1].calls < 60


def test_import_then_report(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rows = [{"text": t, "llm": "x"} for t in ["Oslo"] * 20 + ["Rome"] * 10]
    (tmp_path / "raw.jsonl").write_text("\n".join(map(json.dumps, rows)))
    assert main(["import", "raw.jsonl", "-o", "r.jsonl", "--model-field", "llm"]) == 0
    assert len(load(tmp_path / "r.jsonl")) == 30
    assert main(["report", "r.jsonl", "--expect", "Rome", "--target", "Oslo", "--no-patterns"]) == 0
    assert "67%" in capsys.readouterr().out and (tmp_path / "r.html").exists()
    assert main(["import", "raw.jsonl", "-o", "r.jsonl"]) == 2, "never overwrites"


def test_options_and_paths_that_cannot_work(tmp_path, make, capsys):
    file = str(tmp_path / "r.jsonl")
    write_new(tmp_path / "r.jsonl", make(["a"] * 5))
    for level in ("0", "1", "95"):
        with pytest.raises(SystemExit) as e:
            main(["report", file, "--level", level])
        assert e.value.code == 2
    assert main(["report", file, "--html", str(tmp_path)]) == 2
    assert "error: " in capsys.readouterr().err


def test_expect_needs_one_prompt(tmp_path, make, capsys):
    write_new(tmp_path / "r.jsonl", make(["a"], "p1") + make(["a"], "p2"))
    assert main(["report", str(tmp_path / "r.jsonl"), "--expect", "a"]) == 2
    assert "single prompt" in capsys.readouterr().err


@pytest.mark.parametrize("which", ["stories", "arithmetic"])
def test_demos(which, tmp_path, capsys):
    page = tmp_path / "page.html"
    assert main(["demo", which, "-o", str(page)]) == 0
    assert page.stat().st_size > 100_000
    if which == "stories":
        out = capsys.readouterr().out
        assert "Rotterdam 94/100" in out and " NO " not in out


def test_init_writes_once(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["init"]) == 0 and main(["init"]) == 2


def test_providers_never_prints_a_key(monkeypatch, capsys, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-very-secret")
    (tmp_path / ".env").write_text("GROQ_API_KEY=gsk-very-secret\n")
    assert main(["providers"]) == 0
    lines = {line.split()[0]: line for line in capsys.readouterr().out.splitlines() if line.strip()}
    assert "environment" in lines["openai"] and ".env" in lines["groq"]
    assert not any("secret" in line for line in lines.values())


def test_a_run_takes_its_key_from_the_env_file(server, tmp_path, monkeypatch):
    monkeypatch.setenv("SPARE_KEY", "")
    study = f"""samples = 2
[[prompt]]
text = "Hi"
[[model]]
model = "fake"
base_url = "http://127.0.0.1:{server[0].server_port}/v1"
api_key_env = "SPARE_KEY"
price = {{ input = 0, output = 0 }}
"""
    (tmp_path / "s.toml").write_text(study)
    assert main(["run", str(tmp_path / "s.toml"), "-y", "-o", str(tmp_path / "r.jsonl")]) == 2
    (tmp_path / ".env").write_text("SPARE_KEY=k\n")
    assert main(["run", str(tmp_path / "s.toml"), "-y", "-o", str(tmp_path / "r.jsonl")]) == 0


def test_a_removed_prompt_leaves_the_report(study_file, server, capsys):
    assert main(["run", "quiz.toml", "--yes"]) == 0
    (study_file / "q.jsonl").write_text('{"id": "sum", "text": "2 + 2?", "expect": 4}\n')
    capsys.readouterr()
    assert main(["report", "results/quiz.jsonl", "--study", "quiz.toml", "--json", "r.json"]) == 0
    assert "Left out 30 responses" in capsys.readouterr().err
    assert [g["prompt"] for g in json.loads(Path("r.json").read_text())["groups"]] == ["sum"]


def test_a_removed_prompt_is_not_read_again(study_file, server, capsys):
    assert main(["run", "quiz.toml", "--yes"]) == 0
    (study_file / "q.jsonl").write_text('{"id": "sum", "text": "2 + 2?", "expect": 4}\n')
    study = (
        (study_file / "quiz.toml")
        .read_text()
        .replace("regex = 'Answer: (.+)'", 'model = "The number?"\nreader = "fake"')
    )
    (study_file / "quiz.toml").write_text(study)
    assert main(["run", "quiz.toml", "--yes"]) == 0
    assert server[1].calls == 60 + 30, "only the prompt still in the study is read"
    assert capsys.readouterr().err.count("Left out 30") == 1


def test_providers_reads_the_env_file_of_a_study(study_file, tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub/.env").write_text("GROQ_API_KEY=k\n")
    assert main(["providers", "sub/s.toml"]) == 0
    assert ".env" in next(x for x in capsys.readouterr().out.splitlines() if x.strip().startswith("groq"))
