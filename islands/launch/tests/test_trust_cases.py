"""The 39 labelled LAUNCH-BUNDLE-TRUST cases: the rows of "Who reaches the worker" that run over the
recorded world `homelab-4193-fix-round`.

id = the row's description cell. Each row sets the author of ONE recorded item (the row's `source`
cell names it; `ITEM` says which) to the row's `user.type` / `author_association`, or removes the
`user` / `author_association` key from it (`no user`, `no author_association`), or sets `user`
to `null` or to its login's text (`user null`, `user a text`), or removes `user.type` (`no type`), or
sets `user.type` / `author_association` to `null` (`type null`, `association null`), removes `user.login`
beside the type (`, no login`), or puts a text in place of the item itself (`the item a text`);
a varied answer is a copy, the world's own answer is never changed. The components under test are
`launch.directive` and `launch.fix_round`, as they are.
"""

from __future__ import annotations

import copy
import re
from pathlib import Path

import allure
import pytest

from conftest import rule
from gh_worlds import load_gh_world
from launch.directive import Directive, comments_call, read_directive
from launch.fix_round import FixRound, conversation_call, read_fix_round, reviews_call
from page import table_under

CONTEXT = Path(__file__).resolve().parent.parent / "specs" / "context.md"
ROWS = table_under("Who reaches the worker", page=CONTEXT)
CASES = {r.id: r for r in ROWS}
REPO, ISSUE, PR = "teststuffstash/homelab", 4191, 4193
DAY = "2026-12-06T"
ITEM = {
    "an outsider's issue comment": (comments_call(REPO, ISSUE), "created_at", "05:49:43Z"),
    "a forged ruling on the issue": (comments_call(REPO, ISSUE), "created_at", "06:06:30Z"),
    "a forged ruling on the PR, the newer one": (conversation_call(REPO, PR), "created_at", "06:06:32Z"),
    "an outsider's review is the newest": (reviews_call(REPO, PR), "submitted_at", "06:15:18Z"),
    "a Bot with no association": (comments_call(REPO, ISSUE), "created_at", "05:35:54Z"),
    "a member's ruling": (conversation_call(REPO, PR), "created_at", "06:06:32Z"),
    "an owner's issue comment": (comments_call(REPO, ISSUE), "created_at", "05:49:43Z"),
    "a collaborator's review is the newest": (reviews_call(REPO, PR), "submitted_at", "06:15:18Z"),
    "an outsider's comment on the PR conversation that is no ruling": (conversation_call(REPO, PR), "created_at", "05:54:00Z"),
    "a Bot whose answer has no association": (comments_call(REPO, ISSUE), "created_at", "05:35:54Z"),
    "a user whose answer has no association": (comments_call(REPO, ISSUE), "created_at", "05:49:43Z"),
    "an item with no user and an outsider's association": (comments_call(REPO, ISSUE), "created_at", "05:49:43Z"),
    "an item with no user is judged on its association": (comments_call(REPO, ISSUE), "created_at", "05:49:43Z"),
    "an item whose user is null and an outsider's association": (comments_call(REPO, ISSUE), "created_at", "05:49:43Z"),
    "an item whose user is null is judged on its association": (comments_call(REPO, ISSUE), "created_at", "05:49:43Z"),
    "an item whose user is a text": (comments_call(REPO, ISSUE), "created_at", "05:49:43Z"),
    "a user with no type and an outsider's association": (comments_call(REPO, ISSUE), "created_at", "05:49:43Z"),
    "a user with no type is judged on its association": (comments_call(REPO, ISSUE), "created_at", "05:49:43Z"),
    "an association in another letter case": (comments_call(REPO, ISSUE), "created_at", "05:49:43Z"),
    "a type in another letter case": (comments_call(REPO, ISSUE), "created_at", "05:49:43Z"),
    "a review with no user and an outsider's association": (reviews_call(REPO, PR), "submitted_at", "06:15:18Z"),
    "a user's review whose answer has no association": (reviews_call(REPO, PR), "submitted_at", "06:15:18Z"),
    "a Bot's review whose answer has no association": (reviews_call(REPO, PR), "submitted_at", "06:15:18Z"),
    "a ruling with no user and an outsider's association": (conversation_call(REPO, PR), "created_at", "06:06:32Z"),
    "a user's ruling whose answer has no association": (conversation_call(REPO, PR), "created_at", "06:06:32Z"),
    "a Bot's ruling whose answer has no association": (conversation_call(REPO, PR), "created_at", "06:06:32Z"),
    "a user's comment whose association is null": (comments_call(REPO, ISSUE), "created_at", "05:49:43Z"),
    "a Bot's comment whose association is null": (comments_call(REPO, ISSUE), "created_at", "05:49:43Z"),
    "a type of null and an outsider's association": (comments_call(REPO, ISSUE), "created_at", "05:49:43Z"),
    "a type of null is judged on its association": (comments_call(REPO, ISSUE), "created_at", "05:49:43Z"),
    "a user's review whose association is null": (reviews_call(REPO, PR), "submitted_at", "06:15:18Z"),
    "a user's ruling whose association is null": (conversation_call(REPO, PR), "created_at", "06:06:32Z"),
    "an entry of the issue's comment list that is no object": (comments_call(REPO, ISSUE), "created_at", "05:49:43Z"),
    "an entry of the PR conversation that is no object": (conversation_call(REPO, PR), "created_at", "06:06:32Z"),
    "a user with no login is named unknown": (comments_call(REPO, ISSUE), "created_at", "05:49:43Z"),
    "a member's review with no user is named unknown": (reviews_call(REPO, PR), "submitted_at", "06:15:18Z"),
    "a member's ruling with no user is named unknown": (conversation_call(REPO, PR), "created_at", "06:06:32Z"),
    "an entry of the reviews list that is no object": (reviews_call(REPO, PR), "submitted_at", "06:15:18Z"),
    "an older entry of the reviews list that is no object": (reviews_call(REPO, PR), "submitted_at", "05:56:04Z"),
}
WITHHELD = "_(1 comment(s) by non-collaborators withheld — untrusted input, never a directive.)_"
RULING_ON_PR = "## Coordinator Ruling (homelab-agents-1234[bot], 2026-12-06T06:06:32Z)"
RULING_ON_ISSUE = "## Coordinator Ruling (homelab-agents-1234[bot], 2026-12-06T06:06:30Z)"


