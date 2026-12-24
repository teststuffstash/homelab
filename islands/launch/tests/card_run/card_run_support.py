"""Support of the LAUNCH-CARD-RUN cases: the process under test is started as a process, with a stand-in `gh` on
PATH that answers from a recorded world or from the row, and a stand-in registry on 127.0.0.1. No case reaches a
live address; a call the stand-in does not answer is recorded and fails the case.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from gh_worlds import load_gh_world
from page import table_under

ISLAND = Path(__file__).resolve().parent.parent.parent
REPO = ISLAND.parent.parent
PAGE = ISLAND / "specs" / "card-run.md"
SCHEMA = ISLAND / "specs" / "card-run.schema.json"
PARSER = REPO / "agents" / "issue_body.py"
FOOTPRINT = REPO / "agents" / "footprint.sh"
R = "/repos/teststuffstash/homelab"
SECRET = "ghp_standin-secret-token-0123456789"
DIGEST = "sha256:" + "a" * 64
SERVED_TAG = "v0.6.9"
SNIPPETS = "teststuffstash/allure-behavior-snippets-process"

C1 = {"spec": {"repos": [
    {"name": "homelab", "fixer": {"egress": {"enforce": True, "profile": "python"}},
     "specs": {"root": "gateway/specs", "tests": "gateway/tests"}},
    {"name": "circles", "fixer": {"docker": True}}]}}
C2 = {"items": [C1, {"spec": {"mcp": {"endpoint": "https://mcp.example/"}, "repos": [
    {"name": "homelab", "fixer": {"docker": True}}, {"name": "oracle-iac"}]}}]}
C3 = {"spec": {"repos": [{"name": "homelab", "fixer": {"imageVolumes": [{
    "name": "corpus", "mountPath": "/corpus",
    "reference": "registry.teststuff.net/oracle-fleet/ert-corpus@sha256:"
                 "d0e86892e2ded179be6588904a20ed0131ce89669e536f4fddcd6fe990bea3f0"}]}}]}}
CLAIMS = {"C1": {"items": [C1]}, "C2": C2, "C3": {"items": [C3]}}

STAND_IN = """#!{python}
import json, os, sys
log = os.environ["GH_STANDIN_LOG"]
answers = json.load(open(os.environ["GH_STANDIN_ANSWERS"]))
with open(log, "a") as handle:
    handle.write(json.dumps(sys.argv[1:]) + "\\n")
path = sys.argv[3] if sys.argv[1:3] == ["api", "--include"] and len(sys.argv) == 4 else None
answer = answers.get(path)
if answer is None:
    with open(log, "a") as handle:
        handle.write(json.dumps(["UNANSWERED", path]) + "\\n")
    sys.exit(99)
if answer["status"] is not None:
    sys.stdout.write("HTTP/2.0 %d Status\\r\\nContent-Type: application/json\\r\\n\\r\\n%s" % (answer["status"], answer["body"]))
