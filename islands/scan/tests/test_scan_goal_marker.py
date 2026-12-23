"""SCAN-CLAUSE-DEBOUNCE, SCAN-CLAUSE-GOAL (specs/scan-decision.md): the marker stage's (b) and (c) markers of a spawned `goal-checkpoint` unit.

One case per row of `#### Does an unchanged condition re-emit?` whose description names a Goal marker (`goal-b-*`, `goal-c-*`, `due-without-spawn`): the
description cell is the case id verbatim, every other header cell a parameter (tests/page.py) decoded HERE into value overrides on the recorded world
the row names. The stage runs as a process, `python -m scan_island.scan.prs.conflict_marker teststuffstash/homelab`, the row's lines on its standard
input. `goal-checkpoint` rows: A is #3270 as tests/test_scan_assembly.py derives it, open and REVIEW_REQUIRED, the assembly pull request of Goal #3118.
`goal-tree` rows: Goal #4884 with two open members, #4888 (`agent/in-progress`) and one unruled and unlabelled, as tests/test_scan_goal_lane.py builds its tree.
"""

from __future__ import annotations

import hashlib
import re
import sys

import allure
import pytest

from .page import tables
from .rules import SPECS, rule
from .test_scan_assembly import COMMENTS as A_COMMENTS
from .test_scan_assembly import DEBOUNCE, N, derived
from .test_scan_goal_lane import G, Tree, members_hash
from .world import World

REPO = "teststuffstash/homelab"
GOAL = 3118
STAGE = ["sh", "-c", 'exec "$@" < "$LINES"', "sh", sys.executable, "-m", "scan_island.scan.prs.conflict_marker", REPO]
PREFIXES = ("goal-b", "goal-c", "due-")
[(HEADER, ROWS)] = [(h, [r for r in rows if r[0].removeprefix("⚖ ").startswith(PREFIXES)]) for q, h, rows in tables(SPECS / "scan-decision.md") if q == DEBOUNCE and h[0] == "description" and any(r[0].removeprefix("⚖ ").startswith(PREFIXES) for r in rows)]
PARAMS = [pytest.param(*r[1:], id=r[0]) for r in ROWS]


def b_hash() -> str:
    return hashlib.sha256(f"pr={N}".encode()).hexdigest()[:12]


def due(reasons: str, goal: int) -> str:
    done = 1 if reasons.startswith("findings") else 6
    return f"report goal-checkpoint-due {REPO}#{goal} {reasons}; store 6 total / {done} dispositioned"


def stdin(cell: str) -> list[str]:
    """The standard input a cell names: `due(<reasons>)` for #<g> and the spawn line, in the order the cell gives them."""
    lines: list[str] = []
    for m in re.finditer(r"`due\((.+?)\)` for #([0-9]+)|`(spawn [^`]+)`", cell):
        lines.append(due(m[1], int(m[2])) if m[1] else m[3])
    return lines


def build(world: str, state: str) -> World:
    w = World(world)
    if world == "goal-tree":
        Tree(w).the_tree(counted_open=True)
        Tree(w).add(9001, "an unruled member 9001", "OPEN")
        if "the create is refused" in state:
            w.fault("create-comment", "status", status=403)
        return w
    derived(w)
    if "A carries the (b) marker" in state:
        n = len(w.get(A_COMMENTS, ()))
        w.add(A_COMMENTS, (), copy_of=0, changes={("body",): f"🤖 `state-fp:goal-checkpoint-b:{b_hash()}` — the (b) marker of #{N}"})
        assert len(w.get(A_COMMENTS, ())) == n + 1
    return w


def first_line(call: dict) -> str:
    [body] = [a.removeprefix("body=") for a in call["argv"] if a.startswith("body=")]
    return body.split("\n")[0]


@rule("SCAN-CLAUSE-DEBOUNCE")
@pytest.mark.parametrize(", ".join(["world", "state_since_last_marker", "expected_expect"]), PARAMS)
def test_the_goal_markers(tmp_path, world, state_since_last_marker, expected_expect):
    state = state_since_last_marker
    if state.startswith("as `⚖ goal-b-marked`, the input's first line"):
        state += " " + "`due(findings 5 undispositioned)` for #3118, `spawn goal-checkpoint|homelab|issue-3118 goal/x`"
    elif state.startswith("as `⚖ goal-b-marked`") or state.startswith("as `⚖ goal-c-marked`"):
        state += " `due(child-set complete pre-launch)` for #3118, `spawn goal-checkpoint|homelab|issue-3118 goal/x`" if "goal-b" in state else " `due(members 1 undispositioned)` for #4884, `spawn goal-checkpoint|homelab|issue-4884 goal/x`"
    lines = stdin(state)
    w = build(world, state)
    f = tmp_path / "lines.txt"
    f.write_text("\n".join(lines) + "\n")
    with allure.step(f"Given {world}, standard input {lines!r}"):
        pass
    with allure.step("When the marker stage runs"):
        r = w.run(STAGE, env={"LINES": str(f)})
    writes = [c for c in r.calls if c["kind"] == "write"]
    with allure.step(f"Then it answers {expected_expect}"):
        assert r.rc == 0, r.stderr
        if expected_expect == "no write, no line":
            assert writes == [] and r.stdout == "" and r.stderr == ""
            return
        [write] = writes
        assert write["op"] == "create-comment"
        marker = first_line(write)
        if "goal-checkpoint-b" in expected_expect:
            assert f"repos/{REPO}/issues/{N}/comments" in write["argv"]
            assert marker.startswith(f"🤖 `state-fp:goal-checkpoint-b:{b_hash()}`")
            assert r.stdout == f"report goal-checkpoint-b-marked {REPO}#{N} {b_hash()}\n" and r.stderr == ""
            return
        digest = members_hash([9001])
        assert f"repos/{REPO}/issues/{G}/comments" in write["argv"]
        assert marker.startswith(f"🤖 `state-fp:goal-checkpoint-c:{digest}`")
        if "refused" in state:
            assert r.stdout == f"report goal-checkpoint-c-unmarked {REPO}#{G}\n"
            assert len(r.stderr.splitlines()) == 1 and r.stderr.startswith("conflict-marker[")
        else:
            assert r.stdout == f"report goal-checkpoint-c-marked {REPO}#{G} {digest}\n" and r.stderr == ""
