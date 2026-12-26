"""The footprint keys and the markers (specs/github-grammar.md §SCAN-GH-BODY, §SCAN-GH-MARKERS), rows read from the page.

Every row of the three tables is one case: the description cell is the case id verbatim, every other header cell a
parameter whose value is the row's cell verbatim (tests/page.py). The cells are decoded HERE into value overrides on
the recorded world `goal-checkpoint` (tests/world.py); the entry runs as a process against the island's fake `gh`, and
the case asserts the printed object, standard error and the exit code.
"""

from __future__ import annotations

import json
import re
import sys

import allure
import pytest

from .page import params as page_params
from .page import tables, ticks
from .rules import SPECS, rule
from .world import World

PAGE = SPECS / "github-grammar.md"
COMPONENT = [sys.executable, "-m", "scan_island.grammar"]
WORLD = "goal-checkpoint"
_PROBE = World(WORLD)
REPO = _PROBE.provenance["repo"]
TABLES = tables(PAGE)
BODY_ARGS, BODY_ROWS = page_params(TABLES, "What does the queued lane read from a body?")
MARK_ARGS, MARK_ROWS = page_params(TABLES, "Where does a `blocked-on:` marker count?")
FP_ARGS, FP_ROWS = page_params(TABLES, "Which state fingerprints does an item carry?")


def _world(cell: str) -> World:
    assert cell == WORLD, f"world cell {cell!r}: the page's World line names {WORLD}"
    return World(WORLD)


def _item(cell: str) -> int:
    assert re.fullmatch(r"#\d+", cell), cell
    return int(cell[1:])


# ---------------------------------------------------------------- SCAN-GH-BODY


def _body_text(block_cell: str, other_cell: str) -> str:
    lines: list[str] = []
    if block_cell != "none":
        lines = ticks(block_cell)
        if " twice" in block_cell:
            lines = lines * 2
    other = [] if other_cell == "—" else [ticks(other_cell)[0]]
    return "\n".join(["---", *lines, "---", ""] + other) if lines else "\n".join(other)


def _expected_keys(cell: str) -> dict:
    keys: dict = {"Touches": None, "Base": None, "Revert": None}
    for name, value, null in re.findall(r"`(Touches|Base|Revert)` = (?:`([^`]*)`|(null))", cell):
        keys[name] = None if null else value
    keys["exclusive"] = re.search(r"`exclusive` (true|false)", cell)[1] == "true"
    return keys


@rule("SCAN-GH-BODY")
@pytest.mark.parametrize(BODY_ARGS, BODY_ROWS)
def test_body(world, machine_block, other_body_lines, expected_read):
    issue = _PROBE.provenance["items"][0]
    ref = f"{REPO}#{issue}"
    with allure.step(f"Given {world}: block {machine_block}; other lines {other_body_lines}"):
        w = _world(world)
        w.set(f"api.issues.{issue}.json", ("body",), _body_text(machine_block, other_body_lines))
    run = w.run([*COMPONENT, "body", REPO, str(issue)])
    assert run.argvs == [["api", f"repos/{REPO}/issues/{issue}"]]
    exit_code = int(re.search(r"exit (\d)", expected_read)[1])
    assert run.rc == exit_code
    out = run.stdout.splitlines()
    if exit_code == 3:
        assert len(out) == 1 and out[0].startswith(f"HELD: {ref} "), run.stdout
        assert run.stderr == ""
        return
    assert len(out) == 1
    want = _expected_keys(expected_read)
    got = json.loads(out[0])
    assert list(got) == ["Touches", "Base", "Revert", "exclusive"]
    assert got == want
    if "standard error empty" in expected_read:
        assert run.stderr == ""
    else:
        [line] = [t for t in ticks(expected_read) if t.startswith(("LEGACY-GRAMMAR", "TOUCHES-MALFORMED"))]
        assert run.stderr.splitlines() == [line.replace("<ref>", ref)]


# ---------------------------------------------------------------- SCAN-GH-MARKERS


def _comments_file(item: int) -> str:
    return f"api.issues.{item}.comments@per_page=100.json"


def _newest_body(cell: str) -> str:
    """The newest comment's body, and (for the older-marker row) a marker on the comment before it, decoded from the cell."""
    if cell == "no such line" or cell.startswith("no such line;"):
        return "a ruling with no marker line"
    [text] = ticks(cell)
    if cell.startswith("first line"):
        return f"{text}\nthe rest of the ruling"
    if cell.startswith("third line"):
        return f"a ruling\nwith a second line\n{text}\nand a last line"
    if cell.startswith("a line"):
        return f"a ruling\n{text}"
    if cell.startswith("one line"):
        return text
    raise ValueError(f"comment cell {cell!r}: no decoder")


@rule("SCAN-GH-MARKERS")
@pytest.mark.parametrize(MARK_ARGS, MARK_ROWS)
def test_blocked_on(world, item, the_newest_comment_s_body, fault, expected_marker):
    n = _item(item)
    with allure.step(f"Given {world}: item {item}; newest comment {the_newest_comment_s_body}"):
        w = _world(world)
        file = _comments_file(n)
        newest = len(w.get(file, ())) - 1
        w.set(file, (newest, "body"), _newest_body(the_newest_comment_s_body))
        if the_newest_comment_s_body.startswith("no such line;"):
            [older] = ticks(the_newest_comment_s_body)
            w.set(file, (newest - 1, "body"), f"{older}\nthe older ruling")
        assert fault == "—" or fault.startswith("every `gh api graphql` call would fail")
    run = w.run([*COMPONENT, "markers", REPO, str(n)])
    assert run.rc == 0, run.stdout
    assert run.argvs == [["api", f"repos/{REPO}/issues/{n}/comments?per_page=100"]]  # no graphql call, no write
    got = json.loads(run.stdout)
    assert list(got) == ["blocked_on", "state_fp"]
    assert got["blocked_on"] == (None if expected_marker == "none" else ticks(expected_marker)[0])
    assert run.stderr == ""


@rule("SCAN-GH-MARKERS")
@pytest.mark.parametrize(FP_ARGS, FP_ROWS)
def test_state_fp(world, item, comments, expected_fingerprints):
    n = _item(item)
    with allure.step(f"Given {world}: item {item}; comments {comments}"):
        w = _world(world)
        if comments.startswith("as recorded, one comment's body"):
            assert "> 🤖 `state-fp:assembly-cr:00edca49844d`" in comments
            w.set(_comments_file(n), (0, "body"), "> 🤖 `state-fp:assembly-cr:00edca49844d` — a quote")
        else:
            assert comments == "as recorded (19 comments)"
    run = w.run([*COMPONENT, "markers", REPO, str(n)])
    assert run.rc == 0, run.stdout
    got = json.loads(run.stdout)["state_fp"]
    if expected_fingerprints == "none":
        want = []
    else:
        want = [dict(zip(("clause", "hash"), t.rsplit(":", 1), strict=True)) for t in ticks(expected_fingerprints)]
        assert int(re.match(r"(\d+),", expected_fingerprints)[1]) == len(want)
    assert got == want
    assert all(list(f) == ["clause", "hash"] for f in got)
