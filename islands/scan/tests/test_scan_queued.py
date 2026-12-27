"""SCAN-CLAUSE-QUEUED (specs/scan-decision.md): a queued issue's unit or dependency hold, over the recorded world `issue-board`.

One case per row of the page's two tables, id = the description cell verbatim; every other header cell is a parameter
read through tests/page.py and decoded here. #3887 is made the only queued issue of the recorded list (the label
`agent/queued` of #3877, #3882, #3883 and #3885 becomes `agent/blocked`); its list entry, issue read and dependency
read are overridden by value, a second blocker is a copy of the recorded one. The entry runs as a process.
"""

from __future__ import annotations

import json
import re
import sys

import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .world import World

TABLES = tables(SPECS / "scan-decision.md")
WORLD = "issue-board"
REPO = World(WORLD).provenance["repo"]
N = 3887
OTHERS = (3877, 3882, 3883, 3885)
ISSUE_READ = f"api.issues.{N}.json"
DEPS_READ = f"api.issues.{N}.dependencies.blocked_by@per_page=100.json"
COMPONENT = [sys.executable, "-m", "scan_island.scan.clauses.queued_dispatch", REPO]
UNIT = f"unit queued-dispatch|homelab|issue-{N}|build goal/x"
RECORDED = json.loads((World(WORLD).dir / "issue-list.json").read_text("utf-8"))
INDEX = {e["number"]: i for i, e in enumerate(RECORDED)}
ENTRY = INDEX[N]


def labelled(entry: dict, names: list[str]) -> list[dict]:
    template = entry["labels"][0]
    return [{**template, "name": n} for n in names]


def board(labels: list[str]) -> World:
    w = World(WORLD)
    for n in OTHERS:
        entry = RECORDED[INDEX[n]]
        w.set("issue-list.json", (INDEX[n], "labels"), labelled(entry, ["agent/blocked" if x["name"] == "agent/queued" else x["name"] for x in entry["labels"]]))
    w.set("issue-list.json", (ENTRY, "labels"), labelled(RECORDED[ENTRY], labels))
    return w


def body_of(block: list[str]) -> str:
    touches = [] if any(b.startswith("Touches:") for b in block) else ["Touches: islands/scan/x"]
    return "".join(f"{line}\n" for line in ["---", *touches, *block, "---"])


def run_entry(w: World, tmp_path):
    facts = tmp_path / "facts.json"
    facts.write_text(json.dumps({"live_workers": [], "session_pods": []}))
    return w.run([*COMPONENT, "--facts", str(facts)])


def parent_of(cell: str):
    if cell == "absent":
        return cell
    [value] = ticks(cell)
    return None if value == "null" else value


def check(run, expected_line: str, expected_exit: str, dependency_read: bool):
    assert run.rc == int(expected_exit), run.stderr
    lines = run.stdout.splitlines()
    if expected_line == "unreadable":
        assert lines == []
        assert [x for x in run.stderr.splitlines() if x.startswith(f"UNREADABLE: {REPO}#{N} ")], run.stderr
    elif expected_line == "none":
        assert lines == [] and "UNREADABLE" not in run.stderr
    else:
        assert lines == [expected_line] and "UNREADABLE" not in run.stderr
    assert any("dependencies/blocked_by" in " ".join(a) for a in run.argvs) is dependency_read


UNIT_ARGS, UNIT_ROWS = params(TABLES, "Does a queued issue become a dispatchable unit?")


@rule("SCAN-CLAUSE-QUEUED")
@pytest.mark.parametrize(UNIT_ARGS, UNIT_ROWS)
def test_does_a_queued_issue_become_a_dispatchable_unit(world, labels, block, parent_issue_url, expected_line, expected_exit, tmp_path):
    assert world == WORLD
    w = board(ticks(labels))
    w.set(ISSUE_READ, ("body",), body_of(ticks(block)))
    parent = parent_of(parent_issue_url)
    if parent == "absent":
        w.fault(ISSUE_READ, "absent", field=("parent_issue_url",))
    else:
        w.set(ISSUE_READ, ("parent_issue_url",), parent)
    w.set(ISSUE_READ, ("issue_dependencies_summary", "total_blocked_by"), 0)
    run = run_entry(w, tmp_path)
    line = ticks(expected_line)
    check(run, line[0] if line else expected_line, expected_exit, dependency_read=False)


DEP_ARGS, DEP_ROWS = params(TABLES, "Is a queued issue held by its dependencies?")


@rule("SCAN-CLAUSE-QUEUED")
@pytest.mark.parametrize(DEP_ARGS, DEP_ROWS)
def test_is_a_queued_issue_held_by_its_dependencies(world, total, blockers, fault, expected_dependency_read, expected_line, expected_exit, tmp_path):
    assert world == WORLD
    w = board(["agent/queued"])
    w.set(ISSUE_READ, ("body",), body_of(["Class: build", "Base: goal/x"]))
    w.set(ISSUE_READ, ("parent_issue_url",), None)
    if total != "not read":
        w.set(ISSUE_READ, ("issue_dependencies_summary", "total_blocked_by"), int(total))
    if blockers != "not read":
        found = re.findall(r"([\w.-]+/[\w.-]+)?#(\d+) `(\w+)` (\d+)", blockers)
        listed = [(f"https://api.github.com/repos/{other or REPO}", int(n), state, int(blocked)) for other, n, state, blocked in found]
        (u0, n0, s0, b0), *rest = listed
        w.set(DEPS_READ, (0, "number"), n0).set(DEPS_READ, (0, "state"), s0).set(DEPS_READ, (0, "issue_dependencies_summary", "blocked_by"), b0)
        w.set(DEPS_READ, (0, "repository_url"), u0)
        for url, n, state, blocked in rest:
            changes = {("repository_url",): url, ("number",): n, ("state",): state, ("issue_dependencies_summary", "blocked_by"): blocked}
            w.add(DEPS_READ, (), copy_of=0, changes=changes)
    if fault == "the dependency read fails":
        w.fault(DEPS_READ, "fail")
    elif fault == "the issue read fails":
        w.fault(ISSUE_READ, "fail")
    elif fault.startswith("the issue read answers without"):
        w.fault(ISSUE_READ, "absent", field=("issue_dependencies_summary",))
    else:
        assert fault == "none"
    run = run_entry(w, tmp_path)
    line = ticks(expected_line)
    check(run, UNIT if expected_line == "the unit" else line[0] if line else expected_line, expected_exit, expected_dependency_read == "yes")
