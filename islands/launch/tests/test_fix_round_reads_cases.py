"""The 17 labelled LAUNCH-BUNDLE-FIX-ROUND cases of "What the fix round's other reads leave", run over
the recorded world `homelab-4193-fix-round`.

id = the row's description cell. The `varied` cell is prose, so the case carrying the row's id sets up
what it describes; a varied answer is a copy, the world's own answer is never changed.
"""

from __future__ import annotations

import copy
import re
from pathlib import Path

import allure
import pytest

from conftest import rule
from gh_worlds import load_gh_world
from launch.directive import Deferral, comments_call
from launch.fix_round import (
    FixRound,
    commits_call,
    conversation_call,
    pr_call,
    read_fix_round,
    reviews_call,
)
from page import table_under

CONTEXT = Path(__file__).resolve().parent.parent / "specs" / "context.md"
ROWS = table_under("What the fix round's other reads leave", page=CONTEXT)
CASES = {r.id: r for r in ROWS}
CASE_IDS = [
    "the PR and its own commits",
    "the PR read fails on a fix round",
    "the commits read fails",
    "the commits read answers no commit",
    "commits over two pages",
    "the newest review has no state",
    "the PR-conversation read fails",
    "a ruling on the conversation's second page",
    "the issue's ruling is the newer one",
    "two rulings of one time",
    "a longer word is no ruling",
    "a PR-conversation read whose second page fails counts as empty",
    "a reviews answer that holds no object defers",
    "a PR answer with no head",
    "a PR answer whose base names no branch",
    "a ruling with no time is the older one",
    "the only ruling has no time",
]
REPO, ISSUE, PR = "teststuffstash/homelab", 4191, 4193
# the legend's "as recorded"
TITLE = "launch island: extraSpecs switches the spec-process mount (LAUNCH-CARD-SPECS-PROCESS)"
SUBJECTS = {
    "40a0b5b5": "launch island: extraSpecs switches the spec-process mount, 8 rows (LAUNCH-CARD-SPECS-PROCESS)",
    "b1edc612": "context.md: paginated-reviews row carries its own cells",
}
COMMITS_HEADING = "## Commits (master...fix/issue-4191-extra-specs)"
FAILS = object()


def _ruling_comment(comments):
    return next(c for c in comments if c["body"].startswith("ARBITRATE"))


