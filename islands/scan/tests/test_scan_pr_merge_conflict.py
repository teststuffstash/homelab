"""The `merge-conflict` entry of SCAN-CLAUSE-PR (specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### What does the merge-conflict entry print for a pull request?`, of `#### Does a live worker
or an item session hold a pull request's unit?` and of `#### Does a blocked source issue hold a pull request's unit?`
(the last two: both entries): the description cell is the
case id verbatim, every other header cell a parameter (tests/page.py). Each row's state is pull request #3557's
recorded answers with the row's cells applied as value overrides, as the table's legend says.
"""

from __future__ import annotations

import sys

import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .test_scan_pr_changes_requested import ARGV as CR_ARGV
from .test_scan_pr_changes_requested import (
    COMMITS,
    EDITED,
    FAULTS,
    LIST,
    NEWEST_CONTENT_OID,
    PULL,
    REPO,
    SOURCE,
    WORKER,
    _heads,
    entry_index,
    run_entry,
)
from .world import World

QUESTION = "What does the merge-conflict entry print for a pull request?"
NAMES, ROWS = params(tables(SPECS / "scan-decision.md"), QUESTION)
ARGV = [sys.executable, "-m", "scan_island.scan.prs.merge_conflict", REPO]
HOLD_QUESTION = "Does a live worker or an item session hold a pull request's unit?"
HOLD_NAMES, HOLD_ROWS = params(tables(SPECS / "scan-decision.md"), HOLD_QUESTION)
ENTRIES = {"changes-requested": CR_ARGV, "merge-conflict": ARGV}
BLOCKED_QUESTION = "Does a blocked source issue hold a pull request's unit?"
BLOCKED_NAMES, BLOCKED_ROWS = params(tables(SPECS / "scan-decision.md"), BLOCKED_QUESTION)
SOURCE_READ = f"api repos/{REPO}/issues/3491"
COMMENTS_READ = f"api repos/{REPO}/issues/3557/comments?per_page=100"


def build(author, labels, review_decision, newest_content_commit, body_last_edited, fault, head="as recorded") -> World:
    w = World("pr-board")
    i = entry_index(w)
    if author == "worker":
        w.set(LIST, (i, "author", "login"), WORKER)
    elif author != "as recorded":
        w.set(LIST, (i, "author", "login"), ticks(author)[0])
    if head != "as recorded":
        w.set(LIST, (i, "headRefName"), ticks(head)[0])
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
    return run_entry(w, ARGV)


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_merge_conflict_entry(world, author, head, labels, review_decision, newest_content_commit, body_last_edited, fault, expected_line, expected_exit):
    assert world == "pr-board"
    r = run(build(author, labels, review_decision, newest_content_commit, body_last_edited, fault, head))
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
    w = build(v[1], *v[3:8], v[2])
    if extra:
        extra(w)
    return run(w)


def test_conflict_unit_makes_the_list_read_the_pull_read_the_source_issue_read_and_the_comments_read():
    calls = _heads(_run_row("conflict-unit"))
    assert len(calls) == 4 and calls[1:] == [f"api repos/{REPO}/pulls/3557", SOURCE_READ, COMMENTS_READ]


def test_conflict_unit_does_not_depend_on_the_probe():
    r = _run_row("conflict-unit", lambda w: w.fault(COMMITS, "fail"))
    assert r.stdout == "unit merge-conflict|homelab|pr-3557 goal/3490-scan-island-worlds\n" and r.rc == 0


def test_round_pushed_makes_six_calls_and_no_graphql():
    calls = _heads(_run_row("⚖ cr-round-pushed"))
    assert len(calls) == 6 and calls[3:] == [f"api repos/{REPO}/pulls/3557", SOURCE_READ, COMMENTS_READ]
    assert calls[1] == f"pr view 3557 --repo {REPO} --json commits,reviews"
    assert calls[2] == f"api repos/{REPO}/pulls/3557/commits?per_page=100"
    assert not any(c.startswith("api graphql") for c in calls)


