"""The four `renovate-rebase-tick-*` replay families, old member against the Renovate rebase tick (`scan_island.scan.prs.renovate_tick`).

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never
copied, rule 4). A case counts as compared only when both sides decided; any other new side is a failed comparison no
ruling passes. A differing case passes only with a ruling in `comparison/renovate-rebase-tick.rulings`.
Mechanism: tests/compare_scan_pr_renovate_tick.py.
"""

import sys
import tempfile
from pathlib import Path

import allure
import pytest

from .compare_scan_pr_renovate_tick import (
    ADAPTED,
    CASES,
    DIFFERS,
    DIRECTORIES,
    FLOOR,
    MARKER,
    NO_BOX,
    NOTHING,
    PREFIX,
    REPO,
    REQUESTED,
    TICKED,
    Case,
    Result,
    compare,
    created_event,
    decision,
    family_view,
    lift,
    load_rulings,
    new_run,
    old_stream,
    ticked,
    verdict,
)
from .world import OverrideRefused

_RESULTS: dict[str, Result] = {}

UNTICKED = "- [ ] <!-- rebase-check -->"
EVENT = "- `2026-09-28T09:00:00Z` · text <!-- agent-event kind=repair ts=2026-09-28T09:00:00Z -->"


def result(case: Case) -> Result:
    if case.name not in _RESULTS:
        _RESULTS[case.name] = compare(case)
    return _RESULTS[case.name]


def _case(short: str, n: int) -> Case:
    return next(c for c in CASES if c.directory == PREFIX + short and c.number == n)


def test_the_case_set_is_the_five_pull_requests_of_the_four_families():
    assert [c.name for c in CASES] == [
        "renovate-rebase-tick-adapted/24",
        "renovate-rebase-tick-already-ticked/22",
        "renovate-rebase-tick-no-checkbox/23",
        "renovate-rebase-tick-unticked/20",
        "renovate-rebase-tick-unticked/21",
    ]
    assert len(CASES) == FLOOR == 5 and len(DIRECTORIES) == 4


def test_the_lift_gives_a_merge_branch_headline_two_parents_and_every_other_commit_one():
    with tempfile.TemporaryDirectory() as t:
        w = lift(_case("unticked", 20), Path(t).resolve())
        heads = [c["messageHeadline"] for c in w.get("lifted.view.json", ("commits",))]
        parents = [len(c["parents"]) for c in w.get("lifted.pull-commits.json", ())]
    assert heads == ["fix(deps): update dependency mermaid to v11.17.2", "Merge branch 'master' into renovate/mermaid-11.17.x"]
    assert parents == [1, 2]
    with tempfile.TemporaryDirectory() as t:
        w = lift(_case("adapted", 24), Path(t).resolve())
        assert [len(c["parents"]) for c in w.get("lifted.pull-commits.json", ())] == [1, 1]
        assert [a["login"] for c in w.get("lifted.view.json", ("commits",)) for a in c["authors"]] == [
            "homelab-renovate-1234[bot]",
            "homelab-agents-1234[bot]",
        ]


def test_the_lifted_pull_read_carries_the_body_of_the_directory_s_pr_view():
    for c in CASES:
        view = family_view(c)
        with tempfile.TemporaryDirectory() as t:
            w = lift(c, Path(t).resolve())
            if view is None:
                with pytest.raises(OverrideRefused):
                    w.get("lifted.pull.json", ("body",))
            else:
                assert w.get("lifted.pull.json", ("body",)) == view["body"]
                assert w.get("lifted.pull.json", ("number",)) == c.number


def test_a_created_comment_is_the_marker_line_and_one_event_as_its_last_line():
    assert created_event(f"{MARKER}\n{EVENT}") == "repair"
    assert created_event(f"{MARKER}\nheader\n\n{EVENT}") == "repair"
    assert created_event(f"{MARKER}\n{EVENT}\n{EVENT}") is None
    assert created_event(f"{MARKER}\n{EVENT}\ntrailing") is None
    assert created_event(EVENT) is None


def test_a_decision_is_one_line_with_no_write_or_the_tick_with_its_event():
    body = f"x\n {UNTICKED}box"
    assert decision(ADAPTED, [], [], body) == ADAPTED
    assert decision(None, [], [], body) == NOTHING
    assert decision(TICKED, [ticked(body)], [f"{MARKER}\n{EVENT}"], body) == TICKED
    assert decision(TICKED, [body], [f"{MARKER}\n{EVENT}"], body) is None
    assert decision(TICKED, [ticked(body)], [], body) is None
    assert decision(ADAPTED, [ticked(body)], [], body) is None
    assert decision(TICKED, [ticked(body)], [f"{MARKER}\n{EVENT.replace('kind=repair', 'kind=arbitrate')}"], body) is None


