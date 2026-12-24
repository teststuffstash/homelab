"""Gate checks of the card run's cases — carry no rule() label."""

from __future__ import annotations

import ast
import io
import json
import sys
import tokenize
from pathlib import Path

import pytest
from card_run_support import ISLAND, PAGE, SCHEMA
from test_card_run_cases import NONE, SAYS, WHICH

from conftest import rule_pages
from launch.arm import ride_arming
from launch.gh_read import ReadFailed, split_answer
from launch.ride_card import Dispatch, ride_card

SRC = ISLAND / "src" / "launch"
ENTRY = "card_run"


def test_every_page_row_has_a_case() -> None:
    assert (len(WHICH), len(NONE), len(SAYS)) == (13, 7, 6)


def test_the_requirement_is_on_the_page_and_in_the_schema() -> None:
    assert rule_pages()["LAUNCH-CARD-RUN"] == "card-run"
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert {r for reqs in schema["x-requirements"].values() for r in reqs} == {"LAUNCH-CARD-RUN"}
    for path in schema["x-requirements"]:
        assert path.removeprefix("/properties/") in schema["properties"], path
    assert '--8<-- "LAUNCH-CARD-RUN.md"' in PAGE.read_text(encoding="utf-8")


def _closure() -> dict[str, Path]:
    """The island modules the command runs: card_run and every `launch.` module it imports, transitively."""
    todo, seen = [ENTRY], {}
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen[name] = SRC / (name + ".py")
        tree = ast.parse(seen[name].read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level == 0 and (node.module or "").startswith("launch."):
                todo.append(node.module.split(".")[1])
    return seen


def _fstrings(text: str) -> tuple[list[str], list[str]]:
    """The source of each f-string literal (an implicit concatenation is several), and each token inside a
    replacement field that holds a backslash."""
    lines = text.splitlines(keepends=True)

    def at(pos: tuple[int, int]) -> int:
        return sum(len(x) for x in lines[:pos[0] - 1]) + pos[1]

    out, starts, slashed = [], [], []
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if starts and tok.type not in (tokenize.FSTRING_START, tokenize.FSTRING_MIDDLE, tokenize.FSTRING_END):
            if "\\" in tok.string:
                slashed.append(tok.string)
        if tok.type == tokenize.FSTRING_START:
            starts.append(tok.start)
        elif tok.type == tokenize.FSTRING_END:
            begin = starts.pop()
            if not starts:
                out.append(text[at(begin):at(tok.end)])
    return out, slashed


def test_the_command_runs_modules_the_pods_python_parses() -> None:
    modules = _closure()
    assert {"card_run", "claim_read", "gh_read", "ride_card", "card_reads"} <= set(modules)
    for name, path in modules.items():
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text, feature_version=(3, 11))
        roots = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                roots.add((node.module or "").split(".")[0])
        assert roots <= set(sys.stdlib_module_names) | {"launch"}, (name, roots)
        segments, slashed = _fstrings(text)
        assert slashed == [], (name, slashed)
        for seg in segments:
            body = seg.lstrip("fFrR")
            quote = body[0]
            assert quote not in body[1:-1] or body[:3] == quote * 3, (name, seg)


def test_a_status_line_and_the_first_empty_line_split_the_answer() -> None:
    assert split_answer("HTTP/2.0 404 Not Found\r\nA: b\r\n\r\n{\"x\": 1}\n\n2") == (404, '{"x": 1}\n\n2')
    assert split_answer("HTTP/1.1 200\nA: b\n\n") == (200, "")
    for text in ("", "{}", "A: b\n\n{}"):
        with pytest.raises(ReadFailed):
            split_answer(text)


def test_the_ride_takes_its_repo_from_the_dispatch() -> None:
    asked: list[str] = []

    def read_parent(call: str):
        asked.append(call)
        return None

    def parse(_key: str, _ref: str, _body: str):
        return 0, "", ""

    result = ride_card(Dispatch(task="issue-7", repo="teststuffstash/circles", preflight=False),
                       {"GW_HARNESS": "claude", "GW_MODEL": "m"}, lambda *_: False, lambda _r: False,
                       read_parent, parse=parse)
    assert not isinstance(result, tuple)
    assert asked == ["GET /repos/teststuffstash/circles/issues/7/parent"]
    prs: list[str] = []
    ride_arming("teststuffstash/circles", None, "", "fix", False, 0, "fix/x", lambda c: prs.append(c) or [])
    assert prs == ["GET /repos/teststuffstash/circles/pulls?state=open&per_page=100"]
