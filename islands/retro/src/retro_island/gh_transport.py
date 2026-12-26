"""The live transport of the island's GitHub requests — RETRO-ACCEPT-QUEUE (specs/findings.md), RETRO-HARVEST-RUN
(specs/harvest.md).

`get` and `send` are the two callables the port of `github_port.py` is given, and `patch` is the harvest command's
third; one `gh` run per call; any HTTP
status is an answer; no header is kept; never run by a test or `ci.sh` against the live surface.
"""

from __future__ import annotations

import json
import subprocess
import urllib.parse

from retro_island.record_github import Refused, split_answer


def _gh(argv: list[str], stdin: bytes | None) -> bytes:
    try:
        p = subprocess.run(["gh", *argv], input=stdin, capture_output=True, check=False, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return b""
    return p.stdout


def _answer(raw: bytes) -> tuple[int | None, str | None]:
    try:
        status, body = split_answer(raw)
        return status, body.decode("utf-8")
    except (Refused, UnicodeDecodeError):
        return None, None


def get(path: str, query: dict, run=_gh) -> tuple[int | None, str | None]:
    endpoint = path[1:] + ("?" + urllib.parse.urlencode(query) if query else "")
    return _answer(run(["api", "-i", endpoint], None))


def _write(method: str, path: str, payload: dict, run) -> tuple[int | None, str | None]:
    raw = run(
        ["api", "-i", "--method", method, path[1:], "--input", "-"],
        json.dumps(payload).encode("utf-8"),
    )
    return _answer(raw)


def send(path: str, payload: dict, run=_gh) -> tuple[int | None, str | None]:
    return _write("POST", path, payload, run)


def patch(path: str, payload: dict, run=_gh) -> tuple[int | None, str | None]:
    return _write("PATCH", path, payload, run)