def test_nothing_newer_makes_four_calls():
    calls = _heads(_run_row("⚖ cr-nothing-newer"))
    assert len(calls) == 4
    assert calls[3].startswith("api graphql") and calls[3].endswith("number=3557")


def test_cr_blocked_label_makes_the_list_read_only():
    assert len(_run_row("⚖ cr-blocked-label").argvs) == 1


@pytest.mark.parametrize("description", ["⚖ cr-assembly-head", "⚖ cr-assembly-head-no-read"])
def test_a_changes_requested_assembly_pull_request_makes_the_list_read_only(description):
    assert len(_run_row(description).argvs) == 1


def test_an_assembly_pull_request_that_is_not_changes_requested_makes_the_reads_of_conflict_unit():
    assert _heads(_run_row("⚖ assembly-head-not-cr")) == _heads(_run_row("conflict-unit"))


@pytest.mark.parametrize("description", ["not-the-workers", "⚖ cr-seat-authored", "renovate-authored", "⚖ error-label", "⚖ arbitrate-label"])
def test_a_pull_request_decided_by_author_and_labels_makes_the_list_read_only(description):
    assert len(_run_row(description).argvs) == 1


def _listed(cell: str) -> list[int] | None:
    return None if cell == "absent" else ([] if cell == "empty" else [int(cell)])


def hold_run(entry, labels, review_decision, body_last_edited, body, live_workers, session_pods, fault, source_issue="as recorded", source_issue_labels="as recorded", pr_session_pods="empty"):
    w = build("worker", labels, review_decision, "as recorded", body_last_edited, "none")
    if body != "as recorded":
        w.set(PULL, ("body",), ticks(body)[0])
    if source_issue != "as recorded":
        w.set(SOURCE, ("state",), source_issue)
    if source_issue_labels != "as recorded":
        first = w.get(SOURCE, ("labels", 0))
        w.set(SOURCE, ("labels",), [{**first, "name": name} for name in ticks(source_issue_labels)])
    if fault != "none":
        w.fault({"the pull read fails": PULL, "the source issue read fails": SOURCE}[fault], "fail")
    keys = (("live_workers", _listed(live_workers)), ("session_pods", _listed(session_pods)), ("live_worker_pods", 0), ("pr_session_pods", _listed(pr_session_pods)))
    return run_entry(w, ENTRIES[entry], {k: v for k, v in keys if v is not None})


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(HOLD_NAMES), [p for p in HOLD_ROWS])
def test_source_issue_hold(world, entry, labels, review_decision, body_last_edited, body, live_workers, session_pods, pr_session_pods, fault, expected_line, expected_exit):
    assert world == "pr-board"
    r = hold_run(entry, labels, review_decision, body_last_edited, body, live_workers, session_pods, fault, pr_session_pods=pr_session_pods)
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    if expected_line == "unreadable":
        assert r.stdout == ""
        lines = r.stderr.splitlines()
        assert len(lines) == 1 and lines[0].startswith("UNREADABLE: "), r.stderr
    elif expected_line == "none":
        assert r.stdout == "" and "UNREADABLE" not in r.stderr
    else:
        assert r.stdout == ticks(expected_line)[0] + "\n" and "UNREADABLE" not in r.stderr


def _hold_row(description: str):
    v = next(p for p in HOLD_ROWS if p.id == description).values
    return hold_run(*v[1:8], v[9], pr_session_pods=v[8])


@pytest.mark.parametrize("description", ["⚖ rereview-not-held", "⚖ blocked-not-held", "⚖ cr-conflict-one-line", "⚖ conflict-blocked-not-held"])
def test_a_pull_request_without_a_unit_line_makes_no_pull_read(description):
    assert f"api repos/{REPO}/pulls/3557" not in _heads(_hold_row(description))


