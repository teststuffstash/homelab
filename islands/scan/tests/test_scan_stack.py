"""SCAN-LANE-WALK, the stack's run and its pod stage (specs/scan-decision.md §What does one run of a stack start?, the janitor call's table and the pod stage's two).

One case per row; the description cell is the case id verbatim, every other header cell a parameter (tests/page.py).
The run is `python -m scan_island.scan.stack --spawn` in a copy of the checkout in which every process it starts is a
stand-in at its own path (the collapse, the fast path, the facts, the pass and the launch as modules; the dead-ride record
as an `agents/` script), recording its arguments and exiting as the row says. The old script has a stand-in at its path,
`agents/coordinator-scan.sh`, too: no row starts it. The claims read is a
stand-in `kubectl` named by `KUBECTL`, the default branch read a stand-in `gh` first on PATH. No case reaches GitHub or the cluster.

A pod stage case calls `python -m scan_island.scan.pods` itself, with a stand-in `kubectl` that answers the lists from constructed pods
and records every call.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import allure
import pytest

from .page import params, tables, ticks
from .rules import ISLAND, SPECS, rule

TABLES = tables(SPECS / "scan-decision.md")
ARGS, ROWS = params(TABLES, "What does one run of a stack start?")
CO_ARGS, CO_ROWS = params(TABLES, "Which passes of a stack's run are told that the repository runs no workers?")
JAN_ARGS, JAN_ROWS = params(TABLES, "What does a janitor call of a stack's run start?")
STAND = '''"""A stand-in process of the stack's run (tests/test_scan_stack.py): NOT a component."""
import json
import os
import sys


def go(who, args):
    spec = json.loads(open(os.environ["STANDIN_SPEC"], encoding="utf-8").read())
    stdin = "" if who in ("collapse", "fast", "old", "dead", "strike", "unlatch", "pods") else sys.stdin.read()
    key = who if who in ("collapse", "fast", "old", "pods", "board") else f"{who}:{args[0].split('/')[-1]}"
    mine = spec.get(key, {})
    with open(os.environ["STANDIN_LOG"], "a", encoding="utf-8") as f:
        f.write(json.dumps({"key": key, "args": args, "stdin": stdin,
                            "pushgateway": os.environ.get("AGENT_PUSHGATEWAY_URL"),
                            "rings": os.environ.get("SCAN_RINGS_ABSORBED")}) + "\\n")
    sys.stdout.write(mine.get("stdout", ""))
    return mine.get("rc", 0)
