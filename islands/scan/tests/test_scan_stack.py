"""SCAN-LANE-WALK, the stack's run (specs/scan-decision.md §What does one run of a stack start?).

One case per row; the description cell is the case id verbatim, every other header cell a parameter (tests/page.py).
The run is `python -m scan_island.scan.stack --spawn` in a copy of the checkout in which every process it starts is a
stand-in at its own path (the collapse, the fast path, the facts, the pass and the launch as modules; the dead-ride record
and the old script as `agents/` scripts), recording its arguments and exiting as the row says. The claims read is a
stand-in `kubectl` named by `KUBECTL`, the default branch read a stand-in `gh` first on PATH. No case reaches GitHub or the cluster.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import allure
import pytest

from .page import params, tables, ticks
from .rules import ISLAND, SPECS, rule

TABLES = tables(SPECS / "scan-decision.md")
ARGS, ROWS = params(TABLES, "What does one run of a stack start?")
STAND = '''"""A stand-in process of the stack's run (tests/test_scan_stack.py): NOT a component."""
import json
import os
import sys


def go(who, args):
    spec = json.loads(open(os.environ["STANDIN_SPEC"], encoding="utf-8").read())
    stdin = "" if who in ("collapse", "fast", "old", "dead", "strike", "unlatch") else sys.stdin.read()
    key = who if who in ("collapse", "fast", "old") else f"{who}:{args[0].split('/')[-1]}"
    mine = spec.get(key, {})
    with open(os.environ["STANDIN_LOG"], "a", encoding="utf-8") as f:
        f.write(json.dumps({"key": key, "args": args, "stdin": stdin, "unit": os.environ.get("SCAN_UNIT")}) + "\\n")
    sys.stdout.write(mine.get("stdout", ""))
    return mine.get("rc", 0)
'''
MODULES = {"collapse": "scan/wake/collapse.py", "fast": "scan/wake/fast_path.py", "facts": "scan/facts.py", "pass": "scan/run.py", "launch": "scan/launch.py",
           "strike": "scan/fleet/strike.py", "unlatch": "scan/fleet/unlatch.py"}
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


def claim_doc(state: str) -> str:
    repos = [{"name": "homelab"}, {"name": "agent-runtime"}]
    return json.dumps({"items": [{"metadata": {"name": "oracle"}, "spec": {"repos": [{"name": "x"}], "coordinator": {"enabled": True}}},
                                 {"metadata": {"name": "platform"}, "spec": {"repos": repos, "mainRepo": "homelab", "coordinator": {"enabled": state == "enabled"}}}]})


def decode_faults(cell: str) -> dict[str, dict]:
    if cell == "none":
        return {}
    if m := re.fullmatch(r"(\w+)(?:\(([\w-]+)\))? exits (\d+)", cell):
        return {f"{m[1]}:{m[2]}" if m[2] else m[1]: {"rc": int(m[3])}}
    if cell.startswith("fast prints a `spawn` line"):
        return {"fast": {"stdout": "spawn changes-requested|homelab|pr-3147 master\n"}}
    [line] = ticks(cell)
    full = {"report fast-path-held …": "report fast-path-held teststuffstash/homelab#3147 item=pr-3147",
            "report fast-path-fallthrough …": "report fast-path-fallthrough teststuffstash/homelab#3147 reason=wip"}[line]
    return {"fast": {"stdout": full + "\n"}}


def decode_starts(cell: str) -> list[str]:
    out: list[str] = []
    for tok in cell.split(", "):
        if m := re.fullmatch(r"repo\(([\w-]+)\)", tok):
            out += [f"{x}:{m[1]}" for x in ("dead", "facts", "pass", "launch")]
        elif tok == "fleet":
            out += [f"{x}:{n}" for n in ("homelab", "agent-runtime") for x in ("strike", "unlatch")]
        elif m := re.fullmatch(r"(\w+)\(([\w-]+)\)", tok):
            out.append(f"{m[1]}:{m[2]}")
        else:
            out.append(tok)
    return out


@rule("SCAN-LANE-WALK")
@pytest.mark.parametrize(ARGS, ROWS)
def test_one_run_of_a_stack(world, scan_unit, claim, fault, expected_starts, expected_lines, expected_warnings, expected_exit, tmp_path):
    with allure.step(f"Given {world}: unit {scan_unit}, claim {claim}, fault {fault}"):
        assert world == "none"
        [unit] = ticks(scan_unit)
        claim, _, mirror_state = claim.partition("; mirror ")
        assert claim in ("enabled", "off", "unreadable") and mirror_state in ("", "enabled")
        root = copy()
        spec, log, bindir = tmp_path / "spec.json", tmp_path / "log", tmp_path / "bin"
        spec.write_text(json.dumps(decode_faults(fault)), "utf-8")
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
               "STANDIN_SPEC": str(spec), "STANDIN_LOG": str(log), "SCAN_ISLAND_STACKS_FILE": str(mirror)}
        env.pop("KUBE", None)
    with allure.step("When the stack's run runs"):
        run = subprocess.run([sys.executable, "-m", "scan_island.scan.stack", "--spawn"], env=env, stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, cwd=tmp_path, check=False)
        allure.attach(run.stdout + run.stderr, "output", allure.attachment_type.TEXT)
    calls = [json.loads(x) for x in log.read_text("utf-8").splitlines()] if log.exists() else []
    with allure.step(f"Then it starts {expected_starts}, prints {expected_lines}, warns {expected_warnings}, exits {expected_exit}"):
        assert [c["key"] for c in calls] == decode_starts(expected_starts), run.stderr
        printed = [x for x in run.stdout.splitlines() if x not in {s.get("stdout", "").strip() for s in decode_faults(fault).values()}]
        assert printed == ([] if expected_lines == "none" else ticks(expected_lines))
        assert run.returncode == int(expected_exit), run.stderr
        prefix = "scan-island: stack: "
        warnings = [x.removeprefix(prefix) for x in run.stderr.splitlines() if x.startswith(prefix)]
        assert warnings == ([] if expected_warnings == "none" else ticks(expected_warnings)), run.stderr
    with allure.step("And each process is given what the page says"):
        for c in calls:
            if c["key"] == "collapse":
                want = ["platform-agents", "--self", "coordinate-perstack-x1", *([] if unit == "-" else ["--unit", unit])]
                assert c["args"] == want
            if c["key"] == "fast":
                assert c["args"] == ["teststuffstash", unit]
            if c["key"] == "old":
                assert c["args"] == [] and c["unit"] is None
            if c["key"].startswith("launch:"):
                name = c["key"].split(":")[1]
                assert c["args"][:7] == [f"teststuffstash/{name}", "--stack", "platform", "--repos", "homelab agent-runtime", "--main-repo", "homelab"]
            if c["key"].startswith("pass:"):
                name = c["key"].split(":")[1]
                assert c["args"][:4] == [f"teststuffstash/{name}", "--default-branch", "master", "--facts"]
            if c["key"].startswith("dead:"):
                assert c["args"] == [c["key"].split(":")[1]]


def test_the_stack_is_named_by_the_environment(tmp_path):
    """A stack in neither the claims nor the mirror is a refusal, not an empty run (unverified in the page: no row)."""
    env = {**os.environ, "SCAN_STACK": "nowhere", "KUBECTL": "false", "SCAN_ISLAND_STACKS_FILE": str(tmp_path / "none.json")}
    run = subprocess.run([sys.executable, "-m", "scan_island.scan.stack", "--spawn"], env={**env, "PYTHONPATH": str(ISLAND / "src")},
                         stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
    assert run.returncode == 2 and "no stack" in run.stderr
