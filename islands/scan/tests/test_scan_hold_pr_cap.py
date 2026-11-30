"""SCAN-HOLD-TRANSIENT, the per-base PR cap (specs/scan-decision.md), over the recorded world `issue-board`.

One case per row of `Does the per-base PR cap hold?`; the description cell is the case id verbatim, every other
header cell a parameter read through tests/page.py and decoded here. Every recorded pull request is moved to the
base `recorded`, so the pull requests a row names are the only ones on their base; each is a copy of a recorded
armed or un-armed entry. The unit line reaches standard input by a shell redirect from a file the case wrote.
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
QUESTION = "Does the per-base PR cap hold?"
WORLD = "issue-board"
REPO = World(WORLD).provenance["repo"]
RECORDED = json.loads((World(WORLD).dir / "pr-list.json").read_text("utf-8"))
ARMED = next(i for i, p in enumerate(RECORDED) if p["autoMergeRequest"] is not None)
UNARMED = next(i for i, p in enumerate(RECORDED) if p["autoMergeRequest"] is None)
ARGV = ["sh", "-c", 'exec "$@" < "$UNITS"', "sh", sys.executable, "-m", "scan_island.scan.holds.pr_cap", REPO, "--default-branch", "master"]
NAMES, CASES = params(TABLES, QUESTION)
FIRST_NUMBER = 910000


def build(open_prs: str) -> World:
    """The world with every recorded PR on base `recorded`, plus the PRs the cell names."""
    w = World(WORLD)
    for i in range(len(RECORDED)):
        w.set("pr-list.json", (i, "baseRefName"), "recorded")
    n = FIRST_NUMBER
    if open_prs == "not read":
        w.fault("pr-list.json", "fail")
        return w
    for group in open_prs.split(";"):
        group = group.strip()
        count = int(re.match(r"(\d+) on", group)[1])
        base = ticks(group)[0]
        armed = "not armed" not in group
        decision = "APPROVED"
        if "REVIEW_REQUIRED" in group:
            decision = "REVIEW_REQUIRED"
        for _ in range(count):
            n += 1
            w.add(
                "pr-list.json",
                (),
                copy_of=ARMED if armed else UNARMED,
                changes={("number",): n, ("baseRefName",): base, ("reviewDecision",): decision},
            )
    return w


def run(w: World, tmp_path, unit_line: str, cap: str | None = None):
    units = tmp_path / "units.txt"
    units.write_text(unit_line)
    env = {"UNITS": str(units)}
    if cap is not None:
        env["REPO_PR_CAP"] = cap
    return w.run(ARGV, env=env)


UNIT = "unit {clause}|homelab|issue-3887|build {base}\n"


@rule("SCAN-HOLD-TRANSIENT")
@pytest.mark.parametrize(",".join(NAMES), [c.values for c in CASES], ids=[c.id for c in CASES])
def test_pr_cap(tmp_path, monkeypatch, world, open_prs, the_unit_s_clause, the_unit_s_base, repo_pr_cap, fault, expected_line, expected_exit):
    assert world == WORLD
    monkeypatch.delenv("REPO_PR_CAP", raising=False)
    w = build(open_prs)
    line = UNIT.format(clause=ticks(the_unit_s_clause)[0], base=ticks(the_unit_s_base)[0])
    r = run(w, tmp_path, line, None if repo_pr_cap == "unset" else repo_pr_cap)
    assert r.rc == int(expected_exit)
    if expected_line == "unreadable":
        assert r.stdout == ""
        assert r.stderr.startswith("UNREADABLE: ") and len(r.stderr.strip().splitlines()) == 1
    elif expected_line == "the unit":
        assert r.stdout == line
    else:
        assert r.stdout == ticks(expected_line)[0] + "\n"


def test_passes_other_lines_unchanged_in_order(tmp_path):
    lines = [
        "hold transient footprint-overlap teststuffstash/homelab#1 x",
        "unit queued-dispatch|homelab|issue-3887|build master",
        "unit c4c5-redispatch|homelab|issue-3888|build master",
        "not a unit line at all",
        "unit queued-dispatch|homelab|issue-3889|build goal/y",
    ]
    r = run(build("3 on `master`"), tmp_path, "\n".join(lines) + "\n")
    assert r.rc == 0
    assert r.stdout.splitlines() == [
        lines[0],
        f"hold transient pr-cap-per-base {REPO}#3887 base=master armed=3 cap=3",
        lines[2],
        lines[3],
        lines[4],
    ]


def test_missing_base_ref_name_is_unreadable(tmp_path):
    w = World(WORLD).fault("pr-list.json", "absent", field=(0, "baseRefName"))
    r = run(w, tmp_path, UNIT.format(clause="queued-dispatch", base="master"))
    assert r.rc == 4
    assert r.stdout == ""
    assert r.stderr.startswith("UNREADABLE: ") and "baseRefName" in r.stderr
