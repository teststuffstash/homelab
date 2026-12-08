"""The 5 labelled LAUNCH-BUNDLE-FIX-ROUND cases: the rows of "The fix-round items" that run over the
recorded world `homelab-4193-fix-round`.

id = the row's description cell. The `reviews_read` / `arbitrate_on` cells are prose, so the case
carrying the row's id sets up what they describe; a varied answer is a copy, the world's own answer
is never changed. The row `agent-session-paginated-reviews` has no case (its world is hand-written).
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
    "context-prefetch/fix-round-unreadable",
    "the reviews read fails",
]
REPO, ISSUE, PR = "teststuffstash/homelab", 4191, 4193
RULING_ON_PR = "## Coordinator Ruling (homelab-agents-1234[bot], 2026-12-06T06:06:32Z)"
RULING_ON_ISSUE = "## Coordinator Ruling (homelab-agents-1234[bot], 2026-12-06T06:06:30Z)"


def _without_ruling(comments):
    return [c for c in copy.deepcopy(comments) if not str(c.get("body")).startswith("ARBITRATE")]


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
        answer = world.answer(call)
        if case_id == "context-prefetch/fix-round-unreadable" and call == reviews_call(REPO, PR):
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
        if md_cell != "—":
            assert isinstance(result, FixRound)
            pairs = re.findall(r"(\w+) \((\d\d:\d\d:\d\dZ)\)", md_cell)
            headings = [ln for ln in result.reviews_md.splitlines() if ln.startswith("### ")]
            assert len(headings) == len(pairs)
            for heading, (state, time) in zip(headings, pairs, strict=True):
                assert f" — {state} (2026-12-06T{time})" in heading

    arb_cell = row["arbitration_md?"]
    with allure.step(f"then arbitration.md carries {arb_cell}"):
        if arb_cell == "—":
            if isinstance(result, FixRound) and case_id == "context-prefetch/fix-round":
                assert result.arbitration_md is None
        else:
            assert isinstance(result, FixRound)
            assert result.arbitration_md is not None
            first = result.arbitration_md.splitlines()[0]
            assert first == (RULING_ON_PR if case_id == "context-prefetch/fix-round-with-arbitration" else RULING_ON_ISSUE)
