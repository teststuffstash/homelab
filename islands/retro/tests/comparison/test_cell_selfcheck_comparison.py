"""RETRO-CELL-SELFCHECK comparison (unlabelled): the five replay family rows, then the old step's self-check block
and the component on the texts of the rows that ride and exit 0. A difference needs a rulings.json entry."""

import pytest
from conftest import family_rows
from old_member import old_cell_selfcheck
from rulings import check
from test_cell_selfcheck import ROWS
from test_report_floor import make_text

from retro_island.cell_step import cell_step

REQ = "RETRO-CELL-SELFCHECK"
FAMILY = "retro-cell-report"

COMPARED = [r for r in ROWS if r.values[2] == "0" and r.values[1] != "(empty)"]


@pytest.mark.parametrize("case", ["present", "missing", "skeleton", "multi-block", "longlog"])
def test_family_row(case):
    rows = family_rows(f"{FAMILY}/{case}")
    key = f"{FAMILY}-{case}"
    old = "missing" if key not in rows else ("green" if rows[key] else "red")
    check(REQ, f"{case} (family row)", old, "green")


@pytest.mark.parametrize("world, CELL, ride_rc, input, expected_rides, expected_step, expected_reason", COMPARED)
def test_old_vs_new(request, tmp_path, world, CELL, ride_rc, input, expected_rides, expected_step, expected_reason):
    text = make_text(input)
    step = cell_step(CELL, lambda: (0, text))
    new = step.phase if step.reason is None else f"{step.phase}: {step.reason}"
    check(REQ, request.node.callspec.id, old_cell_selfcheck(tmp_path, CELL, text), new)
