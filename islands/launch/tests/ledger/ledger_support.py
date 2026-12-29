"""Shared harness of the ledger cases (specs/ledger.md): a stand-in Pushgateway on 127.0.0.1, never a live address."""

from __future__ import annotations

import socket
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PROXY_VARS = ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY")


@contextmanager
def pushgateway(status: int, body: str):
    requests: list[str] = []

    class H(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            requests.append(self.path)
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_a) -> None:
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield f"http://127.0.0.1:{srv.server_address[1]}", requests
    finally:
        srv.shutdown()
        srv.server_close()


def dead_address() -> str:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{s.getsockname()[1]}"


def sample(metric: str, repo: str, issue: str, rnd: str, value: str) -> str:
    return (f'{metric}{{error_class="",exit_status="clean",harness="goose",instance="",issue="{issue}",'
            f'job="agent_run",model="deepseek/deepseek-v4-flash",node="wk-metal-03",project="{repo}",'
            f'role="worker",round="{rnd}"}} {value}')
