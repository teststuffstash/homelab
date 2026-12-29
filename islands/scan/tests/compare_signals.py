"""The scan's signal replay families as a ruled comparison, one case per leg (homelab#3969).

Families (each a `mode: actions` fixture that walks several legs in one process): `scan-phase-marker`,
`dispatch-phase` (its `scan` fixture), `item-class` and `item-class-batch`.

Old: the fixture's clause, run once more with its standard output appended to the actions file, so that the file says
which leg made which request (`run_actions_case`'s stream puts every `OUT ` line after every `CALL ` line). The run is
built from the adapter's own parts; `tests/replay.py` is imported, not edited. Cut at the markers `REACHED: <text>` /
`=== <text> ===` into legs; a leg's requests are its `CALL curl` lines (POST when it holds `--data-binary`, else GET)
with the `STDIN ` lines that follow as the body; its return is its `RETURN <n>` / `FLUSH_DONE <n>` line.

New: `python -m scan_island.signals` as one process per case, served by `PushWorld("push-scan")` (and, for
`dispatch-phase`, `KubeWorld("kube-workflows")`). Its requests are the ones the fake pushgateway recorded.

The decision is computed, never written: the return and the requests in order, each (method, path, sorted set of its
body lines) after a clock sample's value is replaced by `<clock>`. A compared case is one BOTH sides decided: the old leg
is in the file and has its return line; the new process exited 0 and the worlds met no unrecorded call. Any other new
side is a failed comparison no ruling passes.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .compare import parse_rulings as _parse_rulings
from .kube_world import KubeWorld
from .push_world import PushWorld, _rec
from .replay import FIXTURES, STUBS, UNSET, ReplayRed, actions_world, compose_actions, load_family
from .world import UnrecordedCall

RULINGS_DIR = Path(__file__).resolve().parent / "comparison"
DIFFERS = "decision differs:"
FAMILIES = ("scan-phase-marker", "dispatch-phase", "item-class", "item-class-batch")
FIXTURE_DIRS = {
    "scan-phase-marker": FIXTURES / "scan-phase-marker" / "scan-phase-marker",
    "dispatch-phase": FIXTURES / "dispatch-phase" / "scan",
    "item-class": FIXTURES / "item-class" / "item-class",
    "item-class-batch": FIXTURES / "item-class-batch" / "item-class-batch",
}
FAMILY_HOLDS = {  # the fixture directories each family directory holds (`session` is the launcher's: #3890)
    "scan-phase-marker": {"scan-phase-marker"},
    "dispatch-phase": {"scan", "session"},
    "item-class": {"item-class"},
    "item-class-batch": {"item-class-batch"},
}
NEW_ENTRY = [sys.executable, "-m", "scan_island.signals"]
WF_FILE = "get.workflows.platform-agents.json"
PENDING = ("coordinate-perstack-nk26h", "coordinate-perstack-pm9cg")  # recorded rings the old side's fixture does not hold
CRON_LABEL = "workflows.argoproj.io/cron-workflow"
SCAN_START = "1786464900"  # the bridge's DISPATCH_PHASE_T0
SEEDED = {("homelab", "833", "held-merged-unlinked", "operator", "master"): "1786000000",
          ("homelab", "834", "queued-held-by-ghost", "operator", "master"): "1786100000"}
WORKFLOW_PODS = {  # pod → (fixture file, recorded item copied, cron-labelled)
    "coordinate-circles-1": ("get-workflow.json", "coordinate-perstack-bhj9j", False),
    "coordinate-circles-2": ("get-workflow-coordinate-circles-2.json", "coordinate-perstack-bhj9j", False),
    "coordinate-circles-cron-1": ("get-workflow-coordinate-circles-cron-1.json", "probe-platform-1795999260", True),
    "coordinate-circles-cron-2": ("get-workflow-coordinate-circles-cron-2.json", "probe-platform-1795999260", True),
}


# ── the cases (the issue's tables, by marker text) ───────────────────────────────────────────────────


@dataclass(frozen=True)
class Case:
    family: str
    name: str
    markers: tuple[str, ...]
    argv: tuple[str, ...]  # the entry's arguments
    pod: str  # SCAN_PHASE_POD
    ns: str  # SCAN_PHASE_NS
    stdin: str = ""
    gateway: str = "answers"  # answers | empty | refused
    janitor: bool = False
    workflow: str | None = None  # dispatch-phase: "unreadable" | "readable" (the pod's item is added)
    seeded: bool = False  # item-class-batch: the previous state the bridge's CURL_GET_BODY holds

    @property
    def seeded_values(self) -> set[str]:
        return set(SEEDED.values()) if self.seeded else set()


def _phase_cases() -> list[Case]:
    def c(name, marker, phase, gateway="answers"):
        return Case("scan-phase-marker", name, (marker,), ("phase", phase), "coordinate-circles-1", "circles-agents", gateway=gateway)

    return [
        c("dispatch-transition", "dispatch transition", "dispatch"),
        c("back-in-deterministic", "back in the deterministic pass", "deterministic"),
        c("unknown-phase", "unknown phase", "sideways"),
        c("gateway-disabled", "gateway disabled", "dispatch", "empty"),
        c("gateway-refuses", "gateway refuses the push", "dispatch", "refused"),
    ]


def _dispatch_cases() -> list[Case]:
    def c(name, marker, project, pod, flags=(), gateway="answers", janitor=False, workflow="readable"):
        argv = ("dispatch", project, "--scan-start", SCAN_START, *flags)
        return Case("dispatch-phase", name, (marker,), argv, pod, "platform-agents", gateway=gateway, janitor=janitor, workflow=workflow)

    one, two, cron1, cron2 = "coordinate-circles-1", "coordinate-circles-2", "coordinate-circles-cron-1", "coordinate-circles-cron-2"
    return [
        c("workflow-unreadable", "the Workflow is unreadable — the ring row is absent, the scan row still ships", "circles", one, workflow="unreadable"),
        c("ring-edge-readable", "the ring edge is readable", "circles", one),
        c("second-dispatch-other-stack", "a second dispatch, a different stack", "oracle-fleet", one),
        c("no-project", "no project", "", one),
        c("gateway-disabled", "gateway disabled", "circles", one, gateway="empty"),
        c("gateway-refuses", "gateway refuses the push", "circles", one, gateway="refused"),
        c("gateway-refuses-again", "gateway refuses again — latched, no second warning", "circles", one, gateway="refused"),
        c("cron-submitted", "cron-submitted scan — no ring row, the cron stamp instead", "circles", cron1),
        c("second-cron-dispatch", "second cron dispatch — cached, fresh stamp", "circles", cron1),
        c("janitor-tick", "janitor tick — timing rows ship, NO wake stamp (homelab#459)", "circles", cron1, janitor=True),
        c("cron-with-clause", "cron dispatch with clause — second push, own group", "circles", cron2, ("--clause", "changes-requested")),
        c("edge-clause-and-unit", "edge dispatch with clause and bare unit class", "circles", two, ("--clause", "queued-dispatch", "--unit", "fix")),
        c("edge-master-lane", "edge dispatch on the master lane — base keys both groups", "circles", two, ("--clause", "queued-dispatch", "--unit", "fix", "--base", "master")),
        c("edge-goal-lane", "edge dispatch on a goal lane — the slash keys as a dash", "circles", two, ("--clause", "changes-requested", "--base", "goal/278")),
    ]


def _class_cases() -> list[Case]:
    def c(name, marker, row, gateway="answers", pod="coordinate-homelab-1"):
        return Case("item-class", name, (marker,), ("board",), pod, "homelab-agents", stdin=row + "\n", gateway=gateway)

    return [
        c("held-merged-unlinked", "push: held-merged-unlinked (who=operator)", "homelab 833 held-merged-unlinked operator master"),
        c("queued-held-by-ghost", "push: queued-held-by-ghost (who=operator)", "homelab 834 queued-held-by-ghost operator master"),
        c("riding", "push: riding (who=machine)", "homelab 889 riding machine master"),
        c("container", "push: container (who=none)", "homelab 840 container none master"),
        c("backlog-aggregate", "push: backlog-aggregate (who=operator)", "homelab aggregate backlog-aggregate operator master"),
        c("gateway-disabled", "push: gateway disabled", "homelab 999 riding machine master", gateway="empty"),
        c("no-pod-identity", "push: no pod identity", "homelab 999 riding machine master", pod=""),
        c("gateway-refuses", "push: gateway refuses", "homelab 999 riding machine master", gateway="refused"),
    ]


def _batch_cases() -> list[Case]:
    def c(name, markers, rows, seeded):
        return Case("item-class-batch", name, markers, ("board",), "coordinate-homelab-1", "homelab-agents", stdin="".join(r + "\n" for r in rows), seeded=seeded)

    return [
        c("scenario-1", ("scenario 1: accumulate and flush new items", "flush batch to pushgateway"),
          ("homelab 833 held-merged-unlinked operator master", "homelab 834 queued-held-by-ghost operator master",
           "homelab 889 riding machine master", "homelab 840 container none master", "homelab aggregate backlog-aggregate operator master"), False),
        c("scenario-2", ("scenario 2: timestamp carry-over for unchanged items", "flush with timestamp preservation"),
          ("homelab 833 held-merged-unlinked operator master", "homelab 835 riding machine master"), True),
        c("scenario-3", ("scenario 3: a lane change re-stamps (carry-over matches on base)",),
          ("homelab 833 held-merged-unlinked operator goal/278",), True),
    ]


CASES: dict[str, list[Case]] = {
    "scan-phase-marker": _phase_cases(),
    "dispatch-phase": _dispatch_cases(),
    "item-class": _class_cases(),
    "item-class-batch": _batch_cases(),
}
FLOOR = {f: len(CASES[f]) for f in FAMILIES}


def cases(family: str) -> list[Case]:
    return CASES[family]


def table_markers(family: str) -> list[str]:
    """The markers a fixture must hold: every marker text of the family's table, then `end`."""
    return [m for c in CASES[family] for m in c.markers] + ["end"]


