"""The `no-op-after-directive-cr-*` cases of the replay family `arbitrate`, old member against the escalation of a no-op round (`scan_island.scan.prs.escalate`, fed the `changes-requested` entry's lines).

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never
copied, rule 4). A case counts as compared only when both sides decided; any other new side is a failed comparison no
ruling passes. A differing case passes only with a ruling in `comparison/arbitrate-no-op-cr-escalate.rulings`.
Mechanism: tests/compare_scan_pr_escalate.py.
"""

import sys
import tempfile
from pathlib import Path

import allure
import pytest

from .compare_scan_pr_escalate import (
    COMMENTS,
    DIFFERS,
    ESCALATE,
    FLOOR,
    NOTHING,
    Result,
    appended,
    compare,
    decision,
    family_comments,
    lift_ids,
    load_rulings,
    new_run,
    old_stream,
    verdict,
)
from .compare_scan_pr_noop import CASES, DIRECTORIES, PREFIX, REPO, Case, family_view

_RESULTS: dict[str, Result] = {}

MARKER = "<!-- agent-summary -->"
SUMMARY_ID = 901208
ESCALATED = f"label agent/arbitrate on #1208; arbitrate event appended to comment {SUMMARY_ID}"
NO_RERUN = ("second", "outsider", "rerun-spent", "stale-directive")
RERUN = ("first", "outsider-late")


def result(case: Case) -> Result:
    if case.name not in _RESULTS:
        _RESULTS[case.name] = compare(case)
    return _RESULTS[case.name]


def _case(short: str) -> Case:
    return next(c for c in CASES if c.directory == PREFIX + short)


def test_the_case_set_is_the_six_changes_requested_no_op_cases():
    assert [c.directory for c in CASES] == list(DIRECTORIES)
    assert len(CASES) == FLOOR == 6
    assert sorted(NO_RERUN + RERUN) == sorted(d.removeprefix(PREFIX) for d in DIRECTORIES)


def test_the_family_inputs_are_as_the_comparison_reads_them():
    for c in CASES:
        listed = family_comments(c)
        # the summary comment is the first comment of the REST answer, and the only one that starts with the marker
        assert listed[0]["id"] == SUMMARY_ID and [x["id"] for x in listed if x["body"].startswith(MARKER)] == [SUMMARY_ID]
        # the view the entry's comments read is lifted from holds the same body: both sides append to one text
        [in_view] = [x["body"] for x in family_view(c)["comments"] if x["body"].startswith(MARKER)]
        assert in_view == listed[0]["body"] and "\\" not in in_view


def test_the_lift_gives_the_summary_comment_its_id_and_every_other_comment_its_position():
    with tempfile.TemporaryDirectory() as t:
        w = lift_ids(_case("outsider-late"), Path(t).resolve())
        # every comment of this case is in the directory's REST answer
        assert [c["id"] for c in w.get(COMMENTS, ())] == [SUMMARY_ID, 901230, 901235]
    with tempfile.TemporaryDirectory() as t:
        # the member's comment of this case is not: it carries its position
        w = lift_ids(_case("second"), Path(t).resolve())
        assert [(c["id"], c["body"].startswith(MARKER)) for c in w.get(COMMENTS, ())] == [(SUMMARY_ID, True), (2, False)]


def test_an_appended_event_is_the_body_one_line_break_and_one_event_line():
    stats = "- `2026-09-09T10:05:00Z` · run stats <!-- agent-event kind=stats ts=2026-09-09T10:05:00Z -->"
    arbitrate = "- `2026-09-09T13:10:00Z` · text <!-- agent-event kind=arbitrate ts=2026-09-09T13:10:00Z -->"
    before = f"{MARKER}\n{stats}"
    assert appended(before, f"{before}\n{arbitrate}") == "arbitrate"
    assert appended(before, f"{before}\n{stats}") == "stats"
    assert appended(before, f"{before}\n{arbitrate}\n{arbitrate}") is None
    assert appended(before, f"{before}\nno event") is None
    assert appended(before, f"{MARKER}\n{arbitrate}") is None
    assert appended(before, before) is None


def test_a_decision_is_the_label_with_one_arbitration_or_nothing():
    assert decision(1208, ["agent/arbitrate"], [(SUMMARY_ID, "arbitrate")]) == ESCALATED
    assert decision(1208, [], []) == NOTHING
    assert decision(1208, [], [(SUMMARY_ID, "noop-rerun")]) == NOTHING
    assert decision(1208, ["agent/arbitrate"], []) is None
    assert decision(1208, [], [(SUMMARY_ID, "arbitrate")]) is None
    assert decision(1208, ["agent/error"], [(SUMMARY_ID, "arbitrate")]) is None
    assert decision(1208, ["agent/arbitrate"], [(SUMMARY_ID, "arbitrate"), (2, "arbitrate")]) is None
    assert decision(1208, ["agent/arbitrate"], [(SUMMARY_ID, None)]) is None


@pytest.mark.parametrize("case", [pytest.param(c, id=c.name) for c in CASES])
def test_comparison(case):
    rulings = load_rulings()
    with allure.step(f"Given the old member's run of case {case.name}, and the entry and the escalation as two processes over the recorded world"):
        res = result(case)
    with allure.step("Then both sides decided, and arbitrate-no-op-cr-escalate.rulings rules the difference"):
        problem = verdict(res, rulings.get(case.name))
        assert problem is None, problem


