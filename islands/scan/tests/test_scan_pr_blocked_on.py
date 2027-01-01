"""The `blocked-on:` marker hold of SCAN-CLAUSE-PR (specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### Does a blocked-on marker hold a pull request's unit?` (both entries): the description cell
is the case id verbatim, every other header cell a parameter (tests/page.py). Each row's state is pull request #3147's
recorded answers — the one pull request of `pr-board` whose comments read holds a comment — with the row's cells and
the table's legend applied as value overrides.
"""

from __future__ import annotations

import json
import re

import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .test_scan_pr_changes_requested import COMMITS, LIST, PULL, REPO, SOURCE, WORKER, _heads, run_entry
from .test_scan_pr_merge_conflict import ENTRIES
from .world import WORLDS, World

QUESTION = "Does a blocked-on marker hold a pull request's unit?"
NAMES, ROWS = params(tables(SPECS / "scan-decision.md"), QUESTION)
VIEW = "pr-view-3147.commits,reviews.json"
COMMENTS = "api.issues.3147.comments@per_page=100.json"
BODY = "api.pulls.3147.json"
COMMENTS_READ = f"api repos/{REPO}/issues/3147/comments?per_page=100"
OTHER = "teststuffstash/agent-runtime"
OTHER_ISSUE, OTHER_PULL = "agent-runtime.api.issues.181.json", "agent-runtime.api.pulls.215.json"
# The read a marker's `(kind, target)` names, as the table's legend pairs them.
TARGETS = {
    ("issue", "3491"): SOURCE,
    ("issue", f"{REPO}#3491"): SOURCE,
    ("pr", "3557"): PULL,
    ("issue", f"{OTHER}#181"): OTHER_ISSUE,
    ("pr", f"{OTHER}#215"): OTHER_PULL,
}
FAULTS = {
    "the comments read fails": COMMENTS,
    "the issue read of #3491 fails": SOURCE,
    "the pull read of #3557 fails": PULL,
    "the other repository's issue read fails": OTHER_ISSUE,
}
# A repository the world holds no read of: the read is served for the row only so that it can fail.
NOT_HELD = "the issue read of octo-org/agent-runtime#181 fails"
NOT_HELD_ARGV = ["api", "repos/octo-org/agent-runtime/issues/181"]


def _index(number: int) -> int:
    board = json.loads((WORLDS / "pr-board" / LIST).read_text("utf-8"))
    return next(i for i, pr in enumerate(board) if pr["number"] == number)


def build(entry, review_decision, newest_content_commit, body, marker_comment, later_comment, target, fault) -> World:
    w = World("pr-board")
    i = _index(3147)
    w.set(LIST, (i, "author", "login"), WORKER)
    if entry == "merge-conflict":
        w.set(LIST, (i, "labels"), [{**w.get(LIST, (_index(3557), "labels", 0)), "name": "merge-conflict"}])
    if review_decision != "as recorded":
        w.set(LIST, (i, "reviewDecision"), ticks(review_decision)[0])
        w.set(VIEW, ("reviews",), w.get(COMMITS, ("reviews",)))
    if newest_content_commit == "after the verdict":
        commits = w.get(VIEW, ("commits",))
        k = max(range(len(commits)), key=lambda j: commits[j]["committedDate"])
        w.set(VIEW, ("commits", k, "committedDate"), "2026-11-19T22:27:00Z")
    if body != "as recorded":
        w.set(BODY, ("body",), ticks(body)[0])
    if marker_comment != "as recorded":
        w.set(COMMENTS, (0, "body"), ticks(marker_comment)[0])
    if later_comment != "none":
        said = ticks(later_comment)
        changes = {("created_at",): "2026-11-08T11:00:00Z", ("user", "type"): "Bot" if later_comment.startswith("by a Bot") else "User"}
        w.add(COMMENTS, (), copy_of=0, changes={**changes, ("body",): said[0] if said else "An answer."})
    if target not in ("—", "as recorded"):
        named = re.findall(r"blocked-on: (issue|pr)=([^`]+)", marker_comment + " " + later_comment)[-1]
        w.set(TARGETS[named], ("state",), target)
    if fault == NOT_HELD:
        w.copy_read(OTHER_ISSUE, NOT_HELD_ARGV, "octo-org.agent-runtime.api.issues.181.json")
        w.fault("octo-org.agent-runtime.api.issues.181.json", "fail")
    elif fault != "none":
        w.fault(FAULTS[fault], "fail")
    return w