def rulings_file(family: str) -> Path:
    return RULINGS_DIR / f"{family}.rulings"


def load_rulings(family: str) -> dict[str, tuple[str, str]]:
    f = rulings_file(family)
    return _parse_rulings(f.read_text("utf-8"), {c.name for c in CASES[family]}, f.name)


# ── the old side: the clause with its standard output in the actions file ────────────────────────────


@dataclass
class OldRun:
    family: str
    fixture: Path
    actions: str
    stderr: str
    rc: int
    gateway: str  # the fixture's AGENT_PUSHGATEWAY_URL


def run_old(family: str) -> OldRun:
    """The fixture's clause, built as `replay.run_actions_case` builds it, with the actions file as its standard output."""
    d = FIXTURE_DIRS[family].resolve()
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
            REPLAY_WORLD=str(world),
            REPLAY_ACTIONS=str(actions),
            REPLAY_STUB_DIR=str(STUBS),
            REPLAY_FIXTURE=str(d),
            REPLAY_ROOT=str(ROOT_DIR),
            PATH=f"{bin_dir}{os.pathsep}{env.get('PATH', '')}",
        )
        with open(actions, "ab") as out:
            p = subprocess.run(["bash", str(clause)], cwd=d, env=env, stdout=out, stderr=subprocess.PIPE, restore_signals=False)
        return OldRun(family, d, actions.read_text("utf-8"), p.stderr.decode(), p.returncode, env.get("AGENT_PUSHGATEWAY_URL", ""))


