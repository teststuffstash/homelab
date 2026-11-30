"""The island's fake pushgateway: serves ONE recorded pushgateway world over HTTP (specs/worlds/README.md §Recorded pushgateway worlds).

Standard library only; started and stopped in the test process by `tests/push_world.py`. One record per
request received: `method`, `path`, `query`, `body` (text); a push also holds `job` and `grouping`; a request
the world does not hold is answered 404 and marked `unrecorded`.

- A read is `GET /metrics` (the query string is not part of the key): `200`, the world's `metrics.txt`
  (the case's overrides applied), `Content-Type: text/plain; version=0.0.4`.
- A push is a `POST` or `PUT` of `/metrics/job/<job>` plus zero or more `/<label>/<value>` pairs, `<job>` a
  declared job: `200`, empty body, recorded, never applied.
- Anything else (another path, a `DELETE`, an undeclared job, an odd number of segments after the job): 404.
- A fault replaces one answer of its target (`metrics.txt` or `push`), the n-th such request (None: every one):
  `fail` closes the connection without an answer; `status` answers that HTTP status with an empty body.
"""

from __future__ import annotations

import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

CONTENT_TYPE = "text/plain; version=0.0.4"


def parse_push_path(path: str, jobs: list[str]) -> tuple[str, list[tuple[str, str]]] | None:
    """(job, grouping) of a push path, or None when the path is no push the world declares."""
    parts = path.split("/")
    if len(parts) < 4 or parts[:3] != ["", "metrics", "job"] or parts[3] not in jobs:
        return None
    rest = parts[4:]
    if len(rest) % 2 or any(not p for p in parts[3:]):
        return None
    return parts[3], list(zip(rest[::2], rest[1::2], strict=True))


class FakePushgateway:
    def __init__(self, metrics: str, jobs: list[str], faults: list[dict] | None = None) -> None:
        self.metrics = metrics.encode("utf-8")
        self.jobs = jobs
        self.faults = faults or []
        self.requests: list[dict] = []
        self._seen = {"metrics.txt": 0, "push": 0}
        self._lock = threading.Lock()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: object) -> None:  # silence
                pass

            def handle_any(self) -> None:
                fake._handle(self)

            do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = handle_any

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}"

    def start(self) -> FakePushgateway:
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)

    def _fault(self, target: str) -> dict | None:
        self._seen[target] += 1
        return next((f for f in self.faults if f["target"] == target and f["occurrence"] in (None, self._seen[target])), None)

    def _handle(self, h: BaseHTTPRequestHandler) -> None:
        split = urlsplit(h.path)
        length = int(h.headers.get("Content-Length") or 0)
        body = h.rfile.read(length).decode("utf-8", "replace") if length else ""
        record: dict = {"method": h.command, "path": split.path, "query": split.query, "body": body}
        push = parse_push_path(split.path, self.jobs) if h.command in ("POST", "PUT") else None
        with self._lock:
            if h.command == "GET" and split.path == "/metrics":
                fault = self._fault("metrics.txt")
                payload: bytes | None = self.metrics
            elif push is not None:
                record["job"], record["grouping"] = push[0], push[1]
                fault = self._fault("push")
                payload = b""
            else:
                record["unrecorded"] = True
                self.requests.append(record)
                self._reply(h, 404, b"", None)
                return
            self.requests.append(record)
        if fault is not None and fault["kind"] == "fail":
            h.close_connection = True
            h.connection.shutdown(socket.SHUT_RDWR)
            return
        if fault is not None and fault["kind"] == "status":
            self._reply(h, int(fault["status"]), b"", None)
            return
        self._reply(h, 200, payload or b"", CONTENT_TYPE if payload else None)

    @staticmethod
    def _reply(h: BaseHTTPRequestHandler, status: int, payload: bytes, ctype: str | None) -> None:
        h.send_response(status)
        if ctype:
            h.send_header("Content-Type", ctype)
        h.send_header("Content-Length", str(len(payload)))
        h.end_headers()
        if h.command != "HEAD":
            h.wfile.write(payload)
