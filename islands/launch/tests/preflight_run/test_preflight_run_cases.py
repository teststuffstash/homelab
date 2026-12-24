"""LAUNCH-PREFLIGHT-RUN: the 27 rows of the page's three tables — one case per row, each starting the command as
a process. `gh` and `kubectl` are stand-ins on PATH and the Pushgateway is a stand-in server on 127.0.0.1; all
three write to one log, so the order of the calls is the log's. A call the row does not state fails the case.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import allure
import pytest

from conftest import rule
from gh_worlds import world_answers
from launch.goal_step import Terms, refusal_body
from page import table_under

ISLAND = Path(__file__).resolve().parent.parent.parent
PAGE = ISLAND / "specs" / "preflight-run.md"
PARSER = ISLAND.parent.parent / "agents" / "issue_body.py"
R = "/repos/teststuffstash/homelab"
C = "/repos/teststuffstash/circles"
SECRET = "ghp_standin-secret-token-0123456789"

ANSWERS = table_under("What a run answers", page=PAGE)
SAYS = table_under("What a call's output says", page=PAGE)
COMMENTS = table_under("How the refusal comment is kept", page=PAGE)

# one stand-in for both commands: it answers by the call's key and records the argv and the stdin of a write
STAND_IN = """#!{python}
import json, os, sys
name, args = os.path.basename(sys.argv[0]), sys.argv[1:]
stdin = None
if name == "gh" and len(args) == 3 and args[:2] == ["api", "--include"]:
    key = args[2]
elif (name == "gh" and len(args) == 7 and args[:3] == ["api", "--include", "--method"]
      and args[5:] == ["--input", "-"]):
    key, stdin = args[3] + " " + args[4], sys.stdin.read()
elif name == "kubectl" and len(args) == 8 and args == [
        "-n", args[1], "get", "pods", "-l", "app=agent-session,project=" + args[1], "-o", "json"]:
    key = "pods " + args[1]
else:
    key = None
answer = json.load(open(os.environ["STANDIN_ANSWERS"])).get(key)
with open(os.environ["STANDIN_LOG"], "a") as handle:
    handle.write(json.dumps({{"key": key, "argv": [name, *args], "stdin": stdin, "stated": answer is not None}}) + "\\n")
if answer is None:
    sys.exit(99)
if name == "kubectl":
    sys.stdout.write(answer["body"])
elif answer["status"] is not None:
    head = "".join(h + "\\r\\n" for h in ["Content-Type: application/json", *answer.get("headers", [])])
    sys.stdout.write("HTTP/2.0 %d Status\\r\\n%s\\r\\n%s" % (answer["status"], head, answer["body"]))
