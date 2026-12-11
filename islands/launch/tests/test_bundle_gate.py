"""Gate checks of the bundle cases — carries no rule() label."""

from __future__ import annotations

from launch.bundle import Bundle, assemble
from launch.ci_red import CiFailure
from launch.delivery import deliver
from launch.directive import Deferral, Directive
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
