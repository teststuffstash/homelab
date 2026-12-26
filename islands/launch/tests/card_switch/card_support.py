"""Shared harness of the card switch-over cases (specs/card-switch.md): the stand-in Pushgateway, the
stand-in card run, the sourced-file driver and the card `K` the shadow rows change.

Every run sets `AGENT_PUSHGATEWAY_URL` to a stand-in (or sets it empty), so no case can reach a live
address. The `python3` on `PATH` is a wrapper: it answers `-m launch.card_run` as the row states and runs
every other command with the real interpreter (the comparison is the real one).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from launch.card import CardParts, card
from launch.card_facts import (
    DOCKER_NO,
    base_line,
    egress_line,
    issue_context_line,
    package_proxies_line,
    round_line,
    web_research_line,
    write_scope_line,
)
from launch.goal_card import goal_card
from page import Row, table_under

ISLAND = Path(__file__).resolve().parent.parent.parent
PAGE = ISLAND / "specs" / "card-switch.md"
BASH = shutil.which("bash") or "/bin/bash"
PUSH = "/metrics/job/launch_island_member/member/"
LAUNCHER_VARS = ("ROUNDS_MAX AGENT_BASE_IMAGE GROUND_RULES_FILE AGENT_PREFLIGHT AGENT_NIX_CACHE_URL AGENT_DEVBOX_SEARCH_HOST "
                 "AGENT_MIRROR_DOCKER_IO AGENT_MIRROR_GHCR AGENT_MIRROR_MCR AGENT_PYPI_CACHE_URL AGENT_NPM_CACHE_URL").split()
SCRUB = (*LAUNCHER_VARS, "AGENT_PUSHGATEWAY_URL", "LAUNCH_ISLAND_FALLBACK", "LAUNCH_ISLAND_CARD_FALLBACK",
         "LAUNCH_ISLAND_CARD_SHADOW", "LAUNCH_ISLAND_PUSHGATEWAY_DEFAULT", "LAUNCH_ISLAND_POD_NAMESPACE_FILE",
         "PYTHONPATH", "http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY")

DRIVER = r'''
set -euo pipefail
# shellcheck disable=SC1090
source "$ROOT/islands/launch/bin/member.sh"
source "$ROOT/islands/launch/bin/card.sh"
while IFS= read -r l; do [ -z "$l" ] || declare -g "${l%%=*}=${l#*=}"; done < "$PRESET"
snap() { declare -p | grep -v -E '^declare -[-a-zA-Z]* (BASH|_=|RANDOM|SECONDS|EPOCH|LINENO|PIPESTATUS|SRANDOM|rc=|before=|after=|fn=|l=)' | sort; }
fn="$1"; shift
before="$(snap)"
rc=0
"$fn" "$@" || rc=$?
after="$(snap)"
same=yes; [ "$before" = "$after" ] || same=no
{ printf 'rc\0%s\0reached\0yes\0same\0%s\0' "$rc" "$same"; } >> "$RESULT"
'''

STUB = r'''#!/bin/sh
echo "python3 $*" >> "$STUB_LOG"
if [ "$1" = -m ] && [ "$2" = launch.card_run ]; then
  printf '%s\n' "$@" > "$STUB_ARGS"
  env > "$STUB_ENV"
  prev=""
  for a in "$@"; do
    if [ "$prev" = --out ]; then out="$a"; fi
    prev="$a"
  done
  if [ -f "$STUB_RECORDS" ]; then cp "$STUB_RECORDS" "$out"; fi
  exit "${STUB_EXIT:-0}"
fi
exec "$REAL_PYTHON" "$@"
'''


def rows(heading: str) -> list[Row]:
    return table_under(heading, PAGE)


class Server:
    """A stand-in HTTP server that records every request and answers 200."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, str, bytes]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _do(self) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.requests.append((self.command, self.path, body))
                self.send_response(200)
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


def records(*pairs: tuple[str, str]) -> bytes:
    return b"".join(k.encode() + b"\0" + v.encode() + b"\0" for k, v in pairs)


def answer(card_text: str | None, *lines: str, outcome: str = "card") -> bytes:
    """What a card run leaves in its file: its LINE records, its CARD when it has one, its OUTCOME last."""
    pairs = [("LINE", ln) for ln in lines]
    if card_text is not None:
        pairs.append(("CARD", card_text))
    pairs.append(("OUTCOME", outcome))
    return records(*pairs)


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


@dataclass
class Run:
    rc: int
    reached: bool
    same: bool
    stdout: str
    stderr: str
    pushes: list[tuple[str, str]] = field(default_factory=list)
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    ran: bool = False
    root: Path = Path()