sys.exit(answer["exit"])
"""


@dataclass
class Result:
    records: list[tuple[str, str]]
    entries: list[dict]
    streams: str

    @property
    def calls(self) -> list[str]:
        return [e["key"] for e in self.entries]

    @property
    def unstated(self) -> list[list[str]]:
        return [e["argv"] for e in self.entries if not e["stated"]]

    def all(self, name: str) -> list[str]:
        return [v for k, v in self.records if k == name]

    def one(self, name: str) -> str | None:
        values = self.all(name)
        assert len(values) <= 1, self.records
        return values[0] if values else None


def run(argv: list[str], answers: dict[str, dict], env_extra: dict[str, str] | None = None) -> Result:
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        log = tmpdir / "calls.log"

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args) -> None:
                pass

            def do_GET(self) -> None:
                stated = self.path == "/metrics"
                with log.open("a") as handle:
                    handle.write(json.dumps({"key": "ledger" if stated else self.path, "argv": [self.path],
                                             "stdin": None, "stated": stated}) + "\n")
                body = b'agent_run_cost_usd{project="homelab",issue="1001"} 3\n'
                self.send_response(200 if stated else 404)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        bindir = tmpdir / "bin"
        bindir.mkdir()
        for name in ("gh", "kubectl"):
            (bindir / name).write_text(STAND_IN.format(python=sys.executable), encoding="utf-8")
            (bindir / name).chmod(0o755)
        (tmpdir / "answers.json").write_text(json.dumps(answers), encoding="utf-8")
        env = {
            "PATH": str(bindir) + os.pathsep + os.environ["PATH"],
            "HOME": str(tmpdir),
            "PYTHONPATH": str(ISLAND / "src"),
            "STANDIN_LOG": str(log),
            "STANDIN_ANSWERS": str(tmpdir / "answers.json"),
            "AGENT_PUSHGATEWAY_URL": f"http://127.0.0.1:{server.server_address[1]}",
            "GH_TOKEN": SECRET,
            "GITHUB_TOKEN": SECRET,
            **(env_extra or {}),
        }
        cmd = [sys.executable, "-m", "launch.preflight_run", "--out", str(tmpdir / "out"),
               "--parser", str(PARSER), "--", *argv]
        try:
            done = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False, timeout=120,
                                  stdin=subprocess.DEVNULL, cwd=tmp)
        finally:
            server.shutdown()
            server.server_close()
        raw = (tmpdir / "out").read_bytes()
        entries = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    assert raw.endswith(b"\0"), raw
    parts = raw.decode("utf-8").split("\0")[:-1]
    result = Result(list(zip(parts[0::2], parts[1::2], strict=True)), entries, done.stdout + done.stderr)
    assert result.records[-1][0] == "OUTCOME", result.records
    assert SECRET not in result.streams
    assert all(SECRET not in value for _, value in result.records)
    assert all(SECRET not in word for e in entries for word in e["argv"])
    return result


def gh(status: int | None, body, code: int | None = None, headers: tuple[str, ...] = ()) -> dict:
    text = body if isinstance(body, str) else json.dumps(body)
    ok = status is not None and status < 300
    return {"status": status, "body": text, "exit": (0 if ok else 1) if code is None else code,
            "headers": list(headers)}


def kubectl(body: str, code: int = 0) -> dict:
    return {"body": body, "exit": code}


def pods(cell: str) -> dict:
    items = []
    if cell != "none":
        name, phase = cell.rsplit(" ", 1)
        items.append({"metadata": {"name": name}, "status": {"phase": phase}})
    return kubectl(json.dumps({"items": items}))


def issue(n: int, body: str | None = "Fix it.\n") -> dict:
    return {"number": n, "title": "an issue", "state": "open", "labels": [], "body": body}


NO_PARENT = gh(404, {"message": "No parent issue found"})


def goal_answers() -> dict[str, dict]:
    """The goal `#600, $3 of $1`: #600, its one closed sub-issue homelab#1001, and no comment."""
    url = "https://api.github.com" + R
    parent = {"number": 600, "repository_url": url, "labels": [{"name": "task/goal"}],
              "body": "---\nBudget: 1\n---\n\nx\n"}
    child = {"number": 1001, "state": "closed", "labels": [], "body": "x", "repository_url": url}
    return {
        R + "/issues/4300/parent": gh(200, parent),
        R + "/issues/600/sub_issues?per_page=100": gh(200, [child]),
        R + "/issues/1001/sub_issues?per_page=100": gh(200, []),
        R + "/issues/600/comments?per_page=100": gh(200, []),
        "POST " + R + "/issues/600/comments": gh(201, {}),
    }


def the_refusal() -> str:
    return refusal_body(Decimal(1), Terms(Decimal(3), Decimal(0), Decimal(0), Decimal(3)))


def argv_cell(cell: str) -> tuple[list[str], dict[str, str]]:
    words = cell.split()
    env: dict[str, str] = {}
    while words and re.fullmatch(r"[A-Z_]+=[^ ]*", words[0]):
        k, _, v = words.pop(0).partition("=")
        env[k] = v
    return words, env


