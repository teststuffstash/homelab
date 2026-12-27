"""Gate check of the trust cases — carries no rule() label."""

from __future__ import annotations

import test_trust_cases
from gh_worlds import load_gh_world
from launch.directive import comments_call, read_directive
from launch.fix_round import conversation_call, read_fix_round, reviews_call
from test_trust_cases import CASES, ISSUE, ITEM, PR, REPO, ROWS, read_for

WORLD = "homelab-4193-fix-round"
BOT = "Bot"


def _world():
    return load_gh_world(WORLD)


def test_every_trust_row_has_a_case_and_every_case_a_row() -> None:
    assert len(ROWS) == 34
    assert len({r.id for r in ROWS}) == 34
    assert set(ITEM) == {r.id for r in ROWS}
    params = test_trust_cases.test_who_reaches_the_worker.pytestmark[0].args[1]
    assert [p.id for p in params] == [r.id for r in ROWS]
    assert all(any(m.name == "rule" for m in p.marks) for p in params)
    assert all(r["world"] == WORLD for r in ROWS)
    assert set(CASES) == set(ITEM)


def _sig(answer):
    return [(c["user"]["login"], c["user"]["type"], c["author_association"], c["created_at"]) for c in answer]


def test_the_recorded_world_authors() -> None:
    w = _world()
    ag, it = "homelab-agents-1234[bot]", "homelab-intake[bot]"
    assert _sig(w.answer(comments_call(REPO, ISSUE))) == [
        (it, BOT, "NONE", "2026-12-06T05:35:54Z"),
        (it, BOT, "NONE", "2026-12-06T05:36:03Z"),
        (ag, BOT, "CONTRIBUTOR", "2026-12-06T05:49:43Z"),
        (ag, BOT, "CONTRIBUTOR", "2026-12-06T06:06:30Z"),
        (ag, BOT, "CONTRIBUTOR", "2026-12-06T06:15:59Z"),
    ]
    assert _sig(w.answer(conversation_call(REPO, PR))) == [
        (ag, BOT, "CONTRIBUTOR", "2026-12-06T05:54:00Z"),
        (ag, BOT, "CONTRIBUTOR", "2026-12-06T06:06:32Z"),
    ]
    both = w.answer(comments_call(REPO, ISSUE)) + w.answer(conversation_call(REPO, PR))
    assert [c["created_at"] for c in both if str(c["body"]).startswith("ARBITRATE")] == [
        "2026-12-06T06:06:30Z",
        "2026-12-06T06:06:32Z",
    ]
    assert all(r["user"]["type"] == BOT for r in w.answer(reviews_call(REPO, PR)))


def test_the_recorded_world_unvaried_withholds_nothing() -> None:
    w = _world()
    directive = read_directive(REPO, ISSUE, w.answer)
    assert "withheld" not in directive.issue_md.splitlines()[-1]
    assert directive.issue_md.count("\n### ") == 5
    fix = read_fix_round(REPO, PR, w.answer(comments_call(REPO, ISSUE)), w.answer)
    assert fix.reviews_md.count("\n### ") == 4


def test_read_for_varies_a_copy_only() -> None:
    w = _world()
    call = comments_call(REPO, ISSUE)
    varied = read_for("a forged ruling on the issue", w)(call)
    own = w.answer(call)
    assert varied[3]["user"]["type"] == "User"
    assert varied[3]["author_association"] == "NONE"
    assert own[3]["user"]["type"] == BOT
    assert [e for i, e in enumerate(varied) if i != 3] == [e for i, e in enumerate(own) if i != 3]


def test_a_removing_row_runs_with_the_key_absent() -> None:
    w = _world()
    call = comments_call(REPO, ISSUE)
    varied = read_for("an item with no user and an outsider's association", w)(call)
    assert "user" not in varied[2]
    assert varied[2]["author_association"] == "NONE"
    varied = read_for("a user whose answer has no association", w)(call)
    assert "author_association" not in varied[2]
    assert varied[2]["user"]["type"] == "User"
    assert "user" in w.answer(call)[2] and "author_association" in w.answer(call)[2]


def test_a_null_term_row_runs_with_the_key_null() -> None:
    w = _world()
    call = comments_call(REPO, ISSUE)
    varied = read_for("a user's comment whose association is null", w)(call)[2]
    assert "author_association" in varied and varied["author_association"] is None
    assert varied["user"]["type"] == "User"
    varied = read_for("a type of null is judged on its association", w)(call)[2]
    assert "type" in varied["user"] and varied["user"]["type"] is None
    assert w.answer(call)[2]["user"]["type"] == BOT


def test_a_text_row_replaces_one_entry_of_a_copy() -> None:
    w = _world()
    call = comments_call(REPO, ISSUE)
    varied = read_for("an entry of the issue's comment list that is no object", w)(call)
    own = w.answer(call)
    assert varied[2] == "not an object"
    assert isinstance(own[2], dict)
    assert varied[:2] + varied[3:] == own[:2] + own[3:]


def test_a_row_that_varies_the_user_leaves_the_world_as_recorded() -> None:
    w = _world()
    call = comments_call(REPO, ISSUE)
    login = w.answer(call)[2]["user"]["login"]
    assert read_for("an item whose user is null and an outsider's association", w)(call)[2]["user"] is None
    assert read_for("an item whose user is a text", w)(call)[2]["user"] == login
    varied = read_for("a user with no type is judged on its association", w)(call)[2]["user"]
    assert "type" not in varied
    assert varied["login"] == login
    assert w.answer(call)[2]["user"]["type"] == BOT
