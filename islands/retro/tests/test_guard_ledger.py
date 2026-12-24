"""RETRO-GUARD-LEDGER (specs/guard.md) — no world. One case per row of the page's two tables: the decision for `prepare`'s
exit code, and the floor as the exit code of the island's `prepare` command over a store directory."""

import json
import os
import subprocess
import sys

import allure
import pytest
from conftest import ISLAND, rule

from retro_island.guard_expr import FAIL, FIRE, QUIET
from retro_island.guard_ledger import decide

pytestmark = rule("RETRO-GUARD-LEDGER")

VERDICT = {"fire": FIRE, "quiet week": QUIET, "fail": FAIL}
# `—` = none written; `→` = the cell is RETRO-GUARD-QUIET's, so this decision gives neither.
QUIET_CELL = {"false": False, "—": None, "→": None}
RC_CELL = {"0": 0, "1": 1, "→": None}

NOW = "2026-09-28T05:00:00Z"
ACTIVITY = {"version": 1, "events": [], "items": {}, "collected_until": "2026-09-28T00:00:00Z", "observed_at": NOW}
LEDGER_ROW = {
    "ts": "2026-09-21T00:00:00Z",
    "key": "homelab#2001",
    "terminal_label": "agent/done",
    "rounds": [{"model": "sonnet", "exit_status": "clean", "ci": True}],
    "total_cost_usd": 0.5,
}


@pytest.mark.parametrize(
    "world, prepare_exit, expected_verdict, expected_QUIET, expected_rc",
    [
        pytest.param("—", "0", "fire", "false", "0", id="prepare-ok"),
        pytest.param("—", "1", "fail", "—", "1", id="prepare-fails"),
        pytest.param("—", "2", "fail", "—", "1", id="⚖ a usage error of prepare fails the step with 1"),
        pytest.param("—", "3", "quiet week", "→", "→", id="a quiet verdict is the quiet week's"),
    ],
)
def test_guard_step_decision(world, prepare_exit, expected_verdict, expected_QUIET, expected_rc):
    allure.dynamic.parameter("world", world)
    allure.dynamic.parameter("prepare exit", prepare_exit)  # the page's header holds a space, which no argname can
    with allure.step(f"given world={world}: prepare exit={prepare_exit}"):
        code = int(prepare_exit)
    with allure.step(f"when the step decides on prepare exit={prepare_exit} (prepare_exit)"):
        decision = decide(code)
    with allure.step(f"then expected_verdict={expected_verdict}"):
        assert decision.verdict == VERDICT[expected_verdict]
    with allure.step(f"then expected_QUIET={expected_QUIET}"):
        assert decision.quiet is QUIET_CELL[expected_QUIET]
    with allure.step(f"then expected_rc={expected_rc}"):
        assert decision.rc == RC_CELL[expected_rc]


@pytest.mark.parametrize(
    "world, ledger_tasks, min_tasks, expected_exit",
    [
        pytest.param("—", "8", "8", "0", id="enough tasks ride"),
        pytest.param("—", "7", "8", "3", id="one task short of the floor is a quiet week"),
        pytest.param("—", "3", "8", "3", id="⚖ a thin week is quiet and rolls forward"),
        pytest.param("—", "1", "8", "3", id="one task is a quiet week"),
        pytest.param("—", "0", "8", "1", id="⚖ zero tasks is a dead ledger source, not quiet"),
        pytest.param("—", "0", "0", "0", id="a floor of 0 refuses nothing"),
    ],
)
def test_floor_verdict(tmp_path, world, ledger_tasks, min_tasks, expected_exit):
    allure.dynamic.parameter("world", world)
    store, output = tmp_path / "store", tmp_path / "bundle.json"
    with allure.step(f"given world={world}: a covered window with ledger_tasks={ledger_tasks}"):
        store.mkdir()
        (store / "activity.json").write_text(json.dumps(ACTIVITY), encoding="utf-8")
        lines = [json.dumps({**LEDGER_ROW, "key": f"homelab#{2001 + i}"}) + "\n" for i in range(int(ledger_tasks))]
        (store / "_ledger.jsonl").write_text("".join(lines), encoding="utf-8")
    with allure.step(f"when prepare runs with min_tasks={min_tasks}"):
        argv = [sys.executable, "-m", "retro_island.pipeline", "prepare", "--min-tasks", min_tasks, "--output", str(output), "--store", str(store), "--now", NOW]
        run = subprocess.run(argv, env={**os.environ, "PYTHONPATH": str(ISLAND / "src")}, capture_output=True, text=True, check=False)
    with allure.step(f"then expected_exit={expected_exit}"):
        assert run.returncode == int(expected_exit), run.stderr