def marker_run(entry, review_decision, newest_content_commit, body, live_workers, marker_comment, later_comment, target, fault):
    w = build(entry, review_decision, newest_content_commit, body, marker_comment, later_comment, target, fault)
    facts = {"live_workers": [] if live_workers == "empty" else [int(live_workers)], "session_pods": [], "live_worker_pods": 0, "pr_session_pods": []}
    return run_entry(w, ENTRIES[entry], facts)


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_blocked_on_marker_hold(
    world, entry, review_decision, newest_content_commit, body, live_workers, marker_comment, later_comment, target, fault, expected_line, expected_exit
):
    assert world == "pr-board"
    r = marker_run(entry, review_decision, newest_content_commit, body, live_workers, marker_comment, later_comment, target, fault)
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    if expected_line == "unreadable":
        assert r.stdout == ""
        lines = r.stderr.splitlines()
        assert len(lines) == 1 and lines[0].startswith("UNREADABLE: "), r.stderr
    else:
        assert r.stdout == ticks(expected_line)[0] + "\n" and "UNREADABLE" not in r.stderr


def _row(description: str):
    return marker_run(*next(p for p in ROWS if p.id == description).values[1:10])


def test_the_recorded_comment_is_a_users_and_carries_no_marker():
    w = World("pr-board")
    [comment] = w.get(COMMENTS, ())
    assert comment["user"]["type"] == "User" and comment["created_at"] == "2026-11-08T10:20:17Z"
    assert not [line for line in comment["body"].split("\n") if line.startswith("blocked-on: ")]
    assert w.get("api.issues.3557.comments@per_page=100.json", ()) == []
    assert [(r["author"]["login"], r["state"]) for r in w.get(COMMITS, ("reviews",))] == [
        ("RasmusSoot", "COMMENTED"),
        ("homelab-reviewer", "COMMENTED"),
        ("homelab-reviewer", "COMMENTED"),
        ("homelab-reviewer", "CHANGES_REQUESTED"),
    ]


@pytest.mark.parametrize("description", ["marker-human", "no-marker", "human-answered", "⚖ app-comment-does-not-answer", "⚖ cr-marker-human", "cr-no-marker"])
def test_a_human_marker_or_none_makes_the_comments_read_last(description):
    assert _heads(_row(description))[-1] == COMMENTS_READ


@pytest.mark.parametrize("description", ["issue-open", "issue-closed", "⚖ target-unreadable-holds"])
def test_an_issue_marker_makes_the_issue_read_after_the_comments_read(description):
    assert _heads(_row(description))[-2:] == [COMMENTS_READ, f"api repos/{REPO}/issues/3491"]


@pytest.mark.parametrize("description", ["pr-open", "pr-closed"])
def test_a_pr_marker_makes_the_pull_read_of_its_target_after_the_comments_read(description):
    assert _heads(_row(description))[-2:] == [COMMENTS_READ, f"api repos/{REPO}/pulls/3557"]


@pytest.mark.parametrize("description", ["⚖ worker-before-marker", "⚖ cr-rereview-not-held"])
def test_a_pull_request_held_before_the_marker_makes_no_comments_read(description):
    assert COMMENTS_READ not in _heads(_row(description))


@pytest.mark.parametrize(
    "description, read",
    [
        ("⚖ other-repository-issue-open", f"api repos/{OTHER}/issues/181"),
        ("other-repository-issue-closed", f"api repos/{OTHER}/issues/181"),
        ("⚖ other-repository-pr-open", f"api repos/{OTHER}/pulls/215"),
        ("other-repository-pr-closed", f"api repos/{OTHER}/pulls/215"),
        ("⚖ another-owners-repository-holds", " ".join(NOT_HELD_ARGV)),
        ("⚖ own-repository-spelled-out", f"api repos/{REPO}/issues/3491"),
    ],
)
def test_a_marker_that_names_a_repository_makes_its_read_there(description, read):
    assert _heads(_row(description))[-2:] == [COMMENTS_READ, read]


def test_the_comments_read_failure_names_the_pull_request():
    assert _row("⚖ comments-unreadable").stderr.startswith(f"UNREADABLE: {REPO}#3147 the comments read")
