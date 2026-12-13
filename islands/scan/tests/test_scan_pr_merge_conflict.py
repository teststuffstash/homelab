"""The `merge-conflict` entry of SCAN-CLAUSE-PR (specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### What does the merge-conflict entry print for a pull request?`: the description cell is the
case id verbatim, every other header cell a parameter (tests/page.py). Each row's state is pull request #3557's
recorded answers with the row's cells applied as value overrides, as the table's legend says.
"""

from __future__ import annotations

import sys

import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .test_scan_pr_changes_requested import (
    COMMITS,
    EDITED,
    FAULTS,
    LIST,
    NEWEST_CONTENT_OID,
    REPO,
    WORKER,
    _heads,
    entry_index,
)
from .world import World

QUESTION = "What does the merge-conflict entry print for a pull request?"
NAMES, ROWS = params(tables(SPECS / "scan-decision.md"), QUESTION)
ARGV = [sys.executable, "-m", "scan_island.scan.prs.merge_conflict", REPO]


def build(author, labels, review_decision, newest_content_commit, body_last_edited, fault) -> World:
    w = World("pr-board")
    i = entry_index(w)
    if author == "worker":
        w.set(LIST, (i, "author", "login"), WORKER)
    elif author != "as recorded":
        w.set(LIST, (i, "author", "login"), ticks(author)[0])
    if labels != "as recorded":
        first = w.get(LIST, (i, "labels", 0))
        w.set(LIST, (i, "labels"), [{**first, "name": name} for name in ticks(labels)])
    if review_decision != "as recorded":
        w.set(LIST, (i, "reviewDecision"), ticks(review_decision)[0])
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


def run(w: World):
    return w.run(ARGV, scrub=("WORKER_AUTHOR",))


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_merge_conflict_entry(world, author, labels, review_decision, newest_content_commit, body_last_edited, fault, expected_line, expected_exit):
    assert world == "pr-board"
    r = run(build(author, labels, review_decision, newest_content_commit, body_last_edited, fault))
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    if expected_line == "unreadable":
        assert r.stdout == ""
        lines = r.stderr.splitlines()
        assert len(lines) == 1 and lines[0].startswith("UNREADABLE: "), r.stderr
    elif expected_line == "none":
        assert r.stdout == "" and "UNREADABLE" not in r.stderr
    else:
        assert r.stdout == ticks(expected_line)[0] + "\n" and "UNREADABLE" not in r.stderr


def _state(description: str):
    p = next(p for p in ROWS if p.id == description)
    return p.values


def _run_row(description: str, extra=None):
    v = _state(description)
    w = build(*v[1:7])
    if extra:
        extra(w)
    return run(w)


def test_conflict_unit_makes_the_list_read_only():
    r = _run_row("conflict-unit")
    assert len(r.argvs) == 1


def test_conflict_unit_does_not_depend_on_the_probe():
    r = _run_row("conflict-unit", lambda w: w.fault(COMMITS, "fail"))
    assert r.stdout == "unit merge-conflict|homelab|pr-3557 goal/3490-scan-island-worlds\n" and r.rc == 0


def test_round_pushed_makes_three_calls_and_no_graphql():
    calls = _heads(_run_row("⚖ cr-round-pushed"))
    assert len(calls) == 3
    assert calls[1] == f"pr view 3557 --repo {REPO} --json commits,reviews"
    assert calls[2] == f"api repos/{REPO}/pulls/3557/commits?per_page=100"
    assert not any(c.startswith("api graphql") for c in calls)


def test_nothing_newer_makes_four_calls():
    calls = _heads(_run_row("⚖ cr-nothing-newer"))
    assert len(calls) == 4
    assert calls[3].startswith("api graphql") and calls[3].endswith("number=3557")


def test_cr_blocked_label_makes_the_list_read_only():
    assert len(_run_row("⚖ cr-blocked-label").argvs) == 1


@pytest.mark.parametrize("description", ["not-the-workers", "⚖ cr-seat-authored", "renovate-authored", "⚖ error-label", "⚖ arbitrate-label"])
def test_a_pull_request_decided_by_author_and_labels_makes_the_list_read_only(description):
    assert len(_run_row(description).argvs) == 1
