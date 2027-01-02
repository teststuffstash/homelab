"""SCAN-CLAUSE-GOAL (specs/scan-decision.md): the merged-closeout entry, `#### Which closed or merged issue gets a merged-closeout unit?`.

One case per row: the description cell is the case id verbatim, every other header cell a parameter (tests/page.py) decoded HERE into value
overrides on the recorded world `closeout`. The entry runs as a process: `python -m scan_island.scan.clauses.merged_closeout teststuffstash/homelab`.
The recording holds no closed issue updated in the window and no pull request of the last day, so a row's state is the picked element's fields
overridden relative to the real clock (the window is 21 days). The one open recorded issue, #4892, is referenced by the open pull request #4932; the
rows of leg 3 override that reference away and the issue's `Base: goal/…` block (the recorded issue is a goal child) (the `ilg06-*` rows state that no open pull request references the issue).
"""

from __future__ import annotations

import datetime as dt
import json
import sys

import allure
import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .world import World

TABLES = tables(SPECS / "scan-decision.md")
WORLD = "closeout"
REPO = World(WORLD).provenance["repo"]
ENTRY = [sys.executable, "-m", "scan_island.scan.clauses.merged_closeout", REPO]
FACTS = {"live_workers": [], "session_pods": [], "live_worker_pods": 0, "pr_session_pods": []}
OPEN_LISTS = ("issue-list.open.agent.review.json", "issue-list.open.agent.in-progress.json", "issue-list.open.agent.blocked.json")
CLOSED = "issue-list.closed.agent.review.json"
OPEN = "issue-list.open.agent.review.json"
MERGED = "pr-list.merged.master.json"
OPEN_PRS = "pr-list.json"
QUESTION = "Which closed or merged issue gets a merged-closeout unit?"
NAMES, ROWS = params(TABLES, QUESTION)
CLOSED_N = 2255  # a recorded closed issue labelled `agent/review` alone: element 0 of the closed list
OPEN_N = 4892  # the recorded open issue labelled `agent/review`
M = 4926  # a recorded merged pull request: element 0 of the merged list


