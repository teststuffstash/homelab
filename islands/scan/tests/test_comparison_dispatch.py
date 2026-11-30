"""The dispatch replay families `session-atomic-gate` (against `scan_island.dispatch create`) and `fu146-resumable-quoted`
(against `scan_island.dispatch argv`), old member against new entry (homelab#3994).

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never
copied, rule 4). A case counts as compared only when both sides decided; any other new side is a failed comparison no
ruling passes. A differing case passes only with a ruling in `comparison/<family>.rulings`. Mechanism: tests/compare_dispatch.py.
"""

import sys

import allure
import pytest

from .compare import RulingError, parse_rulings
from .compare_dispatch import (
    CASES,
    DIFFERS,
    FAMILIES,
    FLOOR,
    GATE_DIR,
    GATE_FAMILY,
    QUOTED_DIR,
    Case,
    Result,
    compare,
    control,
    gate_stream,
    get_pods,
    legs,
    load_rulings,
    new_create,
    old_quoted_stream,
    table_markers,
    table_pods,
    verdict,
)
from .replay import load_family, load_rows

_RESULTS: dict[tuple[str, str], Result] = {}


def result(case: Case) -> Result:
    key = (case.family, case.name)
    if key not in _RESULTS:
        _RESULTS[key] = compare(case)
    return _RESULTS[key]


def _case(family: str, name: str) -> Case:
    return next(c for c in CASES[family] if c.name == name)


def test_the_adapter_drives_the_gate_fixture_as_it_stands():
    assert len(gate_stream().splitlines()) == 14


@pytest.mark.parametrize("row", ["whitespace", "glob"])
def test_the_adapter_drives_the_quoted_rows_as_they_stand(row):
    assert old_quoted_stream(row)


def test_the_gate_family_directory_holds_exactly_its_fixture():
    assert {d.name for d in GATE_FAMILY.iterdir()} == {"session-atomic-gate"}


def test_the_gate_markers_are_exactly_the_table_and_end():
    assert [m for m, _ in legs(gate_stream())] == table_markers() == ["live holder", "terminal holder", "no holder", "end"]


def test_the_gate_world_holds_exactly_the_three_files_of_the_table():
    held = {p.name for p in (GATE_DIR / "world" / "kubectl").iterdir()}
    assert held == {c.phase_file for c in CASES["session-atomic-gate"]}


def test_the_quoted_rows_are_exactly_whitespace_and_glob():
    assert [r.id for r in load_rows(load_family(QUOTED_DIR))] == ["whitespace", "glob"] == [c.name for c in CASES["fu146-resumable-quoted"]]


def test_the_gate_streams_get_pod_lines_name_the_tables_pods_in_order():
    assert control(gate_stream(), table_pods()) == []


@pytest.mark.parametrize("case", [pytest.param(c, id=f"{c.family}/{c.name}") for f in FAMILIES for c in CASES[f]])
def test_comparison(case):
    rulings = load_rulings(case.family)
    with allure.step(f"Given the old member's run of case {case.name} and the entry as one process over the recorded world"):
        res = result(case)
    with allure.step(f"Then both sides decided, and {case.family}.rulings rules the difference"):
        problem = verdict(res, rulings.get(case.name))
        assert problem is None, problem


@pytest.mark.parametrize("family", FAMILIES)
def test_the_floor_every_case_was_decided_on_both_sides(family):
    decided = [c for c in CASES[family] if result(c).decided]
    assert len(decided) == FLOOR[family] == {"session-atomic-gate": 3, "fu146-resumable-quoted": 2}[family]


@pytest.mark.parametrize("family", FAMILIES)
def test_a_ruling_names_a_case_of_its_family(family):
    load_rulings(family)


def test_the_gate_decisions_are_the_computed_ones():
    got = {c.name: (result(c).old, result(c).new) for c in CASES["session-atomic-gate"]}
    assert got == {
        "live-holder": (("refused 3", ()), ("refused 3", ())),
        "terminal-holder": (("proceeds", ("coordinator-homelab-issue-99",)),) * 2,
        "no-holder": (("proceeds", ()),) * 2,
    }


def test_the_refusal_line_names_the_pod_on_both_sides():
    stream = gate_stream()
    assert "ERR PREFLIGHT REFUSED: coordinator session pod coordinator-homelab-issue-153" in stream
    run = new_create(_case("session-atomic-gate", "live-holder"))
    assert run.stderr.startswith("PREFLIGHT REFUSED")
    assert "coordinator-homelab-issue-153" in run.stderr


def test_the_quoted_cases_differ_in_the_work_branch_only():
    for name, branch in (("whitespace", "fix/issue-42-a b"), ("glob", "fix/issue-42-*")):
        res = result(_case("fu146-resumable-quoted", name))
        assert res.old == (0, branch) and res.new == (0, "none")


def test_the_rulings_files_hold_one_line_per_differing_case_and_none_for_an_equal_one():
    assert load_rulings("session-atomic-gate") == {}
    assert set(load_rulings("fu146-resumable-quoted")) == {"whitespace", "glob"}


# ── controls: the reds ─────────────────────────────────────────────────────────────────────────────


def test_control_a_new_side_that_exits_4_is_a_failed_comparison_no_ruling_passes():
    for name in ("live-holder",):
        res = compare(_case("session-atomic-gate", name), [sys.executable, "-c", "import sys; sys.exit(4)"])
        assert not res.decided and "exited 4" in res.failure
        problem = verdict(res, ("old", f"{DIFFERS} whatever"))
        assert problem is not None and "failed comparison" in problem
    res = compare(_case("fu146-resumable-quoted", "glob"), [sys.executable, "-c", "import sys; sys.exit(4)"])
    assert not res.decided and "failed comparison" in verdict(res, ("old", f"{DIFFERS} whatever"))


def test_control_a_create_that_exits_3_with_a_write_or_0_with_none_has_no_outcome():
    res = compare(_case("session-atomic-gate", "no-holder"), [sys.executable, "-c", "pass"])
    assert not res.decided and "no outcome" in res.failure


def test_control_a_create_stand_in_with_no_write_exiting_3_differs_and_passes_only_with_a_ruling():
    res = compare(_case("session-atomic-gate", "no-holder"), [sys.executable, "-c", "import sys; sys.exit(3)"])
    assert res.decided and res.differs
    assert res.decision_text() == "old: proceeds, no delete; new: refused 3, no delete"
    assert "unruled difference" in verdict(res, None)
    assert "does not start" in verdict(res, ("old", f"old: {res.decision_text()}"))
    assert "does not state both decisions" in verdict(res, ("old", f"{DIFFERS} the new side refuses"))
    assert verdict(res, ("old", f"{DIFFERS} {res.decision_text()}")) is None


def test_control_a_ruling_for_an_equal_case_fails():
    res = result(_case("session-atomic-gate", "live-holder"))
    assert not res.differs
    assert "does not differ" in verdict(res, ("old", f"{DIFFERS} x"))


def test_control_the_get_pod_order_fails_when_the_tables_pods_are_reordered():
    pods = table_pods()
    assert control(gate_stream(), pods[::-1])
    assert get_pods(gate_stream()) == pods


@pytest.mark.parametrize(
    ("line", "match"),
    [("live-holder | maybe | a word outside the three", "not one of"), ("no-such-case | old | x", "not a row of the family")],
)
def test_rulings_grammar_refuses(line, match):
    with pytest.raises(RulingError, match=match):
        parse_rulings(line + "\n", {c.name for c in CASES["session-atomic-gate"]}, "probe.rulings")
