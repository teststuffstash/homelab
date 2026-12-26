"""The `no-op-after-directive-cr-*` cases of the replay family `arbitrate`, old member against the no-op-round check of `scan_island.scan.prs.changes_requested`.

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never
copied, rule 4). A case counts as compared only when both sides decided; any other new side is a failed comparison no
ruling passes. A differing case passes only with a ruling in `comparison/arbitrate-no-op-cr.rulings`.
Mechanism: tests/compare_scan_pr_noop.py.
"""

import sys

import allure
import pytest

from .compare_scan_pr_noop import (
    CASES,
    DIFFERS,
    DIRECTORIES,
    FAMILY,
    FLOOR,
    PREFIX,
    Case,
    Result,
    _gh,
    compare,
    family_entry,
    family_types,
    family_view,
    lift_comments,
    load_rulings,
    old_stream,
    verdict,
)

_RESULTS: dict[str, Result] = {}

DIRECTIVE = "2026-09-09T11:30:00Z"
ROUNDS = ["2026-09-09T10:05:00Z", "2026-09-09T11:00:00Z", "2026-09-09T12:00:00Z"]


def result(case: Case) -> Result:
    if case.name not in _RESULTS:
        _RESULTS[case.name] = compare(case)
    return _RESULTS[case.name]


def _case(short: str) -> Case:
    return next(c for c in CASES if c.directory == PREFIX + short)


def _directives(short: str) -> list[tuple[str, str, str | None, str]]:
    """The comments of a case's view that start with `ARBITRATE`: login, association, the author type its REST answer gives, time."""
    c = _case(short)
    types = family_types(c)
    listed = [x for x in family_view(c)["comments"] if x["body"].startswith("ARBITRATE")]
    return [(x["author"]["login"], x["authorAssociation"], types.get(x.get("id") or ""), x["createdAt"]) for x in listed]


def _events(short: str, kind: str) -> list[str]:
    [summary] = [x["body"] for x in family_view(_case(short))["comments"] if x["body"].startswith("<!-- agent-summary -->")]
    return [line.split(f"kind={kind} ts=")[1].split(" ")[0] for line in summary.split("\n") if f"kind={kind} ts=" in line]


@pytest.mark.parametrize("directory", DIRECTORIES)
def test_the_old_side_reproduces_its_own_expected_stream(directory):
    actual, expected = old_stream(Case(directory))
    assert actual == expected


def test_the_case_set_is_every_changes_requested_case_of_the_no_op_cases():
    assert [c.name for c in CASES] == [
        "no-op-after-directive-cr-first/1208",
        "no-op-after-directive-cr-second/1208",
        "no-op-after-directive-cr-outsider/1208",
        "no-op-after-directive-cr-outsider-late/1208",
        "no-op-after-directive-cr-rerun-spent/1208",
        "no-op-after-directive-cr-stale-directive/1208",
    ]
    assert len(CASES) == FLOOR == 6
    assert {p.name for p in FAMILY.iterdir() if p.is_dir() and p.name.startswith(PREFIX)} == set(DIRECTORIES)


def test_the_family_inputs_are_as_the_comparison_reads_them():
    for c in CASES:
        e = family_entry(c)
        assert e["reviewDecision"] == "CHANGES_REQUESTED" and e["author"] == {"login": "app/homelab-agents-1234"}
        assert e["labels"] == [] and e["headRefName"] == "fix/issue-1200-review-findings" and e["body"] == "Fixes #1200"
        # the source issue is open and not blocked, and no comment of it is read by the entry: every directive is on the pull request
        assert [(i["number"], [x["name"] for x in i["labels"]]) for i in _gh(c, "openall.json")] == [(1200, ["agent-fix", "agent/review", "task/build"])]
        assert _gh(c, "issue-view-1200.json") == {"comments": []}
        v = family_view(c)
        # one content commit, before the verdict and before every round: nothing is newer than the verdict
        assert [(x["committedDate"], x["messageHeadline"]) for x in v["commits"]] == [("2026-09-09T10:00:00Z", "fix: address the red step")]
        assert [(r["state"], r["submittedAt"]) for r in v["reviews"]] == [("CHANGES_REQUESTED", "2026-09-09T10:10:00Z")]
        assert _gh(c, "api-graphql.json")["data"]["repository"]["p1208"]["lastEditedAt"] is None
        assert not [x for x in v["comments"] if x["body"].startswith("blocked-on: ")]
    app = ("homelab-coordinator", "NONE", "Bot", DIRECTIVE)
    member = ("rasmus-soot", "MEMBER", None, DIRECTIVE)
    assert _directives("first") == [app] and _events("first", "stats") == ROUNDS
    assert _directives("second") == [member] and _events("second", "stats") == [*ROUNDS, "2026-09-09T13:00:00Z"]
    assert _directives("outsider") == [("drive-by-user", "NONE", "User", DIRECTIVE)] and _events("outsider", "stats") == ROUNDS
    assert _directives("outsider-late") == [app, ("drive-by-user", "NONE", "User", "2026-09-09T12:05:00Z")]
    assert _events("outsider-late", "stats") == ROUNDS
    assert _directives("rerun-spent") == [member] and _events("rerun-spent", "stats") == ROUNDS
    assert _events("rerun-spent", "noop-rerun") == ["2026-09-09T12:05:00Z"]
    assert _directives("stale-directive") == [("rasmus-soot", "MEMBER", None, "2026-09-09T09:30:00Z")]
    assert _events("stale-directive", "stats") == ROUNDS[:2]
    # a re-run was launched in two cases: the one whose second round completed after it, and the one where it completed none
    assert _events("second", "noop-rerun") == ["2026-09-09T12:05:00Z"]
    assert [short for short in ("first", "outsider", "outsider-late", "stale-directive") if _events(short, "noop-rerun")] == []


