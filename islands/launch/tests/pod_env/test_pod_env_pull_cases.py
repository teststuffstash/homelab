"""The 7 rows of LAUNCH-POD-ENV-PULL "What the pull does before the harness" — one case per row, id = the row's
description. The admission's own `PULL_PRELUDE` runs in a shell (bash, as the pod's command does) with the
`curl` of the PATH, against a stand-in gateway: an HTTP server at a local address that answers as the row says."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import allure
import pytest
from pod_env_rows import PULL_ROWS, pairs

from conftest import rule
from launch.gateway_admit import PULL_PRELUDE

pytestmark = pytest.mark.skipif(shutil.which("jq") is None, reason="jq is the pod's own dependency")

PROBE = ('echo HARNESS-STARTED; for v in A B C; do eval "[ \\"\\${$v+set}\\" ] && '
         'printf \'%s=%s\\n\' $v \\"\\$$v\\""; done; true')
TOKEN = "placeholder-pod-token"


@contextmanager
def gateway(answer: str):
    """The base address of the row's gateway; `fails` = an address where nothing listens."""
    if answer == "fails":
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        yield f"http://127.0.0.1:{port}"
        return
    if answer == "refused, 409":
        status, body = 409, b'{"error": {"code": "env-already-pulled", "message": "served once"}}'
    elif answer == "200, not JSON":
        status, body = 200, b"x" * 1_000_000
    else:
        status, body = 200, answer.encode()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args) -> None:
            pass

        def do_POST(self) -> None:
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def run_pull(tmp_path: Path, url: str, keys: str) -> subprocess.CompletedProcess[str]:
    """The prelude as it is (only the token's path moved into the sandbox), then the harness's stand-in."""
    token = tmp_path / "token"
    token.write_text(TOKEN)
    prelude = PULL_PRELUDE.replace("/var/run/secrets/agent-gateway/token", str(token))
    env = {k: v for k, v in os.environ.items() if k not in ("A", "B", "C") and not k.lower().endswith("_proxy")}
    env.update(AGENT_GATEWAY_ENV_KEYS=keys, AGENT_GATEWAY_PULL_URL=url)
    return subprocess.run(["bash", "-c", prelude + PROBE], env=env, capture_output=True, text=True, check=False)


def assert_says(cell: str, url: str, lines: list[str]) -> None:
    """The stderr lines against a `says?` cell: its parts joined by ` then `, in order, and nothing else."""
    left = list(lines)
    for part in (p.removesuffix(",") for p in cell.split(" then ")):
        if part == "curl's errors":
            assert left and left[0].startswith("curl: ("), lines
            while left and left[0].startswith("curl: ("):
                left.pop(0)
        elif part == "curl's error, which names 409":
            line = left.pop(0)
            assert line.startswith("curl: (") and "409" in line, lines
        elif part == "jq's error":
            line = left.pop(0)
            assert line.startswith("jq: ") and len(line) < 200, lines
        else:
            assert left.pop(0) == part.replace("<url>", url), lines
    assert left == []


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-POD-ENV-PULL"), id=i) for i in PULL_ROWS])
def test_the_pull_before_the_harness(case_id: str, tmp_path: Path) -> None:
    row = PULL_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"given the answer {row['answer']} to the pull"), gateway(row["answer"]) as base:
        url = f"{base}/sessions/s-1/env"
        proc = run_pull(tmp_path, url, "A,B")
    before, started, after = proc.stdout.partition("HARNESS-STARTED\n")
    with allure.step(f"then the pod {'exits ' + row['exit?'] if row['exit?'] != '—' else 'goes on to the harness'}"):
        assert bool(started) == (row["exit?"] == "—"), (proc.returncode, proc.stderr)
        assert proc.returncode == (0 if row["exit?"] == "—" else int(row["exit?"]))
    with allure.step(f"then the harness sees {row['exported?']}"):
        assert dict(ln.split("=", 1) for ln in after.splitlines()) == pairs(row["exported?"])
    with allure.step(f"then the pull says {row['says?']}"):
        assert before == ""
        assert_says(row["says?"], url, proc.stderr.splitlines())
        assert TOKEN not in proc.stderr
        assert len(proc.stderr.encode()) < 1000
