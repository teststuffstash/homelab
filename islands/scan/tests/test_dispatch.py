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
    elif cell == "as recorded, and eleven more `Running`":
        for n in range(11):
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


# --- the tables that follow: the ceiling, the stack arguments, the disposition and the bump class ------------------

STACK_NO_LOOP = STACK[:-2]
UNIT_SCAN = "queued-dispatch|homelab|issue-4242|fix"
REFUSED = "scan-island: dispatch: unit refused"


def _cell(c: str) -> str | None:
    if c == "—":
        return None
    [v] = ticks(c)
    return v


def _check_exit0(run, argv):
    assert run.rc == 0, run.stderr
    assert run.stderr == ""
    assert len(run.calls) == 1
    [call] = run.argvs
    assert call == ["-n", "homelab", "get", "pods", "-l", "app=agent-session,project=homelab",
                    "--field-selector=status.phase!=Succeeded,status.phase!=Failed", "-o", "json"]
    lines = run.stdout.splitlines()
    assert len(lines) == 1, run.stdout
    assert json.loads(lines[0]) == argv


def _check_exit2(run):
    assert run.rc == 2
    assert run.stdout == ""
    lines = run.stderr.splitlines()
    assert len(lines) == 1 and lines[0].startswith(REFUSED), run.stderr
    assert run.calls == []


def _scan_argv(wip: str, item: str, loop_ns: bool = True) -> list[str]:
    return [*(STACK if loop_ns else STACK_NO_LOOP), "--wip", wip, "--detach", "--item", item]


SCAN_ITEM = "repo=homelab item=issue-4242 clause=queued-dispatch class=fix"

KNOB_Q = "Where does the ceiling come from?"
KNOB_ARGS, KNOB_ROWS = page_params(tables(PAGE), KNOB_Q)


@rule("SCAN-DISPATCH-ITEM")
@pytest.mark.parametrize(KNOB_ARGS, KNOB_ROWS)
def test_dispatch_ceiling(world, repo_max_wip, worker_pods_of_the_repo, expected_wip):
    with allure.step(f"Given {world}: REPO_MAX_WIP {repo_max_wip}; pods {worker_pods_of_the_repo}"):
        assert world == WORLD
        w = KubeWorld(WORLD)
        _pods(w, worker_pods_of_the_repo)
        value = "" if repo_max_wip == "empty" else _cell(repo_max_wip)
        run = w.run(_entry(UNIT_SCAN, "—"), env={"REPO_MAX_WIP": value})
    _check_exit0(run, _scan_argv(expected_wip, SCAN_ITEM))


LIMIT_Q = "Which limit does a caller's count give?"
LIMIT_ARGS, LIMIT_ROWS = page_params(tables(PAGE), LIMIT_Q)


@rule("SCAN-DISPATCH-ITEM")
@pytest.mark.parametrize(LIMIT_ARGS, LIMIT_ROWS)
def test_dispatch_limit_given(monkeypatch, world, wip, worker_pods_of_the_repo, expected_wip, expected_stderr, expected_exit):
    monkeypatch.delenv("REPO_MAX_WIP", raising=False)
    with allure.step(f"Given {world}: --wip {wip}; pods {worker_pods_of_the_repo}"):
        assert world == WORLD
        cmd = [sys.executable, "-m", "scan_island.dispatch", "argv", *STACK, "--unit", UNIT_SCAN]
        if _cell(wip) is not None:
            cmd += ["--wip", _cell(wip)]
        run = KubeWorld(WORLD).run(cmd)
    if expected_exit == "2":
        assert _cell(expected_stderr) == REFUSED
        _check_exit2(run)
    elif worker_pods_of_the_repo == "not read":
        assert run.rc == 0 and run.stderr == "" and run.calls == []  # no pod read
        assert json.loads(run.stdout) == _scan_argv(expected_wip, SCAN_ITEM)
    else:
        _check_exit0(run, _scan_argv(expected_wip, SCAN_ITEM))


LOOP_Q = "Which stack arguments does the argv carry?"
LOOP_ARGS, LOOP_ROWS = page_params(tables(PAGE), LOOP_Q)


