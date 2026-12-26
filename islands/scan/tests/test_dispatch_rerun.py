"""A no-op re-run's item and launch line (specs/dispatch.md §SCAN-DISPATCH-RERUN), rows read from the page.

Every row of the two tables is one case: the description cell is the case id verbatim, every other header cell a
parameter (tests/page.py). The `argv` entry runs over the recorded world `kube-workers`; the `launch` entry reads
nothing, and its cases assert that no `kubectl` call was made. Both run as processes through `KubeWorld.run`.
"""

from __future__ import annotations

import json
import sys

import allure
import pytest

from .kube_world import KubeWorld
from .page import params as page_params
from .page import tables, ticks
from .rules import SPECS, rule

PAGE = SPECS / "dispatch.md"
ITEM_Q = "Which item does a no-op re-run carry?"
LAUNCH_Q = "What does the scan hand a no-op re-run?"
STACK = ["--stack", "platform", "--repos", "agent-runtime agent-coordinator homelab openrouter-operator",
         "--main-repo", "homelab"]
ITEM_ARGS, ITEM_ROWS = page_params(tables(PAGE), ITEM_Q)
LAUNCH_ARGS, LAUNCH_ROWS = page_params(tables(PAGE), LAUNCH_Q)


@rule("SCAN-DISPATCH-RERUN")
@pytest.mark.parametrize(ITEM_ARGS, ITEM_ROWS)
def test_noop_rerun_item(world, unit, expected_item, expected_exit):
    [u] = ticks(unit)
    with allure.step(f"Given {world}: unit {u}"):
        run = KubeWorld(world).run([sys.executable, "-m", "scan_island.dispatch", "argv", *STACK, "--unit", u],
                                   env={"REPO_MAX_WIP": ""})
    assert run.rc == int(expected_exit), run.stderr
    out = json.loads(run.stdout)
    [item] = ticks(expected_item)
    assert out[out.index("--item") + 1] == item


@rule("SCAN-DISPATCH-RERUN")
@pytest.mark.parametrize(["class_" if n == "class" else n for n in LAUNCH_ARGS], LAUNCH_ROWS)  # `class` is a keyword
def test_noop_rerun_launch(world, repo, task, round, work_branch, class_, expected_launch, expected_stderr, expected_exit):
    assert world == "none"
    cmd = [sys.executable, "-m", "scan_island.dispatch", "launch"]
    for flag, cell in (("repo", repo), ("task", task), ("round", round), ("work-branch", work_branch), ("class", class_)):
        if cell != "—":
            [v] = ticks(cell)
            cmd += [f"--{flag}", v]
    with allure.step(f"Given no world: {cmd[3:]}"):
        run = KubeWorld("kube-workers").run(cmd, env={"REPO_MAX_WIP": ""})
    assert run.rc == int(expected_exit), run.stderr
    assert run.calls == []  # the entry makes no read
    if expected_stderr == "—":
        assert run.stderr == ""
    else:
        [start] = ticks(expected_stderr)
        lines = run.stderr.splitlines()
        assert len(lines) == 1 and lines[0].startswith(start), run.stderr
    if expected_launch == "—":
        assert run.stdout == ""
    else:
        [line] = ticks(expected_launch)
        assert json.loads(run.stdout) == ["--launch", line]
