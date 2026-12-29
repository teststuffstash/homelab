"""RETRO-CELL-RUNID (specs/cell.md) — no world. One case per row of the page's table: every input is a cell of the row."""

import allure
import pytest
from conftest import rule

from retro_island.run_id import RunIdRefused, cell_run_id, task_key

pytestmark = rule("RETRO-CELL-RUNID")

ROWS = [
    pytest.param("—", "r99", "r6", "—", "no", "r99", "retro-r99", 0, id="⚖ the frozen run id wins"),
    pytest.param("—", "r99; malicious", "r6", "—", "no", "—", "—", 1, id="an injected run id is refused"),
    pytest.param("—", "—", "r6", "—", "no", "r6", "retro-r6", 0, id="no frozen run id"),
    pytest.param("—", "r0", "r6", "—", "no", "—", "—", 1, id="a run id of zero is refused"),
    pytest.param("—", "r99", "r6", "feedback-triage", "no", "r99", "retro-feedback-triage-r99", 0, id="⚖ a named series has its own key"),
    pytest.param("—", "—", "r6", "—", "yes", "r6", "retro-r6-xrev", 0, id="a cross-review"),
    pytest.param("—", "—", "r6", "feedback-triage", "yes", "r6", "retro-feedback-triage-r6-xrev", 0, id="a named series' cross-review"),
]


@pytest.mark.parametrize("world, bundle_run_id, counted_run_id, series, review, expected_RUN_ID, expected_task_key, expected_rc", ROWS)
def test_cell_runid(world, bundle_run_id, counted_run_id, series, review, expected_RUN_ID, expected_task_key, expected_rc):
    allure.dynamic.parameter("world", world)
    try:
        run_id = cell_run_id(None if bundle_run_id == "—" else bundle_run_id, counted_run_id)
    except RunIdRefused:
        assert ("—", "—", 1) == (expected_RUN_ID, expected_task_key, expected_rc)
        return
    key = task_key(run_id, None if series == "—" else series, review == "yes")
    assert (run_id, key, 0) == (expected_RUN_ID, expected_task_key, expected_rc)
