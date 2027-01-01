"""The switch-over contract (specs/switch-over.md): which member an entry point starts, what each run reports.

Every row of the SCAN-SWITCH-SELECT and SCAN-SWITCH-REPORT tables (but the alerts', whose three tables the
promtool fixture proves) is one case: the description cell is the case id verbatim, every other header cell a
parameter (tests/page.py). The member is a stand-in `python3` / `bash` first on PATH that records its
argv and exits with the row's code; the Pushgateway is a stand-in HTTP server recording each request.
No case can reach the live gateway: every run sets SCAN_ISLAND_PUSHGATEWAY_DEFAULT and
SCAN_ISLAND_POD_NAMESPACE_FILE whatever its row says about AGENT_PUSHGATEWAY_URL.
"""

from __future__ import annotations

import ast
import shutil
import socket
import sys
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import allure
import pytest

from .page import params, tables, ticks
from .rules import ISLAND, SPECS, rule
from .world import World

ROOT = ISLAND.parent.parent
BIN = ISLAND / "bin"
BASH = shutil.which("bash") or "/bin/bash"
LIVE = "prometheus-pushgateway.monitoring.svc"
TABLES = tables(SPECS / "switch-over.md")
ERRED_ENV = ("SCAN_ISLAND_FALLBACK", "AGENT_PUSHGATEWAY_URL", "PYTHONPATH", "SCAN_STACK", "http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "SCAN_REPO", "SCAN_UNIT", "SCAN_RING_NS", "SCAN_SOURCE", "SCAN_RAIL")

# every request any stand-in gateway of this module received, and every stand-in member's record
ALL_REQUESTS: list[str] = []
ALL_ENVS: list[dict[str, str]] = []


class Gateway:
    """A stand-in Pushgateway: records method, path and body of each request, answers one status."""

    def __init__(self, status: int = 200) -> None:
        self.requests: list[tuple[str, str, str]] = []
        gw = self

        class Handler(BaseHTTPRequestHandler):
            def _do(self) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
                gw.requests.append((self.command, self.path, body))
                ALL_REQUESTS.append(f"{self.command} {self.path}\n{self.headers.get('Host', '')}\n{body}")
                self.send_response(status)
                self.send_header("Content-Length", "0")
                self.end_headers()

            do_PUT = do_POST = do_GET = _do

            def log_message(self, *a: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def dead_url() -> str:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{s.getsockname()[1]}"


@dataclass
class Case:
    tmp: Path
    gateway: Gateway
    env: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        import os

        self.env = {k: v for k, v in os.environ.items() if k not in ERRED_ENV}
        self.env["NO_PROXY"] = "*"
        self.env["SCAN_ISLAND_PUSHGATEWAY_DEFAULT"] = self.gateway.url
        self.env["SCAN_ISLAND_POD_NAMESPACE_FILE"] = str(self.tmp / "no-file")

    def flag(self, cell: str) -> None:
        if cell == "set, empty":
            self.env["SCAN_ISLAND_FALLBACK"] = ""
        elif cell != "unset":
            [value] = ticks(cell)
            self.env["SCAN_ISLAND_FALLBACK"] = value

    def standin_member(self, code: str) -> Path:
        d = self.tmp / "standin"
        d.mkdir(exist_ok=True)
        log = self.tmp / "member.log"
        for name in ("python3", "bash"):
            f = d / name
            record = f'line={name}\nfor a; do [ -n "$a" ] || a=\'""\'; line="$line $a"; done\necho "$line" >> "{log}"'
            f.write_text(f'#!/bin/sh\n{record}\necho "PYTHONPATH=$PYTHONPATH" >> "{log}"\nexit {1 if code.strip("`") == "not started" else int(code)}\n')
            f.chmod(0o755)
        self.env["PATH"] = f"{d}:{self.env.get('PATH', '')}"
        return log

    def run(self, entry_cell: str, args_cell: str):
        import subprocess

        [entry] = ticks(entry_cell)
        assert self.env["SCAN_ISLAND_PUSHGATEWAY_DEFAULT"] == self.gateway.url and "SCAN_ISLAND_POD_NAMESPACE_FILE" in self.env
        ALL_ENVS.append(dict(self.env))
        if args_cell == "none":
            args = ""
            self.env["SCAN_STACK"] = "platform"
        else:
            args, *assigned = ticks(args_cell)  # further ticks are `NAME=value` environment settings (the scan.sh and switchboard.sh rows' legends)
            if entry == "scan.sh":
                self.env["SCAN_STACK"] = "platform"
            self.env.update(a.split("=", 1) for a in assigned)
        return subprocess.run([BASH, str(BIN / entry), *args.split()], env=self.env, capture_output=True, text=True, cwd=self.tmp, check=False)


@pytest.fixture
def case(tmp_path: Path):
    c = Case(tmp_path, Gateway())
    yield c
    c.gateway.close()


def read_member(log: Path) -> tuple[str, str]:
    line, pythonpath = log.read_text().splitlines()
    return line.replace(f"{ROOT}/", ""), pythonpath


# ── SCAN-SWITCH-SELECT ────────────────────────────────────────────────────────────────────────────

SELECT_ARGS, SELECT_ROWS = params(TABLES, "Which member does an entry point start?")


@rule("SCAN-SWITCH-SELECT")
@pytest.mark.parametrize(SELECT_ARGS, SELECT_ROWS)
def test_select(case, world, entry_point, arguments, scan_island_fallback, the_member_exits, expected_starts, expected_stderr_line, expected_exit):
    with allure.step(f"Given {world} member exiting {the_member_exits}; {entry_point} {arguments}; flag {scan_island_fallback}"):
        assert world == "stand-in"
        case.flag(scan_island_fallback)
        log = case.standin_member(the_member_exits)
    with allure.step("When the entry point runs"):
        run = case.run(entry_point, arguments)
        allure.attach(run.stdout + run.stderr, "output", allure.attachment_type.TEXT)
    [starts] = ticks(expected_starts)
    [line] = ticks(expected_stderr_line)
    with allure.step(f"Then it starts `{starts}`, prints `{line}`, exits {expected_exit}"):
        member, pythonpath = read_member(log)
        assert member == starts
        if starts.startswith("python3"):
            assert pythonpath == f"PYTHONPATH={ROOT}/islands/scan/src"
        assert run.stderr == line + "\n", run.stderr
        assert run.stdout == ""
        assert run.returncode == int(expected_exit)


REAL_ARGS, REAL_ROWS = params(TABLES, "Does the island's member start from the entry point?")


def real_env(case: Case) -> dict[str, str]:
    case.env["PATH"] = f"{Path(sys.executable).parent}:{case.env.get('PATH', '')}"
    return case.env


@rule("SCAN-SWITCH-SELECT")
@pytest.mark.parametrize(REAL_ARGS, REAL_ROWS)
def test_real_member(case, world, entry_point, arguments, expected_writes, expected_exit):
    [entry] = ticks(entry_point)
    [args] = ticks(arguments)
    with allure.step(f"Given the recorded world {world}"):
        if entry == "update-pr-branch.sh":
            assert world == "`pr-board`, as recorded"
            w = World("pr-board")
        else:
            assert world == "`pr-handoff`, `reviews` empty"
            w = World("pr-handoff")
            [read] = [r["file"] for r in w.provenance["reads"] if r["argv"][:2] == ["pr", "view"]]
            w.set(read, ("state",), "OPEN").set(read, ("reviews",), [])
        env = real_env(case)
        assert env["SCAN_ISLAND_PUSHGATEWAY_DEFAULT"] == case.gateway.url and "SCAN_ISLAND_POD_NAMESPACE_FILE" in env
        ALL_ENVS.append(dict(env))
    with allure.step("When the entry point runs"):
        run = w.run([BASH, str(BIN / entry), *args.split()], env=env)
        allure.attach(run.stdout + run.stderr, "output", allure.attachment_type.TEXT)
    with allure.step(f"Then it issues no write and exits {expected_exit}"):
        assert expected_writes == "none"
        assert not [c for c in run.calls if c["kind"] == "write"], run.calls
        assert run.rc == int(expected_exit), run.stdout + run.stderr


# ── SCAN-SWITCH-REPORT ────────────────────────────────────────────────────────────────────────────


def samples(body: str) -> dict[str, tuple[str, str]]:
    out = {}
    for line in body.splitlines():
        if line and not line.startswith("#"):
            name, rest = line.split("{", 1)
            labels, value = rest.split("} ")
            out[name] = (labels, value)
    return out


PUSH_ARGS, PUSH_ROWS = params(TABLES, "What does a run push?")


@rule("SCAN-SWITCH-REPORT")
@pytest.mark.parametrize(PUSH_ARGS, PUSH_ROWS)
def test_push(case, world, entry_point, arguments, scan_island_fallback, the_member_exits,
              expected_request_path, expected_impl, expected_exit_code_sample, expected_erred_sample, expected_exit):
    with allure.step(f"Given {world} member exiting {the_member_exits}; {entry_point} {arguments}; flag {scan_island_fallback}; gateway answers 200"):
        assert world == "stand-in"
        case.flag(scan_island_fallback)
        case.env["AGENT_PUSHGATEWAY_URL"] = case.gateway.url
        case.standin_member(the_member_exits)
    with allure.step("When the entry point runs"):
        run = case.run(entry_point, arguments)
    with allure.step(f"Then one request `{expected_request_path}` carries impl {expected_impl}, exit code {expected_exit_code_sample}, erred {expected_erred_sample}; exit {expected_exit}"):
        [(method, path, body)] = case.gateway.requests
        assert f"{method} {path}" == ticks(expected_request_path)[0]
        s = samples(body)
        impl = f'impl="{ticks(expected_impl)[0]}"'
        assert s["scan_island_member_last_exit_code"] == (impl, expected_exit_code_sample)
        assert s["scan_island_member_erred"] == (impl, expected_erred_sample)
        stamp = s["scan_island_member_last_run_timestamp_seconds"]
        assert stamp[0] == impl and int(stamp[1]) > 1_700_000_000
        assert set(s) == {"scan_island_member_last_run_timestamp_seconds", "scan_island_member_last_exit_code", "scan_island_member_erred"}
        assert run.returncode == int(expected_exit)


GW_ARGS, GW_ROWS = params(TABLES, "Which gateway does a run push to?")


@rule("SCAN-SWITCH-REPORT")
@pytest.mark.parametrize(GW_ARGS, GW_ROWS)
def test_gateway(case, world, agent_pushgateway_url, scan_island_pod_namespace_file, expected_requests_the_gateway_records, expected_exit):
    with allure.step(f"Given {world}: AGENT_PUSHGATEWAY_URL {agent_pushgateway_url}; namespace file {scan_island_pod_namespace_file}"):
        assert world == "stand-in"
        case.flag("unset")
        case.standin_member("0")
        if agent_pushgateway_url == "set, empty":
            case.env["AGENT_PUSHGATEWAY_URL"] = ""
        elif agent_pushgateway_url == "`<gateway>`":
            case.env["AGENT_PUSHGATEWAY_URL"] = case.gateway.url
        else:
            assert agent_pushgateway_url == "unset"
        if scan_island_pod_namespace_file == "`<pod file>`":
            pod = case.tmp / "namespace"
            pod.write_text("agent-coordinator")
            case.env["SCAN_ISLAND_POD_NAMESPACE_FILE"] = str(pod)
        else:
            assert scan_island_pod_namespace_file == "`<no file>`"
    with allure.step("When update-pr-branch.sh runs"):
        run = case.run("`update-pr-branch.sh`", "`teststuffstash/homelab`")
    with allure.step(f"Then the gateway records {expected_requests_the_gateway_records}; exit {expected_exit}"):
        assert len(case.gateway.requests) == {"one": 1, "none": 0}[expected_requests_the_gateway_records]
        assert run.returncode == int(expected_exit)


FAIL_ARGS, FAIL_ROWS = params(TABLES, "What does a failed push change?")


@rule("SCAN-SWITCH-REPORT")
@pytest.mark.parametrize(FAIL_ARGS, FAIL_ROWS)
def test_failed_push(case, world, entry_point, arguments, the_member_exits, agent_pushgateway_url, the_gateway_answers,
                     expected_last_stderr_line, expected_exit):
    with allure.step(f"Given {world}: member exiting {the_member_exits}; AGENT_PUSHGATEWAY_URL {agent_pushgateway_url}; gateway: {the_gateway_answers}"):
        assert world == "stand-in"
        case.flag("unset")
        case.standin_member(the_member_exits)
        if agent_pushgateway_url == "`<no listener>`":
            url = dead_url()
        else:
            assert agent_pushgateway_url == "`<gateway>`"
            case.gateway.close()
            case.gateway = Gateway(int(the_gateway_answers))
            case.env["SCAN_ISLAND_PUSHGATEWAY_DEFAULT"] = case.gateway.url
            url = case.gateway.url
        case.env["AGENT_PUSHGATEWAY_URL"] = url
    with allure.step("When the entry point runs"):
        run = case.run(entry_point, arguments)
        allure.attach(run.stdout + run.stderr, "output", allure.attachment_type.TEXT)
    want = ticks(expected_last_stderr_line)[0].replace("<no listener>", url).replace("<gateway>", url)
    with allure.step(f"Then the last stderr line is `{want}` and it exits {expected_exit}"):
        assert run.stderr.splitlines()[-1] == want, run.stderr
        assert run.returncode == int(expected_exit)


UNREPORTED_ARGS, UNREPORTED_ROWS = params(TABLES, "Which first argument is not reported?")


@rule("SCAN-SWITCH-REPORT")
@pytest.mark.parametrize(UNREPORTED_ARGS, UNREPORTED_ROWS)
def test_not_reported(case, world, entry_point, arguments, the_member_exits, expected_starts,
                      expected_requests_the_gateway_records, expected_last_stderr_line, expected_exit):
    with allure.step(f"Given {world} member exiting {the_member_exits}; {entry_point} {arguments}; gateway answers 200"):
        assert world == "stand-in"
        case.flag("unset")
        case.env.pop("SCAN_STACK", None)
        case.env["AGENT_PUSHGATEWAY_URL"] = case.gateway.url
        log = case.standin_member(the_member_exits)
    with allure.step("When the entry point runs"):
        run = case.run(entry_point, arguments)
        allure.attach(run.stdout + run.stderr, "output", allure.attachment_type.TEXT)
    [starts] = ticks(expected_starts)
    [line] = ticks(expected_last_stderr_line)
    with allure.step(f"Then it starts `{starts}`"):
        assert read_member(log)[0] == starts
    with allure.step(f"Then the gateway records {expected_requests_the_gateway_records}"):
        assert expected_requests_the_gateway_records == "none"
        assert case.gateway.requests == []
    with allure.step(f"Then the last stderr line is `{line}` and it exits {expected_exit}"):
        assert run.stderr.splitlines()[-1] == line, run.stderr
        assert run.returncode == int(expected_exit)


# ── the acceptance's two guards ───────────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True, scope="module")
def _no_case_reaches_the_live_gateway():
    """After the module's cases on this worker: no request any stand-in recorded names the cluster's gateway,
    and every entry-point run set both test seams. Checked per worker, so no placement leaves a case unchecked."""
    yield
    assert all("SCAN_ISLAND_PUSHGATEWAY_DEFAULT" in e and "SCAN_ISLAND_POD_NAMESPACE_FILE" in e for e in ALL_ENVS)
    assert all(LIVE not in e["SCAN_ISLAND_PUSHGATEWAY_DEFAULT"] for e in ALL_ENVS)
    assert not [r for r in ALL_REQUESTS if LIVE in r], "a request named the live gateway"


def test_the_members_parse_as_python_3_11():
    """The pod's image runs 3.11; the suite runs a newer interpreter, so the source is parsed at 3.11's grammar."""
    files = sorted((ISLAND / "src" / "scan_island").rglob("*.py"))
    assert files
    for f in files:
        ast.parse(f.read_text("utf-8"), filename=str(f), feature_version=(3, 11))
