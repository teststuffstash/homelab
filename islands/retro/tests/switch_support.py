"""Shared harness of the switch-over cases (specs/switch-over.md): the page's rows, the stand-in `python3`,
the stand-in Pushgateway and the one way the entry point is run.

Every run sets `AGENT_PUSHGATEWAY_URL` (or leaves it unset on a row that says so) together with
`RETRO_ISLAND_PUSHGATEWAY_DEFAULT` and `RETRO_ISLAND_POD_NAMESPACE_FILE`, which name a stand-in or an absent file,
whatever the row says — so no case can reach the live Pushgateway.
"""

from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from conftest import ISLAND, REPO

PAGE = ISLAND / "specs" / "switch-over.md"
ENTRY = ISLAND / "bin" / "pipeline.sh"
BIN = ISLAND / "bin"
BASH = shutil.which("bash") or "/bin/bash"
PYTHON3 = shutil.which("python3") or "/usr/bin/python3"
SCRUB = ("AGENT_PUSHGATEWAY_URL", "RETRO_ISLAND_FALLBACK", "RETRO_ISLAND_PUSHGATEWAY_DEFAULT", "RETRO_ISLAND_POD_NAMESPACE_FILE",
         "PYTHONPATH", "http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY")


def rows(heading: str, page: Path = PAGE) -> list[dict[str, str]]:
    """The rows of the first table after the `#### heading` line: header → cell, backticks removed; `id` = the description without ⚖."""
    lines = page.read_text(encoding="utf-8").splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.strip() == f"#### {heading}")
    table: list[list[str]] = []
    for ln in lines[start + 1:]:
        if ln.startswith("|"):
            table.append([p.strip().replace("`", "") for p in re.split(r"(?<!\\)\|", ln.strip())[1:-1]])
        elif table:
            break
    header, _sep, *body = table
    out = []
    for cells in body:
        d = dict(zip(header, cells, strict=True))
        d["id"] = d["description"]
        out.append(d)
    return out


def dead_url() -> str:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{s.getsockname()[1]}"


class Pushgateway:
    """A stand-in Pushgateway: answers `status` to everything and records every request."""

    def __init__(self, status: int = 200) -> None:
        self.requests: list[tuple[str, str, bytes]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _do(self) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.requests.append((self.command, self.path, body))
                self.send_response(status)
                self.send_header("Content-Length", "0")
                self.end_headers()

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
        return [f"{m} {p}" for m, p, _b in self.requests]


@dataclass
class Run:
    rc: int
    stdout: str
    stderr: str
    argv_log: list[str]
    pushes: list[tuple[str, str]] = field(default_factory=list)


def run_entry(tmp: Path, args: list[str], *, flag: str | None = None, python_exit: int | None = 0, push_url: str | None = None,
              push_default: str, pod: bool = False, cwd: Path | None = None) -> Run:
    """Run the real entry point. `python_exit` = the stand-in `python3` exits with it; None = the real `python3`.
    `push_url` = AGENT_PUSHGATEWAY_URL (None = unset); `push_default` = the stand-in default gateway; `pod` = the pod file exists."""
    env = {k: v for k, v in os.environ.items() if k not in SCRUB}
    env["NO_PROXY"] = "*"
    env["TMPDIR"] = str(tmp)
    if flag is not None:
        env["RETRO_ISLAND_FALLBACK"] = flag
    if push_url is not None:
        env["AGENT_PUSHGATEWAY_URL"] = push_url
    env["RETRO_ISLAND_PUSHGATEWAY_DEFAULT"] = push_default
    ns = tmp / "pod-ns"
    if pod:
        ns.write_text("agent-coordinator")
    env["RETRO_ISLAND_POD_NAMESPACE_FILE"] = str(ns)
    log = tmp / "argv.log"
    log.write_text("")
    if python_exit is not None:
        wrap = tmp / "wrappers"
        wrap.mkdir(exist_ok=True)
        py = wrap / "python3"
        py.write_text(f'#!/bin/sh\necho "python3 $*" >> "{log}"\nexit {python_exit}\n')
        py.chmod(0o755)
        env["PATH"] = f"{wrap}:{env.get('PATH', '')}"
    work = cwd or tmp
    proc = subprocess.run([BASH, str(ENTRY), *args], env=env, capture_output=True, text=True, cwd=work, check=False, timeout=90)
    argv = [ln.replace(str(REPO) + "/", "") for ln in log.read_text().splitlines()]
    return Run(proc.returncode, proc.stdout, proc.stderr, argv)


def run_verdict(tmp: Path, command: list[str], *, flag: str | None = None, stub_exit: int | None = None, stdin: str = "",
                cwd: Path | None = None, path_first: Path | None = None) -> Run:
    """Run a verdict command of bin/ (`command` = script name + arguments) with the real `bash`.
    `stub_exit` = stand-ins for `python3` and `bash`, first on PATH, record their arguments and exit with it; None = the real ones.
    `path_first` = a directory put first on PATH."""
    env = {k: v for k, v in os.environ.items() if k not in SCRUB}
    env["TMPDIR"] = str(tmp)
    if flag is not None:
        env["RETRO_ISLAND_FALLBACK"] = flag
    log = tmp / "argv.log"
    log.write_text("")
    if stub_exit is not None:
        path_first = tmp / "wrappers"
        path_first.mkdir(exist_ok=True)
        for name in ("python3", "bash"):
            stub = path_first / name
            stub.write_text(f'#!/bin/sh\necho "{name} $*" >> "{log}"\nexit {stub_exit}\n')
            stub.chmod(0o755)
    if path_first is not None:
        env["PATH"] = f"{path_first}:{env.get('PATH', '')}"
    script, *args = command
    proc = subprocess.run([BASH, str(BIN / script), *args], env=env, input=stdin, capture_output=True, text=True, cwd=cwd or tmp,
                          check=False, timeout=90)
    argv = [ln.replace(str(REPO) + "/", "") for ln in log.read_text().splitlines()]
    return Run(proc.returncode, proc.stdout, proc.stderr, argv)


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