@pytest.mark.parametrize(
    "description",
    ["own-session-in-flight", "⚖ own-session-before-worker", "conflict-own-session-in-flight", "⚖ conflict-own-session-before-worker"],
)
def test_the_pull_requests_own_session_makes_no_pull_read_and_no_source_issue_read(description):
    calls = _heads(_hold_row(description))
    assert f"api repos/{REPO}/pulls/3557" not in calls and SOURCE_READ not in calls


@pytest.mark.parametrize("description", ["facts-unreadable", "conflict-facts-unreadable", "pr-sessions-absent", "conflict-pr-sessions-absent"])
def test_an_unreadable_facts_file_stops_the_entry_before_any_read(description):
    r = _hold_row(description)
    assert r.argvs == [] and r.stderr.startswith("UNREADABLE: the facts file ")


@pytest.mark.parametrize("entry", list(ENTRIES))
def test_a_facts_file_that_is_not_json_is_unreadable(entry):
    r = run_entry(build("worker", "`merge-conflict`", "as recorded", "as recorded", "before the verdict", "none"), ENTRIES[entry], "not json")
    assert (r.stdout, r.rc, r.argvs) == ("", 4, [])


def test_the_pull_read_failure_names_the_pull_request():
    assert _hold_row("⚖ pull-unreadable").stderr.startswith(f"UNREADABLE: {REPO}#3557 the pull read")


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(BLOCKED_NAMES), [p for p in BLOCKED_ROWS])
def test_blocked_source_issue_hold(
    world, entry, labels, review_decision, body_last_edited, body, live_workers, session_pods, source_issue, source_issue_labels, fault, expected_line, expected_exit
):
    assert world == "pr-board"
    r = hold_run(entry, labels, review_decision, body_last_edited, body, live_workers, session_pods, fault, source_issue, source_issue_labels)
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    if expected_line == "unreadable":
        assert r.stdout == ""
        lines = r.stderr.splitlines()
        assert len(lines) == 1 and lines[0].startswith("UNREADABLE: "), r.stderr
    else:
        assert r.stdout == ticks(expected_line)[0] + "\n" and "UNREADABLE" not in r.stderr


def _blocked_row(description: str):
    v = next(p for p in BLOCKED_ROWS if p.id == description).values
    return hold_run(*v[1:8], v[10], v[8], v[9])


def test_the_recorded_source_issue_is_closed_and_not_blocked():
    w = World("pr-board")
    assert w.get(SOURCE, ("state",)) == "closed"
    assert [label["name"] for label in w.get(SOURCE, ("labels",))] == ["agent-fix", "agent/done", "task/build"]


@pytest.mark.parametrize("description", ["⚖ worker-before-blocked", "⚖ session-before-blocked", "⚖ no-link-not-held", "⚖ rereview-not-held", "⚖ conflict-worker-before-blocked"])
def test_a_pull_request_held_before_the_source_issue_makes_no_source_issue_read(description):
    assert SOURCE_READ not in _heads(_blocked_row(description))


@pytest.mark.parametrize("description", ["source-blocked", "open-not-blocked", "⚖ closed-not-held", "conflict-source-blocked", "cr-conflict-source-blocked"])
def test_the_source_issue_read_follows_the_pull_read_and_only_a_unit_makes_the_comments_read(description):
    calls = _heads(_blocked_row(description))
    k = calls.index(f"api repos/{REPO}/pulls/3557")
    held = description in ("source-blocked", "conflict-source-blocked", "cr-conflict-source-blocked")
    assert calls[k:] == [f"api repos/{REPO}/pulls/3557", SOURCE_READ, *([] if held else [COMMENTS_READ])]


@pytest.mark.parametrize("description", ["⚖ issue-unreadable", "⚖ conflict-issue-unreadable"])
def test_the_source_issue_read_failure_names_the_pull_request_and_the_issue(description):
    assert _blocked_row(description).stderr.startswith(f"UNREADABLE: {REPO}#3557 the source issue read of #3491")