'''
MODULES = {"collapse": "scan/wake/collapse.py", "fast": "scan/wake/fast_path.py", "facts": "scan/facts.py", "pass": "scan/run.py", "launch": "scan/launch.py",
           "strike": "scan/fleet/strike.py", "unlatch": "scan/fleet/unlatch.py", "pods": "scan/pods.py", "classes": "scan/classes.py",
           "board": "signals.py"}
REPOS = ("homelab", "agent-runtime")
GATEWAY = "http://pushgateway.invalid"  # the run's own value; nothing here requests it
_COPY: list[Path] = []


def copy() -> Path:
    """A copy of the checkout's two paths the run reads, with the stand-ins in place."""
    if _COPY:
        return _COPY[0]
    root = Path(tempfile.mkdtemp(prefix="scan-stack-"))
    src = root / "islands" / "scan" / "src"
    shutil.copytree(ISLAND / "src", src, ignore=shutil.ignore_patterns("__pycache__"))
    pkg = src / "scan_island"
    (pkg / "_stackstand.py").write_text(STAND, "utf-8")
    for who, rel in MODULES.items():
        (pkg / rel).write_text(f"import sys\n\nfrom scan_island._stackstand import go\n\nsys.exit(go({who!r}, sys.argv[1:]))\n", "utf-8")
    agents = root / "agents"
    agents.mkdir()
    for who, name in (("dead", "ride-ended.sh"), ("old", "coordinator-scan.sh")):
        f = agents / name
        f.write_text(f'#!/usr/bin/env bash\nexec "{sys.executable}" -c \'import sys; from scan_island._stackstand import go; sys.exit(go("{who}", sys.argv[1:]))\' "$@"\n', "utf-8")
        f.chmod(0o755)
    _COPY.append(root)
    return root


def claim_doc(state: str, workers: tuple[str, ...] = REPOS) -> str:
    repos = [{"name": n, "fixer": {"docker": False}} if n in workers else {"name": n} for n in REPOS]
    return json.dumps({"items": [{"metadata": {"name": "oracle"}, "spec": {"repos": [{"name": "x"}], "coordinator": {"enabled": True}}},
                                 {"metadata": {"name": "platform"}, "spec": {"repos": repos, "mainRepo": "homelab", "coordinator": {"enabled": state == "enabled"}}}]})


def decode_faults(cell: str) -> dict[str, dict]:
    if cell == "none":
        return {}
    if cell == "collapse prints two deleted lines":
        return {"collapse": {"stdout": "".join(f"report doorbell-collapse-deleted platform-agents coordinate-perstack-{x}\n" for x in ("nk26h", "pm9cg"))}}
    if m := re.fullmatch(r"(\w+)(?:\(([\w-]+)\))? exits (\d+)", cell):
        return {f"{m[1]}:{m[2]}" if m[2] else m[1]: {"rc": int(m[3])}}
    if cell.startswith("fast prints a `spawn` line"):
        return {"fast": {"stdout": "spawn changes-requested|homelab|pr-3147 master\n"}}
    [line] = ticks(cell)
    full = {"report fast-path-held …": "report fast-path-held teststuffstash/homelab#3147 item=pr-3147",
            "report fast-path-fallthrough …": "report fast-path-fallthrough teststuffstash/homelab#3147 reason=wip"}[line]
    return {"fast": {"stdout": full + "\n"}}


def printing() -> dict[str, dict]:
    """What the pass and the classification of each repository print: lines the run hands on and does not print itself."""
    return {f"pass:{n}": {"stdout": f"report item-unreadable teststuffstash/{n}#1\n"} for n in REPOS} | {
        f"classes:{n}": {"stdout": f"{n} issue-1 queued-ready machine master\n{n} aggregate backlog-aggregate operator master\n"} for n in REPOS}


def decode_starts(cell: str) -> list[str]:
    out: list[str] = []
    for tok in cell.split(", "):
        if m := re.fullmatch(r"repo\(([\w-]+)\)", tok):
            out += [f"{x}:{m[1]}" for x in ("dead", "facts", "pass", "launch", "classes")]
        elif tok == "fleet":
            out += [f"{x}:{n}" for n in ("homelab", "agent-runtime") for x in ("strike", "unlatch")]
        elif m := re.fullmatch(r"(\w+)\(([\w-]+)\)", tok):
            out.append(f"{m[1]}:{m[2]}")
        else:
            out.append(tok)
    return out


@rule("SCAN-LANE-WALK")
@pytest.mark.parametrize(ARGS, ROWS)
def test_one_run_of_a_stack(world, scan_unit, claim, fault, expected_starts, expected_rings_given_to_the_launch, expected_lines, expected_warnings, expected_exit, tmp_path):
    with allure.step(f"Given {world}: unit {scan_unit}, claim {claim}, fault {fault}"):
        assert world == "none"
        [unit] = ticks(scan_unit)
        claim, _, mirror_state = claim.partition("; mirror ")
        assert claim in ("enabled", "off", "unreadable") and mirror_state in ("", "enabled")
        root = copy()
        assert (root / "agents" / "coordinator-scan.sh").is_file()
        spec, log, bindir = tmp_path / "spec.json", tmp_path / "log", tmp_path / "bin"
        stands = printing()
        for key, value in decode_faults(fault).items():
            stands[key] = {**stands.get(key, {}), **value}
        spec.write_text(json.dumps(stands), "utf-8")
        bindir.mkdir()
        kube = bindir / "kubectl"
        kube.write_text("#!/bin/sh\n" + ("exit 1\n" if claim == "unreadable" else f"cat <<'EOF'\n{claim_doc(claim)}\nEOF\n"), "utf-8")
        gh = bindir / "gh"
        gh.write_text("#!/bin/sh\necho master\n", "utf-8")
        mirror = tmp_path / "stacks.json"
        mirror.write_text(json.dumps({"stacks": [{"name": "platform", "repos": ["homelab", "agent-runtime"], "mainRepo": "homelab", "coordinatorEnabled": mirror_state in ("", "enabled")}]}), "utf-8")
        for f in (kube, gh):
            f.chmod(0o755)
        env = {**os.environ, "PYTHONPATH": str(root / "islands" / "scan" / "src"), "PATH": f"{bindir}:{os.environ['PATH']}", "KUBECTL": str(kube),
               "SCAN_STACK": "platform", "LOOP_NS": "platform-agents", "SCAN_UNIT": unit, "HOSTNAME": "coordinate-perstack-x1",
               "STANDIN_SPEC": str(spec), "STANDIN_LOG": str(log), "SCAN_ISLAND_STACKS_FILE": str(mirror), "AGENT_PUSHGATEWAY_URL": GATEWAY,
               "SCAN_RINGS_ABSORBED": "9"}  # an inherited value: every launch gets the run's own
        env.pop("KUBE", None)
        env.pop("SCAN_ISLAND_SIGNALS", None)
        env.pop("SCAN_JANITOR", None)
    with allure.step("When the stack's run runs"):
        run = subprocess.run([sys.executable, "-m", "scan_island.scan.stack", "--spawn"], env=env, stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, cwd=tmp_path, check=False)
        allure.attach(run.stdout + run.stderr, "output", allure.attachment_type.TEXT)
    calls = [json.loads(x) for x in log.read_text("utf-8").splitlines()] if log.exists() else []
    with allure.step(f"Then it starts {expected_starts}, prints {expected_lines}, warns {expected_warnings}, exits {expected_exit}"):
        assert [c["key"] for c in calls] == decode_starts(expected_starts), run.stderr
        assert "old" not in [c["key"] for c in calls], run.stderr
        stood = [x for s in decode_faults(fault).values() for x in s.get("stdout", "").splitlines()]
        for line in decode_faults(fault).get("collapse", {}).get("stdout", "").splitlines():
            assert run.stdout.splitlines().count(line) == 1, run.stdout
        printed = [x for x in run.stdout.splitlines() if x not in stood]
        assert printed == ([] if expected_lines == "none" else ticks(expected_lines))
        assert run.returncode == int(expected_exit), run.stderr
        prefix = "scan-island: stack: "
        warnings = [x.removeprefix(prefix) for x in run.stderr.splitlines() if x.startswith(prefix)]
        assert warnings == ([] if expected_warnings == "none" else ticks(expected_warnings)), run.stderr
    with allure.step("And each process is given what the page says"):
        given = [c["rings"] for c in calls if c["key"].startswith("launch:")]
        if expected_rings_given_to_the_launch == "—":
            assert given == []
        else:
            assert given and set(given) == set(ticks(expected_rings_given_to_the_launch)), given
        for c in calls:
            if c["key"] == "collapse":
                want = ["platform-agents", "--self", "coordinate-perstack-x1", *([] if unit == "-" else ["--unit", unit])]
                assert c["args"] == want
            if c["key"] == "fast":
                assert c["args"] == ["teststuffstash", unit]
            if c["key"] == "pods":
                assert c["args"] == ["platform-agents", "homelab", "agent-runtime"]
            if c["key"] == "board":
                assert c["args"] == ["board", "--reads-ok"]
                assert c["pushgateway"] == GATEWAY
                assert c["stdin"] == "".join(printing()[f"classes:{n}"]["stdout"] for n in REPOS)
            if c["key"].startswith("classes:"):
                name = c["key"].split(":")[1]
                [facts] = [x["args"] for x in calls if x["key"] == f"pass:{name}"]
                assert c["args"] == [f"teststuffstash/{name}", "--default-branch", "master", "--facts", facts[4]]
                assert c["stdin"] == printing()[f"pass:{name}"]["stdout"]
            if c["key"].startswith("launch:"):
                name = c["key"].split(":")[1]
                assert c["args"][:7] == [f"teststuffstash/{name}", "--stack", "platform", "--repos", "homelab agent-runtime", "--main-repo", "homelab"]
            if c["key"].startswith("pass:"):
                name = c["key"].split(":")[1]
                assert c["args"][:4] == [f"teststuffstash/{name}", "--default-branch", "master", "--facts"]
            if c["key"].startswith("dead:"):
                assert c["args"] == [c["key"].split(":")[1]]


@rule("SCAN-LANE-WALK")
@pytest.mark.parametrize(CO_ARGS, CO_ROWS)
def test_which_passes_are_told_context_only(world, claim, fixer_block, expected_context_only_passes, tmp_path):
    with allure.step(f"Given {world}: claim {claim}, a fixer block on {fixer_block}"):
        assert world == "none" and claim in ("enabled", "unreadable; mirror enabled")
        workers = () if fixer_block == "none" else tuple(fixer_block.split(", "))
        root = copy()
        spec, log, bindir = tmp_path / "spec.json", tmp_path / "log", tmp_path / "bin"
        spec.write_text(json.dumps(printing()), "utf-8")
        bindir.mkdir()
        kube, gh = bindir / "kubectl", bindir / "gh"
        kube.write_text("#!/bin/sh\n" + (f"cat <<'EOF'\n{claim_doc('enabled', workers)}\nEOF\n" if claim == "enabled" else "exit 1\n"), "utf-8")
        gh.write_text("#!/bin/sh\necho master\n", "utf-8")
        for f in (kube, gh):
            f.chmod(0o755)
        mirror = tmp_path / "stacks.json"
        mirror.write_text(json.dumps({"stacks": [{"name": "platform", "repos": list(REPOS), "mainRepo": "homelab", "coordinatorEnabled": True}]}), "utf-8")
        env = {**os.environ, "PYTHONPATH": str(root / "islands" / "scan" / "src"), "PATH": f"{bindir}:{os.environ['PATH']}", "KUBECTL": str(kube),
               "SCAN_STACK": "platform", "LOOP_NS": "platform-agents", "SCAN_UNIT": "-", "HOSTNAME": "coordinate-perstack-x1",
               "STANDIN_SPEC": str(spec), "STANDIN_LOG": str(log), "SCAN_ISLAND_STACKS_FILE": str(mirror), "AGENT_PUSHGATEWAY_URL": GATEWAY}
        env.pop("KUBE", None)
        env.pop("SCAN_ISLAND_SIGNALS", None)
        env.pop("SCAN_JANITOR", None)
    with allure.step("When the stack's run runs"):
        run = subprocess.run([sys.executable, "-m", "scan_island.scan.stack", "--spawn"], env=env, stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, cwd=tmp_path, check=False)
    with allure.step(f"Then the passes told so are: {expected_context_only_passes}"):
        assert run.returncode == 0, run.stderr
        passes = {c["key"].split(":")[1]: c["args"][5:] for c in map(json.loads, log.read_text("utf-8").splitlines()) if c["key"].startswith("pass:")}
        assert list(passes) == list(REPOS)
        told = [n for n, rest in passes.items() if rest == ["--context-only"]]
        assert told == ([] if expected_context_only_passes == "none" else expected_context_only_passes.split(", "))
        assert all(rest in ([], ["--context-only"]) for rest in passes.values())


LAUNCHER = """#!/usr/bin/env bash
printf '%s\\0' "$@" >>"$LAUNCHER_LOG"
exit "$LAUNCHER_RC"
"""


def janitor_call(tmp_path: Path, root: Path, janitor: str, unit: str, claim: str, launcher_rc: str) -> tuple[subprocess.CompletedProcess[str], list[str], Path]:
    """One run over the copy `root`: (the run, the keys of the processes it started beside the launcher, the default branch read's record)."""
    state, _, mirror_state = claim.partition("; mirror ")
    assert state in ("enabled", "off", "unreadable") and mirror_state in ("", "enabled")
    spec, log, bindir, read = tmp_path / "spec.json", tmp_path / "log", tmp_path / "bin", tmp_path / "gh-called"
    spec.write_text(json.dumps(printing()), "utf-8")
    bindir.mkdir()
    kube, gh = bindir / "kubectl", bindir / "gh"
    kube.write_text("#!/bin/sh\n" + ("exit 1\n" if state == "unreadable" else f"cat <<'EOF'\n{claim_doc(state)}\nEOF\n"), "utf-8")
    gh.write_text(f"#!/bin/sh\ntouch '{read}'\necho master\n", "utf-8")
    for f in (kube, gh):
        f.chmod(0o755)
    mirror = tmp_path / "stacks.json"
    mirror.write_text(json.dumps({"stacks": [{"name": "platform", "repos": list(REPOS), "mainRepo": "homelab", "coordinatorEnabled": True}]}), "utf-8")
    env = {**os.environ, "PYTHONPATH": str(root / "islands" / "scan" / "src"), "PATH": f"{bindir}:{os.environ['PATH']}", "KUBECTL": str(kube),
           "SCAN_STACK": "platform", "LOOP_NS": "platform-agents", "SCAN_JANITOR": janitor, "SCAN_UNIT": unit, "HOSTNAME": "coordinate-perstack-x1",
           "STANDIN_SPEC": str(spec), "STANDIN_LOG": str(log), "SCAN_ISLAND_STACKS_FILE": str(mirror), "AGENT_PUSHGATEWAY_URL": GATEWAY,
           "LAUNCHER_LOG": str(tmp_path / "launcher-log"), "LAUNCHER_RC": "0" if launcher_rc == "—" else launcher_rc}
    env.pop("KUBE", None)
    env.pop("SCAN_ISLAND_SIGNALS", None)
    env.pop("SCAN_ISLAND_LAUNCHER", None)
    stand = root / "agents" / "coordinator-session.sh"
    if not stand.exists():  # the rows name their launcher; the copy of the default path is the unlabelled case's own
        named = tmp_path / "launcher.sh"
        named.write_text(LAUNCHER, "utf-8")
        env["SCAN_ISLAND_LAUNCHER"] = f"bash {named}"
    run = subprocess.run([sys.executable, "-m", "scan_island.scan.stack", "--spawn"], env=env, stdin=subprocess.DEVNULL,
                         capture_output=True, text=True, cwd=tmp_path, check=False)
    allure.attach(run.stdout + run.stderr, "output", allure.attachment_type.TEXT)
    others = [json.loads(x)["key"] for x in log.read_text("utf-8").splitlines()] if log.exists() else []
    return run, others, read


def launched(tmp_path: Path) -> list[str] | None:
    """The argument list of the launcher's calls, None when there was none."""
    log = tmp_path / "launcher-log"
    return log.read_text("utf-8").split("\0")[:-1] if log.exists() else None


@rule("SCAN-LANE-WALK")
@pytest.mark.parametrize(JAN_ARGS, JAN_ROWS)
def test_a_janitor_call(world, scan_janitor, scan_unit, claim, launcher_exits, expected_launcher_arguments, expected_other_processes, expected_warnings, expected_exit, tmp_path):
    with allure.step(f"Given {world}: SCAN_JANITOR {scan_janitor}, unit {scan_unit}, claim {claim}, launcher exits {launcher_exits}"):
        assert world == "none"
        [janitor], [unit] = ticks(scan_janitor), ticks(scan_unit)
    with allure.step("When the stack's run runs"):
        run, others, read = janitor_call(tmp_path, copy(), janitor, unit, claim, launcher_exits)
    with allure.step(f"Then it calls the launcher with {expected_launcher_arguments}, starts {expected_other_processes}, warns {expected_warnings}, exits {expected_exit}"):
        want = None if expected_launcher_arguments == "no call" else shlex.split(ticks(expected_launcher_arguments)[0])
        assert launched(tmp_path) == want, run.stderr  # one call: a second one would lengthen the list
        assert expected_other_processes in ("none", "a full run's")
        full = expected_other_processes == "a full run's"
        assert others == (decode_starts("collapse, repo(homelab), repo(agent-runtime), board, fleet, pods") if full else []), run.stderr
        assert read.exists() == full
        assert run.returncode == int(expected_exit), run.stderr
        prefix = "scan-island: stack: "
        warnings = [x.removeprefix(prefix) for x in run.stderr.splitlines() if x.startswith(prefix)]
        assert warnings == ([] if expected_warnings == "none" else ticks(expected_warnings)), run.stderr


def test_the_janitor_launcher_by_default(tmp_path):
    """Without `SCAN_ISLAND_LAUNCHER` the janitor call starts the checkout's `agents/coordinator-session.sh`."""
    root = tmp_path / "checkout"
    shutil.copytree(copy(), root)
    (root / "agents" / "coordinator-session.sh").write_text(LAUNCHER, "utf-8")
    run, others, _ = janitor_call(tmp_path, root, "1", "-", "enabled", "0")
    assert run.returncode == 0 and others == [], run.stderr
    assert launched(tmp_path) == ["--stack", "platform", "--repos", "homelab agent-runtime", "--main-repo", "homelab", "--loop-ns", "platform-agents", "--janitor", "--detach"]


def test_the_stack_is_named_by_the_environment(tmp_path):
    """A stack in neither the claims nor the mirror is a refusal, not an empty run (unverified in the page: no row)."""
    env = {**os.environ, "SCAN_STACK": "nowhere", "KUBECTL": "false", "SCAN_ISLAND_STACKS_FILE": str(tmp_path / "none.json")}
    run = subprocess.run([sys.executable, "-m", "scan_island.scan.stack", "--spawn"], env={**env, "PYTHONPATH": str(ISLAND / "src")},
                         stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
    assert run.returncode == 2 and "no stack" in run.stderr


POD_ARGS, POD_ROWS = params(TABLES, "Which finished pod does the pod stage delete?")
FAULT_ARGS, FAULT_ROWS = params(TABLES, "What does the pod stage do when a read or a delete fails?")
KUBE_STAND = '''"""A stand-in `kubectl` of the pod stage (tests/test_scan_stack.py): NOT a component."""
import json
import os
import sys