@rule("SCAN-DISPATCH-ITEM")
@pytest.mark.parametrize(LOOP_ARGS, LOOP_ROWS)
def test_dispatch_stack_arguments(monkeypatch, world, loop_ns, expected_argv):
    monkeypatch.delenv("REPO_MAX_WIP", raising=False)
    with allure.step(f"Given {world}: --loop-ns {loop_ns}"):
        assert world == WORLD
        w = KubeWorld(WORLD)
        cmd = [sys.executable, "-m", "scan_island.dispatch", "argv", *STACK_NO_LOOP, "--unit", UNIT_SCAN]
        ns = _cell(loop_ns)
        if ns:
            cmd += ["--loop-ns", ns]
        run = w.run(cmd)
    [want] = ticks(expected_argv)
    _check_exit0(run, json.loads(want))


DISP_Q = "What do the caller's disposition and bump class add to the item?"
DISP_ARGS, DISP_ROWS = page_params(tables(PAGE), DISP_Q)


@rule("SCAN-DISPATCH-ITEM")
@pytest.mark.parametrize(DISP_ARGS, DISP_ROWS)
def test_dispatch_disposition(monkeypatch, world, unit, goal, bucket, harvest, bump_class, expected_item,
                              expected_stderr, expected_exit):
    monkeypatch.delenv("REPO_MAX_WIP", raising=False)
    with allure.step(f"Given {world}: unit {unit}; goal {goal}; bucket {bucket}; harvest {harvest}; bump class {bump_class}"):
        assert world == WORLD
        w = KubeWorld(WORLD)
        cmd = [sys.executable, "-m", "scan_island.dispatch", "argv", *STACK, "--unit", _cell(unit)]
        for flag, cell in (("--goal", goal), ("--bucket", bucket), ("--harvest", harvest), ("--bump-class", bump_class)):
            if _cell(cell) is not None:
                cmd += [flag, _cell(cell)]
        run = w.run(cmd)
    if expected_exit == "2":
        assert expected_stderr != "—" and _cell(expected_stderr) == REFUSED
        _check_exit2(run)
    else:
        assert expected_stderr == "—"
        _check_exit0(run, _scan_argv("3", _cell(expected_item)))


# --- SCAN-DISPATCH-ATOMIC: the launcher's gate over the recorded world kube-sessions -------------------------------

ATOMIC = "What does the launcher do with a same-key pod?"
ATOMIC_ARGS, ATOMIC_ROWS = page_params(tables(PAGE), ATOMIC)
SESSIONS = "kube-sessions"
LIST = "get.pods.platform-agents.agent-coordinator.json"
NS = "platform-agents"
MANIFEST = {"apiVersion": "v1", "kind": "Pod", "metadata": {"labels": {"app": "agent-coordinator"}}, "spec": {}}
READ = ["-n", NS, "get", "pods", "-l", "app=agent-coordinator", "-o", "json"]


def _holder(w: KubeWorld, cell: str, pod: str) -> None:
    if cell in ("none", "not read", "—", "as recorded"):
        return
    if not cell.startswith("as recorded, its phase "):
        raise ValueError(f"same-key pod cell {cell!r}: no decoder")
    [phase] = ticks(cell.removeprefix("as recorded, its phase "))
    items = w.get(LIST, ("items",))
    [idx] = [i for i, p in enumerate(items) if p["metadata"]["name"] == pod]
    w.set(LIST, ("items", idx, "status", "phase"), phase)


def _atomic_fault(w: KubeWorld, cell: str) -> None:
    if cell == "—":
        return
    target, kind = {
        "the pod read fails": (LIST, "fail"),
        "the pod read answers a body that is not JSON": (LIST, "non-json"),
        "the create fails": ("create-pod", "fail"),
        "the delete fails": ("delete-pod", "fail"),
        "the wait fails": ("wait-ready", "fail"),
    }.get(cell, (None, None))
    if target is None:
        raise ValueError(f"fault cell {cell!r}: no decoder")
    w.fault(target, kind)


def _writes(cell: str) -> list[tuple[str, str]]:
    if cell == "none":
        return []
    out = []
    for part in cell.split(", "):
        verb, name = part.split(" ", 1)
        [n] = ticks(name)
        out.append((verb, n))
    return out


def _atomic_run(tmp_path, item, same_key_pod, fault):
    [it] = ticks(item)
    kv = dict(t.split("=", 1) for t in it.split())
    pod = f"coordinator-{kv.get('repo', '')}-{kv.get('item', '')}"
    w = KubeWorld(SESSIONS)
    _holder(w, same_key_pod, pod)
    _atomic_fault(w, fault)
    mf = tmp_path / "manifest.json"
    mf.write_text(json.dumps(MANIFEST))
    cmd = [sys.executable, "-m", "scan_island.dispatch", "create", "--item", it, "--loop-ns", NS, "--manifest", str(mf)]
    return w.run(cmd), pod


