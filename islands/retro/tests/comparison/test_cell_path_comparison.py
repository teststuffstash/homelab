"""RETRO-CELL-PATH comparison (unlabelled): the old launcher's `retro-cell-path` and `retro-gateway-cell` clauses
beside the component, on the ten rows. A difference needs a rulings.json entry."""

import pytest
from old_member import old_cell_path
from rulings import check
from test_cell_path import ROWS

from retro_island.cell_path import cell_path

REQ = "RETRO-CELL-PATH"


@pytest.mark.parametrize("world, STACK, CELL, REVIEW, run_id, HANDOFF_RC, expected_path, expected_task, expected_rc", ROWS)
def test_old_vs_new(request, tmp_path, world, STACK, CELL, REVIEW, run_id, HANDOFF_RC, expected_path, expected_task, expected_rc):
    # a row with no hand-off gives the old launcher a served one: since #5386 it hands off on every stack
    old = old_cell_path(tmp_path, STACK, CELL, REVIEW, run_id, "0" if HANDOFF_RC == "—" else HANDOFF_RC)
    answer = cell_path(STACK, CELL, REVIEW != "—", run_id, lambda harness, task: int(HANDOFF_RC))
    new = ""
    if answer.gateway:
        new += f"gateway {CELL.partition(':')[0]} {answer.task}; "
    if answer.old_proxy:
        new += f"old-proxy {answer.old_proxy[0]}/{answer.old_proxy[1]} {answer.task}; "
    check(REQ, request.node.callspec.id, old, new + f"rc {answer.rc}")