ROOT_DIR = Path(__file__).resolve().parents[3]
_MARKER = re.compile(r"^(?:REACHED: (.*)|=== (.*) ===)$")
_RETURN = re.compile(r"^(?:RETURN|FLUSH_DONE) (\d+)$")


def legs(actions: str) -> list[tuple[str, list[str]]]:
    """(marker text, the lines after it up to the next marker), in file order."""
    out: list[tuple[str, list[str]]] = []
    for line in actions.splitlines():
        m = _MARKER.match(line)
        if m:
            out.append((m.group(1) if m.group(1) is not None else m.group(2), []))
        elif out:
            out[-1][1].append(line)
    return out


def old_requests(lines: list[str], gateway: str) -> list[tuple[str, str, list[str]]]:
    """Each `CALL curl … <url>` line as (method, path, body lines): the `STDIN ` lines that follow, the prefix removed."""
    out: list[tuple[str, str, list[str]]] = []
    for line in lines:
        if line.startswith("CALL curl "):
            url = line.split()[-1]
            path = url.removeprefix(gateway).split("?", 1)[0]
            out.append(("POST" if "--data-binary" in line else "GET", path, []))
        elif line.startswith("STDIN ") and out:
            out[-1][2].append(line.removeprefix("STDIN "))
    return out