def test_the_floor_every_case_was_decided_on_both_sides():
    assert len([c for c in CASES if result(c).decided]) == FLOOR


def test_a_ruling_names_a_case_of_the_family():
    load_rulings()


def test_the_decisions_are_the_predicted_ones():
    expected = {short: (ESCALATED, ESCALATED) for short in NO_RERUN} | {short: (NOTHING, NOTHING) for short in RERUN}
    assert {c.directory.removeprefix(PREFIX): (result(c).old, result(c).new) for c in CASES} == expected


def test_no_case_differs():
    assert load_rulings() == {}
    assert not [c.name for c in CASES if result(c).differs]


@pytest.mark.parametrize("short", NO_RERUN)
def test_what_is_not_compared_is_as_the_module_says(short):
    c = _case(short)
    lines = old_stream(c)[0].decode().splitlines()
    calls = [ln for ln in lines if ln.startswith("CALL ")]
    # the old member: no label create; the label add, then the comments read, then the append
    assert not [ln for ln in calls if "label create" in ln or f"repos/{REPO}/labels" in ln]
    tail = [ln.split(" -f ")[0] for ln in calls[-3:]]
    assert tail == [
        f"CALL gh api -X POST repos/{REPO}/issues/1208/labels",
        f"CALL gh api repos/{REPO}/issues/1208/comments --paginate",
        f"CALL gh api --method PATCH repos/{REPO}/issues/comments/{SUMMARY_ID}",
    ]
    # the escalation: the comments read first, then the label create, the label add and the append
    with tempfile.TemporaryDirectory() as t:
        _, entry, run = new_run(c, Path(t).resolve())
    assert entry.stdout == f"report changes-requested-noop-round {REPO}#1208\n"
    assert [(x["kind"], x.get("op")) for x in run.calls] == [("read", None), ("write", "create-label"), ("write", "add-labels"), ("write", "update-comment")]
    assert run.stdout == f"report changes-requested-arbitrated {REPO}#1208\n"


@pytest.mark.parametrize("short", RERUN)
def test_a_re_run_case_gets_no_call_of_the_escalation(short):
    c = _case(short)
    with tempfile.TemporaryDirectory() as t:
        _, entry, run = new_run(c, Path(t).resolve())
    assert entry.stdout == f"report changes-requested-noop-rerun {REPO}#1208 round=3\n"
    assert run.rc == 0 and run.calls == [] and run.stdout == ""
    # the old member appends its own event there, a `noop-rerun` one, and adds no label
    lines = old_stream(c)[0].decode().splitlines()
    assert not [ln for ln in lines if "/labels" in ln]
    [patch] = [ln for ln in lines if ln.startswith("CALL gh api --method PATCH ")]
    assert patch.endswith("-->") and "kind=noop-rerun ts=" in patch.rsplit("\\n", 1)[1]


# ── controls: the reds ───────────────────────────────────────────────────────────────────────────────

EXIT3 = [sys.executable, "-c", "import sys; sys.exit(3)"]
SILENT = [sys.executable, "-c", "pass"]
LINE = f"report changes-requested-noop-round {REPO}#1208"
FORCED = ["sh", "-c", f'echo "{LINE}" | "$@"', "sh", *ESCALATE[4:]]
LABEL_ONLY = ["gh", "api", "-X", "POST", f"repos/{REPO}/issues/1208/labels", "-f", "labels[]=agent/arbitrate"]
NEW_COMMENT = ["gh", "api", "-X", "POST", f"repos/{REPO}/issues/1208/comments", "-f", f"body={MARKER}\nx"]


def test_control_an_escalation_that_exits_3_is_a_failed_comparison_no_ruling_passes():
    res = compare(_case("second"), EXIT3)
    assert not res.decided and "exited 3" in res.failure
    problem = verdict(res, ("old", f"{DIFFERS} whatever"))
    assert problem is not None and "failed comparison" in problem


@pytest.mark.parametrize("short", NO_RERUN)
def test_control_an_escalation_that_writes_nothing_differs_and_passes_only_with_a_ruling(short):
    res = compare(_case(short), SILENT)
    assert res.decided and res.differs
    assert res.decision_text() == f"old: {ESCALATED}; new: {NOTHING}"
    assert "unruled difference" in verdict(res, None)
    assert "does not start" in verdict(res, ("old", f"old: {res.decision_text()}"))
    assert verdict(res, ("old", f"{DIFFERS} {res.decision_text()}")) is None


@pytest.mark.parametrize("short", RERUN)
def test_control_an_escalation_of_a_re_run_case_is_an_unruled_difference(short):
    res = compare(_case(short), FORCED)
    assert res.decided and res.differs
    assert res.decision_text() == f"old: {NOTHING}; new: {ESCALATED}"
    assert "unruled difference" in verdict(res, None)


@pytest.mark.parametrize("subject", [LABEL_ONLY, NEW_COMMENT])
def test_control_a_label_without_its_event_or_an_event_in_a_new_comment_is_a_failed_comparison(subject):
    res = compare(_case("second"), subject)
    assert not res.decided and "no decision" in res.failure


def test_control_a_ruling_for_an_equal_case_fails():
    res = result(_case("second"))
    assert not res.differs
    assert "does not differ" in verdict(res, ("old", f"{DIFFERS} x"))