def _write_calls(run):
    return [c for c in run.calls if c.get("kind") == "write" and c.get("op") in ("delete-pod", "create-pod")]


@rule("SCAN-DISPATCH-ATOMIC")
@pytest.mark.parametrize(ATOMIC_ARGS, ATOMIC_ROWS)
def test_dispatch_atomic(tmp_path, world, item, same_key_pod, fault, expected_writes, expected_stderr_starts, expected_exit):
    with allure.step(f"Given {world}: item {item}; same-key pod {same_key_pod}; fault {fault}"):
        assert world == SESSIONS
        run, pod = _atomic_run(tmp_path, item, same_key_pod, fault)
    assert run.rc == int(expected_exit), run.stderr
    assert all(c["argv"][:3] != ["apply"] and "apply" not in c["argv"][:3] for c in run.calls)
    writes = [("delete" if c["op"] == "delete-pod" else "create", c.get("name") or json.loads(c["stdin"])["metadata"]["name"])
              for c in _write_calls(run)]
    assert writes == _writes(expected_writes)
    for c in _write_calls(run):
        assert c["argv"][:3] == ["-n", NS, c["argv"][2]]
        if c["op"] == "delete-pod":
            assert c["argv"] == ["-n", NS, "delete", "pod", c["name"], "--ignore-not-found"]
        else:
            assert c["argv"] == ["-n", NS, "create", "-f", "-"]
    if expected_stderr_starts == "—":
        assert run.stderr == ""
    else:
        [start] = ticks(expected_stderr_starts)
        first = run.stderr.splitlines()[0]
        assert first.startswith(start), run.stderr
        if start == "PREFLIGHT REFUSED" and same_key_pod.startswith("as recorded"):
            phase = same_key_pod.split("its phase ")[1].strip("`") if "its phase" in same_key_pod else "Running"
            assert pod in first and phase in first, first
    if expected_exit == "0":
        assert run.stdout == f"created {NS}/{pod}\n"
    else:
        assert run.stdout == ""
    if expected_exit == "2":
        assert run.calls == []
    if expected_exit in ("0", "3"):
        assert [c for c in run.calls if c.get("kind") != "write"] and [c["argv"] for c in run.calls if c.get("kind") != "write"] == [READ]
    if expected_exit == "4":
        assert [c["argv"] for c in run.calls] == [READ]


def test_atomic_create_is_given_the_manifest_with_the_pod_name(tmp_path):
    run, pod = _atomic_run(tmp_path, "`repo=homelab item=issue-4242 clause=queued-dispatch class=fix`", "none", "—")
    [create] = [c for c in _write_calls(run) if c["op"] == "create-pod"]
    assert json.loads(create["stdin"]) == {**MANIFEST, "metadata": {**MANIFEST["metadata"], "name": "coordinator-homelab-issue-4242"}}


READY = "Does the launcher wait for the pod to be Ready?"
READY_ARGS, READY_ROWS = page_params(tables(PAGE), READY)


@rule("SCAN-DISPATCH-ATOMIC")
@pytest.mark.parametrize(READY_ARGS, READY_ROWS)
def test_dispatch_atomic_ready(tmp_path, world, item, same_key_pod, fault, expected_wait, expected_stdout,
                               expected_stderr_starts, expected_exit):
    with allure.step(f"Given {world}: item {item}; same-key pod {same_key_pod}; fault {fault}"):
        assert world == SESSIONS
        run, pod = _atomic_run(tmp_path, item, same_key_pod, fault)
    assert run.rc == int(expected_exit), run.stderr
    if expected_stdout == "—":
        assert run.stdout == ""
    else:
        [out] = ticks(expected_stdout)
        assert run.stdout == out + "\n"
    if expected_stderr_starts == "—":
        assert run.stderr == ""
    else:
        [start] = ticks(expected_stderr_starts)
        assert run.stderr.splitlines()[0].startswith(start), run.stderr
        if start.startswith("scan-island: dispatch: pod not Ready"):
            assert pod in run.stderr.splitlines()[0]
    waits = [c for c in run.calls if c.get("op") == "wait-ready"]
    if expected_wait == "none":
        assert waits == []
    else:
        [name] = ticks(expected_wait.removeprefix("wait "))
        assert name == pod
        [w] = waits
        assert w["name"] == pod
        assert w["argv"] == ["-n", NS, "wait", "--for=condition=Ready", f"pod/{pod}", "--timeout=180s"]
        assert run.calls[-1] is w
