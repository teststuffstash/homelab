"""RETRO-FINDINGS-IDENTITY (specs/findings.md) — world reports. One case per row of the page's table, on
the recorded report: `opus` as it is, `goose` with the ONE change the World line names."""

import hashlib
import json

import allure
import pytest
from conftest import rule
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