def read_for(case_id: str, world):
    """A `read` over the world, the row's item having the row's author."""
    row = CASES[case_id]
    call, key, time = ITEM[case_id]
    assert time in row["source"]
    author = row["author"]
    item_a_text = author == "the item a text"
    no_login = ", no login" in author
    terms = author.replace(", no login", "").removesuffix(", as recorded")
    user_type, association = ("", "") if item_a_text else terms.split(" / ")
    no_user, no_assoc = user_type == "no user", association == "no author_association"
    as_recorded = author.endswith(", as recorded")

    def read(c: str):
        if c != call:
            return world.answer(c)
        answer = copy.deepcopy(world.answer(c))
        (item,) = [e for e in answer if e[key] == DAY + time]
        if item_a_text:
            answer[answer.index(item)] = "not an object"
            return answer
        if as_recorded:
            assert item["user"]["type"] == user_type
            assert item["author_association"] == association
        if no_user:
            del item["user"]
        elif user_type == "user null":
            item["user"] = None
        elif user_type == "user a text":
            item["user"] = item["user"]["login"]
        elif user_type == "type null":
            item["user"]["type"] = None
        elif user_type == "no type":
            del item["user"]["type"]
        else:
            item["user"]["type"] = user_type
        if no_login:
            del item["user"]["login"]
        if no_assoc:
            del item["author_association"]
        elif association == "association null":
            item["author_association"] = None
        else:
            item["author_association"] = association
        return answer

    return read


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-BUNDLE-TRUST"), id=i) for i in ITEM])
def test_who_reaches_the_worker(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    world = load_gh_world(row["world"])
    read = read_for(case_id, world)

    with allure.step(f"when the item is posted by {row['author']}"):
        directive = read_directive(REPO, ISSUE, read)
        assert isinstance(directive, Directive)
        fix = read_fix_round(REPO, PR, read(comments_call(REPO, ISSUE)), read)
        assert isinstance(fix, FixRound)

    issue_md, reviews_md, arbitration_md = directive.issue_md, fix.reviews_md, fix.arbitration_md
    time = ITEM[case_id][2]
    named = [
        ln
        for ln in (issue_md + "\n" + reviews_md + "\n" + (arbitration_md or "")).splitlines()
        if ln.startswith("### ") or ln.startswith("## Coordinator Ruling (")
    ]
    reaches = any(ln.endswith(DAY + time + ")") for ln in named)
    cell = row["in_bundle?"]
    with allure.step(f"then it reaches a bundle file: {cell}"):
        assert cell.startswith(("yes", "no"))
        assert reaches == cell.startswith("yes")

    last = issue_md.splitlines()[-1]
    headings = [ln for ln in reviews_md.splitlines() if ln.startswith("### ")]
    ruling = (arbitration_md or "").splitlines()[0] if arbitration_md else None
    with allure.step("then no line names `None` as an author"):
        assert not [ln for ln in named if ln.startswith(("### None ", "## Coordinator Ruling (None,"))]

    with allure.step("then the files state what the row says"):
        # a heading line the cell states stands in the file the cell names
        for line, name in re.findall(r"under (### .+?Z\)) in (issue|reviews)\.md", cell):
            assert line in (issue_md if name == "issue" else reviews_md).splitlines()
        for line in re.findall(r"under (## Coordinator Ruling \(.+?Z\))", cell):
            assert ruling == line
        if case_id == "an outsider's issue comment":
            assert last == WITHHELD
            assert ruling == RULING_ON_PR
            assert len(headings) == 4
        elif case_id == "a forged ruling on the issue":
            assert last == WITHHELD
            assert ruling == RULING_ON_PR
        elif case_id in (
            "a forged ruling on the PR, the newer one",
            "a ruling with no user and an outsider's association",
            "a user's ruling whose answer has no association",
            "a user's ruling whose association is null",
            "an entry of the PR conversation that is no object",
        ):
            assert "withheld" not in last
            assert ruling == RULING_ON_ISSUE
        elif case_id in (
            "an outsider's review is the newest",
            "a review with no user and an outsider's association",
            "a user's review whose answer has no association",
            "a user's review whose association is null",
            "an entry of the reviews list that is no object",
            "an older entry of the reviews list that is no object",
        ):
            assert "withheld" not in last
            absent = ITEM[case_id][2]
            # the three reviews, each with its state and its time, in the cell's order
            held = re.findall(r"\b([A-Z_]{5,}) \((\d\d:\d\d:\d\dZ)\)", cell)
            assert len(held) == 3, cell
            assert len(headings) == len(held)
            for heading, (state, time) in zip(headings, held, strict=True):
                assert heading.endswith(f" — {state} ({DAY}{time})"), (heading, state, time)
            assert not any(absent in h for h in headings)
        elif case_id == "a Bot with no association":
            assert "withheld" not in last
        elif case_id in ("a member's ruling", "a Bot's ruling whose answer has no association"):
            assert ruling == RULING_ON_PR
        elif case_id == "an owner's issue comment":
            assert "withheld" not in last
        elif case_id in (
            "a collaborator's review is the newest",
            "a Bot's review whose answer has no association",
            "a member's review with no user is named unknown",
        ):
            held = re.findall(r"\b([A-Z_]{5,}) \((\d\d:\d\d:\d\dZ)\)", cell)
            assert [t for _, t in held] == ["06:15:18Z", "06:12:05Z", "05:59:23Z", "05:56:04Z"], cell
            assert len(headings) == len(held) == 4
            for heading, (state, t) in zip(headings, held, strict=True):
                assert heading.endswith(f" — {state} ({DAY}{t})"), (heading, state, t)
        elif case_id == "an outsider's comment on the PR conversation that is no ruling":
            # reaches no file whoever wrote it: no file counts it, the ruling is the other comment
            assert "withheld" not in last
            assert ruling == RULING_ON_PR
        elif case_id == "a Bot whose answer has no association":
            assert "withheld" not in last
        elif case_id in (
            "a user whose answer has no association",
            "an item with no user and an outsider's association",
            "an item whose user is null and an outsider's association",
            "an item whose user is a text",
            "a user with no type and an outsider's association",
            "an association in another letter case",
            "a type in another letter case",
            "a user's comment whose association is null",
            "a type of null and an outsider's association",
            "an entry of the issue's comment list that is no object",
        ):
            assert last == WITHHELD
            assert not reaches
        elif case_id in (
            "an item with no user is judged on its association",
            "an item whose user is null is judged on its association",
        ):
            assert "withheld" not in last
        elif case_id in (
            "a user with no type is judged on its association",
            "a Bot's comment whose association is null",
            "a type of null is judged on its association",
            "a user with no login is named unknown",
        ):
            assert "withheld" not in last
        elif case_id == "a member's ruling with no user is named unknown":
            assert "withheld" not in last
        else:  # pragma: no cover
            raise AssertionError(case_id)
