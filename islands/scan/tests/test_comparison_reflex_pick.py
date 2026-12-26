"""The replay families `review-pick` and `assembly-review-dispatch`, old member against `scan_island.review_reflex` (homelab#3933).

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never
copied, rule 4). A case counts as compared only when both sides decided (the tick exited 0; a dispatch case printed its
`dispatch` line); any other new side is a failed comparison no ruling passes. The decision is computed from both
streams; a differing case passes only with a ruling in `comparison/<family>.rulings`. Mechanism: tests/compare_reflex_pick.py.
"""

import sys

import allure
import pytest

from .compare import RulingError, parse_rulings
from .compare_reflex_pick import (
    DIFFERS,
    DISPATCH_DIR,
    NOT_COMPARABLE,
    PICK_DIR,
    Case,
    Result,
    cases,
    compare,
    load_rulings,
    verdict,
)

FAMILIES = ("review-pick", "assembly-review-dispatch")
ALL = {f: cases(f) for f in FAMILIES}
_RESULTS: dict[tuple[str, str], Result] = {}


def result(case: Case) -> Result:
    key = (case.family, case.name)
    if key not in _RESULTS:
        _RESULTS[key] = compare(case)
    return _RESULTS[key]


def comparable(family: str) -> list[Case]:
    return [c for c in ALL[family] if c.name not in NOT_COMPARABLE]


def test_the_families_hold_their_cases():
    assert {c.name for c in ALL["review-pick"]} >= {
        "behind-cr-no-content-held", "behind-cr-remote-merge-held", "behind-first-review-admitted", "only-cancelled-held",
        "required-context-absent-held", "required-contexts-present-admitted", "same-lane-oldest", "superseded-cancel-admitted",
        "two-lanes-two-picks",
    }
    assert {c.name for c in ALL["assembly-review-dispatch"]} >= {"child-head", "goal-head"}


def test_a_case_not_comparable_is_named_with_its_reason():
    for name, reason in NOT_COMPARABLE.items():
        assert reason.startswith("not comparable: ")
        assert any(name == c.name for f in FAMILIES for c in ALL[f]), name
        assert name in load_rulings_all(), f"{name} is named not comparable but its rulings file has no line for it"


def load_rulings_all() -> set[str]:
    out: set[str] = set()
    for f in FAMILIES:
        out |= set(load_rulings(f, {c.name for c in ALL[f]}))
    return out


@pytest.mark.parametrize("case", [pytest.param(c, id=f"{c.family}/{c.name}") for f in FAMILIES for c in comparable(f)])
def test_comparison(case):
    rulings = load_rulings(case.family, {c.name for c in ALL[case.family]})
    with allure.step(f"Given case {case.name} of the {case.family} family, lifted onto the recorded world pr-board"):
        res = result(case)
    with allure.step(f"Then both sides decided, and {case.family}.rulings rules the difference"):
        problem = verdict(res, rulings.get(case.name))
        assert problem is None, problem


@pytest.mark.parametrize("family", FAMILIES)
def test_the_floor_every_case_was_decided_on_both_sides(family):
    decided = [c for c in comparable(family) if result(c).decided]
    assert len(decided) == len(list(({"review-pick": PICK_DIR, "assembly-review-dispatch": DISPATCH_DIR}[family]).iterdir())) - len(
        [n for n in NOT_COMPARABLE if any(n == c.name for c in ALL[family])]
    )
    assert decided, "a comparison that compared nothing does not pass"


@pytest.mark.parametrize("family", FAMILIES)
def test_a_ruling_names_a_case_of_its_family(family):
    load_rulings(family, {c.name for c in ALL[family]})


# ── controls: the reds ─────────────────────────────────────────────────────────────────────────────


def _case(family: str, name: str) -> Case:
    return next(c for c in ALL[family] if c.name == name)


def test_control_a_new_side_that_exits_4_is_a_failed_comparison_no_ruling_passes():
    case = _case("review-pick", "behind-first-review-admitted")
    res = compare(case, [sys.executable, "-c", "import sys; sys.exit(4)"])
    assert not res.decided and "exited 4" in res.failure
    problem = verdict(res, ("old", f"{res.decision_text()} whatever"))
    assert problem is not None and "failed comparison" in problem


def test_control_a_dispatch_case_with_no_dispatch_line_is_a_failed_comparison():
    case = _case("assembly-review-dispatch", "goal-head")
    res = compare(case, [sys.executable, "-c", "print('pick teststuffstash/homelab #101 base=master')"])
    assert not res.decided and "no `dispatch` line" in res.failure
    assert "failed comparison" in verdict(res, ("old", "x"))


def test_control_a_ruled_case_whose_picked_sets_differ_without_the_prefix_fails():
    case = _case("review-pick", "behind-first-review-admitted")
    res = compare(case, [sys.executable, "-c", "print('pick teststuffstash/homelab #999 base=master')"])
    assert res.decided and res.decisions_differ
    problem = verdict(res, ("old", f"the same picks. {res.decision_text()}"))
    assert problem is not None and f"does not start `{DIFFERS}`" in problem
    assert verdict(res, ("new", f"{DIFFERS} {res.decision_text()}")) is None


def test_control_equal_decisions_refuse_the_prefix():
    case = _case("review-pick", "behind-first-review-admitted")
    res = result(case)
    assert not res.decisions_differ
    assert "starts" in verdict(res, ("old", f"{DIFFERS} {res.decision_text()}"))


def test_control_a_ruling_must_state_the_computed_decision():
    res = result(_case("review-pick", "behind-first-review-admitted"))
    assert "does not state the decision" in verdict(res, ("old", "same picks"))


def test_control_a_ruling_for_a_case_that_does_not_differ_fails():
    res = result(_case("review-pick", "behind-first-review-admitted"))
    same = Result(res.case, b"a\n", b"a\n", res.old_decision, res.new_decision)
    assert "does not differ" in verdict(same, ("old", "why"))


def test_control_an_unlifted_case_is_not_counted_as_compared(monkeypatch):
    from . import compare_reflex_pick as m

    def refuse(case, tmp):
        raise m.NotLifted("a field")

    monkeypatch.setattr(m, "lift", refuse)
    res = compare(_case("review-pick", "behind-first-review-admitted"))
    assert not res.decided and "not lifted" in res.failure


@pytest.mark.parametrize(
    ("line", "match"),
    [("same-lane-oldest | maybe | a word outside the three", "not one of"), ("no-such-case | old | x", "not a row of the family")],
)
def test_rulings_grammar_refuses(line, match):
    with pytest.raises(RulingError, match=match):
        parse_rulings(line + "\n", {c.name for c in ALL["review-pick"]}, "probe.rulings")
