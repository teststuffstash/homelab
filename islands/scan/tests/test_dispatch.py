"""The item argv of the launcher (specs/dispatch.md §SCAN-DISPATCH-ITEM), rows read from the page.

Every row of "What reaches the launcher?" is one case: the description cell is the case id verbatim, every other
header cell a parameter (tests/page.py). The cells are decoded HERE into overrides and faults on the recorded world
`kube-workers`; the entry runs as a process through `KubeWorld.run`, and the case asserts the legend's cells.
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
QUESTION = "What reaches the launcher?"
WORLD = "kube-workers"
FILE = "get.pods.homelab.agent-session.json"
STACK = ["--stack", "platform", "--repos", "agent-runtime agent-coordinator homelab openrouter-operator",
         "--main-repo", "homelab", "--loop-ns", "platform-agents"]
ARGS, ROWS = page_params(tables(PAGE), QUESTION)


def _pods(w: KubeWorld, cell: str) -> None:
    if cell in ("as recorded", "not read", "—"):
        return
    if cell == "as recorded, and one more `Running`":
        w.add(FILE, ("items",), copy_of=0, changes={("metadata", "name"): "agent-homelab-issue-1-r1"})
    elif cell == "as recorded, one of them `Succeeded`":
        w.set(FILE, ("items", 0, "status", "phase"), "Succeeded")
    elif cell == "as recorded, and eight more `Running`":
        for n in range(8):
            w.add(FILE, ("items",), copy_of=0, changes={("metadata", "name"): f"agent-homelab-issue-{n + 10}-r1"})
    else:
        raise ValueError(f"pods cell {cell!r}: no decoder")


def _fault(w: KubeWorld, cell: str) -> None:
    if cell == "—":
        return
    kind = {"the pod read fails": "fail", "the pod read answers a body that is not JSON": "non-json"}.get(cell)
    if kind is None:
        raise ValueError(f"fault cell {cell!r}: no decoder")
    w.fault(FILE, kind)


def _entry(unit: str, branch: str) -> list[str]:
    cmd = [sys.executable, "-m", "scan_island.dispatch", "argv", *STACK, "--unit", unit]
    if branch != "—":
        [b] = ticks(branch)
        cmd += ["--work-branch", b]
    return cmd


def _run(world, unit, work_branch, pods, fault):
    assert world == WORLD
    [u] = ticks(unit)
    w = KubeWorld(WORLD)
    _pods(w, pods)
    _fault(w, fault)
    return w.run(_entry(u, work_branch), env={"REPO_MAX_WIP": ""})


@rule("SCAN-DISPATCH-ITEM")
@pytest.mark.parametrize(ARGS, ROWS)
def test_dispatch_item(world, unit, work_branch, worker_pods_of_the_repo, fault, expected_wip, expected_item,
                       expected_stderr, expected_exit):
    with allure.step(f"Given {world}: unit {unit}; work branch {work_branch}; pods {worker_pods_of_the_repo}; fault {fault}"):
        run = _run(world, unit, work_branch, worker_pods_of_the_repo, fault)
    assert run.rc == int(expected_exit), run.stderr
    if expected_stderr == "—":
        assert run.stderr == ""
    else:
        [start] = ticks(expected_stderr)
        lines = run.stderr.splitlines()
        assert len(lines) == 1 and lines[0].startswith(start), run.stderr
    if expected_exit == "2":
        assert run.stdout == ""
        assert run.calls == []  # no kubectl call was made
        return
    assert len(run.calls) == 1
    [call] = run.argvs
    assert call == ["-n", "homelab", "get", "pods", "-l", "app=agent-session,project=homelab",
                    "--field-selector=status.phase!=Succeeded,status.phase!=Failed", "-o", "json"]
    lines = run.stdout.splitlines()
    assert len(lines) == 1, run.stdout
    out = json.loads(lines[0])
    assert isinstance(out, list) and all(isinstance(x, str) for x in out)
    [item] = ticks(expected_item)
    assert out == [*STACK, "--wip", expected_wip, "--detach", "--item", item]
    assert "--model" not in out


def test_scan_row_prints_the_whole_argv():
    run = _run(WORLD, "`queued-dispatch|homelab|issue-4242|fix`", "—", "as recorded", "—")
    assert run.rc == 0, run.stderr
    assert json.loads(run.stdout) == [
        "--stack", "platform", "--repos", "agent-runtime agent-coordinator homelab openrouter-operator",
        "--main-repo", "homelab", "--loop-ns", "platform-agents", "--wip", "3", "--detach",
        "--item", "repo=homelab item=issue-4242 clause=queued-dispatch class=fix",
    ]