def control(old: OldRun, expected_file: Path | None = None) -> list[str]:
    """The interleaved run is the same run in another order: None problems when the file, standard error and exit code
    agree with `expected/actions.txt` (acceptance 3)."""
    expected = (expected_file or old.fixture / "expected" / "actions.txt").read_text("utf-8").splitlines()
    problems = []
    kept = [(ln[4:] if ln.startswith("OUT ") else ln) for ln in expected if not ln.startswith(("ERR ", "RC "))]
    if sorted(old.actions.splitlines()) != sorted(kept):
        problems.append("the actions file's sorted lines are not the expected stream's sorted lines (ERR and RC dropped, OUT removed)")
    if ["ERR " + ln for ln in old.stderr.splitlines()] != [ln for ln in expected if ln.startswith("ERR ")]:
        problems.append("the captured standard error is not the expected ERR lines")
    rcs = [ln for ln in expected if ln.startswith("RC ")]
    if [f"RC {old.rc}"] != rcs:
        problems.append(f"the exit code {old.rc} is not the expected {rcs}")
    return problems


# ── the decision ───────────────────────────────────────────────────────────────────────────────────

_CLOCK = re.compile(
    r'^(agent_scan_phase_start_timestamp\{[^}]*\}|agent_dispatch_phase_seconds\{phase="scan"\}'
    r"|agent_dispatch_(?:edge_woken|cron_woken|wake_clause)_timestamp(?:\{[^}]*\})?) \S+$"
)
_SINCE = re.compile(r"^(agent_item_class_since_timestamp_seconds\{[^}]*\}) (\S+)$")


def normalize(line: str, seeded: set[str]) -> str:
    m = _CLOCK.match(line)
    if m:
        return f"{m.group(1)} <clock>"
    m = _SINCE.match(line)
    if m and m.group(2) not in seeded:
        return f"{m.group(1)} <clock>"
    return line


Request = tuple[str, str, tuple[str, ...]]
Decision = tuple[int, tuple[Request, ...]]


def decide(rc: int, requests: list[tuple[str, str, list[str]]], seeded: set[str]) -> Decision:
    return rc, tuple((m, p, tuple(sorted({normalize(ln, seeded) for ln in body if ln}))) for m, p, body in requests)


def _shape(d: Decision) -> str:
    return f"return {d[0]}, " + (", ".join(f"{m} {p}" for m, p, _ in d[1]) or "no request")


def describe(old: Decision, new: Decision) -> str:
    """Each side's return, then each request's method and path (or `no request`); where the two agree in all of those and
    differ only in body lines, each side's part also lists the body lines the other side lacks."""
    a, b = _shape(old), _shape(new)
    if a == b and old != new:
        def lacks(x: Decision, y: Decision) -> str:
            parts = [f"{m} {p} lacks-on-other-side {sorted(set(bx) - set(by))}" for (m, p, bx), (_, _, by) in zip(x[1], y[1], strict=True)]
            return "; ".join(f"[{s}]" for s in parts)

        a, b = f"{a} {lacks(old, new)}", f"{b} {lacks(new, old)}"
    return f"old: {a}; new: {b}"


# ── the new side ─────────────────────────────────────────────────────────────────────────────────────


def _workflow_index(name: str) -> int:
    from .world import WORLDS

    items = json.loads((WORLDS / "kube-workflows" / WF_FILE).read_text("utf-8"))["items"]
    [i] = [i for i, it in enumerate(items) if it["metadata"]["name"] == name]
    return i


def _kube(case: Case) -> KubeWorld:
    kw = KubeWorld("kube-workflows")
    if case.workflow == "unreadable":
        kw.fault(WF_FILE, "fail")
        return kw
    for name in PENDING:
        kw.set(WF_FILE, ("items", _workflow_index(name), "status", "phase"), "Succeeded")
    file, source, cron = WORKFLOW_PODS[case.pod]
    meta = json.loads((FIXTURE_DIRS["dispatch-phase"] / "world" / "kubectl" / file).read_text("utf-8"))["metadata"]
    assert meta["name"] == case.pod
    changes: dict = {("metadata", "name"): meta["name"], ("metadata", "creationTimestamp"): meta["creationTimestamp"]}
    if cron:
        changes[("metadata", "labels", CRON_LABEL)] = meta["labels"][CRON_LABEL]
    return kw.add(WF_FILE, ("items",), copy_of=_workflow_index(source), changes=changes)