def calls_cell(cell: str) -> list[str]:
    if cell == "—":
        return []
    return [re.sub(r"(^| )([RC])/", lambda m: m[1] + (R if m[2] == "R" else C) + "/", part.strip())
            for part in cell.split(" → ")]


def optional(cell: str) -> str | None:
    return None if cell == "—" else "" if cell == "empty" else cell


def check_answer(result: Result, row, *, outcome: str, exit_: str, lines: str) -> None:
    assert result.one("OUTCOME") == outcome
    assert result.one("EXIT") == optional(exit_)
    assert result.all("LINE") == ([] if lines == "—" else [lines])


def cases(table):
    return [pytest.param(r, marks=rule("LAUNCH-PREFLIGHT-RUN"), id=r.id) for r in table]


@pytest.mark.parametrize("row", cases(ANSWERS))
def test_what_a_run_answers(row) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    argv, env = argv_cell(row["argv"])
    repo = C if argv[0] == "circles" else R
    n = int(argv[argv.index("--task") + 1].removeprefix("issue-")) if "--task" in argv else None
    answers = world_answers(row["world"])
    answers.setdefault(repo + "/pulls?state=open&per_page=100", gh(200, []))
    if row["issue"] != "—":
        assert row["issue"] == "no block"
        answers[repo + f"/issues/{n}"] = gh(200, issue(n))
    if row["pods"] != "—":
        answers["pods " + argv[0]] = pods(row["pods"])
    if row["goal"] == "no parent":
        answers[repo + f"/issues/{n}/parent"] = NO_PARENT
    elif row["goal"] == "#600, $3 of $1":
        answers.update(goal_answers())
    else:
        assert row["goal"] in ("recorded", "—"), row["goal"]
    with allure.step(f"when the command is started with {row['argv']}"):
        result = run(argv, answers, env)
    with allure.step("then the calls are the ones the row states, in order"):
        assert result.unstated == []
        assert result.calls == calls_cell(row["calls?"])
    with allure.step(f"then OUTCOME is {row['outcome?']}, with the exit and the lines the row states"):
        check_answer(result, row, outcome=row["outcome?"], exit_=row["exit?"], lines=row["lines?"])
    with allure.step(f"then BASE is {row['base?']} and NO_ARM {row['no_arm?']}"):
        assert result.one("BASE") == optional(row["base?"])
        assert result.one("NO_ARM") == optional(row["no_arm?"])
    writes = [e for e in result.entries if e["stdin"] is not None]
    if row.id == "a goal over its budget is told so on the goal":
        with allure.step("then the comment goes on stdin, as a JSON object with the one key body"):
            (write,) = writes
            sent = json.loads(write["stdin"])
            assert list(sent) == ["body"]
            assert sent["body"].split("\n")[0] == "<!-- agent-budget-refusal -->"
            assert "$3 settled + $0 live caps + $0 this dispatch = $3" in sent["body"].split("\n")
            argv_words = " ".join(word for e in result.entries for word in e["argv"])
            assert not any(word in argv_words for word in ("agent-budget-refusal", "AGENT_BUDGET_REFUSED",
                                                           "settled", "re-scope"))
    else:
        assert writes == []


_CALLS = {
    "the issue": R + "/issues/4300",
    "the pods": "pods homelab",
    "the open PRs": R + "/pulls?state=open&per_page=100",
    "the parent": R + "/issues/4300/parent",
    "the goal's sub-issues": R + "/issues/600/sub_issues?per_page=100",
}
_OUTPUT = re.compile(r"(\d{3}), (.*?), exit ([0-9])(?:, with the header (.*))?")