def test_the_lift_gives_a_comment_its_type_and_its_association():
    rec = {"body": "x", "created_at": "t", "updated_at": "t", "author_association": "COLLABORATOR", "user": {"login": "someone", "type": "User"}}
    c = _case("outsider-late")
    lifted = lift_comments(rec, family_view(c)["comments"], family_types(c))
    assert [(x["user"] and (x["user"]["login"], x["user"]["type"]), x["author_association"], x["created_at"]) for x in lifted] == [
        (None, "NONE", "2026-09-09T10:05:00Z"),
        (("homelab-coordinator", "Bot"), "NONE", DIRECTIVE),
        (("drive-by-user", "User"), "NONE", "2026-09-09T12:05:00Z"),
    ]
    # a member's comment the REST answer does not hold: no author type, trusted by its association alone
    [_, by_member] = lift_comments(rec, family_view(_case("second"))["comments"], family_types(_case("second")))
    assert by_member["user"] is None and by_member["author_association"] == "MEMBER"


@pytest.mark.parametrize("case", [pytest.param(c, id=c.name) for c in CASES])
def test_comparison(case):
    rulings = load_rulings()
    with allure.step(f"Given the old member's run of case {case.name} and the entry as one process over the recorded world"):
        res = result(case)
    with allure.step("Then both sides decided, and arbitrate-no-op-cr.rulings rules the difference"):
        problem = verdict(res, rulings.get(case.name))
        assert problem is None, problem


def test_the_floor_every_case_was_decided_on_both_sides():
    assert len([c for c in CASES if result(c).decided]) == FLOOR


def test_a_ruling_names_a_case_of_the_family():
    load_rulings()


def test_the_decisions_are_the_predicted_ones():
    assert {c.directory.removeprefix(PREFIX): (result(c).old, result(c).new) for c in CASES} == {
        "first": ("re-run 3", "re-run 3"),
        "second": ("no re-run", "no re-run"),
        "outsider": ("no re-run", "no re-run"),
        "outsider-late": ("re-run 3", "re-run 3"),
        "rerun-spent": ("no re-run", "no re-run"),
        "stale-directive": ("no re-run", "no re-run"),
    }


def test_no_case_differs():
    assert load_rulings() == {}
    assert not [c.name for c in CASES if result(c).differs]


# ── controls: the reds ───────────────────────────────────────────────────────────────────────────────

EXIT3 = [sys.executable, "-c", "import sys; sys.exit(3)"]
SILENT = [sys.executable, "-c", "pass"]
UNIT = [sys.executable, "-c", "print('unit changes-requested|homelab|pr-1208 master')"]
NOOP = [sys.executable, "-c", "print('report changes-requested-noop-round teststuffstash/homelab#1208')"]
RERUN2 = [sys.executable, "-c", "print('report changes-requested-noop-rerun teststuffstash/homelab#1208 round=2')"]


def test_control_a_new_side_that_exits_3_is_a_failed_comparison_no_ruling_passes():
    res = compare(_case("first"), EXIT3)
    assert not res.decided and "exited 3" in res.failure
    problem = verdict(res, ("old", f"{DIFFERS} whatever"))
    assert problem is not None and "failed comparison" in problem


@pytest.mark.parametrize("subject", [SILENT, UNIT])
def test_control_a_new_side_that_finds_no_no_op_round_is_a_failed_comparison(subject):
    res = compare(_case("second"), subject)
    assert not res.decided and "printed no no-op line" in res.failure


@pytest.mark.parametrize("short", ["first", "outsider-late"])
def test_control_a_stand_in_that_never_re_runs_differs_and_passes_only_with_a_ruling(short):
    res = compare(_case(short), NOOP)
    assert res.decided and res.differs
    assert res.decision_text() == "old: re-run 3; new: no re-run"
    assert "unruled difference" in verdict(res, None)
    assert "does not start" in verdict(res, ("old", f"old: {res.decision_text()}"))
    assert verdict(res, ("old", f"{DIFFERS} {res.decision_text()}")) is None


def test_control_a_stand_in_that_re_runs_another_round_is_an_unruled_difference():
    res = compare(_case("first"), RERUN2)
    assert res.decided and res.differs
    assert res.decision_text() == "old: re-run 3; new: re-run 2"
    assert "unruled difference" in verdict(res, None)


@pytest.mark.parametrize("short", ["second", "outsider", "rerun-spent", "stale-directive"])
def test_control_a_stand_in_that_re_runs_a_round_the_old_member_does_not_is_an_unruled_difference(short):
    res = compare(_case(short), RERUN2)
    assert res.decided and res.differs
    assert res.decision_text() == "old: no re-run; new: re-run 2"
    assert "unruled difference" in verdict(res, None)


def test_control_a_ruling_for_an_equal_case_fails():
    res = result(_case("first"))
    assert not res.differs
    assert "does not differ" in verdict(res, ("old", f"{DIFFERS} x"))
