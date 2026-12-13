"""RETRO-CELL-RUNID comparison (unlabelled): the old launcher's task-key line and `retro-window-run-id` clause beside
the component, on the six rows and a bundle without a run_id. A difference needs a rulings.json entry."""

import pytest
from old_member import old_run_id_lines
from rulings import check
from test_cell_runid import ROWS

from retro_island.run_id import RunIdRefused, cell_run_id, task_key

REQ = "RETRO-CELL-RUNID"


def _new(bundle_run_id, counted_run_id, series, review):
    try:
        run_id = cell_run_id(bundle_run_id, counted_run_id)
    except RunIdRefused:
        return "refused rc 1"
    return f"{run_id} {task_key(run_id, series, review)}"


@pytest.mark.parametrize("world, bundle_run_id, counted_run_id, series, review, expected_RUN_ID, expected_task_key, expected_rc", ROWS)
def test_old_vs_new(request, tmp_path, world, bundle_run_id, counted_run_id, series, review, expected_RUN_ID, expected_task_key, expected_rc):
    bundle = None if bundle_run_id == "—" else bundle_run_id
    s = None if series == "—" else series
    old = old_run_id_lines(tmp_path, bundle, counted_run_id, s, review == "yes")
    check(REQ, request.node.callspec.id, old, _new(bundle, counted_run_id, s, review == "yes"))


def test_bundle_without_run_id(tmp_path):
    old = old_run_id_lines(tmp_path, "{}", "r6", None, False)
    check(REQ, "a bundle without a run_id", old, _new(None, "r6", None, False))
