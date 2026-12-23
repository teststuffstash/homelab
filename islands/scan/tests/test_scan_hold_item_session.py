"""SCAN-HOLD-TRANSIENT, the item-session hold (specs/scan-decision.md), over the recorded world `issue-board`.

One case per row of `Does an item session in flight hold?`; the description cell is the case id verbatim, every
other header cell a parameter read through tests/page.py and decoded here. The unit line reaches standard input
by a shell redirect from a file the case wrote; the facts file is written to the case's temp directory.
"""

from __future__ import annotations

import json
import sys

import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .world import World

TABLES = tables(SPECS / "scan-decision.md")
QUESTION = "Does an item session in flight hold?"
WORLD = "issue-board"
REPO = World(WORLD).provenance["repo"]
MODULE = "scan_island.scan.holds.item_session"
NAMES, CASES = params(TABLES, QUESTION)
UNIT = "unit {clause}|homelab|issue-3887|{cls} goal/x\n"


def run(tmp_path, stdin: str, facts: object | None = "missing"):
    """Run the entry; `facts` is a dict (written as JSON), a str (written raw), or None (no file)."""
    units = tmp_path / "units.txt"
    units.write_text(stdin)
    path = tmp_path / "facts.json"
    if isinstance(facts, dict):
        path.write_text(json.dumps(facts))
    elif isinstance(facts, str) and facts != "missing":
        path.write_text(facts)
    argv = ["sh", "-c", 'exec "$@" < "$UNITS"', "sh", sys.executable, "-m", MODULE, REPO, "--facts", str(path)]
    return World(WORLD).run(argv, env={"UNITS": str(units)})


def numbers(cell: str) -> list[int]:
    return [] if cell in ("empty", "absent") else [int(x) for x in cell.split(",")]


def facts_of(session_pods: str, live_workers: str, pr_session_pods: str = "empty") -> dict:
    facts = {"live_workers": numbers(live_workers), "session_pods": numbers(session_pods), "pr_session_pods": numbers(pr_session_pods)}
    if session_pods == "absent":
        del facts["session_pods"]
    if live_workers == "absent":
        del facts["live_workers"]
    return facts


@rule("SCAN-HOLD-TRANSIENT")
@pytest.mark.parametrize(",".join(NAMES), [c.values for c in CASES], ids=[c.id for c in CASES])
def test_item_session(tmp_path, world, the_unit_s_clause, the_unit_s_class, session_pods, live_workers, expected_line, expected_gh_calls, expected_exit):
    assert world == WORLD
    line = UNIT.format(clause=ticks(the_unit_s_clause)[0], cls=ticks(the_unit_s_class)[0])
    r = run(tmp_path, line, facts_of(session_pods, live_workers))
    assert r.rc == int(expected_exit)
    assert len(r.argvs) == int(expected_gh_calls)
    if expected_line == "unreadable":
        assert r.stdout == ""
        assert r.stderr.startswith("UNREADABLE: ") and len(r.stderr.strip().splitlines()) == 1
    elif expected_line == "the unit":
        assert r.stdout == line
    else:
        assert expected_line == "held"
        assert r.stdout == f"hold transient item-session-in-flight {REPO}#3887\n"


FACTS = {"live_workers": [], "session_pods": [3887], "pr_session_pods": []}


def test_other_lines_pass_unchanged_in_order(tmp_path):
    lines = [
        "hold transient footprint-overlap teststuffstash/homelab#1 x",
        "unit queued-dispatch|homelab|issue-3887|build master",
        "unit c4c5-redispatch|homelab|issue-3887|build master",
        "unit queued-dispatch|homelab|issue-3888|build master",
        "not a unit line at all",
    ]
    r = run(tmp_path, "\n".join(lines) + "\n", FACTS)
    assert r.rc == 0
    assert r.stdout.splitlines() == [lines[0], f"hold transient item-session-in-flight {REPO}#3887", lines[2], lines[3], lines[4]]


def test_five_field_unit_is_held(tmp_path):
    r = run(tmp_path, "unit queued-dispatch|homelab|issue-3887|build|3879 goal/x\n", FACTS)
    assert r.rc == 0
    assert r.stdout == f"hold transient item-session-in-flight {REPO}#3887\n"


@pytest.mark.parametrize(
    "facts",
    [None, "not json {", {"session_pods": [3887], "pr_session_pods": []}, {"live_workers": [], "session_pods": [3887]}],
    ids=["missing-file", "not-json", "without-live-workers", "without-pr-session-pods"],
)
def test_unreadable_facts(tmp_path, facts):
    r = run(tmp_path, UNIT.format(clause="queued-dispatch", cls="build"), facts)
    assert r.rc == 4
    assert r.stdout == ""
    assert r.stderr.startswith("UNREADABLE: ")


NAMES2, CASES2 = params(TABLES, "Does an item session hold a closing or a goal unit?")


@rule("SCAN-HOLD-TRANSIENT")
@pytest.mark.parametrize(",".join(NAMES2), [c.values for c in CASES2], ids=[c.id for c in CASES2])
def test_item_session_holds_a_closing_or_a_goal_unit(tmp_path, world, unit, session_pods, pr_session_pods, expected_line, expected_exit):
    assert world == WORLD
    names, _, token = unit.partition(", token ")
    line = f"unit {ticks(names)[0]} master" + (f" {ticks(token)[0]}" if token else "") + "\n"
    r = run(tmp_path, line, facts_of(session_pods, "empty", pr_session_pods))
    assert r.rc == int(expected_exit), r.stderr
    assert r.stdout == (line if expected_line == "the unit" else f"hold transient item-session-in-flight {REPO}#3887\n")
    assert len(r.argvs) == 0
