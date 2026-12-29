"""Shared harness of the switch-over cases (specs/switch-over.md): the stand-in gateway and Pushgateway,
the sourced-file driver, and the island's own answer for a call (the shadow's `old side` base).

Every run sets `AGENT_GATEWAY_URL`, `LAUNCH_ISLAND_PUSHGATEWAY_DEFAULT` and
`LAUNCH_ISLAND_POD_NAMESPACE_FILE` to stand-ins or absent files whatever its row says, so no case can
reach a live address. A run's wrappers log every argv of `python3` and `curl`; the caller token must be
in none of them, nor in any output of the case.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from launch.gateway_admit import GatewayAdmit, Reply, Request, TransportError
from page import Row, table_under
from worlds import load_world

ISLAND = Path(__file__).resolve().parent.parent.parent
PAGE = ISLAND / "specs" / "switch-over.md"
BASH = shutil.which("bash") or "/bin/bash"
CURL = shutil.which("curl") or "/usr/bin/curl"
TOKEN = "tok-SECRET-5f3a9c-caller"
OUTPUTS = ("GW_SESSION_ID GW_RAIL GW_HARNESS GW_MODEL GW_WIRE_MODEL GW_CONTEXT_TOKENS GW_EXPIRES_AT "
           "GW_ENV_KEYS GW_PULL_URL GW_PULL_PRELUDE GW_DEFER_REASON GW_RETRY_AFTER").split()
SCRUB = ("AGENT_GATEWAY_URL", "AGENT_GATEWAY_CALLER_SA", "AGENT_GATEWAY_CALLER_TOKEN_FILE", "AGENT_PUSHGATEWAY_URL",
         "LAUNCH_ISLAND_FALLBACK", "LAUNCH_ISLAND_SHADOW", "LAUNCH_ISLAND_PUSHGATEWAY_DEFAULT",
         "LAUNCH_ISLAND_POD_NAMESPACE_FILE", "PYTHONPATH", "http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY")

BOUND = "--stack platform --role worker --task issue-42 --round 1 --bind homelab/agentstack-worker/agent-homelab-issue-42-r1"
UNBOUND = "--stack platform --role responder --task t --env-file F"
PUSH = "/metrics/job/launch_island_member/member/"

DRIVER = r'''
set -euo pipefail
# shellcheck disable=SC1090
source "$ROOT/islands/launch/bin/member.sh"
fn="$1"; shift
for n in $OUTS; do ov="OLD_$n"; if [ -n "${!ov+x}" ]; then printf -v "$n" '%s' "${!ov}"; fi; done
rc=0
"$fn" "$@" || rc=$?
{ printf 'rc\0%s\0' "$rc"; for n in $OUTS; do printf '%s\0%s\0' "$n" "${!n-}"; done; printf 'reached\0yes\0'; } >> "$RESULT"
'''


def rows(heading: str) -> list[Row]:
    return table_under(heading, PAGE)


def dead_url() -> str:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{s.getsockname()[1]}"


class Server:
    """A stand-in HTTP server: `answer(method, path)` → (status, headers, body); every request recorded."""

    def __init__(self, answer) -> None:
        self.requests: list[tuple[str, str, dict[str, str], bytes]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _do(self) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.requests.append((self.command, self.path, dict(self.headers), body))
                status, headers, payload = answer(self.command, self.path)
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            do_GET = do_POST = do_PUT = do_DELETE = _do

            def log_message(self, *a: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def lines(self) -> list[str]:
        return [f"{m} {p}" for m, p, _h, _b in self.requests]


def gateway(post: tuple[int, dict[str, str], bytes] | None) -> Server:
    """`POST /sessions` answers `post`; a release answers 200; any other path 404 (a followed redirect shows)."""

    def answer(method: str, path: str):
        if method == "POST" and path == "/sessions" and post is not None:
            return post
        if method == "DELETE" and path.startswith("/sessions/"):
            return 200, {"Content-Type": "application/json"}, b'{"released_at": "2026-12-23T00:00:00Z"}'
        return 404, {}, b""

    return Server(answer)


def pushgateway(status: int = 200) -> Server:
    return Server(lambda _m, _p: (status, {}, b""))


def world_reply(world_id: str, change=None) -> tuple[int, dict[str, str], bytes]:
    w = load_world(world_id)
    body = json.loads(json.dumps(w.get("body")))
    if change:
        body = change(body)
    return int(w.get("status")), {"Content-Type": "application/json"}, json.dumps(body).encode()


def other_pull(body: dict) -> dict:
    return {**body, "pull_url": body["pull_url"].replace(body["session"]["id"], "s-other")}


@dataclass
class Island:
    """The island's own answer to `argv` over a reply (None = no answer): what a shadow's old side starts from."""

    rc: int
    outputs: dict[str, str]
    request: dict | None


def island_answer(argv: list[str], reply: tuple[int, bytes] | None) -> Island:
    sent: list[Request] = []

    def transport(req: Request) -> Reply:
        if req.method != "POST":
            return Reply(200, {})
        sent.append(req)
        if reply is None:
            raise TransportError("none")
        try:
            return Reply(reply[0], json.loads(reply[1]))
        except ValueError:
            return Reply(reply[0], reply[1].decode())

    adm = GatewayAdmit(transport, lambda: "t").admit(argv)
    return Island(adm.rc, {n: adm.outputs.get(n, "") for n in OUTPUTS}, sent[0].body if sent else None)


@dataclass
class Run:
    rc: int
    outputs: dict[str, str]
    reached: bool
    stdout: str
    stderr: str
    gateway: Server
    push: Server
    argv_log: str
    pushes: list[tuple[str, str]] = field(default_factory=list)


class Case:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.env = {k: v for k, v in os.environ.items() if k not in SCRUB}
        self.env["NO_PROXY"] = "*"
        self.env["TMPDIR"] = str(tmp)
        self.token_file = tmp / "token"
        self.token_file.write_text(TOKEN + "\n")
        self.env["AGENT_GATEWAY_CALLER_TOKEN_FILE"] = str(self.token_file)
        self.env["LAUNCH_ISLAND_POD_NAMESPACE_FILE"] = str(tmp / "no-pod-file")
        self.python_exit: int | None = None
        self.default_line = "1"
        self.pod = False
        self.pushgateway_cell = "set"

    def root(self) -> Path:
        """A copy of the island's bin/ under a throwaway root, its default line set to the row's."""
        root = self.tmp / "root"
        (root / "islands" / "launch" / "bin").mkdir(parents=True, exist_ok=True)
        text = (ISLAND / "bin" / "member.sh").read_text(encoding="utf-8")
        text, n = re.subn(r"(?m)^LAUNCH_ISLAND_FALLBACK_DEFAULT=.*$", f"LAUNCH_ISLAND_FALLBACK_DEFAULT={self.default_line}", text)
        assert n == 1
        (root / "islands" / "launch" / "bin" / "member.sh").write_text(text, encoding="utf-8")
        link = root / "islands" / "launch" / "src"
        if not link.exists():
            link.symlink_to(ISLAND / "src")
        return root

    def wrappers(self) -> Path:
        d = self.tmp / "wrappers"
        d.mkdir(exist_ok=True)
        log = self.tmp / "argv.log"
        py = d / "python3"
        if self.python_exit is None:
            py.write_text(f'#!/bin/sh\necho "python3 $*" >> "{log}"\nexec "{sys.executable}" "$@"\n')
        else:
            py.write_text(f'#!/bin/sh\necho "python3 $*" >> "{log}"\nexit {self.python_exit}\n')
        curl = d / "curl"
        curl.write_text(f'#!/bin/sh\necho "curl $*" >> "{log}"\nexec "{CURL}" "$@"\n')
        for f in (py, curl):
            f.chmod(0o755)
        return d

    def run(self, fn: str, args: list[str], gw: Server | None, push: Server, old: dict[str, str] | None = None,
            gateway_url: str | None = None) -> Run:
        env = dict(self.env)
        gw_url = gateway_url or (gw.url if gw else dead_url())
        env["AGENT_GATEWAY_URL"] = gw_url
        env["LAUNCH_ISLAND_PUSHGATEWAY_DEFAULT"] = push.url
        cell = self.pushgateway_cell
        if cell in ("set", "answers 500"):
            env["AGENT_PUSHGATEWAY_URL"] = push.url
        elif cell == "empty":
            env["AGENT_PUSHGATEWAY_URL"] = ""
        elif cell.startswith("default"):
            if cell == "default, in a pod":
                (self.tmp / "pod-ns").write_text("agent-coordinator")
                env["LAUNCH_ISLAND_POD_NAMESPACE_FILE"] = str(self.tmp / "pod-ns")
        for k, v in (old or {}).items():
            env["OLD_" + k] = v
        env["PATH"] = f"{self.wrappers()}:{env.get('PATH', '')}"
        env["ROOT"] = str(self.root())
        env["OUTS"] = " ".join(OUTPUTS)
        result = self.tmp / "result"
        result.write_bytes(b"")
        env["RESULT"] = str(result)
        driver = self.tmp / "driver.sh"
        driver.write_text(DRIVER)
        proc = subprocess.run([BASH, str(driver), fn, *args], env=env, capture_output=True, text=True,
                              cwd=self.tmp, check=False, timeout=90)
        parts = result.read_bytes().decode().split("\0")[:-1]
        got = dict(zip(parts[0::2], parts[1::2], strict=False))
        log = self.tmp / "argv.log"
        run = Run(int(got["rc"]) if "rc" in got else -1, {n: got.get(n, "") for n in OUTPUTS}, got.get("reached") == "yes",
                  proc.stdout, proc.stderr, gw or gateway(None), push, log.read_text() if log.exists() else "")
        run.pushes = [(p, b.decode()) for m, p, _h, b in push.requests if m == "PUT"]
        self.check_token(run)
        return run

    def check_token(self, run: Run) -> None:
        """The caller token is in no argv, no output and nothing pushed (acceptance 4)."""
        seen = [run.stdout, run.stderr, run.argv_log, json.dumps(run.outputs)] + [p + b for p, b in run.pushes]
        assert not any(TOKEN in s for s in seen)


def argv_of(call: str, tmp: Path) -> list[str]:
    words = {"bound": BOUND, "unbound": UNBOUND}[call].split()
    return [str(tmp / "env-file") if w == "F" else w for w in words]


def parse_group(body: str) -> dict[str, tuple[str, str]]:
    """metric name → (labels, value) of a pushed text-format body."""
    out: dict[str, tuple[str, str]] = {}
    for line in body.splitlines():
        if line.startswith("#") or not line.strip():
            continue
        m = re.fullmatch(r"([a-z_]+)(\{[^}]*\})? (\S+)", line)
        assert m, line
        out[m.group(1)] = (m.group(2) or "", m.group(3))
    return out