def _vary(case_id: str, cell: str, issue_comments: list, world) -> dict:
    """The answers the row changes, by call (`FAILS` = the read fails); `issue_comments` is a copy."""
    commits = copy.deepcopy(world.answer(commits_call(REPO, PR)))
    reviews = copy.deepcopy(world.answer(reviews_call(REPO, PR)))
    conversation = copy.deepcopy(world.answer(conversation_call(REPO, PR)))
    if case_id == "the PR read fails on a fix round":
        return {pr_call(REPO, PR): FAILS}
    if case_id == "the commits read fails":
        return {commits_call(REPO, PR): FAILS}
    if case_id == "the commits read answers no commit":
        return {commits_call(REPO, PR): []}
    if case_id == "commits over two pages":
        by_sha = {c["sha"][:8]: c for c in commits}
        return {commits_call(REPO, PR): [by_sha["40a0b5b5"]] * 100, commits_call(REPO, PR, 2): [by_sha["b1edc612"]]}
    if case_id == "the newest review has no state":
        next(r for r in reviews if r["submitted_at"] == "2026-12-06T06:15:18Z")["state"] = None
        return {reviews_call(REPO, PR): reviews}
    if case_id == "the PR-conversation read fails":
        return {conversation_call(REPO, PR): FAILS}
    if case_id == "a ruling on the conversation's second page":
        plain = next(c for c in conversation if c["created_at"] == "2026-12-06T05:54:00Z")
        assert not plain["body"].startswith("ARBITRATE")
        return {
            conversation_call(REPO, PR): [plain] * 100,
            conversation_call(REPO, PR, 2): [_ruling_comment(conversation)],
        }
    if case_id in ("the issue's ruling is the newer one", "two rulings of one time"):
        (stamp,) = re.findall(r"2026-12-06T\d\d:\d\d:\d\dZ", cell)
        _ruling_comment(issue_comments)["created_at"] = stamp
        return {}
    if case_id == "a longer word is no ruling":
        _ruling_comment(conversation)["body"] = cell.split("is replaced by ")[1]
        return {conversation_call(REPO, PR): conversation}
    if case_id == "a PR-conversation read whose second page fails counts as empty":
        plain = next(c for c in conversation if c["created_at"] == "2026-12-06T05:54:00Z")
        return {
            conversation_call(REPO, PR): [plain] * 99 + [_ruling_comment(conversation)],
            conversation_call(REPO, PR, 2): FAILS,
        }
    if case_id == "a reviews answer that holds no object defers":
        return {reviews_call(REPO, PR): ["not an object"]}
    if case_id in ("a PR answer with no head", "a PR answer whose base names no branch"):
        answer = copy.deepcopy(world.answer(pr_call(REPO, PR)))
        if case_id == "a PR answer with no head":
            del answer["head"]
        else:
            answer["base"]["ref"] = None
        return {pr_call(REPO, PR): answer}
    if case_id in ("a ruling with no time is the older one", "the only ruling has no time"):
        del _ruling_comment(conversation)["created_at"]
        if case_id == "the only ruling has no time":
            issue_comments.remove(_ruling_comment(issue_comments))
        return {conversation_call(REPO, PR): conversation}
    assert case_id == "the PR and its own commits" and cell == "nothing"
    return {}


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-BUNDLE-FIX-ROUND"), id=i) for i in CASE_IDS])
def test_fix_round_reads(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    world = load_gh_world(row["world"])

    with allure.step(f"given the recorded round, varied: {row['varied']}"):
        issue_comments = copy.deepcopy(world.answer(comments_call(REPO, ISSUE)))
        varied = _vary(case_id, row["varied"], issue_comments, world)

    unrecorded: list[str] = []

    def read(call: str):
        if call in varied:
            if varied[call] is FAILS:
                raise RuntimeError("boom")
            return varied[call]
        if call not in world.answers:
            unrecorded.append(call)  # the code swallows a failed read, so the strict miss is checked below
        return world.answer(call)

    with allure.step("when the fix round is read"):
        result = read_fix_round(REPO, PR, issue_comments, read)
        assert unrecorded == []

    rc_cell, what_cell = row["rc?"], row["what?"]
    with allure.step(f"then the dispatch ends with {rc_cell}, what: {what_cell}"):
        if rc_cell == "—":
            assert what_cell == "—"
            assert isinstance(result, FixRound)
        else:
            assert rc_cell == "0 (deferred)"
            assert result == Deferral(0, f"→ dispatch deferred — directive unreadable ({what_cell}) — the next pass retries")

    items_cell = row["items?"]
    with allure.step(f"then the index lines are {items_cell}"):
        if items_cell == "—":
            assert isinstance(result, Deferral)
        else:
            parts = items_cell.split(", ")
            assert len(parts) == 3
            for line, part in zip(result.index, parts, strict=True):
                name, state = part.split(" ")
                if state == "OK":
                    assert line == f"{name}.md  OK"
                else:
                    assert line.startswith(f"{name}.md  {state}  ")

    commits_cell = row["commits?"]
    with allure.step(f"then pr.md's commit lines are {commits_cell}"):
        if commits_cell == "—":
            assert isinstance(result, Deferral) or result.pr_md is None
        else:
            parts = commits_cell.split(" + ")
            heading = parts.pop(0) if parts[0].startswith("## Commits (") else COMMITS_HEADING
            expected: list[str] = []
            for part in parts:
                m = re.fullmatch(r"(?:(\d+) × )?([0-9a-f]{8})", part)
                expected += [f"{m[2]} {SUBJECTS[m[2]]}"] * int(m[1] or 1) if m else [part]
            lines = result.pr_md.splitlines()
            assert lines[0] == f"# PR #{PR}: {TITLE}"
            assert lines[lines.index(heading) + 1:] == expected

    ruling_cell = row["ruling?"]
    with allure.step(f"then arbitration.md carries {ruling_cell}"):
        if ruling_cell == "—":
            assert isinstance(result, Deferral)
        else:
            whose, time = re.fullmatch(r"(the PR conversation's|the issue's) comment \((\d\d:\d\d:\d\dZ|unknown)\)", ruling_cell).groups()
            call = comments_call(REPO, ISSUE) if whose == "the issue's" else conversation_call(REPO, PR)
            recorded = _ruling_comment(world.answer(call))
            stamp = time if time == "unknown" else f"2026-12-06T{time}"
            assert result.arbitration_md == (
                f"## Coordinator Ruling ({recorded['user']['login']}, {stamp})\n\n{recorded['body']}\n"
            )
