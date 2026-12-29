"""The `unarmed-major` entry of SCAN-CLAUSE-PR (specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### What does the unarmed-major entry print for a pull request?`: the description cell is the
case id verbatim, every other header cell a parameter (tests/page.py). Each row's state is the recorded answers with
the row's cells applied as value overrides to the pull request its `pull request` cell names, as the table's legend says.
"""

from __future__ import annotations

import json
import sys

import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .test_scan_pr_changes_requested import LIST, REPO, _heads, run_entry
from .world import WORLDS, World

QUESTION = "What does the unarmed-major entry print for a pull request?"
NAMES, ROWS = params(tables(SPECS / "scan-decision.md"), QUESTION)
ARGV = [sys.executable, "-m", "scan_island.scan.prs.unarmed_major", REPO]
COMMENTS = "api.issues.3147.comments@per_page=100.json"
FAULTS = {"the open list read fails": LIST, "the comments read fails": COMMENTS}
RULING = "<!-- agent-summary -->\n- `{ts}` · ruling <!-- agent-event kind=arbitrate ts={ts} -->"


def _index(number: int) -> int:
    board = json.loads((WORLDS / "pr-board" / LIST).read_text("utf-8"))
    return next(i for i, pr in enumerate(board) if pr["number"] == number)


def assert_not_red(w: World, head: str) -> None:
    """A `checks` cell's `not red`: the world's two check reads of `head` hold checks, and none of them is red as the page defines red."""
    runs = [r["conclusion"] for r in w.get(f"api.commits.{head}.check-runs@per_page=100.json", ("check_runs",))]
    states = [s["state"] for s in w.get(f"api.commits.{head}.status.json", ("statuses",))]
    assert runs and states, (runs, states)
    assert not {"failure", "timed_out"} & set(runs) and not {"failure", "error"} & set(states), (runs, states)


def _rides(w: World, clause: str = "unarmed-major", count: int = 5) -> None:
    for j in range(1, count + 1):
        body = f"🤖 `state-fp:{clause}:00000000000{j}` — dispatching an `unarmed-major` unit"
        w.add(COMMENTS, (), copy_of=0, changes={("created_at",): f"2026-11-09T0{j}:00:00Z", ("body",): body})


def _ruling(w: World, ts: str) -> None:
    w.add(COMMENTS, (), copy_of=0, changes={("created_at",): ts, ("body",): RULING.format(ts=ts)})


def build(pull_request, author, labels, review_decision, comments, fault) -> World:
    w = World("pr-board")
    i = _index(int(pull_request.removeprefix("#")))
    if author != "as recorded":
        w.set(LIST, (i, "author", "login"), ticks(author)[0])
    if labels != "as recorded":
        first = w.get(LIST, (_index(3557), "labels", 0))
        w.set(LIST, (i, "labels"), [{**first, "name": name} for name in ticks(labels)])
    if review_decision != "as recorded":
        w.set(LIST, (i, "reviewDecision"), ticks(review_decision)[0])
    if comments == "four rides":
        _rides(w, count=4)
    elif comments == "five rides":
        _rides(w)
    elif comments == "five merge-conflict markers":
        _rides(w, "merge-conflict")
    elif comments == "five rides, then a ruling":
        _rides(w)
        _ruling(w, "2026-11-09T06:00:00Z")
    elif comments == "a ruling, then five rides":
        _ruling(w, "2026-11-09T00:30:00Z")
        _rides(w)
    elif comments.startswith("five rides, then a `blocked-on: "):
        _rides(w)
        w.add(COMMENTS, (), copy_of=0, changes={("created_at",): "2026-11-09T06:00:00Z", ("body",): ticks(comments)[0]})
    elif comments.startswith("a `blocked-on: "):
        w.set(COMMENTS, (0, "body"), ticks(comments)[0])
        if comments.endswith(", then an answer"):
            w.add(COMMENTS, (), copy_of=0, changes={("created_at",): "2026-11-08T11:00:00Z", ("body",): "An answer."})
    else:
        assert comments in ("as recorded", "—"), comments
    if fault in FAULTS:
        w.fault(FAULTS[fault], "fail")
    elif fault != "none":
        w.fault(COMMENTS, "absent", field=(0, ticks(fault)[0]))
    return w


def run(w: World):
    return run_entry(w, ARGV)


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_unarmed_major_entry(world, pull_request, author, labels, review_decision, comments, fault, expected_line, expected_exit):
    assert world == "pr-board"
    r = run(build(pull_request, author, labels, review_decision, comments, fault))
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    if expected_line == "unreadable":
        assert r.stdout == ""
        lines = r.stderr.splitlines()
        assert len(lines) == 1 and lines[0].startswith("UNREADABLE: "), r.stderr
    elif expected_line == "none":
        assert r.stdout == "" and "UNREADABLE" not in r.stderr
    else:
        assert r.stdout == ticks(expected_line)[0] + "\n" and "UNREADABLE" not in r.stderr


UNIT = ("#3147", "`app/homelab-renovate-1234`", "`major`", "as recorded", "as recorded", "none")


def test_a_pull_request_in_scope_makes_the_list_read_its_comments_read_and_the_two_reads_of_its_head_s_checks():
    r = run(build(*UNIT))
    calls = _heads(r)
    assert len(calls) == 4
    assert calls[0].startswith(f"pr list --repo {REPO} --state open --limit 100 --json ")
    assert calls[1] == f"api repos/{REPO}/issues/3147/comments?per_page=100"
    oid = "dd452d85dc02f12d0fbfd5c794eeec51bbe96770"
    assert calls[2:] == [f"api repos/{REPO}/commits/{oid}/check-runs?per_page=100", f"api repos/{REPO}/commits/{oid}/status"]


def test_no_pull_request_in_scope_makes_the_list_read_only():
    r = run(build("#3147", "as recorded", "as recorded", "as recorded", "as recorded", "none"))
    assert (r.stdout, r.rc, len(r.argvs)) == ("", 0, 1)


def test_an_unreadable_facts_file_stops_the_entry_before_any_read():
    r = run_entry(build(*UNIT), ARGV, "{}")
    assert (r.stdout, r.rc, len(r.argvs)) == ("", 4, 0)
    assert r.stderr.startswith("UNREADABLE: ")


def test_list_entry_lacking_a_field_is_unreadable():
    w = build(*UNIT)
    w.fault(LIST, "absent", field=(_index(3147), "autoMergeRequest"))
    r = run(w)
    assert r.stdout == "" and r.rc == 4
    lines = r.stderr.splitlines()
    assert len(lines) == 1 and lines[0].startswith(f"UNREADABLE: {REPO} the open pull request list ")