spec = json.loads(open(os.environ["STANDIN_SPEC"], encoding="utf-8").read())
args = sys.argv[1:]
with open(os.environ["STANDIN_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps(args) + "\\n")
namespace, verb = args[1], args[2]
if (f"list {namespace}" if verb == "get" else f"delete {args[4]}") in spec["fail"]:
    sys.exit("refused")
if verb == "get":
    print(json.dumps({"items": spec["pods"].get(namespace, [])}))
else:
    print(f'pod "{args[4]}" deleted')
'''
CONTAINERS = {"ride": "agent", "session": "coordinator"}


def ago(cell: str) -> str:
    number, unit = cell.split()
    span = timedelta(minutes=int(number)) if unit == "min" else timedelta(hours=int(number))
    return (datetime.now(UTC) - span).strftime("%Y-%m-%dT%H:%M:%SZ")


def a_pod(kind: str, name: str, phase: str, main_ended: str, started: str) -> dict:
    state = {"running": {}} if main_ended == "not recorded" else {"terminated": {"finishedAt": ago(main_ended)}}
    labels = {"app": "agent-session", "project": "homelab"} if kind == "ride" else {"app": "agent-coordinator"}
    return {"metadata": {"name": name, "labels": labels, "creationTimestamp": ago(started)},
            "status": {"phase": phase, "startTime": ago(started), "containerStatuses": [{"name": CONTAINERS[kind], "state": state}]}}


def run_pods(tmp_path: Path, names: list[str], pods: dict, fail: list[str]) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
    spec, log, kube = tmp_path / "spec.json", tmp_path / "log", tmp_path / "kubectl"
    spec.write_text(json.dumps({"pods": pods, "fail": fail}), "utf-8")
    (tmp_path / "kube.py").write_text(KUBE_STAND, "utf-8")
    kube.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{tmp_path / "kube.py"}" "$@"\n', "utf-8")
    kube.chmod(0o755)
    env = {**os.environ, "PYTHONPATH": str(ISLAND / "src"), "KUBECTL": str(kube), "STANDIN_SPEC": str(spec), "STANDIN_LOG": str(log)}
    env.pop("KUBE", None)
    with allure.step(f"When the pod stage runs over {' '.join(names)}"):
        run = subprocess.run([sys.executable, "-m", "scan_island.scan.pods", "platform-agents", *names], env=env, stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, cwd=tmp_path, check=False)
        calls = [json.loads(x) for x in log.read_text("utf-8").splitlines()]
        allure.attach(run.stdout + run.stderr, "output", allure.attachment_type.TEXT)
        allure.attach("\n".join(" ".join(c) for c in calls), "kubectl calls", allure.attachment_type.TEXT)
    return run, calls


def the_list(namespace: str) -> list[str]:
    selector = "app=agent-coordinator" if namespace == "platform-agents" else f"app=agent-session,project={namespace}"
    return ["-n", namespace, "get", "pods", "-l", selector, "-o", "json"]


def the_delete(namespace: str, name: str) -> list[str]:
    return ["-n", namespace, "delete", "pod", name, "--ignore-not-found", "--wait=false"]


@rule("SCAN-LANE-WALK")
@pytest.mark.parametrize(POD_ARGS, POD_ROWS)
def test_which_finished_pod_is_deleted(world, pod, phase, main_container_ended, pod_started, expected_deleted, tmp_path):
    with allure.step(f"Given {world}: a {pod} pod, phase {phase}, main container ended {main_container_ended}, pod started {pod_started}"):
        assert world == "none" and expected_deleted in ("yes", "no")
        namespace = "homelab" if pod == "ride" else "platform-agents"
        pods = {namespace: [a_pod(pod, "the-pod", phase, main_container_ended, pod_started)]}
    run, calls = run_pods(tmp_path, ["homelab"], pods, [])
    with allure.step(f"Then deleted? = {expected_deleted}"):
        deleted = expected_deleted == "yes"
        assert calls == [the_list("homelab"), *([the_delete(namespace, "the-pod")] if deleted and pod == "ride" else []),
                         the_list("platform-agents"), *([the_delete(namespace, "the-pod")] if deleted and pod == "session" else [])]
        assert run.stdout.splitlines() == ([f"report pod-deleted {namespace}/the-pod"] if deleted else [])
        assert run.returncode == 0 and run.stderr == "", run.stderr


PODS = {"ride-a": "homelab", "ride-b": "agent-runtime", "session-a": "platform-agents"}


@rule("SCAN-LANE-WALK")
@pytest.mark.parametrize(FAULT_ARGS, FAULT_ROWS)
def test_a_failed_read_or_delete(world, fault, expected_delete_calls, expected_pod_deleted_lines, expected_warnings, expected_exit, tmp_path):
    with allure.step(f"Given {world}: three finished pods, fault {fault}"):
        assert world == "none"
        pods = {ns: [a_pod("session" if name.startswith("session") else "ride", name, "Succeeded", "48 h", "49 h")] for name, ns in PODS.items()}
        fail = []
        if fault != "none":
            [target] = ticks(fault)
            fail = [f"list {target}" if fault.startswith("the pod list of ") else f"delete {target}"]
    run, calls = run_pods(tmp_path, ["homelab", "agent-runtime"], pods, fail)
    with allure.step(f"Then it deletes {expected_delete_calls}, prints {expected_pod_deleted_lines}, warns {expected_warnings}, exits {expected_exit}"):
        names = expected_delete_calls.split(", ")
        assert [c for c in calls if c[2] == "delete"] == [the_delete(PODS[n], n) for n in names]
        assert [c for c in calls if c[2] == "get"] == [the_list(ns) for ns in PODS.values()]
        assert run.stdout.splitlines() == [f"report pod-deleted {PODS[n]}/{n}" for n in expected_pod_deleted_lines.split(", ")]
        assert run.stderr.splitlines() == ([] if expected_warnings == "none" else [f"scan-island: pods: {w}" for w in ticks(expected_warnings)])
        assert run.returncode == int(expected_exit)
