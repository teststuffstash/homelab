"""The two escalated cases of the replay family `unarmed-major`, the old member's writes against the escalation's (`scan_island.scan.prs.escalate`, fed the `unarmed-major` entry's lines).

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never
copied, rule 4). A case counts as compared only when both sides decided; any other new side is a failed comparison no
ruling passes. A differing case passes only with a ruling in `comparison/unarmed-major-escalate.rulings`.
Mechanism: tests/compare_scan_pr_unarmed_major_escalate.py.
"""

import re
import sys
import tempfile
from pathlib import Path

import allure
import pytest

from .compare_scan_pr_unarmed_major_escalate import (
    CASES,
    DIFFERS,
    FLOOR,
    LABEL,
    MARKER,
    NOTHING,
    REPO,
    Result,
    compare,
    created_kind,
    decision,
    load_rulings,
    new_run,
    old_decision,
    old_stream,
    verdict,
)

_RESULTS: dict[str, Result] = {}
EVENT = "- `2026-09-29T10:10:00Z` · text <!-- agent-event kind=arbitrate ts=2026-09-29T10:10:00Z -->"
NEW_COMMENT = lambda n: f"label {LABEL} on #{n}; arbitrate event in a new comment"  # noqa: E731


def result(case) -> Result:
    if case.name not in _RESULTS:
        _RESULTS[case.name] = compare(case)
    return _RESULTS[case.name]


def _case(directory: str):
    return next(c for c in CASES if c.directory == directory)


def test_the_case_set_is_the_two_escalated_cases():
    assert [c.name for c in CASES] == ["noop-ride-arbitrates/30", "deps-review-rides-exhausted/191"]
    assert len(CASES) == FLOOR == 2


def test_a_created_comment_is_the_marker_line_and_one_event():
    assert created_kind(f"{MARKER}\nprose\n\n{EVENT}") == "arbitrate"
    assert created_kind(f"{MARKER}\n{EVENT}") == "arbitrate"
    assert created_kind(f"{MARKER}\n{EVENT}\n{EVENT}") is None
    assert created_kind(f"{MARKER}\nno event") is None
    assert created_kind(EVENT) is None
    assert created_kind(f"{MARKER}\n{EVENT.replace('kind=arbitrate', 'kind=stats')}") == "stats"


def test_a_decision_is_the_label_with_one_arbitrate_event_or_nothing():
    assert decision(30, [LABEL], ["arbitrate"], []) == NEW_COMMENT(30)
    assert (
        decision(30, [LABEL], [], [(7, "arbitrate")])
        == f"label {LABEL} on #30; arbitrate event appended to comment 7"
    )
    assert decision(30, [], [], []) == NOTHING
    assert decision(30, [], ["arbitrate"], []) is None
    assert decision(30, [LABEL], [], []) is None
    assert decision(30, [LABEL], ["stats"], []) is None
    assert decision(30, [LABEL], [None], []) is None
    assert decision(30, ["agent/error"], ["arbitrate"], []) is None
    assert decision(30, [LABEL], ["arbitrate", "arbitrate"], []) is None
    assert decision(30, [LABEL], ["arbitrate"], [(7, "arbitrate")]) is None


@pytest.mark.parametrize("case", [pytest.param(c, id=c.name) for c in CASES])
def test_comparison(case):
    rulings = load_rulings()
    with allure.step(
        f"Given the old member's run of case {case.name}, and the entry then the escalation as two processes over the recorded world"
    ):
        res = result(case)
    with allure.step("Then both sides decided, and unarmed-major-escalate.rulings rules the difference"):
        problem = verdict(res, rulings.get(case.name))
        assert problem is None, problem


def test_the_floor_every_case_was_decided_on_both_sides():
    assert len([c for c in CASES if result(c).decided]) == FLOOR


def test_a_ruling_names_a_case_of_the_family():
    load_rulings()


def test_the_decisions_are_the_predicted_ones():
    assert {c.name: (result(c).old, result(c).new) for c in CASES} == {
        c.name: (NEW_COMMENT(c.number),) * 2 for c in CASES
    }


def test_no_case_differs():
    assert load_rulings() == {}
    assert not [c.name for c in CASES if result(c).differs]