def output_cell(call: str, cell: str) -> dict:
    nothing = re.fullmatch(r"nothing, exit ([0-9])", cell)
    if nothing:
        return kubectl("", int(nothing[1])) if call == "the pods" else gh(None, "", int(nothing[1]))
    if call == "the pods":
        empty = re.fullmatch(r"an empty list, exit ([0-9])", cell)
        assert empty, cell
        return kubectl('{"items": []}', int(empty[1]))
    found = _OUTPUT.fullmatch(cell)
    assert found, cell
    status, body, code, header = found.groups()
    if body == "an issue whose body is null":
        body = json.dumps(issue(4300, None))
    return gh(int(status), body, int(code), (header,) if header else ())


@pytest.mark.parametrize("row", cases(SAYS))
def test_what_a_calls_output_says(row) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    answers = {
        R + "/issues/4300": gh(200, issue(4300)),
        "pods homelab": pods("none"),
        R + "/pulls?state=open&per_page=100": gh(200, []),
        R + "/issues/4300/parent": NO_PARENT,
    }
    if row["call"] == "the goal's sub-issues":
        answers[R + "/issues/4300/parent"] = goal_answers()[R + "/issues/4300/parent"]
    answers[_CALLS[row["call"]]] = output_cell(row["call"], row["output"])
    with allure.step(f"when {row['call']} prints {row['output']}"):
        result = run(["homelab", "--task", "issue-4300", "--recipe", ".agents/fix.yaml"], answers)
    with allure.step(f"then OUTCOME is {row['outcome?']}, with the exit and the lines the row states"):
        assert result.unstated == []
        assert _CALLS[row["call"]] in result.calls
        check_answer(result, row, outcome=row["outcome?"], exit_=row["exit?"], lines=row["lines?"])


def comment_pages(cell: str) -> list[dict]:
    """The answers of the comment list's reads, page by page."""
    pages, next_id = [], 1
    for text in cell.split(" / "):
        if text == "503":
            pages.append(gh(503, {}))
            continue
        items = []
        for part in [] if text == "none" else text.split(", "):
            others = re.fullmatch(r"([0-9]+) others", part)
            refusal = re.fullmatch(r"#([0-9]+) (older|the same)", part)
            if others:
                for _ in range(int(others[1])):
                    items.append({"id": next_id, "body": "a comment"})
                    next_id += 1
            else:
                assert refusal, part
                body = the_refusal() if refusal[2] == "the same" else "<!-- agent-budget-refusal -->\nold"
                items.append({"id": int(refusal[1]), "body": body})
        pages.append(gh(200, items))
    return pages


@pytest.mark.parametrize("row", cases(COMMENTS))
def test_how_the_refusal_comment_is_kept(row) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    answers = {
        R + "/issues/4300": gh(200, issue(4300)),
        "pods homelab": pods("none"),
        R + "/pulls?state=open&per_page=100": gh(200, []),
        **goal_answers(),
    }
    del answers["POST " + R + "/issues/600/comments"]
    first = R + "/issues/600/comments?per_page=100"
    for i, page in enumerate(comment_pages(row["comments"]), 1):
        answers[first if i == 1 else f"{first}&page={i}"] = page
    expected = calls_cell(row["calls?"])
    writes = [c for c in expected if c.startswith(("POST ", "PATCH "))]
    assert bool(writes) == (row["write"] != "—")
    for call in writes:
        answers[call] = gh(int(row["write"]), {})
    with allure.step(f"when the goal's comment list answers {row['comments']}"):
        result = run(["homelab", "--task", "issue-4300", "--recipe", ".agents/fix.yaml"], answers)
    with allure.step("then the calls after the ledger read are the ones the row states"):
        assert result.unstated == []
        assert result.calls[result.calls.index("ledger") + 1:] == expected
        for e in result.entries:
            if e["stdin"] is not None:
                assert json.loads(e["stdin"]) == {"body": the_refusal()}
    with allure.step("then the dispatch is refused with the one line"):
        check_answer(result, row, outcome="refused", exit_="1",
                     lines="PREFLIGHT REFUSED: the decomposition of goal #600 overruns its Budget.")
