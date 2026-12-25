"""The stand-in registry of the image-volume cases: it records every request it receives and answers by the case."""

from __future__ import annotations

import json
import socket
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


@dataclass
class VolumeRegistry:
    token: int = 200  # the status of the token answer
    manifest: int = 200  # the status of the manifest answer
    digest: str | None = None  # the `Docker-Content-Digest` of a 200
    url: str = ""
    seen: list[tuple[str, str | None, str | None]] = field(default_factory=list)  # request, bearer, Accept

    @property
    def requests(self) -> list[str]:
        return [request for request, _, _ in self.seen]


def serve(reg: VolumeRegistry) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args) -> None:
            pass

        def _answer(self) -> None:
            reg.seen.append((self.command + " " + self.path, self.headers.get("Authorization"),
                             self.headers.get("Accept")))
            headers: dict[str, str] = {}
            body = b""
            if self.path.startswith("/token"):
                status = reg.token
                body = json.dumps({"token": "stand-in"} if status == 200 else {}).encode()
            else:
                status = reg.manifest
                if status == 200 and reg.digest:
                    headers["Docker-Content-Digest"] = reg.digest
                if status == 301:
                    headers["Location"] = self.path + "/"
            self.send_response(status)
            for key, value in headers.items():
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        do_GET = do_HEAD = _answer

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    reg.url = f"http://127.0.0.1:{server.server_address[1]}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def nothing_listens() -> str:
    """An address at which a connection is refused."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{sock.getsockname()[1]}"
