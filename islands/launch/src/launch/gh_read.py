"""One GitHub read through the `gh` on PATH — LAUNCH-CARD-RUN, "The reads" (specs/card-run.md).

`gh_get(call)` runs `gh api --include <path>` for a call of the form `GET <path>` and answers
`(status, body)`: the status of the first line (`HTTP/2.0 404 Not Found` → 404) and the text after the
first empty line, whatever `gh` exits with — `gh` exits 1 on a 404 that is an answer. A call that prints
no status line, that cannot be started or that takes longer than `TIMEOUT` seconds got no answer, and
the read raises `ReadFailed`. `gh_get_linked` answers the text of the `Link` header too. `gh_get_any` is the
read of a body that is not JSON — a job's log — and adds `--allow-escape-sequences` after the path: without
it `gh` prints the status and the headers of a body that holds a terminal escape sequence, no body, and exits 1. `gh` carries the pod's own token, so none is on an argv or in a variable
here. The module sends no write: the method is GET and the call is the only argument but the fixed ones.

Standard library only; it parses at Python 3.11's grammar (the launcher pods' `python3`).
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from typing import Any

TIMEOUT = 10
_STATUS = re.compile(r"HTTP/[0-9.]+ ([0-9]{3})(?: |$)")


class ReadFailed(Exception):
    pass


def split_answer(text: str) -> tuple[int, str]:
    """`(status, body)` of the text `gh api --include` printed; raises `ReadFailed` for no status line."""
    lines = text.replace("\r\n", "\n").split("\n")
    found = _STATUS.match(lines[0]) if lines else None
    if found is None:
        raise ReadFailed("no status line")
    for i, line in enumerate(lines):
        if line == "":
            return int(found.group(1)), "\n".join(lines[i + 1:])
    return int(found.group(1)), ""


def link_header(text: str) -> str | None:
    """The text of the `Link` header of what `gh api --include` printed, or None where it carries none."""
    found = []
    for line in text.replace("\r\n", "\n").split("\n")[1:]:
        if line == "":
            break
        name, colon, value = line.partition(":")
        if colon and name.strip().lower() == "link":
            found.append(value.strip())
    return ", ".join(found) if found else None


def gh_get(call: str, timeout: float = TIMEOUT) -> tuple[int, str]:
    return split_answer(_printed(call, timeout))


def gh_get_any(call: str, timeout: float = TIMEOUT) -> tuple[int, str]:
    """`gh_get` of a body that may hold any bytes, a terminal escape sequence too."""
    return split_answer(_printed(call, timeout, any_bytes=True))


def gh_get_linked(call: str, timeout: float = TIMEOUT) -> tuple[int, str, str | None]:
    """`gh_get` with the answer's `Link` header: `(status, body, link)`."""
    text = _printed(call, timeout)
    return (*split_answer(text), link_header(text))


class GhOnce:
    """The reads of one run: a call is sent once, and every later asker is given what it answered — a call that got
    no answer too. `get` and `get_linked` answer as `gh_get` and `gh_get_linked` do."""

    def __init__(self) -> None:
        self._seen: dict[str, tuple[int, str, str | None] | ReadFailed] = {}

    def get_linked(self, call: str) -> tuple[int, str, str | None]:
        if call not in self._seen:
            try:
                self._seen[call] = gh_get_linked(call)
            except ReadFailed as exc:
                self._seen[call] = exc
        answer = self._seen[call]
        if isinstance(answer, ReadFailed):
            raise answer
        return answer

    def get(self, call: str) -> tuple[int, str]:
        status, body, _link = self.get_linked(call)
        return status, body

    def get_any(self, call: str) -> tuple[int, str]:
        """`get` as `gh_get_any` reads: its answer is kept apart from that of `get` for the same call."""
        key = "any " + call
        if key not in self._seen:
            try:
                self._seen[key] = (*gh_get_any(call), None)
            except ReadFailed as exc:
                self._seen[key] = exc
        answer = self._seen[key]
        if isinstance(answer, ReadFailed):
            raise answer
        return answer[0], answer[1]


def _printed(call: str, timeout: float, any_bytes: bool = False) -> str:
    verb, _, path = call.partition(" ")
    if verb != "GET" or not path.startswith("/"):
        raise ReadFailed("not a GET call: " + call)
    try:
        # a job log may hold any bytes; one that is not UTF-8 is replaced, not a read that failed
        argv = ["gh", "api", "--include", path, *(["--allow-escape-sequences"] if any_bytes else [])]
        done = subprocess.run(argv, capture_output=True, encoding="utf-8",
                              errors="replace", check=False, timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ReadFailed("gh did not answer: " + call) from exc
    return done.stdout


def json_reader(get: Callable[[str], tuple[int, str]] = gh_get) -> Callable[[str], Any]:
    """The `read(call)` of a REST call: the parsed JSON of a 200 answer; raises `ReadFailed` for any other."""
    def read(call: str) -> Any:
        status, body = get(call)
        if status != 200:
            raise ReadFailed(f"{call} answered {status}")
        try:
            return json.loads(body)
        except ValueError as exc:
            raise ReadFailed(f"{call} answered no JSON") from exc
    return read