class Case:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.env = {k: v for k, v in os.environ.items() if k not in SCRUB}
        self.env["NO_PROXY"] = "*"
        self.env["TMPDIR"] = str(tmp)
        self.default_line = "1"
        self.preset: dict[str, str] = {}
        self.stub_records: bytes | None = None
        self.stub_exit = 0
        self.card_file = tmp / "card.out"
        self.old_card = tmp / "old-card.txt"

    def root(self) -> Path:
        """A copy of the island's bin/ under a throwaway root, its default line set to the row's."""
        root = self.tmp / "root"
        (root / "islands" / "launch" / "bin").mkdir(parents=True, exist_ok=True)
        shutil.copy(ISLAND / "bin" / "member.sh", root / "islands" / "launch" / "bin" / "member.sh")
        text = (ISLAND / "bin" / "card.sh").read_text(encoding="utf-8")
        text, n = re.subn(r"(?m)^LAUNCH_ISLAND_CARD_FALLBACK_DEFAULT=.*$", f"LAUNCH_ISLAND_CARD_FALLBACK_DEFAULT={self.default_line}", text)
        assert n == 1
        (root / "islands" / "launch" / "bin" / "card.sh").write_text(text, encoding="utf-8")
        link = root / "islands" / "launch" / "src"
        if not link.exists():
            link.symlink_to(ISLAND / "src")
        return root

    def wrappers(self) -> Path:
        d = self.tmp / "wrappers"
        d.mkdir(exist_ok=True)
        py = d / "python3"
        py.write_text(STUB)
        py.chmod(0o755)
        return d

    def run(self, fn: str, args: list[str], push: Server | None, pushgateway_cell: str = "set") -> Run:
        env = dict(self.env)
        if pushgateway_cell == "set":
            assert push is not None
            env["AGENT_PUSHGATEWAY_URL"] = push.url
        else:
            env["AGENT_PUSHGATEWAY_URL"] = ""
        env["PATH"] = f"{self.wrappers()}:{env.get('PATH', '')}"
        env["REAL_PYTHON"] = sys.executable
        env["ROOT"] = str(self.root())
        stub_records = self.tmp / "stub-records"
        if self.stub_records is not None:
            stub_records.write_bytes(self.stub_records)
        env["STUB_RECORDS"] = str(stub_records)
        env["STUB_EXIT"] = str(self.stub_exit)
        env["STUB_LOG"] = str(self.tmp / "stub.log")
        env["STUB_ARGS"] = str(self.tmp / "stub.args")
        env["STUB_ENV"] = str(self.tmp / "stub.env")
        preset = self.tmp / "preset"
        preset.write_text("".join(f"{k}={v}\n" for k, v in self.preset.items()), encoding="utf-8")
        env["PRESET"] = str(preset)
        result = self.tmp / "result"
        result.write_bytes(b"")
        env["RESULT"] = str(result)
        driver = self.tmp / "driver.sh"
        driver.write_text(DRIVER)
        proc = subprocess.run([BASH, str(driver), fn, *args], env=env, capture_output=True, text=True,
                              cwd=self.tmp, check=False, timeout=90)
        parts = result.read_bytes().decode().split("\0")[:-1]
        got = dict(zip(parts[0::2], parts[1::2], strict=False))
        run = Run(int(got["rc"]) if "rc" in got else -1, got.get("reached") == "yes", got.get("same") == "yes",
                  proc.stdout, proc.stderr, root=Path(env["ROOT"]))
        if push is not None:
            run.pushes = [(p, b.decode()) for m, p, b in push.requests if m == "PUT"]
        args_file = self.tmp / "stub.args"
        if args_file.exists():
            run.ran = True
            run.args = args_file.read_text(encoding="utf-8").splitlines()
            run.env = dict(ln.split("=", 1) for ln in (self.tmp / "stub.env").read_text(encoding="utf-8").splitlines() if "=" in ln)
        return run


# ── the card K of the shadow rows ────────────────────────────────────────────────────────────────

GROUND = "- ground rule one\n- ground rule two"
GOAL = {"number": 278, "title": "Goal: a title", "body": "## Goal\n\nthe goal\n\n## Acceptance\n\n1. done"}


def k_lines(**changes: str | None) -> list[str]:
    """The lines of K, a ride of `homelab`, task `issue-291`, into `goal/12-slug`, armed, under Goal #278;
    `changes` replaces a part's text (None drops it)."""
    parts = {
        "ground_rules": GROUND,
        "package_proxies": package_proxies_line(True, {}),
        "docker": DOCKER_NO,
        "egress": egress_line(True, "baseline"),
        "web_research": web_research_line("claude"),
        "round": round_line(1, "5"),
        "write_scope": write_scope_line(False),
        "base": base_line("goal/12-slug", True),
        "goal": goal_card(GOAL).rstrip("\n"),
        "issue_context": issue_context_line("issue-291", True),
    }
    for k, v in changes.items():
        parts[k] = v
    kwargs = {k: v for k, v in parts.items() if v is not None}
    return card(CardParts(**kwargs)).rstrip("\n").split("\n")


def k_text(**changes: str | None) -> str:
    return "\n".join(k_lines(**changes)) + "\n"


def push_paths(run: Run) -> list[str]:
    return [p for p, _b in run.pushes]
