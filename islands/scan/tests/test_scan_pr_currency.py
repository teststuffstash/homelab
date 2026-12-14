"""The currency gate of the `merge-conflict` entry (SCAN-CLAUSE-PR, specs/scan-decision.md), on the recorded world `pr-board`.

One case per row of `#### Does an unchanged state hold a merge-conflict unit?`: the description cell is the case id
verbatim, every other header cell a parameter (tests/page.py). Each row's state is pull request #3147's recorded
answers with the row's cells and the table's legend applied as value overrides.
"""

from __future__ import annotations

import hashlib

import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .test_scan_pr_blocked_on import COMMENTS, COMMENTS_READ, VIEW, _index
from .test_scan_pr_changes_requested import COMMITS, LIST, REPO, WORKER, _heads, run_entry
from .test_scan_pr_merge_conflict import ARGV
from .world import World

QUESTION = "Does an unchanged state hold a merge-conflict unit?"
NAMES, ROWS = params(tables(SPECS / "scan-decision.md"), QUESTION)
OID = "dd452d85dc02f12d0fbfd5c794eeec51bbe96770"
RUNS = f"api.commits.{OID}.check-runs@per_page=100.json"
STATUS = f"api.commits.{OID}.status.json"
RUNS_READ = f"api repos/{REPO}/commits/{OID}/check-runs?per_page=100"
STATUS_READ = f"api repos/{REPO}/commits/{OID}/status"
FAULTS = {"the check runs read fails": RUNS, "the status read fails": STATUS}
TEXT = "head={oid}|review={review}|checks=approve / approve=SKIPPED,ci={ci},iac-sentinel=SUCCESS,management-sentinel=SUCCESS,opnsense-test-vm=SUCCESS|verdict={verdict}"
LEGEND = {
    "6fe254f288fc": ("REVIEW_REQUIRED", "FAILURE", ""),
    "e1aeb3a983aa": ("REVIEW_REQUIRED", "SUCCESS", ""),
    "06b77672705c": ("REVIEW_REQUIRED", "PENDING", ""),
    "60b8dd8c3404": ("CHANGES_REQUESTED", "FAILURE", "2026-11-19T22:25:54Z"),
}


def _body(quoted: str) -> str:
    return quoted if quoted.startswith("blocked-on: ") else f"🤖 `state-fp:{quoted}`"


def build(review_decision, newest_content_commit, ci_check_run, first_comment, later_comment, fault) -> World:
    w = World("pr-board")
    i = _index(3147)
    w.set(LIST, (i, "author", "login"), WORKER)
    w.set(LIST, (i, "labels"), [{**w.get(LIST, (_index(3557), "labels", 0)), "name": "merge-conflict"}])
    if review_decision != "as recorded":
        assert ticks(review_decision) == ["CHANGES_REQUESTED"]
        w.set(LIST, (i, "reviewDecision"), "CHANGES_REQUESTED")
        w.set(LIST, (i, "reviews"), w.get(LIST, (_index(3557), "reviews")))
        w.set(VIEW, ("reviews",), w.get(COMMITS, ("reviews",)))
    if newest_content_commit == "after the verdict":
        commits = w.get(VIEW, ("commits",))
        k = max(range(len(commits)), key=lambda j: commits[j]["committedDate"])
        w.set(VIEW, ("commits", k, "committedDate"), "2026-11-19T22:27:00Z")
    if ci_check_run != "as recorded":
        k = next(j for j, r in enumerate(w.get(RUNS, ("check_runs",))) if r["name"] == "ci")
        if ci_check_run == "in flight":
            w.set(RUNS, ("check_runs", k, "status"), "in_progress")
            w.set(RUNS, ("check_runs", k, "conclusion"), None)
        else:
            w.set(RUNS, ("check_runs", k, "conclusion"), ticks(ci_check_run)[0])
    if first_comment != "as recorded":
        w.set(COMMENTS, (0, "body"), _body(ticks(first_comment)[0]))
    if later_comment != "none":
        said = ticks(later_comment)
        changes = {("created_at",): "2026-11-08T11:00:00Z", ("user", "type"): "Bot" if later_comment.startswith("by a Bot") else "User"}
        w.add(COMMENTS, (), copy_of=0, changes={**changes, ("body",): _body(said[0]) if said else "An answer."})
    if fault != "none":
        w.fault(FAULTS[fault], "fail")
    return w


def gate_run(review_decision, newest_content_commit, ci_check_run, first_comment, later_comment, fault):
    return run_entry(build(review_decision, newest_content_commit, ci_check_run, first_comment, later_comment, fault), ARGV)


@rule("SCAN-CLAUSE-PR")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_currency_gate(world, review_decision, newest_content_commit, ci_check_run, first_comment, later_comment, fault, expected_line, expected_exit):
    assert world == "pr-board"
    r = gate_run(review_decision, newest_content_commit, ci_check_run, first_comment, later_comment, fault)
    assert r.rc == int(expected_exit), r.stdout + r.stderr
    if expected_line == "unreadable":
        assert r.stdout == ""
        lines = r.stderr.splitlines()
        assert len(lines) == 1 and lines[0].startswith("UNREADABLE: "), r.stderr
    else:
        assert r.stdout == ticks(expected_line)[0] + "\n" and "UNREADABLE" not in r.stderr


def _row(description: str):
    return gate_run(*next(p for p in ROWS if p.id == description).values[1:7])


@pytest.mark.parametrize("recorded", list(LEGEND))
def test_the_legend_s_fingerprints_are_those_of_its_texts(recorded):
    review, ci, verdict = LEGEND[recorded]
    text = TEXT.format(oid=OID, review=review, ci=ci, verdict=verdict)
    assert hashlib.sha256(text.encode()).hexdigest()[:12] == recorded


@pytest.mark.parametrize("description", ["⚖ debounced", "⚖ check-settled-rearms", "another-state-recorded", "⚖ comment-does-not-rearm"])
def test_a_recorded_fingerprint_makes_the_two_check_reads_after_the_comments_read(description):
    assert _heads(_row(description))[-3:] == [COMMENTS_READ, RUNS_READ, STATUS_READ]


@pytest.mark.parametrize("description", ["never-dispatched", "another-clause-marker", "⚖ marker-before-currency", "⚖ no-marker-no-check-read"])
def test_no_check_read_is_made_without_a_fingerprint_to_test(description):
    calls = _heads(_row(description))
    assert calls.count(COMMENTS_READ) == 1 and RUNS_READ not in calls and STATUS_READ not in calls


def test_the_comments_read_is_made_once():
    assert _heads(_row("⚖ debounced")).count(COMMENTS_READ) == 1


def test_a_failed_check_read_names_the_pull_request():
    assert _row("⚖ check-runs-unreadable").stderr.startswith(f"UNREADABLE: {REPO}#3147 the check runs read")
    assert _row("⚖ status-unreadable").stderr.startswith(f"UNREADABLE: {REPO}#3147 the status read")
