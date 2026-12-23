"""The bound of the rounds of the `ci-red` entry of SCAN-CLAUSE-PR (specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### Does the bound of the rounds replace the ci-red entry's unit?`: the description cell is the case id
verbatim, every other header cell a parameter (tests/page.py). Each row is pull request #3557 with the row's comments read
filled with copies of #3147's one recorded comment, as the table's legend says.
"""

from __future__ import annotations

import re
import sys
from datetime import UTC, datetime, timedelta

import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .test_scan_pr_changes_requested import LIST, REPO, WORKER, run_entry
from .test_scan_pr_ci_red import HEADS
from .test_scan_pr_ci_red_holds import COMMENTS, OTHER_COMMENTS
from .test_scan_pr_unarmed_major import _index, assert_not_red
from .world import World

QUESTION = "Does the bound of the rounds replace the ci-red entry's unit?"
NAMES, ROWS = params(tables(SPECS / "scan-decision.md"), QUESTION)
ARGV = [sys.executable, "-m", "scan_island.scan.prs.ci_red", REPO]
START = datetime(2026, 11, 8, 10, 20, tzinfo=UTC)


def bodies(cell: str) -> list[str]:
    """The comment bodies the `comments` cell lists, oldest first."""
    out: list[str] = []
    for part in cell.split("; "):
        if part == "none":
            continue
        if m := re.fullmatch(r"(\d+) × stats", part):
            out += ["Agent run stats"] * int(m[1])
        elif m := re.fullmatch(r"summary with (\d+) events( and an arbitrate event)?", part):
            lines = ["<!-- agent-summary -->"]
            lines += [f"stats <!-- agent-event kind=stats ts=2026-11-08T12:0{i}:00Z -->" for i in range(1, int(m[1]) + 1)]
            if m[2]:
                lines.append("arbitrate <!-- agent-event kind=arbitrate ts=2026-11-08T13:00:00Z -->")
            out.append("\n".join(lines))
        elif part == "a stray event":
            out.append("<!-- agent-event kind=stats ts=2026-11-08T12:00:00Z -->")
        else:
            out.append(ticks(part)[0])
    return out


def build(checks, comments) -> World:
    w = World("pr-board")
    i = _index(3557)
    runs = f"api.commits.{HEADS[3557]}.check-runs@per_page=100.json"
    w.set(LIST, (i, "author", "login"), WORKER)
    if checks == "not red":
        assert_not_red(w, HEADS[3557])
    else:
        assert checks == "`ci` failure", checks
        k = next(j for j, r in enumerate(w.get(runs, ("check_runs",))) if r["name"] == "ci")
        w.set(runs, ("check_runs", k, "conclusion"), "failure")
    for k, body in enumerate(bodies(comments), start=1):
        at = (START + timedelta(minutes=k)).strftime("%Y-%m-%dT%H:%M:%SZ")
        w.add(COMMENTS, (), copy_of=0, source=OTHER_COMMENTS, changes={("body",): body, ("created_at",): at})
    return w


def lists(live_workers) -> dict:
    return {"live_worker_pods": 0, "live_workers": [] if live_workers == "empty" else [int(live_workers)], "session_pods": [], "pr_session_pods": []}


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_ci_red_rounds(world, checks, live_workers, comments, expected_line, expected_exit):
    assert world == "pr-board"
    r = run_entry(build(checks, comments), ARGV, lists(live_workers))
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    assert not [c for c in r.calls if c["kind"] == "write"]
    if expected_line == "none":
        assert r.stdout == "" and "UNREADABLE" not in r.stderr
    else:
        assert r.stdout == ticks(expected_line)[0] + "\n" and "UNREADABLE" not in r.stderr


def test_the_table_has_its_twelve_rows():
    assert len(ROWS) == 12 and NAMES[0] == "world"
