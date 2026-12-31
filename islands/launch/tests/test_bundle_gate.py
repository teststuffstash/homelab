"""Gate checks of the bundle cases — carries no rule() label."""

from __future__ import annotations

import pytest

from gh_worlds import load_gh_world
from launch.bundle import Bundle, assemble, read_bundle
from launch.ci_red import CiFailure
from launch.delivery import deliver
from launch.directive import Deferral, Directive, comments_call, issue_call, read_directive_and_comments
from launch.fix_round import FixRound
from page import table_under
from test_bundle_cases import CASE_IDS, CASES, CONTEXT, ROWS

D = Directive("the issue\n")
FR = FixRound("the pr\n", "the reviews\n", None, ("pr.md  OK", "reviews.md  OK", "arbitration.md  MISSING  none"))
CI = CiFailure("the failure\n", "ci-failure.md  OK")
LATER = Deferral(0, "later")


def test_every_row_has_a_case() -> None:
    assert len(ROWS) == 7
    assert len({r.id for r in ROWS}) == 7
    required = {r.id for r in table_under("The required reads", page=CONTEXT)}
    assert not required & {r.id for r in ROWS}
    from test_bundle_cases import test_bundle_index
    params = test_bundle_index.pytestmark[0].args[1]
    assert [p.id for p in params] == [r.id for r in ROWS] == CASE_IDS
    assert all(any(m.name == "rule" for m in p.marks) for p in params)
    assert all(CASES[i]["world"] == "launcher-vars" for i in CASE_IDS)
    assert {CASES[i]["rc?"] for i in CASE_IDS} == {"—", "0 (deferred)"}


def test_the_first_deferral_wins() -> None:
    first = Deferral(0, "first")
    assert assemble(first, LATER, LATER) is first
    assert assemble(D, first, LATER) is first
    assert assemble(D, FR, first) is first
    assert assemble(first, None, None) is first


def test_not_a_fix_round_lists_two_items() -> None:
    two = Bundle(("index.txt  OK", "issue.md  OK"), (("index.txt", "index.txt  OK\nissue.md  OK\n"), ("issue.md", "the issue\n")))
    assert assemble(D, None, None) == two
    assert assemble(D, None, CI) == two
    assert assemble(D, None, LATER) == two


def test_no_ci_red_answer_lists_five_lines() -> None:
    got = assemble(D, FR, None)
    assert isinstance(got, Bundle)
    assert got.index == ("index.txt  OK", "issue.md  OK", *FR.index)
    assert [n for n, _ in got.files] == ["index.txt", "issue.md", "pr.md", "reviews.md"]


def test_the_files_of_a_whole_fix_round() -> None:
    assert dict(assemble(D, FR, CI).files) == {
        "index.txt": "index.txt  OK\nissue.md  OK\npr.md  OK\nreviews.md  OK\narbitration.md  MISSING  none\nci-failure.md  OK\n",
        "issue.md": "the issue\n",
        "pr.md": "the pr\n",
        "reviews.md": "the reviews\n",
        "ci-failure.md": "the failure\n",
    }


def test_delivery_takes_the_index() -> None:
    got = assemble(D, FR, CI)
    refused = "MISSING  argv fallback (ConfigMap create refused)"
    assert deliver("fix-round", list(got.index), lambda: False).index == (
        "index.txt  OK",
        "issue.md  OK",
        f"pr.md  {refused}",
        f"reviews.md  {refused}",
        "arbitration.md  MISSING  none",
        f"ci-failure.md  {refused}",
    )
    assert deliver("fix-round", list(got.index), lambda: True).index == got.index


ISSUE = {"title": "t", "body": "b", "labels": []}
COMMENT = {"user": {"login": "bot", "type": "Bot"}, "author_association": "NONE", "created_at": "c", "body": "x"}
ANSWERS = {issue_call("o/r", 7): ISSUE, comments_call("o/r", 7): [COMMENT]}


def test_the_reads_table_has_its_cases() -> None:
    import test_bundle_reads_cases as m

    rows = table_under("A ride's reads, one after the other", page=CONTEXT)
    assert len(rows) == 8
    assert len({r.id for r in rows}) == 8
    other = {r.id for r in table_under("The required reads", page=CONTEXT)} | {r.id for r in ROWS}
    assert not other & {r.id for r in rows}
    params = m.test_reads_one_after_the_other.pytestmark[0].args[1]
    assert [p.id for p in params] == [r.id for r in rows] == m.CASE_IDS
    assert all(any(mk.name == "rule" for mk in p.marks) for p in params)
    assert {r["world"] for r in rows} == {"homelab-1622-issue", "homelab-4193-fix-round", "homelab-150-red-round"}
    assert {r["log"] for r in rows} == {"—", "3 lines", "the read fails"}
    assert {r["rc?"] for r in rows} == {"—", "0 (deferred)"}
    assert {r["varied"] for r in rows} == {
        "as recorded",
        "the issue's comments read fails",
        "the reviews read answers an empty list",
        "the conclusion of the check run ci is replaced by success",
    }


def test_the_ci_failure_file_of_a_red_head() -> None:
    world = load_gh_world("homelab-150-red-round")
    got = read_bundle(
        "teststuffstash/homelab",
        148,
        "fix/issue-148-resolve-leg-open-issue-no-comment",
        150,
        world.answer,
        lambda call: "line 1\nline 2\nline 3\n",
    )
    assert isinstance(got, Bundle)
    assert dict(got.files)["ci-failure.md"].splitlines() == [
        "## CI Failures (head 5c44ba08)",
        "",
        "| Check | Conclusion | URL |",
        "|---|---|---|",
        "| ci | failure | https://github.com/teststuffstash/homelab/actions/runs/31271869336/job/93139103491 |",
        "",
        "## Log tail (last 200 lines)",
        "### ci",
        "```",
        "line 1",
        "line 2",
        "line 3",
        "```",
    ]


def test_directive_and_comments() -> None:
    calls: list[str] = []

    def read(call: str):
        calls.append(call)
        return ANSWERS[call]

    got = read_directive_and_comments("o/r", 7, read)
    assert isinstance(got[0], Directive)
    assert got[1] == (COMMENT,)
    assert calls == [issue_call("o/r", 7), comments_call("o/r", 7)]
    assert read_directive_and_comments("o/r", 7, lambda call: None) == (
        Deferral(0, f"→ dispatch deferred — directive unreadable ({issue_call('o/r', 7)}) — the next pass retries"),
        (),
    )


@pytest.mark.parametrize("work_branch,pr", [("", None), ("b", None), ("", 9)])
def test_not_a_fix_round_reads_the_directive_only(work_branch: str, pr: int | None) -> None:
    calls: list[str] = []

    def read(call: str):
        calls.append(call)
        return ANSWERS[call]

    def read_text(call: str) -> str:
        pytest.fail(f"read_text called: {call}")

    got = read_bundle("o/r", 7, work_branch, pr, read, read_text)
    assert isinstance(got, Bundle)
    assert got.index == ("index.txt  OK", "issue.md  OK")
    assert calls == [issue_call("o/r", 7), comments_call("o/r", 7)]
