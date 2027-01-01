"""The 8 labelled LAUNCH-BUNDLE-FIX-ROUND cases: the rows of "The fix-round items", run over the
recorded world `homelab-4193-fix-round`.

id = the row's description cell. The `reviews_read` / `arbitrate_on` cells are prose, so the case
carrying the row's id sets up what they describe; a varied answer is a copy, the world's own answer
is never changed.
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
from launch.fix_round import FixRound, conversation_call, read_fix_round, reviews_call
from page import table_under

CONTEXT = Path(__file__).resolve().parent.parent / "specs" / "context.md"
ROWS = table_under("The fix-round items", page=CONTEXT)
CASES = {r.id: r for r in ROWS}
CASE_IDS = [
    "context-prefetch/fix-round",
    "context-prefetch/fix-round-with-arbitration",
    "the ruling is on the issue only",
    "a PR with no review",
    "the reviews read fails",
    "the newest review is on the second page",
    "a review with no time stands last",
    "no review has a time: they stand in the answer's order, reversed",
]
REPO, ISSUE, PR = "teststuffstash/homelab", 4191, 4193
RULING_ON_PR = "## Coordinator Ruling (homelab-agents-1234[bot], 2026-12-06T06:06:32Z)"
RULING_ON_ISSUE = "## Coordinator Ruling (homelab-agents-1234[bot], 2026-12-06T06:06:30Z)"


def _without_ruling(comments):
    return [c for c in copy.deepcopy(comments) if not str(c.get("body")).startswith("ARBITRATE")]


def _two_pages(reviews):
    """A copy of the recorded reviews: 100 × `CHANGES_REQUESTED`, then `APPROVED` and `DISMISSED`."""
    at = {r["submitted_at"][11:]: r for r in copy.deepcopy(reviews)}
    return {
        reviews_call(REPO, PR): [at["05:59:23Z"]] * 100,
        reviews_call(REPO, PR, 2): [at["06:15:18Z"], at["05:56:04Z"]],
    }


def _without_times(case_id: str, reviews):
    """A copy of the recorded reviews with `submitted_at` removed where the row's `reviews_read` says."""
    varied = copy.deepcopy(reviews)
    for r in varied:
        if case_id == "no review has a time: they stand in the answer's order, reversed" or r["state"] == "CHANGES_REQUESTED":
            del r["submitted_at"]
    return varied


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-BUNDLE-FIX-ROUND"), id=i) for i in CASE_IDS])
def test_fix_round_items(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    world = load_gh_world(row["world"])
    issue_comments = world.answer(comments_call(REPO, ISSUE))

    drop_issue = case_id == "context-prefetch/fix-round"
    drop_pr = case_id in ("context-prefetch/fix-round", "the ruling is on the issue only")
    if drop_issue:
        issue_comments = _without_ruling(issue_comments)

    def read(call: str):
        if case_id == "the reviews read fails" and call == reviews_call(REPO, PR):
            raise RuntimeError("boom")
        if case_id == "the newest review is on the second page":
            paged = _two_pages(world.answer(reviews_call(REPO, PR)))
            if call in paged:
                return paged[call]
        answer = world.answer(call)
        if row["reviews_read"].startswith("the recorded answer, with ") and call == reviews_call(REPO, PR):
            return _without_times(case_id, answer)
        if row["reviews_read"] == "empty" and call == reviews_call(REPO, PR):
            return []
        if drop_pr and call == conversation_call(REPO, PR):
            return _without_ruling(answer)
        return answer

    with allure.step(f"when the reviews read is {row['reviews_read']} and a trusted ARBITRATE is on {row['arbitrate_on']}"):
        result = read_fix_round(REPO, PR, issue_comments, read)

    rc_cell = row["rc?"]
    with allure.step(f"then the dispatch ends with {rc_cell}"):
        if rc_cell == "—":
            assert isinstance(result, FixRound)
        else:
            assert isinstance(result, Deferral)
            assert result.rc == int(rc_cell.split()[0])
            assert result.line.startswith(
                "→ dispatch deferred — directive unreadable (" + reviews_call(REPO, PR) + ")"
            )

    items_cell = row["items?"]
    with allure.step(f"then the index lines are {items_cell}"):
        if items_cell != "—":
            assert isinstance(result, FixRound)
            parts = items_cell.split(", ")
            assert len(parts) == 3
            for k, part in enumerate(parts):
                name, rest = part.split(" ", 1)
                assert result.index[k].startswith(f"{name}.md  {rest}")

    md_cell = row["reviews_md?"]
    with allure.step(f"then reviews.md is ordered {md_cell}"):
        if md_cell == "no review":
            assert isinstance(result, FixRound)
            assert result.reviews_md == "## Reviews (newest first)\n\n_(no review on this PR)_\n"
        elif md_cell != "—":
            assert isinstance(result, FixRound)
            pairs = [
            (state, time)
            for count, state, time in re.findall(r"(?:(\d+) × )?(\w+) \((\d\d:\d\d:\d\dZ|unknown)\)", md_cell)
            for _ in range(int(count or 1))
        ]
            headings = [ln for ln in result.reviews_md.splitlines() if ln.startswith("### ")]
            assert len(headings) == len(pairs)
            for heading, (state, time) in zip(headings, pairs, strict=True):
                stamp = time if time == "unknown" else f"2026-12-06T{time}"
                assert heading.endswith(f" — {state} ({stamp})")

    arb_cell = row["arbitration_md?"]
    with allure.step(f"then arbitration.md carries {arb_cell}"):
        if arb_cell == "—":
            if isinstance(result, FixRound) and case_id == "context-prefetch/fix-round":
                assert result.arbitration_md is None
        else:
            assert isinstance(result, FixRound)
            assert result.arbitration_md is not None
            first = result.arbitration_md.splitlines()[0]
            assert first == (RULING_ON_PR if "PR conversation" in arb_cell else RULING_ON_ISSUE)
