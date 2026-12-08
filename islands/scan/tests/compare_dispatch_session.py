"""The launcher's `dispatch-phase/session` replay fixture as a ruled comparison against `scan_island.dispatch create` (homelab#4139).

Old: `agents/replay/fixtures/dispatch-phase/session` built as `compare_signals.run_old` builds a fixture (it takes a key of
`compare_signals.FIXTURE_DIRS`, which holds the family's `scan` directory, so the build is repeated here), its standard
output appended to the actions file; cut into legs by `compare_signals.legs`.

New: `python -m scan_island.dispatch create … [--main-repo circles]` as one process per case, run by
`KubeWorld("kube-sessions")` inside `PushWorld("push-scan").serve()`; its requests are the ones the fake recorded.

The decision is computed on both sides: the return and the requests in order (method, path, sorted body lines), the
spin-up sample's value replaced by `<clock>`. `compare_signals.py`, `replay.py`, `kube_world.py`, `push_world.py` are imported.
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

from . import compare_signals as cs
from .compare import parse_rulings
from .kube_world import KubeWorld
from .push_world import PushWorld
from .replay import FIXTURES, STUBS, UNSET, ReplayRed, actions_world, compose_actions, load_family
from .world import UnrecordedCall

FAMILY = "dispatch-phase-session"
FIXTURE = FIXTURES / "dispatch-phase" / "session"
RULINGS = cs.RULINGS_DIR / "dispatch-phase-session.rulings"
HOLDS = {"scan", "session"}
MARKERS = [
    "the pod is asked for — the spin-up segment opens",
    "Ready",
    "the log stream ended",
    "a second dispatch — the degenerate paths",
    "unknown phase",
    "no project",
    "gateway disabled",
    "gateway refuses the push",
    "gateway refuses again — latched, no second warning",
    "end",
]
ENTRY = [sys.executable, "-m", "scan_island.dispatch", "create"]
ITEM = "repo=homelab item=issue-4242 clause=queued-dispatch class=fix"
POD = {"apiVersion": "v1", "kind": "Pod", "metadata": {"labels": {"app": "agent-coordinator"}}, "spec": {}}
STDOUT = "created platform-agents/coordinator-homelab-issue-4242"
MAIN_REPO = "circles"
_SPINUP = re.compile(r'^(agent_dispatch_phase_seconds\{phase="coordinator-spinup"\}) \S+$')

CASES = [  # (case, old marker, flags, push world fault, gateway)
    cs.Case(FAMILY, "ready", ("Ready",), ("--main-repo", MAIN_REPO), "", ""),
    cs.Case(FAMILY, "no-project", ("no project",), (), "", ""),
    cs.Case(FAMILY, "gateway-disabled", ("gateway disabled",), ("--main-repo", MAIN_REPO), "", "", gateway="empty"),
    cs.Case(FAMILY, "gateway-refuses", ("gateway refuses the push",), ("--main-repo", MAIN_REPO), "", "", gateway="refused"),
]
FLOOR = len(CASES)


def load_rulings() -> dict[str, tuple[str, str]]:
    return parse_rulings(RULINGS.read_text("utf-8"), {c.name for c in CASES}, RULINGS.name)


def run_old() -> cs.OldRun:
    """The fixture's clause, built as `compare_signals.run_old` builds a fixture, for this fixture directory."""
    d = FIXTURE.resolve()
    fam = load_family(d)
    if fam.scalars.get("mode") != "actions":
        raise ReplayRed(f"{d.name}: not a `mode: actions` fixture")
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        world = actions_world(fam, tmp)
        clause = tmp / "clause.sh"
        clause.write_text(compose_actions(fam), "utf-8")
        bin_dir = tmp / "bin"
        bin_dir.mkdir()
        for stub in ("gh", "kubectl", "claude", "opencode"):
            shutil.copy(STUBS / stub, bin_dir / stub)
            (bin_dir / stub).chmod(0o755)
        actions = tmp / "actions"
        actions.write_bytes(b"")
        env = {k: v for k, v in os.environ.items() if k not in UNSET}
        for e in fam.lists.get("env", []):
            k, _, v = e.partition("=")
            env[k] = v
        env.update(
            REPLAY_WORLD=str(world), REPLAY_ACTIONS=str(actions), REPLAY_STUB_DIR=str(STUBS), REPLAY_FIXTURE=str(d),
            REPLAY_ROOT=str(cs.ROOT_DIR), PATH=f"{bin_dir}{os.pathsep}{env.get('PATH', '')}",
        )
        with open(actions, "ab") as out:
            p = subprocess.run(["bash", str(clause)], cwd=d, env=env, stdout=out, stderr=subprocess.PIPE, restore_signals=False)
        return cs.OldRun(FAMILY, d, actions.read_text("utf-8"), p.stderr.decode(), p.returncode, env.get("AGENT_PUSHGATEWAY_URL", ""))


_OLD: list[cs.OldRun] = []


def old_run() -> cs.OldRun:
    if not _OLD:
        _OLD.append(run_old())
    return _OLD[0]


def decide(rc: int, requests: list[tuple[str, str, list[str]]]) -> cs.Decision:
    def norm(line: str) -> str:
        m = _SPINUP.match(line)
        return f"{m.group(1)} <clock>" if m else line

    return rc, tuple((m, p, tuple(sorted({norm(ln) for ln in body if ln}))) for m, p, body in requests)


def old_decision(case: cs.Case, old: cs.OldRun) -> cs.Decision | str:
    by_marker = dict(cs.legs(old.actions))
    marker = case.markers[0]
    if marker not in by_marker:
        return f"the old leg {marker!r} is not in the actions file"
    lines = by_marker[marker]
    returns = [int(m[1]) for m in map(cs._RETURN.match, lines) if m]
    if not returns:
        return f"the old leg {marker!r} has no return line"
    return decide(returns[-1], cs.old_requests(lines, old.gateway))


def run_new(case: cs.Case, subject: list[str] | None = None):
    """(rc, stdout, stderr, recorded requests); UnrecordedCall when a world met a call it holds no answer for."""
    w = PushWorld("push-scan")
    if case.gateway == "refused":
        w.fault("push", "fail", occurrence=None)
    with tempfile.TemporaryDirectory() as t:
        manifest = Path(t) / "pod.json"
        manifest.write_text(json.dumps(POD), "utf-8")
        argv = list(subject) if subject is not None else [
            *ENTRY, "--item", ITEM, "--loop-ns", "platform-agents", "--manifest", str(manifest), *case.argv]
        with w.serve() as served:
            env = {"AGENT_PUSHGATEWAY_URL": "" if case.gateway == "empty" else served.url}
            run = KubeWorld("kube-sessions").run(argv, env=env)
    return run.rc, run.stdout, run.stderr, served.requests


def compare(case: cs.Case, subject: list[str] | None = None) -> cs.Result:
    old = old_decision(case, old_run())
    if isinstance(old, str):
        return cs.Result(case, None, None, old)
    try:
        rc, stdout, stderr, reqs = run_new(case, subject)
    except UnrecordedCall as e:
        return cs.Result(case, old, None, f"unrecorded: {e}")
    new = decide(rc, [(r["method"], r["path"], r["body"].splitlines()) for r in reqs])
    failure = None
    if rc != 0:
        failure = f"the new side exited {rc}: {stderr.strip()}"
    elif stdout.strip() != STDOUT:
        failure = f"the new side's stdout is {stdout.strip()!r}, not {STDOUT!r}"
    return cs.Result(case, old, new, failure, stderr)
