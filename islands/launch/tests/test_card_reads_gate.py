"""Gate checks of the card's two reads — no rule() label."""

from __future__ import annotations

import ast
import base64
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

import test_card_reads_cases as cases
from launch import card_reads
from launch.card_reads import pin_reader

SRC = Path(card_reads.__file__)


def _answer(**kw):
    base = {"type": "file", "encoding": "base64", "content": base64.b64encode(b"x\n").decode()}
    return {**base, **kw}


def test_every_row_has_a_case_and_every_case_a_row() -> None:
    assert len(cases.ROWS) == 14
    params = cases.test_the_two_reads.pytestmark[0].args[1]
    assert [p.id for p in params] == [r.id for r in cases.ROWS]
    assert all(r["world"] == "homelab-snippets-pin" for r in cases.ROWS)


def test_the_read_asks_the_contents_call_and_decodes() -> None:
    asked = []

    def get(call):
        asked.append(call)
        return _answer()
    assert pin_reader(get, cases.REPO, cases.BASE)(cases.PIN) == "x\n"
    assert asked == [cases.CALL]


@pytest.mark.parametrize("answer", [
    {"type": "dir"}, _answer(type="symlink"), _answer(encoding="none"), {"type": "file", "encoding": "base64"},
    _answer(content="!!!not base64"), _answer(content=base64.b64encode(b"\xff\xfe").decode()), None, "text",
])
def test_an_answer_that_is_no_text_file_cannot_be_read(answer) -> None:
    with pytest.raises(OSError):
        pin_reader(lambda _c: answer, cases.REPO, cases.BASE)(cases.PIN)


def test_a_failing_get_of_any_kind_is_an_oserror() -> None:
    def get(_c):
        raise RuntimeError("boom")
    with pytest.raises(OSError):
        pin_reader(get, cases.REPO, cases.BASE)(cases.PIN)


def test_an_unreachable_registry_is_not_published() -> None:
    # port 9 on loopback refuses; no live address is reached
    assert card_reads.registry_manifest("http://127.0.0.1:9", timeout=1)("ghcr.io/a/b:v1") is None


def test_a_token_body_cut_partway_is_sent_again() -> None:
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args) -> None:
            pass

        def do_GET(self) -> None:
            seen.append("token")
            body = b'{"token": "stand-in-token"}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            # the first sending is closed after 12 of its bytes (HTTP/1.0: the connection ends here)
            self.wfile.write(body[:12] if len(seen) == 1 else body)

        def do_HEAD(self) -> None:
            seen.append("manifest")
            self.send_response(200)
            self.send_header("Docker-Content-Digest", "sha256:" + "a" * 64)
            self.end_headers()

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        manifest = card_reads.registry_manifest("http://127.0.0.1:" + str(srv.server_port))
        assert manifest("ghcr.io/a/b:v1") == "sha256:" + "a" * 64
    finally:
        srv.shutdown()
        srv.server_close()
    assert seen == ["token", "token", "manifest"]


def test_the_module_holds_stdlib_and_island_imports_only_and_parses_at_3_11() -> None:
    text = SRC.read_text(encoding="utf-8")
    tree = ast.parse(text, feature_version=(3, 11))
    import sys
    roots = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            roots.add((node.module or "").split(".")[0])
    assert roots <= set(sys.stdlib_module_names) | {"launch"}, roots
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            seg = ast.get_source_segment(text, node) or ""
            body = seg.lstrip("fFrR")
            quote = body[0]
            assert quote not in body[1:-1] and "\\" not in seg, seg
