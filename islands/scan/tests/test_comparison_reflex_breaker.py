"""The replay family `reflex-breaker`, old member against `scan_island.review_reflex breaker` (homelab#3934).

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never
copied, rule 4). A row counts as compared only when both sides decided (the `breaker` entry exited 0); any other new side
is a failed comparison no ruling passes. The outcome literal is computed on both sides; a differing row passes only with a
ruling in `comparison/reflex-breaker.rulings`. Mechanism: tests/compare_reflex_breaker.py.
"""

import allure
import pytest

from .compare import RulingError, parse_rulings
from .compare_reflex_breaker import (
    DIFFERS,
    FLOOR,
    Result,
    compare,
    floor_verdict,
    load_rulings,
    new_literal,
    rows,
    verdict,
)

ROWS = rows()
IDS = {r.id for r in ROWS}
_RESULTS: dict[str, Result] = {}


def result(row) -> Result:
    if row.id not in _RESULTS:
        _RESULTS[row.id] = compare(row)
    return _RESULTS[row.id]


def test_the_family_holds_its_eight_rows():
    assert IDS == {
        "clean", "error-approved-at-head", "error-two-at-head", "error-label-refused", "arbitrate-at-cap",
        "arbitrate-label-refused", "error-approved-at-head-graphql-drained", "arbitrate-at-cap-graphql-drained",
    }


@pytest.mark.parametrize("row", [pytest.param(r, id=r.id) for r in ROWS])
def test_comparison(row):
    rulings = load_rulings(IDS)
    with allure.step(f"Given row {row.id} of the reflex-breaker family, lifted onto the recorded world pr-board (`#101`)"):
        res = result(row)
    with allure.step("Then both sides decided, and reflex-breaker.rulings rules the difference"):
        problem = verdict(res, rulings.get(row.id))
        assert problem is None, problem


def test_the_floor_every_row_was_decided_on_both_sides():
    results = [result(r) for r in ROWS]
    problem = floor_verdict(results)
    assert problem is None, problem
    assert sum(1 for r in results if r.decided) == len(ROWS) == FLOOR


def test_the_floor_fails_when_fewer_rows_were_decided():
    results = [result(r) for r in ROWS]
    assert "floor is 8" in floor_verdict(results[:7])
    undecided = Result(results[7].row, results[7].old, None, results[7].old_lit, None, "not lifted: x")
    assert "floor is 8" in floor_verdict([*results[:7], undecided])


def test_the_rulings_file_parses():
    load_rulings(IDS)


def test_an_undecided_row_is_red_whatever_its_ruling():
    r = result(ROWS[0])
    undecided = Result(r.row, r.old, None, r.old_lit, None, "the new side exited 1: boom")
    assert "failed comparison" in verdict(undecided, ("old", "any"))
    assert "failed comparison" in verdict(undecided, None)


def test_a_differing_outcome_literal_is_red_without_the_prefix():
    r = result(ROWS[0])
    other = "error-trip" if r.old_lit != "error-trip" else "dispatch"
    differing = Result(r.row, r.old, r.new, r.old_lit, other)
    assert differing.decisions_differ
    reason = f"{differing.text()}: form only"
    assert "does not start" in verdict(differing, ("old", reason))
    assert verdict(differing, ("old", f"{DIFFERS} {reason}")) is None


def test_an_equal_literal_is_red_with_the_prefix():
    r = result(ROWS[0])
    equal = Result(r.row, r.old, r.new, r.old_lit, r.old_lit)
    assert "starts" in verdict(equal, ("old", f"{DIFFERS} {equal.text()}"))


def test_a_ruling_without_a_difference_fails():
    r = result(ROWS[0])
    same = Result(r.row, r.old, r.old, r.old_lit, r.old_lit)
    assert "does not differ" in verdict(same, ("old", "why"))


@pytest.mark.parametrize(
    ("line", "match"),
    [("clean | maybe | a word outside the three", "not one of"), ("no-such-row | old | x", "not a row of the family")],
)
def test_rulings_grammar_refuses(line, match):
    with pytest.raises(RulingError, match=match):
        parse_rulings(line + "\n", IDS, "probe.rulings")


def _w(path, **f):
    return ["api", "-X", "POST", f"repos/o/r/{path}", *[x for k, v in f.items() for x in ("-f", f"{k}={v}")]]


_ERR = _w("issues/1/comments", body="AGENT_ERROR: tripped")
_ARB = _w("issues/1/comments", body="<!-- agent-summary -->\n<!-- agent-event kind=arbitrate ts=2026-01-01T00:00:00Z -->")


@pytest.mark.parametrize(
    ("ops", "args", "want"),
    [
        (["add-labels", "create-comment"], [_w("issues/1/labels", **{"labels[]": "agent/error"}), _ERR], "error-trip"),
        (["add-labels"], [_w("issues/1/labels", **{"labels[]": "agent/error"})], "error-refused"),
        (["create-label", "add-labels", "create-comment"],
         [_w("labels", name="agent/arbitrate"), _w("issues/1/labels", **{"labels[]": "agent/arbitrate"}), _ARB], "arbitrate-trip"),
        (["create-label", "add-labels"],
         [_w("labels", name="agent/arbitrate"), _w("issues/1/labels", **{"labels[]": "agent/arbitrate"})], "arbitrate-refused"),
        # control: a wrong label or a wrong body is unclassified
        (["add-labels", "create-comment"], [_w("issues/1/labels", **{"labels[]": "agent/arbitrate"}), _ERR], "unclassified"),
        (["add-labels"], [_w("issues/1/labels", **{"labels[]": "agent/arbitrate"})], "unclassified"),
        (["add-labels", "create-comment"], [_w("issues/1/labels", **{"labels[]": "agent/error"}), _ARB], "unclassified"),
        (["add-labels", "create-comment"],
         [_w("issues/1/labels", **{"labels[]": "agent/error"}), _w("issues/1/comments", body="hello")], "unclassified"),
        (["create-label", "add-labels", "create-comment"],
         [_w("labels", name="agent/arbitrate"), _w("issues/1/labels", **{"labels[]": "agent/error"}), _ARB], "unclassified"),
        (["create-label", "add-labels"],
         [_w("labels", name="agent/error"), _w("issues/1/labels", **{"labels[]": "agent/arbitrate"})], "unclassified"),
        (["create-label", "add-labels", "create-comment"],
         [_w("labels", name="agent/arbitrate"), _w("issues/1/labels", **{"labels[]": "agent/arbitrate"}), _ERR], "unclassified"),
    ],
)
def test_the_new_literal_reads_the_label_and_the_body(ops, args, want):
    assert new_literal(ops, args, "") == want