@pytest.mark.parametrize("case", [pytest.param(c, id=c.name) for c in CASES])
def test_comparison(case):
    rulings = load_rulings()
    with allure.step(f"Given the old member's run of case {case.name}, and the tick on the recorded world with the case lifted onto it"):
        res = result(case)
    with allure.step("Then both sides decided, and renovate-rebase-tick.rulings rules the difference"):
        problem = verdict(res, rulings.get(case.name))
        assert problem is None, problem


def test_the_floor_every_case_was_decided_on_both_sides():
    assert len([c for c in CASES if result(c).decided]) == FLOOR


def test_a_ruling_names_a_case_of_the_family():
    load_rulings()


def test_the_decisions_are_the_predicted_ones():
    expected = {
        "renovate-rebase-tick-adapted/24": ADAPTED,
        "renovate-rebase-tick-already-ticked/22": REQUESTED,
        "renovate-rebase-tick-no-checkbox/23": NO_BOX,
        "renovate-rebase-tick-unticked/20": TICKED,
        "renovate-rebase-tick-unticked/21": NOTHING,
    }
    assert {c.name: (result(c).old, result(c).new) for c in CASES} == {k: (v, v) for k, v in expected.items()}


def test_no_case_differs():
    assert load_rulings() == {}
    assert not [c.name for c in CASES if result(c).differs]


def test_what_is_not_compared_is_as_the_module_says():
    c = _case("unticked", 20)
    calls = [ln.split(" -f ")[0].split(" --body ")[0] for ln in old_stream(c)[0].decode().splitlines() if ln.startswith("CALL ")]
    # the old member: the body read by the PR view, the edit, then the comments read and the create
    assert calls == [
        f"CALL gh pr view 20 --repo {REPO} --json body,commits",
        f"CALL gh pr edit 20 --repo {REPO}",
        f"CALL gh api repos/{REPO}/issues/20/comments --paginate",
        f"CALL gh api --method POST repos/{REPO}/issues/20/comments",
    ]
    [create] = [ln for ln in old_stream(c)[0].decode().splitlines() if ln.startswith("CALL gh api --method POST ")]
    assert create.split(" -f body=", 1)[1].split("\\n")[1].startswith("🤖 **Agent activity**")
    # the tick: the pull read and the comments read before its first write, and a created body of the marker and the event
    with tempfile.TemporaryDirectory() as t:
        run = new_run(c, Path(t).resolve())
    assert [(x["kind"], x.get("op")) for x in run.calls][-2:] == [("write", "update-pull"), ("write", "create-comment")]
    reads = [x["argv"] for x in run.calls if x["kind"] == "read"]
    assert reads[-2:] == [["api", f"repos/{REPO}/pulls/20"], ["api", f"repos/{REPO}/issues/20/comments?per_page=100"]]
    [created] = [x["argv"] for x in run.calls if x.get("op") == "create-comment"]
    [body] = [a.removeprefix("body=") for a in created if a.startswith("body=")]
    assert body.count("\n") == 1 and body.startswith(MARKER + "\n")


# ── controls: the reds ───────────────────────────────────────────────────────────────────────────────

EXIT3 = [sys.executable, "-c", "import sys; sys.exit(3)"]
SILENT = [sys.executable, "-c", "pass"]
ADAPTED_20 = [sys.executable, "-c", f"print('report renovate-rebase-adapted {REPO}#20')"]
TICKED_21 = [sys.executable, "-c", f"print('report renovate-rebase-ticked {REPO}#21')"]


def test_control_a_tick_that_exits_3_is_a_failed_comparison_no_ruling_passes():
    res = compare(_case("unticked", 20), EXIT3)
    assert not res.decided and "exited 3" in res.failure
    problem = verdict(res, ("old", f"{DIFFERS} whatever"))
    assert problem is not None and "failed comparison" in problem


def test_control_a_tick_that_prints_nothing_differs_and_passes_only_with_a_ruling():
    res = compare(_case("adapted", 24), SILENT)
    assert res.decided and res.differs
    assert res.decision_text() == f"old: {ADAPTED}; new: {NOTHING}"
    assert "unruled difference" in verdict(res, None)
    assert "does not start" in verdict(res, ("old", f"old: {res.decision_text()}"))
    assert verdict(res, ("old", f"{DIFFERS} {res.decision_text()}")) is None


def test_control_a_merge_read_by_its_parents_alone_differs_on_the_ticked_case():
    res = compare(_case("unticked", 20), ADAPTED_20)
    assert res.decided and res.differs
    assert res.decision_text() == f"old: {TICKED}; new: {ADAPTED}"


def test_control_a_ticked_line_without_its_writes_is_a_failed_comparison():
    res = compare(_case("unticked", 21), TICKED_21)
    assert not res.decided and "no decision" in res.failure


def test_control_a_ruling_for_an_equal_case_fails():
    res = result(_case("no-checkbox", 23))
    assert not res.differs
    assert "does not differ" in verdict(res, ("old", f"{DIFFERS} x"))
