"""The rows of LAUNCH-POD-IDENTITY, read from specs/pod.md at collection (rule 1), and the check that
every row has a case and every case a row."""

from __future__ import annotations

from conftest import SPECS
from page import Row, table_under

POD_PAGE = SPECS / "pod.md"
FIELD_ROWS = {r.id: r for r in table_under("The pod's name and fields", POD_PAGE)}
GATE_ROWS = {r.id: r for r in table_under("The create gate", POD_PAGE)}


def missing_and_extra(rows: dict[str, Row], cases: set[str]) -> tuple[set[str], set[str]]:
    """(rows without a case, cases without a row)."""
    return set(rows) - cases, cases - set(rows)


def assert_row_per_case(rows: dict[str, Row], cases: set[str]) -> None:
    without_case, without_row = missing_and_extra(rows, cases)
    assert not without_case, f"rows without a case: {sorted(without_case)}"
    assert not without_row, f"cases without a row: {sorted(without_row)}"
