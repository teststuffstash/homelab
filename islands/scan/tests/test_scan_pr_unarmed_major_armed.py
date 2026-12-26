"""The armed bumps of the `unarmed-major` entry (SCAN-CLAUSE-PR, specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### Which armed pull requests does the unarmed-major entry take?`: the description cell is the case id
verbatim, every other header cell a parameter (tests/page.py). Each row's state is the recorded answers with the row's cells
applied as the table's legend says; #3557's comments read is recorded empty and is filled with copies of the one comment #3147's
comments read records. A time a cell gives as minutes before is taken from the machine's clock when the world is built.
"""

from __future__ import annotations

import time

import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .test_scan_pr_changes_requested import LIST, REPO, _heads, run_entry
from .test_scan_pr_unarmed_major import ARGV, _index, assert_not_red
from .world import World

QUESTION = "Which armed pull requests does the unarmed-major entry take?"
NAMES, ROWS = params(tables(SPECS / "scan-decision.md"), QUESTION)
STAMP = "%Y-%m-%dT%H:%M:%SZ"
VIEW = "pr-view-3557.commits.json"
HEADS = {3557: "3ea0cd4ca2aa08d666f3af3d230b5ec423497cc4", 3147: "dd452d85dc02f12d0fbfd5c794eeec51bbe96770"}


def _files(n: int) -> tuple[str, str]:
    return f"api.commits.{HEADS[n]}.check-runs@per_page=100.json", f"api.commits.{HEADS[n]}.status.json"


def _comments(n: int) -> str:
    return f"api.issues.{n}.comments@per_page=100.json"


def _fill(w: World, n: int, changes: dict) -> None:
    w.add(_comments(n), (), copy_of=0, source=_comments(3147), changes=changes)


def _ago(seconds: int) -> str:
    return time.strftime(STAMP, time.gmtime(time.time() - seconds))


def build(pull_request, labels, review_decision, checks, comments, arming_or_commit, fault) -> World:
    w = World("pr-board")
    n = int(pull_request.removeprefix("#"))
    i = _index(n)
    first = w.get(LIST, (_index(3557), "labels", 0))
    w.set(LIST, (i, "labels"), [{**first, "name": name} for name in ticks(labels)])
    if review_decision != "as recorded":
        w.set(LIST, (i, "reviewDecision"), ticks(review_decision)[0])
    runs, statuses = _files(n)
    not_red = checks.endswith(", not red")
    for part in checks.removesuffix(", not red").split("; "):
        if part == "as recorded":
            continue
        name, value = ticks(part)[0], (ticks(part) + [None])[1]
        if part == "`ci` completed 1 hour before":
            k = next(j for j, r in enumerate(w.get(runs, ("check_runs",))) if r["name"] == name)
            w.set(runs, ("check_runs", k, "completed_at"), _ago(3600))
        elif name == "approve / approve":
            assert part.endswith("in flight, 3 minutes before"), part
            k = next(j for j, r in enumerate(w.get(runs, ("check_runs",))) if r["name"] == name)
            w.set(runs, ("check_runs", k, "status"), "in_progress")
            w.set(runs, ("check_runs", k, "conclusion"), None)
            w.set(runs, ("check_runs", k, "started_at"), time.strftime(STAMP, time.gmtime(time.time() - 180)))
        elif name == "ci":
            k = next(j for j, r in enumerate(w.get(runs, ("check_runs",))) if r["name"] == name)
            w.set(runs, ("check_runs", k, "conclusion"), value)
        else:
            k = next(j for j, s in enumerate(w.get(statuses, ("statuses",))) if s["context"] == name)
            w.set(statuses, ("statuses", k, "state"), value)
    if not_red:
        assert_not_red(w, HEADS[n])
    if comments == "five rides":
        for j in range(1, 6):
            body = f"🤖 `state-fp:unarmed-major:00000000000{j}` — dispatching an `unarmed-major` unit"
            _fill(w, n, {("created_at",): f"2026-11-09T0{j}:00:00Z", ("body",): body})
    elif comments == "a blocked-on: human marker":
        _fill(w, n, {("created_at",): "2026-11-08T10:20:17Z", ("body",): "blocked-on: human"})
    elif comments == "a comment 1 hour before":
        _fill(w, n, {("created_at",): _ago(3600)})
    else:
        assert comments == "as recorded", comments
    if arming_or_commit.removesuffix(", not stale") == "armed 1 hour before":
        w.set(LIST, (i, "autoMergeRequest", "enabledAt"), _ago(3600))
        if arming_or_commit.endswith(", not stale"):
            assert w.get(LIST, (i, "autoMergeRequest", "enabledAt")) > _ago(86400)
    elif arming_or_commit == "commit 1 hour before":
        last = len(w.get(VIEW, ("commits",))) - 1
        w.set(VIEW, ("commits", last, "committedDate"), _ago(3600))
    else:
        assert arming_or_commit == "as recorded", arming_or_commit
    if fault == "the check runs read fails":
        w.fault(runs, "fail")
    elif fault == "the PR view of `commits` fails":
        w.fault(VIEW, "fail")
    elif fault == "the comments read fails":
        w.fault(_comments(n), "fail")
    else:
        assert fault == "none", fault
    return w


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_armed_bumps(world, pull_request, labels, review_decision, checks, comments, arming_or_commit, fault, expected_line, expected_exit):
    assert world == "pr-board"
    r = run_entry(build(pull_request, labels, review_decision, checks, comments, arming_or_commit, fault), ARGV)
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    if expected_line == "unreadable":
        assert r.stdout == ""
        lines = r.stderr.splitlines()
        assert len(lines) == 1 and lines[0].startswith(f"UNREADABLE: {REPO}#3557 "), r.stderr
    elif expected_line == "none":
        assert r.stdout == "" and "UNREADABLE" not in r.stderr
    else:
        assert r.stdout == ticks(expected_line)[0] + "\n" and "UNREADABLE" not in r.stderr