@pytest.mark.parametrize("case", [pytest.param(c, id=c.name) for c in CASES])
def test_what_is_not_compared_is_as_the_module_says(case):
    calls = [ln for ln in old_stream(case)[0].decode().splitlines() if ln.startswith("CALL ")]
    n = case.number
    # the old member: no label create; the label add, the comments read, then the create of the comment
    assert not [ln for ln in calls if "label create" in ln or re.search(r"repos/[^/]+/[^/]+/labels\b", ln)]
    assert [re.sub(r"repos/[^/]+/[^/]+/", "", ln.split(" -f ")[0]) for ln in calls[-3:]] == [
        f"CALL gh api -X POST issues/{n}/labels",
        f"CALL gh api issues/{n}/comments --paginate",
        f"CALL gh api --method POST issues/{n}/comments",
    ]
    # the escalation: the comments read first, then the label create, the label add and the create of the comment
    with tempfile.TemporaryDirectory() as t:
        _, entry, run = new_run(case, Path(t).resolve())
    kind = "noop-ride" if case.directory.startswith("noop") else "rides-exhausted"
    assert entry.stdout == f"report unarmed-major-{kind} {REPO}#{n}\n"
    assert [(x["kind"], x.get("op")) for x in run.calls] == [
        ("read", None),
        ("write", "create-label"),
        ("write", "add-labels"),
        ("write", "create-comment"),
    ]
    assert run.stdout == f"report unarmed-major-arbitrated {REPO}#{n}\n"


# ── controls: the reds ───────────────────────────────────────────────────────────────────────────────

SILENT = [sys.executable, "-c", "pass"]
LABEL_ONLY = ["gh", "api", "-X", "POST", f"repos/{REPO}/issues/30/labels", "-f", f"labels[]={LABEL}"]


def test_control_an_old_side_with_its_label_add_left_out_or_its_kind_changed_has_no_decision():
    case = _case("noop-ride-arbitrates")
    stream, _ = old_stream(case)
    assert old_decision(case, stream) == NEW_COMMENT(30)
    text = stream.decode()
    no_label = "\n".join(ln for ln in text.splitlines() if "/labels" not in ln).encode()
    other_kind = text.replace("kind=arbitrate", "kind=stats").encode()
    for broken in (no_label, other_kind):
        assert old_decision(case, broken) is None
        res = Result(case, None, None, "the old stream holds no decision")
        assert "failed comparison" in verdict(res, ("old", f"{DIFFERS} anything"))


def test_control_a_new_side_with_its_label_add_left_out_or_its_kind_changed_is_a_failed_comparison():
    case = _case("noop-ride-arbitrates")
    for subject in (
        ["gh", "api", "-X", "POST", f"repos/{REPO}/issues/30/comments", "-f", f"body={MARKER}\n{EVENT}"],
        LABEL_ONLY,
    ):
        res = compare(case, subject)
        assert not res.decided and "no decision" in res.failure
        assert "failed comparison" in verdict(res, ("old", f"{DIFFERS} x"))
    other = [
        "gh",
        "api",
        "-X",
        "POST",
        f"repos/{REPO}/issues/30/comments",
        "-f",
        f"body={MARKER}\n{EVENT.replace('arbitrate', 'stats')}",
    ]
    res = compare(case, other)
    assert not res.decided and "no decision" in res.failure


@pytest.mark.parametrize("case", [pytest.param(c, id=c.name) for c in CASES])
def test_control_an_escalation_that_writes_nothing_differs_and_passes_only_with_a_ruling(case):
    res = compare(case, SILENT)
    assert res.decided and res.differs
    assert res.decision_text() == f"old: {NEW_COMMENT(case.number)}; new: {NOTHING}"
    assert "unruled difference" in verdict(res, None)
    assert "does not start" in verdict(res, ("old", f"old: {res.decision_text()}"))


def test_control_an_escalation_that_exits_3_is_a_failed_comparison_no_ruling_passes():
    res = compare(_case("noop-ride-arbitrates"), [sys.executable, "-c", "import sys; sys.exit(3)"])
    assert not res.decided and "exited 3" in res.failure
    assert "failed comparison" in verdict(res, ("old", f"{DIFFERS} whatever"))


def test_control_a_ruling_for_an_equal_case_fails():
    res = result(_case("noop-ride-arbitrates"))
    assert not res.differs
    assert "does not differ" in verdict(res, ("old", f"{DIFFERS} x"))
