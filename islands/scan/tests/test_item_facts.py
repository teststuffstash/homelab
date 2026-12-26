"""The one-read reader of an issue's five facts (specs/github-grammar.md §SCAN-GH-ONE-BLOCK), rows read from the page.

Every row of the table "What does the reader print for an issue?" is one case: the description cell is the case
id verbatim, every other header cell a parameter whose value is the row's cell verbatim (tests/page.py). The cells
are decoded HERE into value overrides on the recorded world `goal-checkpoint` (tests/world.py); the reader runs as
a process against the island's fake `gh`, and the case asserts what the page's legend states: the one read issued,
no write, the facts line (keys in order) or the first words of the one line printed, and the exit code.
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
QUESTION = "What does the reader print for an issue?"
COMPONENT = [sys.executable, "-m", "scan_island.item_facts"]
WORLD = "goal-checkpoint"
KEYS = ["admission", "class", "budget", "state", "verdict"]

_PROBE = World(WORLD)
REPO = _PROBE.provenance["repo"]
ISSUE = _PROBE.provenance["items"][0]
ISSUE_READ = f"api.issues.{ISSUE}.json"
RECORDED = json.loads((_PROBE.dir / ISSUE_READ).read_text("utf-8"))
ARGS, ROWS = page_params(tables(PAGE), QUESTION)


def _labels(w: World, cell: str) -> None:
    """`agent/queued` → one copy of a recorded label per name, added to the recorded ones."""
    if cell == "—":
        return
    names = ticks(cell)
    if ", ".join(f"`{n}`" for n in names) != cell:
        raise ValueError(f"labels added cell {cell!r}: want backticked names, comma-separated")
    for n in names:
        w.add(ISSUE_READ, ("labels",), copy_of=0, changes={("name",): n})


def _body(w: World, cell: str) -> None:
    if cell == "—":
        return
    if m := re.fullmatch(r"the one line `([^`]+)`", cell):
        text = m[1]
    elif m := re.fullmatch(r"the two lines `([^`]+)` and `([^`]+)`", cell):
        text = f"{m[1]}\n{m[2]}"
    elif m := re.fullmatch(r"the recorded body with the line `([^`]+)` added inside its block", cell):
        lines = RECORDED["body"].split("\n")
        end = lines.index("---", 1)  # the block's closing fence
        text = "\n".join([*lines[:end], m[1], *lines[end:]])
    else:
        raise ValueError(f"body cell {cell!r}: no decoder")
    w.set(ISSUE_READ, ("body",), text)


def _fault(w: World, cell: str) -> None:
    if cell == "—":
        return
    if cell == "the issue read fails":
        w.fault(ISSUE_READ, "fail")
        return
    raise ValueError(f"fault cell {cell!r}: no decoder")


def _world(world_cell: str, labels_cell: str, body_cell: str, fault_cell: str) -> World:
    assert world_cell == WORLD, f"world cell {world_cell!r}: the page's World line names {WORLD}"
    w = World(WORLD)
    _labels(w, labels_cell)
    _body(w, body_cell)
    _fault(w, fault_cell)
    return w


def _expected(cell: str) -> object:
    [value] = ticks(cell)  # an expected cell is one backticked JSON value
    return json.loads(value)


@rule("SCAN-GH-ONE-BLOCK")
@pytest.mark.parametrize(ARGS, ROWS)
def test_item_facts(world, labels_added, body, fault, expected_admission, expected_class, expected_budget,
                    expected_state, expected_verdict, expected_exit):
    with allure.step(f"Given {world}: labels added {labels_added}; body {body}; fault {fault}"):
        w = _world(world, labels_added, body, fault)
    run = w.run([*COMPONENT, REPO, str(ISSUE)])
    # exactly one call, the issue read; never a write
    assert run.argvs == [["api", f"repos/{REPO}/issues/{ISSUE}"]]
    assert run.rc == int(expected_exit)
    lines = run.stdout.splitlines()
    assert len(lines) == 1, run.stdout
    if expected_exit == "0":
        facts = json.loads(lines[0])
        assert list(facts) == KEYS
        want = dict(zip(KEYS, map(_expected, (expected_admission, expected_class, expected_budget, expected_state, expected_verdict)), strict=True))
        assert facts == want
    else:
        first = {"3": "HELD", "4": "UNREADABLE"}[expected_exit]
        assert lines[0].startswith(f"{first}: {REPO}#{ISSUE} "), lines[0]
        assert expected_admission == "—"


@rule("SCAN-GH-ONE-BLOCK")
def test_absent_parser_is_unreadable_not_held(tmp_path):
    w = World(WORLD)
    run = w.run([*COMPONENT, REPO, str(ISSUE)], env={"SCAN_ISSUE_BODY": str(tmp_path / "missing.py")})
    assert run.rc == 4
    lines = run.stdout.splitlines()
    assert len(lines) == 1 and lines[0].startswith(f"UNREADABLE: {REPO}#{ISSUE} "), run.stdout
    assert "HELD" not in run.stdout
    assert run.argvs == [["api", f"repos/{REPO}/issues/{ISSUE}"]]
