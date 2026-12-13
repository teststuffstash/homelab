"""RETRO-CELL-PATH (specs/cell.md) — no world. One case per row of the page's table: every input is a cell of the row."""

import allure
import pytest
from conftest import rule

from retro_island.cell_path import cell_path

pytestmark = rule("RETRO-CELL-PATH")

GOOSE_DSV4 = "old-proxy goose/deepseek/deepseek-v4-pro"

ROWS = [
    pytest.param("—", "platform", "claude", "—", "r10", "0", "gateway", "retro-r10", 0, id="gateway-claude"),
    pytest.param("—", "platform", "goose", "docs/agents/retros/x.md", "r10", "0", "gateway", "retro-r10-xrev", 0, id="gateway-goose-review"),
    pytest.param("—", "platform", "claude", "—", "r10", "1", "gateway", "retro-r10", 1, id="gateway-handoff-fails"),
    pytest.param("—", "platform", "claude", "—", "r10", "75", "gateway, then old-proxy claude/opus", "retro-r10", 0, id="⚖ gateway-fallback-claude"),
    pytest.param("—", "platform", "goose", "—", "r10", "75", f"gateway, then {GOOSE_DSV4}", "retro-r10", 0, id="gateway-fallback-goose"),
    pytest.param("—", "platform", "claude:opus", "—", "r10", "—", "none", "—", 2, id="⚖ platform-model-refused"),
    pytest.param("—", "oracle", "goose", "—", "r10", "—", GOOSE_DSV4, "retro-r10", 0, id="oracle-bare-harness"),
    pytest.param("—", "oracle", "claude:sonnet", "—", "r10", "—", "old-proxy claude/sonnet", "retro-r10", 0, id="oracle-pinned"),
    pytest.param("—", "oracle", "opencode", "—", "r10", "—", "none", "—", 2, id="oracle-unknown-harness"),
    pytest.param("—", "platform", "opencode", "—", "r10", "75", "gateway", "retro-r10", 2, id="⚖ gateway-fallback-unknown-harness"),
]


def describe(answer):
    parts = (["gateway"] if answer.gateway else []) + ([f"old-proxy {answer.old_proxy[0]}/{answer.old_proxy[1]}"] if answer.old_proxy else [])
    return ", then ".join(parts) or "none"


@pytest.mark.parametrize("world, STACK, CELL, REVIEW, run_id, HANDOFF_RC, expected_path, expected_task, expected_rc", ROWS)
def test_cell_path(world, STACK, CELL, REVIEW, run_id, HANDOFF_RC, expected_path, expected_task, expected_rc):
    allure.dynamic.parameter("world", world)
    calls = []

    def handoff(harness, task):
        assert HANDOFF_RC != "—", "no gateway hand-off is made on this row"
        calls.append((harness, task))
        return int(HANDOFF_RC)

    answer = cell_path(STACK, CELL, REVIEW != "—", run_id, handoff)
    assert (describe(answer), answer.task or "—", answer.rc) == (expected_path, expected_task, expected_rc)
    assert calls == ([] if HANDOFF_RC == "—" else [(CELL, expected_task)])
