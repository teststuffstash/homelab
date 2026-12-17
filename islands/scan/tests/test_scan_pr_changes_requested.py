"""The `changes-requested` entry of SCAN-CLAUSE-PR (specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### What does the changes-requested entry print for a pull request?`: the description cell is
the case id verbatim, every other header cell a parameter (tests/page.py). Each row's state is pull request #3557's
recorded answers with the row's cells applied as value overrides, as the table's legend says.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .world import WORLDS, World

QUESTION = "What does the changes-requested entry print for a pull request?"
NAMES, ROWS = params(tables(SPECS / "scan-decision.md"), QUESTION)
REPO = "teststuffstash/homelab"
ARGV = [sys.executable, "-m", "scan_island.scan.prs.changes_requested", REPO]
LIST = "pr-list.json"
COMMITS = "pr-view-3557.commits,reviews.json"
EDITED = "api.graphql.a904c9bffcad.json"
WORKER = "app/homelab-agents-1234"
PULL = "api.pulls.3557.json"
SOURCE = "api.issues.3491.json"
NO_ONE = {"live_workers": [], "session_pods": [], "live_worker_pods": 0, "pr_session_pods": []}
NEWEST_CONTENT_OID = "3ea0cd4ca2aa08d666f3af3d230b5ec423497cc4"
FAULTS = {
    "the open list read fails": LIST,
    "the commit and review probe fails": COMMITS,
    "the last-edited read fails": EDITED,
}


def entry_index(w: World) -> int:
    board = json.loads((WORLDS / "pr-board" / LIST).read_text("utf-8"))
    return next(i for i, pr in enumerate(board) if pr["number"] == 3557)


def build(author, head, labels, newest_content_commit, body_last_edited, fault) -> World:
    w = World("pr-board")
    i = entry_index(w)
    if author == "worker":
        w.set(LIST, (i, "author", "login"), WORKER)
    if head != "as recorded":
        w.set(LIST, (i, "headRefName"), ticks(head)[0])
    if labels != "as recorded":
        first = w.get(LIST, (i, "labels", 0))
        w.set(LIST, (i, "labels"), [{**first, "name": name} for name in ticks(labels)])
    if newest_content_commit == "after the verdict":
        commits = w.get(COMMITS, ("commits",))
        k = next(j for j, c in enumerate(commits) if c["oid"] == NEWEST_CONTENT_OID)
        w.set(COMMITS, ("commits", k, "committedDate"), "2026-11-19T22:27:00Z")
    if body_last_edited == "before the verdict":
        w.set(EDITED, ("data", "repository", "pullRequest", "lastEditedAt"), "2026-11-19T22:20:00Z")
    elif body_last_edited == "never":
        w.set(EDITED, ("data", "repository", "pullRequest", "lastEditedAt"), None)
    if fault != "none":
        w.fault(FAULTS[fault], "fail")
    return w


def _heads(r) -> list[str]:
    return [" ".join(a) for a in r.argvs]


def run_entry(w: World, argv: list[str], facts: dict | str = NO_ONE):
    """One run of an entry with a facts file: `facts` is the object the file holds, or the file's text."""
    with tempfile.TemporaryDirectory() as t:
        f = Path(t) / "facts.json"
        f.write_text(facts if isinstance(facts, str) else json.dumps(facts))
        return w.run([*argv, "--facts", str(f)], scrub=("WORKER_AUTHOR",))


def run(w: World):
    return run_entry(w, ARGV)


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_changes_requested_entry(world, author, head, labels, newest_content_commit, body_last_edited, fault, expected_line, expected_exit):
    assert world == "pr-board"
    r = run(build(author, head, labels, newest_content_commit, body_last_edited, fault))
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    if expected_line == "unreadable":
        assert r.stdout == ""
        lines = r.stderr.splitlines()
        assert len(lines) == 1 and lines[0].startswith("UNREADABLE: "), r.stderr
    elif expected_line == "none":
        assert r.stdout == "" and "UNREADABLE" not in r.stderr
    else:
        assert r.stdout == ticks(expected_line)[0] + "\n" and "UNREADABLE" not in r.stderr


FIX_ROUND = ("worker", "as recorded", "as recorded", "as recorded", "before the verdict", "none")


def test_fix_round_makes_seven_calls_the_pull_read_the_source_issue_read_then_the_comments_read():
    r = run(build(*FIX_ROUND))
    flat = _heads(r)
    assert len(flat) == 7
    assert flat[4:] == [f"api repos/{REPO}/pulls/3557", f"api repos/{REPO}/issues/3491", f"api repos/{REPO}/issues/3557/comments?per_page=100"]
    assert flat[0].startswith(f"pr list --repo {REPO} --state open --limit 100 --json ")
    assert flat[1] == f"pr view 3557 --repo {REPO} --json commits,reviews"
    assert flat[2] == f"api repos/{REPO}/pulls/3557/commits?per_page=100"
    assert flat[3].startswith("api graphql") and flat[3].endswith("number=3557")


def test_round_pushed_held_makes_no_graphql_call():
    r = run(build("worker", "as recorded", "as recorded", "after the verdict", "before the verdict", "none"))
    calls = _heads(r)
    assert len(calls) == 3 and not any(c.startswith("api graphql") for c in calls)


def test_blocked_label_makes_the_list_read_only():
    r = run(build("worker", "as recorded", "`agent/blocked`", "as recorded", "before the verdict", "none"))
    assert len(r.argvs) == 1


def test_not_changes_requested_prints_nothing_and_reads_once():
    w = build(*FIX_ROUND)
    w.set(LIST, (entry_index(w), "reviewDecision"), "REVIEW_REQUIRED")
    r = run(w)
    assert (r.stdout, r.rc, len(r.argvs)) == ("", 0, 1)


def test_list_entry_lacking_a_field_is_unreadable():
    w = build(*FIX_ROUND)
    w.fault(LIST, "absent", field=(entry_index(w), "reviewDecision"))
    r = run(w)
    assert r.stdout == "" and r.rc == 4
    lines = r.stderr.splitlines()
    assert len(lines) == 1 and lines[0].startswith(f"UNREADABLE: {REPO} the open pull request list ")