def ago(days: float) -> str:
    return (dt.datetime.now(dt.UTC) - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def label(w: World, file: str, name: str) -> None:
    w.add(file, (0, "labels"), copy_of=0, changes={("name",): name})


def neutral(w: World, keep: int | None = None) -> None:
    """Every recorded child of a Goal in the three open lists but `keep` is based on `master` (the recording's own `Base: goal/…` blocks are replaced)."""
    for file in OPEN_LISTS:
        for i, issue in enumerate(w.get(file, ())):
            if issue["number"] != keep and "Base: goal/" in issue["body"]:
                w.set(file, (i, "body"), "An issue of the default branch: no `Base:` line.")


def run_entry(w: World, tmp_path, facts: dict = FACTS, *extra: str):
    f = tmp_path / "facts.json"
    f.write_text(json.dumps(facts))
    return w.run([*ENTRY, *extra, "--facts", str(f)])


def build(issue: str, merged: str) -> tuple[World, int]:
    w = World(WORLD)
    neutral(w)
    assert w.get(CLOSED, (0, "number")) == CLOSED_N and w.get(OPEN, (0, "number")) == OPEN_N and w.get(MERGED, (0, "number")) == M
    if issue.startswith("closed"):
        n = CLOSED_N
        w.set(CLOSED, (0, "updatedAt"), ago(22 if "22 days" in issue else 1))
        if "`agent/done`" in issue:
            label(w, CLOSED, "agent/done")
        if "`agent/error`" in issue:
            w.set(CLOSED, (0, "labels", 0, "name"), "agent/in-progress")
            label(w, CLOSED, "agent/error")
    elif issue.startswith("open"):
        n = OPEN_N
        w.set(OPEN, (0, "updatedAt"), ago(1))
        w.set(OPEN, (0, "body"), "A default-branch issue: no `Base:` line.")  # the recorded #4892 is based on a goal branch
        for i, p in enumerate(w.get(OPEN_PRS, ())):
            if f"#{n}" in (p["body"] or ""):
                w.set(OPEN_PRS, (i, "body"), "a pull request that no longer names the issue")
        w.set(MERGED, (0, "mergedAt"), ago(1))
        w.set(MERGED, (0, "body"), f"Implements #{n}" if "Implements" in merged else f"Related to #{n}, a sibling seam")
    else:
        assert issue == "the closed-issue list read fails"
        n = CLOSED_N
        w.fault(CLOSED, "fail")
    return w, n


@rule("SCAN-CLAUSE-GOAL")
@pytest.mark.parametrize(", ".join(NAMES), ROWS)
def test_the_merged_closeout_entry(tmp_path, world, issue, merged_pull_request, expected_expect, expected_exit):
    assert world == WORLD
    w, n = build(issue, merged_pull_request)
    with allure.step(f"Given the recorded world with the issue state {issue!r} and the pull request {merged_pull_request!r}"):
        pass
    with allure.step("When the merged-closeout entry runs"):
        r = run_entry(w, tmp_path)
    with allure.step(f"Then the line is {expected_expect} and the exit {expected_exit}"):
        assert r.rc == int(expected_exit), r.stdout + r.stderr
        assert [c for c in r.calls if c["kind"] == "write"] == []
        if expected_expect == "`unreadable`":
            assert r.stdout == ""
            assert r.stderr.startswith(f"UNREADABLE: {REPO} "), r.stderr
            assert r.stderr.count("\n") == 1
        else:
            assert r.stderr == ""
            want = "" if expected_expect == "no unit" else ticks(expected_expect)[0].replace("<n>", str(n)).replace("<m>", str(M)).replace("\\|", "|") + "\n"
            assert r.stdout == want


# --- SCAN-CLAUSE-PHANTOM: `#### Which closed issue loses its stale label?` ---

STALE_ARGS, STALE_ROWS = params(TABLES, "Which closed issue loses its stale label?")
DONE_PR = 4002


@rule("SCAN-CLAUSE-PHANTOM")
@pytest.mark.parametrize(STALE_ARGS, STALE_ROWS)
def test_which_closed_issue_loses_its_stale_label(tmp_path, world, labels, merged_pr, session_pods, live_workers, expected_lines):
    assert world == WORLD
    w = World(WORLD)
    neutral(w)
    w.set(CLOSED, (0, "updatedAt"), ago(1))
    names = ticks(labels)
    w.set(CLOSED, (0, "labels", 0, "name"), names[0])
    for extra in names[1:]:
        label(w, CLOSED, extra)
    w.set(MERGED, (0, "number"), DONE_PR)
    w.set(MERGED, (0, "body"), ticks(merged_pr)[0] if "`" in merged_pr else merged_pr)
    facts = {**FACTS, "session_pods": [] if session_pods == "empty" else [int(session_pods)], "live_workers": [] if live_workers == "empty" else [int(live_workers)]}
    with allure.step(f"Given the closed issue #{CLOSED_N} labelled {labels}, merged by {merged_pr!r}"):
        pass
    with allure.step("When the merged-closeout entry runs"):
        r = run_entry(w, tmp_path, facts)
    unit = f"unit merged-closeout|homelab|issue-{CLOSED_N} master"
    done = f"report merged-closeout-done {REPO}#{CLOSED_N} pr={DONE_PR}"
    with allure.step(f"Then it prints {expected_lines}"):
        assert r.rc == 0, r.stderr
        assert r.stderr == ""
        assert r.stdout.splitlines() == [{"unit": unit, "done": done}[x] for x in ticks(expected_lines)]
        assert [c for c in r.calls if c["kind"] == "write"] == []


# --- SCAN-CLAUSE-PHANTOM: `#### Which open review issue is parked as stale?` ---

REVIEW_ARGS, REVIEW_ROWS = params(TABLES, "Which open review issue is parked as stale?")


@rule("SCAN-CLAUSE-PHANTOM")
@pytest.mark.parametrize(REVIEW_ARGS, REVIEW_ROWS)
def test_which_open_review_issue_is_parked_as_stale(
    tmp_path, world, default_branch, base, issue, open_pull_requests, merged_pull_request, live_workers, session_pods, expected_line, expected_exit
):
    assert world == WORLD
    w = World(WORLD)
    neutral(w)
    assert w.get(OPEN, (0, "number")) == OPEN_N and w.get(MERGED, (0, "number")) == M
    names = ticks(issue)
    at = [x["name"] for x in w.get(OPEN, (0, "labels"))].index("agent/review")
    w.set(OPEN, (0, "labels", at, "name"), names[0])
    for extra in names[1:]:
        label(w, OPEN, extra)
    w.set(OPEN, (0, "body"), "No base line." if base == "none" else f"Base: {ticks(base)[0]}")
    w.set(OPEN, (0, "updatedAt"), ago(int(issue.split("updated ")[1].split()[0])))
    if open_pull_requests == "none mentions it":
        for i, p in enumerate(w.get(OPEN_PRS, ())):
            if f"#{OPEN_N}" in (p["body"] or ""):
                w.set(OPEN_PRS, (i, "body"), "")
    if merged_pull_request != "none":
        w.set(MERGED, (0, "mergedAt"), ago(int(merged_pull_request.split()[1])))
        w.set(MERGED, (0, "body"), ticks(merged_pull_request)[0])
    facts = {**FACTS, "live_workers": [] if live_workers == "empty" else [int(live_workers)], "session_pods": [] if session_pods == "empty" else [int(session_pods)]}
    with allure.step(f"Given a {default_branch} default branch and #{OPEN_N} {issue}, Base: {base}, open pull requests: {open_pull_requests}, merged pull request: {merged_pull_request}"):
        pass
    with allure.step("When the merged-closeout entry runs"):
        r = run_entry(w, tmp_path, facts, "--default-branch", ticks(default_branch)[0])
    with allure.step(f"Then the line is {expected_line} and the exit {expected_exit}"):
        assert r.rc == int(expected_exit), r.stdout + r.stderr
        assert r.stderr == ""
        stale = f"report merged-closeout-review-stale {REPO}#{OPEN_N} pr="
        want = {
            "stale(-)": [stale + "-"],
            f"stale({M})": [stale + str(M)],
            "held": [f"report merged-closeout-mention-held {REPO}#{OPEN_N} pr={M}"],
            "none": [],
        }[expected_line]
        assert r.stdout.splitlines() == want
        assert [c for c in r.calls if c["kind"] == "write"] == []
