"""SCAN-CLAUSE-GOAL (specs/scan-decision.md): the harvest stage over the recorded world `goal-checkpoint`.

One case per row of `#### Which Goal does a merged PR's finding belong to?` that names the world `goal-checkpoint` (the table's circles and
homelab-278 rows are the old member's and are not run here): the description cell is the case id verbatim, every other header cell a
parameter. The stage runs as a process, `python -m scan_island.harvest teststuffstash/homelab`, the row's `unit` line on standard input.
Goal #3118 is open as recorded and #3119 is its recorded child; the `fault` cell replaces the answer of #3118's `sub_issues` read with an
empty list (as the worlds page lets a row fill or empty a list) and, for a refused link, answers the `add-sub-issue` write with its 403.
"""

from __future__ import annotations

import sys

import allure
import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .world import World

TABLES = tables(SPECS / "scan-decision.md")
WORLD = "goal-checkpoint"
REPO = World(WORLD).provenance["repo"]
STAGE = ["sh", "-c", 'exec "$@" < "$LINES"', "sh", sys.executable, "-m", "scan_island.harvest", REPO]
SUBS = "api.issues.3118.sub_issues.json"
QUESTION = "Which Goal does a merged PR's finding belong to?"
NAMES, ROWS = params(TABLES, QUESTION)
ROWS = [r for r in ROWS if r.values[0] == WORLD]
CREATED = 9001  # the number of the hand-written create-issue answer


def writes(r) -> list[str]:
    return [c["op"] for c in r.calls if c["kind"] == "write"]


@rule("SCAN-CLAUSE-GOAL")
@pytest.mark.parametrize(", ".join(NAMES), ROWS)
def test_the_harvest_stage(tmp_path, world, unit, lineage, fault, expected_expect):
    line = ticks(unit)[0]
    w = World(WORLD)
    if fault != "none":
        w._answer(SUBS).clear()  # the sub_issues read answers `[]`
        if "403" in fault:
            w.fault("add-sub-issue", "status", status=403)
    lines = tmp_path / "lines"
    lines.write_text(line + "\n")
    with allure.step(f"Given the unit {line!r} ({lineage}) and fault: {fault}"):
        pass
    with allure.step("When the harvest stage runs on the recorded world"):
        r = w.run(STAGE, env={"LINES": str(lines)})
    with allure.step(f"Then {expected_expect}"):
        assert r.rc == 0, r.stderr
        if fault == "none":
            assert writes(r) == []
            assert r.stderr == ""
        else:
            assert writes(r) == ["create-issue", "add-sub-issue"]
        out = r.stdout.splitlines()
        assert len(out) == 1 and out[0].startswith(line)
        tail = out[0][len(line):]
        if "bucket=3127" in expected_expect:
            assert tail == " goal=3118 bucket=3127" + ("" if line.startswith("unit goal-checkpoint") else " harvest=store")
        elif "bucket=<new>" in expected_expect:
            assert tail == f" goal=3118 bucket={CREATED} harvest=store"
            assert r.stderr == ""
        else:
            assert tail == " goal=3118 harvest=store"
            assert r.stderr.count("warning:") == 1 and "NOT linked" in r.stderr
