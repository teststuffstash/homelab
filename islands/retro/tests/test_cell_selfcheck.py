"""RETRO-CELL-SELFCHECK (specs/cell.md) — world ride-logs. One case per row of the page's table: the cell step over
a fake ride that returns the row's exit code and the recorded log with the ONE change the row's `input` cell names."""

import allure
import pytest
from conftest import rule
from test_report_floor import AS_RECORDED, CUT_BEFORE_BEGIN, EMPTY_BLOCK, SKELETON, make_text

from retro_island.cell_step import cell_step

pytestmark = rule("RETRO-CELL-SELFCHECK")

ROWS = [
    pytest.param("ride-logs", "claude", "0", AS_RECORDED, "yes", "Succeeded", "—", id="present"),
    pytest.param("ride-logs", "claude", "0", CUT_BEFORE_BEGIN, "yes", "Failed", "no-markers", id="⚖ missing"),
    pytest.param("ride-logs", "claude", "0", SKELETON, "yes", "Failed", "under-floor: 0 content lines < 20", id="⚖ a skeleton between the markers"),
    pytest.param("ride-logs", "claude", "0", EMPTY_BLOCK, "yes", "Failed", "empty", id="an empty block"),
    pytest.param("ride-logs", "claude", "1", AS_RECORDED, "yes", "Failed", "—", id="⚖ a ride that exits non-zero"),
    pytest.param("—", "(empty)", "—", "—", "no", "Succeeded", "—", id="harnessB empty"),
]


@pytest.mark.parametrize("world, CELL, ride_rc, input, expected_rides, expected_step, expected_reason", ROWS)
def test_cell_selfcheck(world, CELL, ride_rc, input, expected_rides, expected_step, expected_reason):
    allure.dynamic.parameter("world", world)
    calls = []

    def ride():
        calls.append(1)
        return int(ride_rc), make_text(input)

    step = cell_step("" if CELL == "(empty)" else CELL, ride)
    assert step.rode is (expected_rides == "yes")
    assert len(calls) == (1 if expected_rides == "yes" else 0)
    assert step.phase == expected_step
    assert (step.reason if step.reason is not None else "—") == expected_reason
