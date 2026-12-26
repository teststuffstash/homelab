"""RETRO-CELL-PATH (specs/cell.md) — no world. One case per row of the page's table: every input is a cell of the row."""

import allure
import pytest
from conftest import rule

from retro_island.cell_path import cell_path

pytestmark = rule("RETRO-CELL-PATH")

ROWS = [
    pytest.param("—", "platform", "claude", "—", "r10", "0", "gateway", "retro-r10", 0, id="gateway-claude"),
    pytest.param("—", "platform", "goose", "docs/agents/retros/x.md", "r10", "0", "gateway", "retro-r10-xrev", 0, id="gateway-goose-review"),
    pytest.param("—", "platform", "claude", "—", "r10", "1", "gateway", "retro-r10", 1, id="gateway-handoff-fails"),
    pytest.param("—", "platform", "claude", "—", "r10", "75", "gateway", "retro-r10", 75, id="⚖ gateway-75-claude"),
    pytest.param("—", "platform", "goose", "—", "r10", "75", "gateway", "retro-r10", 75, id="⚖ gateway-75-goose"),
    pytest.param("—", "platform", "claude:opus", "—", "r10", "—", "none", "—", 2, id="platform-model-refused"),
    pytest.param("—", "oracle", "goose", "—", "r10", "0", "gateway", "retro-r10", 0, id="oracle-bare-harness"),
    pytest.param("—", "oracle", "claude", "docs/agents/retros/x.md", "r10", "0", "gateway", "retro-r10-xrev", 0, id="oracle-review"),
    pytest.param("—", "oracle", "claude:sonnet", "—", "r10", "—", "none", "—", 2, id="oracle-model-refused"),
    pytest.param("—", "oracle", "opencode", "—", "r10", "0", "gateway", "retro-r10", 0, id="⚖ unknown-harness"),
]


@pytest.mark.parametrize("world, STACK, CELL, REVIEW, run_id, HANDOFF_RC, expected_path, expected_task, expected_rc", ROWS)
def test_cell_path(world, STACK, CELL, REVIEW, run_id, HANDOFF_RC, expected_path, expected_task, expected_rc):
    allure.dynamic.parameter("world", world)
    calls = []

    def handoff(harness, task):
        assert HANDOFF_RC != "—", "no hand-off is made on this row"
        calls.append((harness, task))
        return int(HANDOFF_RC)

    answer = cell_path(STACK, CELL, REVIEW != "—", run_id, handoff)
    path = "gateway" if answer.gateway else "none"
    assert (path, answer.task or "—", answer.rc) == (expected_path, expected_task, expected_rc)
    assert calls == ([] if HANDOFF_RC == "—" else [(CELL, expected_task)])