sys.exit(answer["exit"])
"""


@dataclass
class Registry:
    seen: list[str] = field(default_factory=list)
    url: str = ""


def registry():
    reg = Registry()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args) -> None:
            pass

        def _send(self, status: int, headers: dict[str, str], body: bytes = b"") -> None:
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _answer(self) -> None:
            reg.seen.append(self.command + " " + self.path)
            if self.path.startswith("/token"):
                self._send(200, {"Content-Type": "application/json"}, b'{"token": "stand-in"}')
            elif self.path == "/v2/" + SNIPPETS + "/manifests/" + SERVED_TAG:
                self._send(200, {"Docker-Content-Digest": DIGEST})
            else:
                self._send(404, {})

        do_GET = do_HEAD = _answer

    server = HTTPServer(("127.0.0.1", 0), Handler)
    reg.url = f"http://127.0.0.1:{server.server_address[1]}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return reg, server


def issue_json(n: int, body: str | None) -> str:
    return json.dumps({"number": n, "title": "an issue", "state": "open", "labels": [], "body": body})


def world_answers(worlds: str) -> dict[str, dict]:
    """The recorded worlds' calls as the stand-in answers them: a parent read with no parent is GitHub's 404."""
    out: dict[str, dict] = {}
    for name in [w.strip() for w in worlds.split("·") if w.strip() and w.strip() != "launcher-vars"]:
        world = load_gh_world(name)
        for call, answer in world.answers.items():
            path = call.removeprefix("GET ")
            if answer is None:
                out[path] = {"status": 404, "body": '{"message":"No parent issue found","status":"404"}', "exit": 1}
            else:
                out[path] = {"status": 200, "body": json.dumps(answer), "exit": 0}
    return out


@dataclass
class Result:
    records: list[tuple[str, str]]
    calls: list[str]
    unanswered: list[str]
    asked: list[list[str]]
    registry_seen: list[str]
    streams: str
    returncode: int

    @property
    def outcome(self) -> str:
        assert self.records and self.records[-1][0] == "OUTCOME", self.records
        return self.records[-1][1]

    @property
    def lines(self) -> list[str]:
        return [v for k, v in self.records if k == "LINE"]

    @property
    def card(self) -> str | None:
        cards = [v for k, v in self.records if k == "CARD"]
        assert len(cards) <= 1
        return cards[0] if cards else None


def read_records(raw: bytes) -> list[tuple[str, str]]:
    assert raw.endswith(b"\0"), raw
    parts = raw.decode("utf-8").split("\0")[:-1]
    assert len(parts) % 2 == 0, parts
    return list(zip(parts[0::2], parts[1::2], strict=True))


def run_card(argv: list[str], answers: dict[str, dict], claims: dict | None, *, env_extra: dict[str, str] | None = None,
             parser: str = str(PARSER), footprint: str = str(FOOTPRINT), rules: bool = True) -> Result:
    reg, server = registry()
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        bindir = tmpdir / "bin"
        bindir.mkdir()
        gh = bindir / "gh"
        gh.write_text(STAND_IN.format(python=sys.executable), encoding="utf-8")
        gh.chmod(0o755)
        (tmpdir / "answers.json").write_text(json.dumps(answers), encoding="utf-8")
        rules_file = tmpdir / "ground-rules.md"
        rules_file.write_text("- ground rules\n", encoding="utf-8")
        env = {
            "PATH": str(bindir) + os.pathsep + os.environ["PATH"],
            "HOME": str(tmpdir),
            "PYTHONPATH": str(ISLAND / "src"),
            "GH_STANDIN_LOG": str(tmpdir / "gh.log"),
            "GH_STANDIN_ANSWERS": str(tmpdir / "answers.json"),
            "LAUNCH_ISLAND_REGISTRY_URL": reg.url,
            "AGENT_BASE_IMAGE": "registry.teststuff.net/agent-base:1",
            "GH_TOKEN": SECRET,
            "GITHUB_TOKEN": SECRET,
        }
        if rules:
            env["GROUND_RULES_FILE"] = str(rules_file)
        env.update(env_extra or {})
        cmd = [sys.executable, "-m", "launch.card_run", "--out", str(tmpdir / "out"), "--harness", "claude",
               "--model", "claude/opus", "--parser", parser, "--footprint", footprint]
        if claims is not None:
            (tmpdir / "claims.json").write_text(json.dumps(claims), encoding="utf-8")
            cmd += ["--claims", str(tmpdir / "claims.json")]
        cmd += ["--", *argv]
        try:
            done = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False, timeout=120,
                                  stdin=subprocess.DEVNULL, cwd=tmp)
        finally:
            server.shutdown()
        out = tmpdir / "out"
        records = read_records(out.read_bytes()) if out.exists() else []
        log = tmpdir / "gh.log"
        entries = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    unanswered = [e[1] for e in entries if e and e[0] == "UNANSWERED"]
    asked = [e for e in entries if not (e and e[0] == "UNANSWERED")]
    return Result(records, [e[2] for e in asked if len(e) == 3], unanswered, asked, reg.seen,
                  done.stdout + done.stderr, done.returncode)


def argv_cell(cell: str) -> tuple[list[str], dict[str, str]]:
    """`AGENT_PREFLIGHT=0 homelab --task …` → the launcher's argv and the variables written before it."""
    words = cell.split()
    env: dict[str, str] = {}
    while words and re.fullmatch(r"[A-Z_]+=[^ ]*", words[0]):
        k, _, v = words.pop(0).partition("=")
        env[k] = v
    return words, env


def calls_cell(cell: str) -> list[str]:
    if cell == "—":
        return []
    return [part.strip().replace("R/", R + "/", 1) for part in cell.split(" → ")]


def rows(heading: str):
    return table_under(heading, page=PAGE)