def _row(description: str):
    return run_entry(build(*next(p for p in ROWS if p.id == description).values[1:8]), ARGV)


def test_the_table_has_its_twentynine_rows():
    assert len(ROWS) == 29 and NAMES[0] == "world"


def test_a_green_armed_bump_costs_the_two_check_reads_and_no_comments_read():
    oid = HEADS[3557]
    assert _heads(_row("⚖ green-with-a-marker-no-line"))[1:] == [
        f"api repos/{REPO}/commits/{oid}/check-runs?per_page=100",
        f"api repos/{REPO}/commits/{oid}/status",
    ]


def test_a_red_armed_bump_reads_the_checks_before_the_comments_and_each_once():
    oid = HEADS[3557]
    assert _heads(_row("⚖ red-head-in-flight-settling"))[1:] == [
        f"api repos/{REPO}/commits/{oid}/check-runs?per_page=100",
        f"api repos/{REPO}/commits/{oid}/status",
        f"api repos/{REPO}/issues/3557/comments?per_page=100",
    ]


def test_an_armed_bump_out_of_scope_makes_no_read_but_the_list():
    assert len(_heads(_row("armed-major-not-taken"))) == 1
    assert len(_heads(_row("arbitrate-label-left-out"))) == 1


def _reads(description: str) -> list[str]:
    return _heads(_row(description))[1:]


def test_a_stale_bump_reads_checks_then_commits_then_comments_each_once():
    oid = HEADS[3557]
    assert _reads("⚖ automerge-stale-taken") == [
        f"api repos/{REPO}/commits/{oid}/check-runs?per_page=100",
        f"api repos/{REPO}/commits/{oid}/status",
        f"pr view 3557 --repo {REPO} --json commits",
        f"api repos/{REPO}/issues/3557/comments?per_page=100",
    ]


def test_a_bump_armed_today_makes_neither_the_commits_nor_the_comments_read():
    assert len(_reads("⚖ automerge-armed-today-not-stale")) == 2
    assert len(_reads("⚖ automerge-check-today-not-stale")) == 2


def test_a_bump_with_a_commit_today_makes_no_comments_read():
    assert _reads("⚖ automerge-commit-today-not-stale")[-1] == f"pr view 3557 --repo {REPO} --json commits"


def test_a_green_deps_review_bump_makes_no_stale_read():
    assert len(_reads("⚖ deps-review-green")) == 2
