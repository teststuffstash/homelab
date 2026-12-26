"""The `ci-red` entry of SCAN-CLAUSE-PR (specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### What does the ci-red entry print for a pull request?`: the description cell is the case id
verbatim, every other header cell a parameter (tests/page.py). Each row's state is the recorded answers with the row's
cells applied as value overrides, as the table's legend says.
"""

from __future__ import annotations

import sys

import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .test_scan_pr_changes_requested import LIST, REPO, _heads, run_entry
from .test_scan_pr_unarmed_major import _index
from .world import World

QUESTION = "What does the ci-red entry print for a pull request?"
NAMES, ROWS = params(tables(SPECS / "scan-decision.md"), QUESTION)
ARGV = [sys.executable, "-m", "scan_island.scan.prs.ci_red", REPO]
HEADS = {3557: "3ea0cd4ca2aa08d666f3af3d230b5ec423497cc4", 3147: "dd452d85dc02f12d0fbfd5c794eeec51bbe96770"}


def build(pull_request, author, labels, review_decision, head, checks, fault) -> World:
    w = World("pr-board")
    n = int(pull_request.removeprefix("#"))
    i = _index(n)
    runs = f"api.commits.{HEADS[n]}.check-runs@per_page=100.json"
    statuses = f"api.commits.{HEADS[n]}.status.json"
    if author != "as recorded":
        w.set(LIST, (i, "author", "login"), ticks(author)[0])
    if labels != "as recorded":
        first = w.get(LIST, (_index(3557), "labels", 0))
        w.set(LIST, (i, "labels"), [{**first, "name": name} for name in ticks(labels)])
    if review_decision != "as recorded":
        w.set(LIST, (i, "reviewDecision"), ticks(review_decision)[0])
    if head != "as recorded":
        w.set(LIST, (i, "headRefName"), ticks(head)[0])
    for part in checks.split("; "):
        if part == "as recorded":
            continue
        name, value = ticks(part)[0], part.split("` ", 1)[1]
        if name == "approve / approve":
            assert part.endswith("in flight"), part
            k = next(j for j, r in enumerate(w.get(runs, ("check_runs",))) if r["name"] == name)
            w.set(runs, ("check_runs", k, "status"), "in_progress")
            w.set(runs, ("check_runs", k, "conclusion"), None)
        elif name == "ci":
            k = next(j for j, r in enumerate(w.get(runs, ("check_runs",))) if r["name"] == name)
            w.set(runs, ("check_runs", k, "conclusion"), value)
        else:
            k = next(j for j, s in enumerate(w.get(statuses, ("statuses",))) if s["context"] == name)
            w.set(statuses, ("statuses", k, "state"), value)
    if fault == "the check runs read fails":
        w.fault(runs, "fail")
    elif fault == "the status read fails":
        w.fault(statuses, "fail")
    elif fault == "the open list read fails":
        w.fault(LIST, "fail")
    elif fault == "the check runs read answers text that is not JSON":
        w.fault(runs, "non-json")
    elif fault == "the status read answers without `statuses`":
        w.fault(statuses, "absent", field=("statuses",))
    else:
        assert fault == "none", fault
    return w


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_ci_red_entry(world, pull_request, author, labels, review_decision, head, checks, fault, expected_line, expected_exit):
    assert world == "pr-board"
    r = run_entry(build(pull_request, author, labels, review_decision, head, checks, fault), ARGV)
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    if expected_line == "unreadable":
        assert r.stdout == ""
        lines = r.stderr.splitlines()
        assert len(lines) == 1 and lines[0].startswith("UNREADABLE: "), r.stderr
        if fault != "the open list read fails":
            assert lines[0].startswith(f"UNREADABLE: {REPO}#3557 "), r.stderr
    elif expected_line == "none":
        assert r.stdout == "" and "UNREADABLE" not in r.stderr
    else:
        assert r.stdout == ticks(expected_line)[0] + "\n" and "UNREADABLE" not in r.stderr


def test_the_table_has_its_twentyfive_rows():
    assert len(ROWS) == 25 and NAMES[0] == "world"


def test_an_out_of_scope_pull_request_makes_the_list_read_only():
    w = build("#3557", "as recorded", "as recorded", "as recorded", "as recorded", "`ci` failure", "none")
    assert len(_heads(run_entry(w, ARGV))) == 1


def test_a_pull_request_in_scope_makes_the_list_read_and_the_two_check_reads_first():
    w = build("#3557", "`app/homelab-agents-1234`", "as recorded", "as recorded", "as recorded", "`ci` failure", "none")
    oid = HEADS[3557]
    assert _heads(run_entry(w, ARGV))[1:3] == [f"api repos/{REPO}/commits/{oid}/check-runs?per_page=100", f"api repos/{REPO}/commits/{oid}/status"]  # the hold reads follow
