"""The 14 labelled LAUNCH-CARD-SPECS-PROCESS cases of "The two reads": id = the row's description cell.

The GitHub read is served from the recorded world `homelab-snippets-pin` by the strict reader; the
registry is a stand-in HTTP server on 127.0.0.1 — no case reaches a live address.
"""

from __future__ import annotations

import base64
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import allure
import pytest

from conftest import rule
from gh_worlds import load_gh_world
from launch.card_reads import ACCEPT, pin_reader, registry_manifest
from launch.specs_process import specs_process
from page import table_under

CONTEXT = Path(__file__).resolve().parent.parent / "specs" / "context.md"
ROWS = table_under("The two reads", page=CONTEXT)
CASES = {r.id: r for r in ROWS}
REPO = "teststuffstash/homelab"
BASE = "4906c99ceafc07312a01aa9b40f06fb1690cb921"
PIN = "gateway/scripts/lib/snippets.sh"
CALL = "GET /repos/" + REPO + "/contents/" + PIN + "?ref=" + BASE
SPECS = {"root": "gateway/specs", "tests": "gateway/tests"}
NAME = "teststuffstash/allure-behavior-snippets-process"
TOKEN_REQ = "GET /token?scope=repository:" + NAME + ":pull"
MANIFEST_REQ = "HEAD /v2/" + NAME + "/manifests/v0.6.9"
REQUESTS = {"token": TOKEN_REQ, "manifest": MANIFEST_REQ}
BEARER = "stand-in-token"


def _always(_touches: str, _roots: str) -> bool:
    return True


def _server(token: str, manifest: str):
    seen: list[str] = []
    tokens, manifests = token.split(" then "), manifest.split(" then ")

    def nth(answers: list[str], method: str) -> str:
        sending = sum(request.startswith(method + " ") for request in seen)
        return answers[min(sending, len(answers)) - 1]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args) -> None:
            pass

        def _reply(self, status: int, headers: dict[str, str], body: bytes = b"") -> None:
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def do_GET(self) -> None:
            seen.append("GET " + self.path)
            if urlsplit(self.path).path != "/token":
                return self._reply(404, {})
            answer = nth(tokens, "GET")
            if answer == "a token":
                return self._reply(200, {"Content-Type": "application/json"}, b'{"token": "' + BEARER.encode() + b'"}')
            self._reply(int(answer), {"Content-Type": "application/json"}, b'{"errors": []}')

        def do_HEAD(self) -> None:
            seen.append("HEAD " + self.path)
            accept = self.headers.get("Accept", "")
            if (self.headers.get("Authorization") != "Bearer " + BEARER
                    or any(t not in [a.strip() for a in accept.split(",")] for t in ACCEPT.split(", "))):
                return self._reply(406, {})
            answer = nth(manifests, "HEAD")
            if answer == "cut":
                self.close_connection = True
                return None
            if answer.startswith("200, sha256:"):
                return self._reply(200, {"Docker-Content-Digest": answer.removeprefix("200, ")})
            if answer == "200, no digest":
                return self._reply(200, {})
            if answer == "301":
                return self._reply(301, {"Location": self.path + "/"})
            self._reply(int(answer), {})

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, seen


def _get(contents: str):
    world = load_gh_world("homelab-snippets-pin")

    def get(call: str):
        if contents == "fails":
            raise OSError("no answer: " + call)
        answer = world.answer(call)
        if contents == "a list":
            return []
        if contents == "no SNIPPETS_WHEEL= line":
            return {**answer, "content": base64.b64encode(b"# no pin here\n").decode()}
        assert contents == "as recorded", contents
        return answer
    return get


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-CARD-SPECS-PROCESS"), id=i) for i in CASES])
def test_the_two_reads(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    srv, seen = _server(row["token"], row["manifest"])
    try:
        base_url = "http://127.0.0.1:" + str(srv.server_port)
        with allure.step("when the ride's reads are the island's, the registry a stand-in at " + base_url):
            result = specs_process(SPECS, "gateway/specs/x.md", _always, pin_reader(_get(row["contents"]), REPO, BASE),
                                   registry_manifest(base_url))
    finally:
        srv.shutdown()
        srv.server_close()
    want_digest = row["digest?"]
    with allure.step("then the state is " + row["specs_process?"] + " and the registry saw " + row["requests?"]):
        assert result.state == row["specs_process?"]
        if want_digest == "—":
            assert result.image is None
        else:
            assert result.image == "ghcr.io/" + NAME + ":v0.6.9@" + want_digest
        want = [] if row["requests?"] == "none" else [REQUESTS[x.strip()] for x in row["requests?"].split(",")]
        assert seen == want
