"""RETRO-FINDINGS-IDENTITY (specs/findings.md) — world reports. One case per row of the page's table, on
the recorded report: `opus` as it is, `goose` with the ONE change the World line names."""

import hashlib
import json

import allure
import pytest
from conftest import ISLAND, rule
from switch_support import rows
from test_findings_block import changed, recorded_text

from retro_island.findings_block import extract
from retro_island.findings_identity import add_reports

pytestmark = rule("RETRO-FINDINGS-IDENTITY")

NOW = "2026-11-16T05:40:00+00:00"


def _goose_change(data: dict) -> None:
    for c in data["findings"]:
        c["mechanism"] = " " + c["mechanism"].upper() + " "
        c["surface"] = c["surface"].replace(" ", "  ")


def make_cell(name: str) -> tuple[str, str, list[dict]]:
    text = recorded_text()
    if name == "goose":
        text = changed(text, _goose_change)
    elif name != "opus":
        raise AssertionError(name)
    return (name, hashlib.sha256(text.encode("utf-8")).hexdigest(), extract(text))


def cells_of(cell: str) -> list[tuple[str, str, list[dict]]]:
    return [make_cell(n.strip()) for n in cell.split(",")]


def state_of(previous: str) -> dict | None:
    if previous == "none":
        return None
    state = None
    for cell in cells_of(previous):
        state = add_reports(state, [cell], NOW)
    return state


@pytest.mark.parametrize(
    "world, previous, cells, expected_findings, expected_occurrences, expected_first_candidate_id, expected_state_changed",
    [
        pytest.param("reports", "none", "opus", "6", "1 on each", "rf-cade61c43dd88076", "yes", id="a first report"),
        pytest.param("reports", "opus", "goose", "6", "2 on each", "rf-cade61c43dd88076", "yes", id="⚖ two cells, one mechanism"),
        pytest.param("reports", "opus, goose", "opus, goose", "6", "2 on each", "rf-cade61c43dd88076", "no", id="a re-run is idempotent"),
    ],
)
def test_findings_identity(world, previous, cells, expected_findings, expected_occurrences, expected_first_candidate_id, expected_state_changed):
    allure.dynamic.parameter("world", world)
    start = state_of(previous)
    before = json.dumps(start, sort_keys=True)
    new = add_reports(start, cells_of(cells), NOW)
    assert json.dumps(start, sort_keys=True) == before  # previous is never changed
    assert len(new["findings"]) == int(expected_findings)
    n = int(expected_occurrences.split(" ")[0])
    assert expected_occurrences == f"{n} on each"
    assert all(len(f["occurrences"]) == n for f in new["findings"])
    first = extract(recorded_text())[0]["summary"]
    (hit,) = [f for f in new["findings"] if any(o["summary"] == first for o in f["occurrences"])]
    assert hit["id"] == expected_first_candidate_id
    assert ("yes" if new != start else "no") == expected_state_changed


HELD_AT = "2026-11-16T05:00:00Z"
ADDED_AT = "2026-11-23T05:00:00Z"
KEPT_ROWS = rows("What does a finding keep?", ISLAND / "specs" / "findings.md")


def _ref(cell: str) -> list[str]:
    return [] if cell == "—" else [r.replace("o/r#", "https://github.com/o/r/issues/") for r in cell.split(", ")]


def one_cell(model: str, mechanism: str, related_work: str) -> tuple[str, str, list[dict]]:
    candidate = {"mechanism": mechanism, "surface": "cell", "summary": "x", "evidence": ["https://github.com/o/r/issues/1"]}
    if related_work != "—":
        candidate["related_work"] = _ref(related_work)
    return (model, hashlib.sha256(json.dumps(candidate).encode("utf-8")).hexdigest(), [candidate])


def kept_input(held: str, decision: str, mechanism: str, related_work: str) -> tuple[dict | None, list]:
    """(previous state, cells) for one row's input cells."""
    previous = None
    if held == "yes":
        previous = add_reports(None, [one_cell("opus", "Résumé  Lost", "o/r#2")], HELD_AT)
        if decision != "—":
            previous["findings"][0].update(decision={"disposition": decision}, reconciliation={"disposition": decision})
    return previous, [one_cell("goose", mechanism, related_work)]


@pytest.mark.parametrize(
    "world, held, decision, mechanism, related_work, expected_id, expected_first_seen_at, expected_occurrences, expected_related_work, expected_decision",
    [
        pytest.param(
            r["world"], r["held"], r["decision"], r["mechanism"], r["related_work"], r["id?"], r["first_seen_at?"], r["occurrences?"],
            r["related_work?"], r["decision?"], id=r["id"],
        )
        for r in KEPT_ROWS
    ],
)
def test_what_a_finding_keeps(world, held, decision, mechanism, related_work, expected_id, expected_first_seen_at, expected_occurrences,
                              expected_related_work, expected_decision):
    assert world == "—"
    previous, cells = kept_input(held, decision, mechanism, related_work)
    (finding,) = add_reports(previous, cells, ADDED_AT)["findings"]
    assert (finding["id"], finding["first_seen_at"], str(len(finding["occurrences"]))) == (expected_id, expected_first_seen_at, expected_occurrences)
    assert finding["related_work"] == _ref(expected_related_work)
    if expected_decision == "—":
        assert "decision" not in finding and "reconciliation" not in finding
    else:
        assert finding["decision"] == finding["reconciliation"] == {"disposition": expected_decision}
