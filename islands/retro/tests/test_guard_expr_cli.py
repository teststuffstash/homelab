"""RETRO-GUARD-EXPR (specs/guard.md) — world prom-instant. One case per row of the page's second table: the command
`python3 -m retro_island.guard_expr` runs as a process with the island's `src` on PYTHONPATH and the row's stdin."""

import os
import subprocess
import sys

import allure
import pytest
from conftest import ISLAND, rule

from retro_island import worlds

pytestmark = rule("RETRO-GUARD-EXPR")

SCALAR = '{"status":"success","data":{"resultType":"scalar","result":[0,"1"]}}'
NAN = '{"status":"success","data":{"resultType":"vector","result":[{"metric":{},"value":[0,"NaN"]}]}}'
FIRE, QUIET, FAILED = "guard: FIRE", "GUARD REFUSED: quiet week", "GUARD FAILED: "

ROWS = [
    ("⚖ cmd-fires", "prom-instant", "1", "the entry's body", 0, FIRE, "—"),
    ("⚖ cmd-quiet", "prom-instant", "0", "the entry's body", 3, QUIET, "—"),
    ("⚖ cmd-absent", "prom-instant", "absent", "the entry's body", 1, "—", FAILED),
    ("cmd-error", "prom-instant", "error", "the entry's body", 1, "—", FAILED),
    ("⚖ cmd-scalar-fires", "—", "—", SCALAR, 0, FIRE, "—"),
    ("cmd-nan", "—", "—", NAN, 1, "—", FAILED),
    ("⚖ cmd-empty-stdin", "—", "—", "nothing", 1, "—", FAILED),
]


def _check(stream, starts):
    lines = stream.splitlines()
    if starts == "—":
        assert stream == ""
    else:
        assert len(lines) == 1 and lines[0].startswith(starts)


@pytest.mark.parametrize(
    "world, PROM_VALUE, stdin, expected_exit, expected_stdout_starts, expected_stderr_starts",
    [pytest.param(*row[1:], id=row[0]) for row in ROWS],
)
def test_guard_expr_command(world, PROM_VALUE, stdin, expected_exit, expected_stdout_starts, expected_stderr_starts):
    allure.dynamic.parameter("world", world)
    if world == "prom-instant":
        text = worlds.load("prom-instant", PROM_VALUE).body
    else:
        text = "" if stdin == "nothing" else stdin
    env = {**os.environ, "PYTHONPATH": str(ISLAND / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
    p = subprocess.run([sys.executable, "-m", "retro_island.guard_expr"], input=text, capture_output=True, text=True, env=env, check=False)
    assert p.returncode == expected_exit
    _check(p.stdout, expected_stdout_starts)
    _check(p.stderr, expected_stderr_starts)
