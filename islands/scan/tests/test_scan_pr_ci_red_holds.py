"""The holds of the `ci-red` entry of SCAN-CLAUSE-PR (specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### Does a hold replace the ci-red entry's unit?`: the description cell is the case id verbatim,
every other header cell a parameter (tests/page.py). Each row's state is pull request #3557's recorded answers, the worker
App as its author, with the row's cells applied as value overrides, as the table's legend says.
"""

from __future__ import annotations

import sys

import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .test_scan_pr_changes_requested import LIST, PULL, REPO, SOURCE, WORKER, run_entry
from .test_scan_pr_ci_red import HEADS
from .test_scan_pr_unarmed_major import _index
from .world import World

QUESTION = "Does a hold replace the ci-red entry's unit?"
NAMES, ROWS = params(tables(SPECS / "scan-decision.md"), QUESTION)
ARGV = [sys.executable, "-m", "scan_island.scan.prs.ci_red", REPO]
COMMENTS = "api.issues.3557.comments@per_page=100.json"
OTHER_COMMENTS = "api.issues.3147.comments@per_page=100.json"
FAULTS = {"the pull read fails": PULL, "the issue read of #3491 fails": SOURCE, "the comments read fails": COMMENTS}


def build(labels, checks, body, source_issue, source_issue_labels, marker_comment, later_comment, fault) -> World:
    w = World("pr-board")
    i = _index(3557)
    runs = f"api.commits.{HEADS[3557]}.check-runs@per_page=100.json"
    w.set(LIST, (i, "author", "login"), WORKER)
    if labels != "as recorded":
        first = w.get(LIST, (i, "labels", 0))
        w.set(LIST, (i, "labels"), [{**first, "name": name} for name in ticks(labels)])
    if checks != "as recorded":
        assert checks == "`ci` failure", checks
        k = next(j for j, r in enumerate(w.get(runs, ("check_runs",))) if r["name"] == "ci")
        w.set(runs, ("check_runs", k, "conclusion"), "failure")
    if body != "as recorded":
        w.set(PULL, ("body",), ticks(body)[0])
    if source_issue != "as recorded":
        w.set(SOURCE, ("state",), source_issue)
    if source_issue_labels != "as recorded":
        first = w.get(SOURCE, ("labels", 0))
        w.set(SOURCE, ("labels",), [{**first, "name": name} for name in ticks(source_issue_labels)])
    if marker_comment != "none":
        w.add(COMMENTS, (), copy_of=0, source=OTHER_COMMENTS, changes={("body",): ticks(marker_comment)[0]})
    if later_comment != "none":
        kind = "Bot" if later_comment == "by a Bot" else "User"
        w.add(COMMENTS, (), copy_of=0, source=OTHER_COMMENTS, changes={("created_at",): "2026-11-08T11:00:00Z", ("user", "type"): kind, ("body",): "An answer."})
    if fault != "none":
        w.fault(FAULTS[fault], "fail")
    return w


def lists(live_workers, session_pods, pr_session_pods) -> dict:
    facts: dict = {"live_worker_pods": 0}
    for key, cell in (("live_workers", live_workers), ("session_pods", session_pods), ("pr_session_pods", pr_session_pods)):
        if cell != "absent":
            facts[key] = [] if cell == "empty" else [int(cell)]
    return facts


def hold_run(labels, checks, body, live_workers, session_pods, pr_session_pods, source_issue, source_issue_labels, marker_comment, later_comment, fault):
    w = build(labels, checks, body, source_issue, source_issue_labels, marker_comment, later_comment, fault)
    return run_entry(w, ARGV, lists(live_workers, session_pods, pr_session_pods))


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_ci_red_hold(
    world, labels, checks, body, live_workers, session_pods, pr_session_pods, source_issue, source_issue_labels, marker_comment, later_comment, fault, expected_line, expected_exit
):
    assert world == "pr-board"
    r = hold_run(labels, checks, body, live_workers, session_pods, pr_session_pods, source_issue, source_issue_labels, marker_comment, later_comment, fault)
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    assert not [c for c in r.calls if c["kind"] == "write"]
    if expected_line == "unreadable":
        assert r.stdout == ""
        lines = r.stderr.splitlines()
        assert len(lines) == 1 and lines[0].startswith("UNREADABLE: "), r.stderr
    elif expected_line == "none":
        assert r.stdout == "" and "UNREADABLE" not in r.stderr
    else:
        assert r.stdout == ticks(expected_line)[0] + "\n" and "UNREADABLE" not in r.stderr


def test_the_table_has_its_twentynine_rows():
    assert len(ROWS) == 29 and NAMES[0] == "world"
