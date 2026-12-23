"""Gate checks of the duplicate-guard cases — carry no rule() label."""

from __future__ import annotations

import pytest

import test_duplicate_cases as cases
from gh_worlds import load_gh_world
from launch.directive import Deferral
from launch.duplicate import Clear, Refusal, check_duplicate, open_prs_call, strongly_links

REPO = cases.REPO
WORLD = "homelab-open-prs"
DUP = "PREFLIGHT REFUSED: issue #7 has multiple open PRs — resolve duplicates before dispatching (FU-042)."


def test_every_case_is_a_row_and_carries_the_rule() -> None:
    assert len(cases.ROWS) == 15
    assert len(cases.CASE_IDS) == 13
    marks = cases.test_duplicates.pytestmark[0]
    assert marks.args[0] == "case_id"
    params = marks.args[1]
    ids = [p.id for p in params]
    assert ids == cases.CASE_IDS
    assert set(ids) <= {r.id for r in cases.ROWS}
    assert all(any(m.name == "rule" for m in p.marks) for p in params)
    assert all(cases.ROW_BY_ID[i]["world"] == WORLD for i in ids)
    assert "fu042-wip-cap" in cases.ROW_BY_ID and "fu042-wip-cap" not in ids
    assert cases.ROW_BY_ID["fu042-wip-cap"]["world"] == "launcher-vars"


def test_the_call_text() -> None:
    assert open_prs_call("o/r") == "GET /repos/o/r/pulls?state=open&per_page=100"
    assert open_prs_call("o/r", 2) == "GET /repos/o/r/pulls?state=open&per_page=100&page=2"


def _recorded(branch: str, issue: int):
    world = load_gh_world(WORLD)
    asked: list[str] = []

    def read(call: str):
        asked.append(call)
        return world.answer(call)

    return check_duplicate(REPO, issue, branch, read), asked


def test_recorded_world_unvaried() -> None:
    head = "fix/issue-4222-fix-round-items"
    got, asked = _recorded("", 4222)
    assert got == Refusal(
        3,
        f"PREFLIGHT REFUSED: issue #4222 already has open PR #4226 (teststuffstash/homelab, branch {head})"
        f" — resume it with --work-branch {head}, don't fork it (FU-042).",
    )
    assert asked == [open_prs_call(REPO)]
    assert _recorded("fix/another-branch", 4222)[0] == Refusal(
        3,
        f"PREFLIGHT REFUSED: --work-branch fix/another-branch does not match open PR #4226's branch {head}"
        " — a resume must land on the PR's own branch (FU-042).",
    )
    assert _recorded("", 4024)[0] == Clear(None)
    assert _recorded("", 422)[0] == Clear(None)
    assert _recorded("fix/x", 1988)[0] == Clear(None)


@pytest.mark.parametrize("body", [
    "Fixes #7", "fixes: #7", "FIXED #7.", "fix #7", "close #7", "Closes #7", "closed #7", "resolve #7",
    "Resolves: #7", "resolved #7", "Implements #7", "x (fixes #7)", "`Fixes #7` is withheld", "a\nFixes #7\nb",
])
def test_strongly_links(body: str) -> None:
    assert strongly_links(body, 7) is True


@pytest.mark.parametrize("body", [
    "#7", "Refs #7", "see #7 and fixes it", "unresolved #7", "prefixes #7", "disclose #7", "Fixes #70",
    "Fixes #17", "Fixes  #7", "Fixes#7", "Fixes :#7", "implement #7", "implemented #7", "fixing #7",
    "Fixes #7a", "Fixes o/r#7", "", None, 7,
])
def test_does_not_strongly_link(body) -> None:
    assert strongly_links(body, 7) is False


def pr(n, body, head=None):
    return {"number": n, "body": body, "head": {"ref": head or f"fix/{n}"}}


def run(answers: dict, branch: str):
    def read(call: str):
        if call not in answers:
            raise KeyError(call)
        return answers[call]

    return check_duplicate("o/r", 7, branch, read)


C1 = open_prs_call("o/r")
C2 = open_prs_call("o/r", 2)


@pytest.mark.parametrize("branch", ["", "fix/1"])
def test_two_linked_refuse_whatever_the_branch(branch: str) -> None:
    assert run({C1: [pr(1, "Fixes #7"), pr(2, "closes #7")]}, branch) == Refusal(3, DUP)