def _push_world(case: Case) -> PushWorld:
    w = PushWorld("push-scan")
    if case.gateway == "refused":
        w.fault("push", "status", occurrence=None, status=503)
    if case.seeded:
        name = "agent_item_class_since_timestamp_seconds"
        want = {"repo": "homelab", "item": "issue-3889", "class": "queued-ready", "who": "machine", "base": "master"}
        [labels] = [s[1] for s in map(_rec.parse_sample, w._lines) if s and s[0] == name and all(s[1].get(k) == v for k, v in want.items())]
        for (repo, item, klass, who, base), value in SEEDED.items():
            w.add(name, labels, {"namespace": "homelab-agents", "repo": repo, "item": item, "class": klass, "who": who, "base": base}, value=value)
    return w


@dataclass
class Result:
    case: Case
    old: Decision | None
    new: Decision | None
    failure: str | None = None  # a side did not decide: a failed comparison no ruling passes
    stderr: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def decided(self) -> bool:
        return self.failure is None

    @property
    def differs(self) -> bool:
        return self.old != self.new

    def decision_text(self) -> str:
        assert self.old is not None and self.new is not None
        return describe(self.old, self.new)


def old_decision(case: Case, old: OldRun) -> Decision | str:
    """The old side's decision for the case, or why the old side did not decide."""
    by_marker = dict(legs(old.actions))
    missing = [m for m in case.markers if m not in by_marker]
    if missing:
        return f"the old leg {missing[0]!r} is not in the actions file"
    lines = [ln for m in case.markers for ln in by_marker[m]]
    returns = [int(m[1]) for m in map(_RETURN.match, lines) if m]
    if not returns:
        return f"the old leg {case.markers[0]!r} has no return line"
    return decide(returns[-1], old_requests(lines, old.gateway), case.seeded_values)


def run_new(case: Case, subject: list[str] | None = None):
    """(rc, stderr, recorded requests) of one new-side process; UnrecordedCall when a world met a call it holds no answer for."""
    argv = list(subject) if subject is not None else [*NEW_ENTRY, *case.argv]
    env = {"SCAN_PHASE_POD": case.pod, "SCAN_PHASE_NS": case.ns, "HOSTNAME": "", "SCAN_JANITOR": "1" if case.janitor else "", "SCAN_RINGS_ABSORBED": ""}
    w = _push_world(case)
    if case.family == "dispatch-phase":
        kw = _kube(case)
        with w.serve() as served:
            env["AGENT_PUSHGATEWAY_URL"] = "" if case.gateway == "empty" else served.url
            run = kw.run(argv, env=env)
        return run.rc, run.stderr, served.requests
    if case.gateway == "empty":
        env["AGENT_PUSHGATEWAY_URL"] = ""
    run = w.run(argv, env=env, input=case.stdin)
    return run.rc, run.stderr, run.calls


_OLD_CACHE: dict[str, OldRun] = {}


def old_run(family: str) -> OldRun:
    if family not in _OLD_CACHE:
        _OLD_CACHE[family] = run_old(family)
    return _OLD_CACHE[family]


def compare(case: Case, subject: list[str] | None = None) -> Result:
    old = old_decision(case, old_run(case.family))
    if isinstance(old, str):
        return Result(case, None, None, old)
    try:
        rc, stderr, reqs = run_new(case, subject)
    except UnrecordedCall as e:
        return Result(case, old, None, f"unrecorded: {e}")
    new = decide(rc, [(r["method"], r["path"], r["body"].splitlines()) for r in reqs], case.seeded_values)
    failure = f"the new side exited {rc}: {stderr.strip()}" if rc != 0 else None
    return Result(case, old, new, failure, stderr)


def verdict(result: Result, ruling: tuple[str, str] | None) -> str | None:
    """None when the case passes. A failed comparison never passes; a differing case needs a ruling whose reason starts
    `decision differs:` and states both decisions as computed; a ruling for an equal case fails."""
    if not result.decided:
        return f"failed comparison (no ruling passes it): {result.failure}"
    if not result.differs:
        return None if ruling is None else f"ruling `{ruling[0]}` for a case that does not differ — remove it"
    if ruling is None:
        return f"unruled difference — rule it spec/old/new in {rulings_file(result.case.family).name}: {result.decision_text()}"
    word, reason = ruling
    if not reason.startswith(DIFFERS):
        return f"the decisions differ ({result.decision_text()}) and the ruling's reason does not start `{DIFFERS}`"
    if result.decision_text() not in reason:
        return f"the ruling's reason does not state both decisions as computed: `{result.decision_text()}`"
    return None