def test_resume_among_unlinked_and_malformed() -> None:
    got = run({C1: [pr(1, None), {}, pr(2, "Fixes #7", "b")]}, "b")
    assert got == Clear("→ pre-flight: resuming open PR #2 on its branch b (fix round)")


@pytest.mark.parametrize("item", [None, "x", 7, []])
@pytest.mark.parametrize("branch", ["", "b"])
def test_an_item_that_is_not_an_object_defers_and_stops_the_reading(item, branch: str) -> None:
    got = run({C1: [pr(1, "Fixes #7", "b"), item]}, branch)
    assert got == Deferral(
        0,
        f"→ dispatch deferred — open-PR list unreadable ({C1}), cannot run the duplicate-PR guard (FU-042)"
        " — the next pass retries",
    )


def test_empty_list() -> None:
    assert run({C1: []}, "") == Clear(None)


def test_second_page_is_read() -> None:
    answers = {C1: [pr(i, "x") for i in range(100)], C2: [pr(100, "Fixes #7", "b")]}
    assert run(answers, "") == Refusal(
        3,
        "PREFLIGHT REFUSED: issue #7 already has open PR #100 (o/r, branch b)"
        " — resume it with --work-branch b, don't fork it (FU-042).",
    )


def test_second_page_unreadable_defers() -> None:
    got = run({C1: [pr(i, "Fixes #7") for i in range(100)]}, "")
    assert got == Deferral(
        0,
        f"→ dispatch deferred — open-PR list unreadable ({C2}), cannot run the duplicate-PR guard (FU-042)"
        " — the next pass retries",
    )


def test_non_list_answer_defers() -> None:
    got = run({C1: {"message": "x"}}, "")
    assert got == Deferral(
        0,
        f"→ dispatch deferred — open-PR list unreadable ({C1}), cannot run the duplicate-PR guard (FU-042)"
        " — the next pass retries",
    )


def test_prints_nothing(capsys) -> None:
    run({C1: [pr(1, "Fixes #7")]}, "")
    out = capsys.readouterr()
    assert out.out == "" and out.err == ""



def test_the_list_rows_are_cases() -> None:
    import test_duplicate_pages_cases as pages

    params = pages.test_a_list_the_row_states.pytestmark[0].args[1]
    assert [p.id for p in params] == pages.CASE_IDS == [r.id for r in pages.ROWS]
    assert len(params) == 31 and len(set(pages.CASE_IDS)) == 31
    assert all(any(m.name == "rule" for m in p.marks) for p in params)
    assert not set(pages.CASE_IDS) & {r.id for r in cases.ROWS}


@pytest.mark.parametrize("number", [None, True, False, 0, -3, 11.0, "11", [11]])
@pytest.mark.parametrize("head", [None, "no head", {}, {"ref": None}, {"ref": 3}, "text"])
@pytest.mark.parametrize("branch", ["", "fix/a"])
def test_a_linking_pr_that_cannot_be_named_defers(number, head, branch) -> None:
    def broken(extra):
        p = {"body": "Fixes #7", **extra}
        if number is not None:
            p["number"] = number
        if head != "no head":
            p["head"] = head
        return p

    got = run({C1: [broken({})]}, branch)
    assert got == Deferral(0, run({C1: {}}, "").line)


@pytest.mark.parametrize("bad", [{"number": 0}, {"number": 1.0}, {"head": None}, {}])
def test_two_linking_prs_refuse_even_when_one_cannot_be_named(bad) -> None:
    got = run({C1: [pr(1, "Fixes #7"), {"body": "Fixes #7", **bad}]}, "fix/1")
    assert got == Refusal(3, DUP)


def test_a_pr_that_cannot_be_named_on_the_second_page_names_that_page() -> None:
    answers = {C1: [pr(i, "x") for i in range(100)], C2: [{"body": "Fixes #7", "number": 5}]}
    got = run(answers, "")
    assert isinstance(got, Deferral) and C2 in got.line


@pytest.mark.parametrize("labels", [[], [{"name": "major"}]])
def test_arm_still_skips_an_item_that_is_not_an_object(labels) -> None:
    from launch.arm import fix_round_arming

    page = [None, {"number": 11, "head": {"ref": "fix/a"}, "labels": labels, "auto_merge": None}]
    got, lines = fix_round_arming("o/r", "fix/a", "", lambda call: page)
    assert (got, len(lines)) == (("1", 1) if labels else ("", 0))
