"""The dispatch replay families as a ruled comparison (homelab#3994).

`session-atomic-gate` (a `mode: actions` fixture, three legs) against `python -m scan_island.dispatch create`, and
`fu146-resumable-quoted` (a `mode: table` fixture, rows `whitespace` and `glob`) against `python -m scan_island.dispatch argv`.
`tests/replay.py`, `tests/compare.py`, `tests/kube_world.py` are imported, not edited.

The decision is computed from each side's own run, never written:
- `session-atomic-gate`: (outcome, deletes). Old: the leg of the stream (`OUT ` lines after one `REACHED: <text>` marker up
  to the next) gives the outcome, the stream's `CALL … delete pod <pod> --ignore-not-found` lines naming the case's pod give
  the deletes. New: the exit and the write records of one `create` process.
- `fu146-resumable-quoted`: (return, work branch). Old: the row's `RC` line and `UWORKBRANCH [..]` line. New: the exit and
  the work branch the printed argv's `--item` element carries.

A compared case is one BOTH sides decided. Any other new side is a failed comparison no ruling passes.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .compare import parse_rulings as _parse_rulings
from .kube_world import KubeWorld
from .replay import FIXTURES, compose_actions, load_family, load_rows, run_actions_case, run_row
from .world import WORLDS, UnrecordedCall

RULINGS_DIR = Path(__file__).resolve().parent / "comparison"
DIFFERS = "decision differs:"
FAMILIES = ("session-atomic-gate", "fu146-resumable-quoted")
FLOOR = {"session-atomic-gate": 3, "fu146-resumable-quoted": 2}
GATE_FAMILY = FIXTURES / "session-atomic-gate"
GATE_DIR = GATE_FAMILY / "session-atomic-gate"
QUOTED_DIR = FIXTURES / "fu146-resumable-quoted"
ENTRY = [sys.executable, "-m", "scan_island.dispatch"]
NS = "platform-agents"
LIST = "get.pods.platform-agents.agent-coordinator.json"
SEED_POD = "coordinator-homelab-issue-3296"
MANIFEST = {"apiVersion": "v1", "kind": "Pod", "metadata": {"labels": {"app": "agent-coordinator"}}, "spec": {}}
ITEM_CLAUSE = "clause=queued-dispatch"
UNIT = "c4c5-redispatch|homelab|issue-42"
ARGV_BASE = ["argv", "--stack", "platform", "--repos", "agent-runtime agent-coordinator homelab openrouter-operator",
             "--main-repo", "homelab", "--loop-ns", NS, "--unit", UNIT]


@dataclass(frozen=True)
class Case:
    family: str
    name: str
    marker: str = ""  # session-atomic-gate: the REACHED text
    pod: str = ""
    item_key: str = ""
    phase_file: str = ""  # the fixture file (world/kubectl/) holding the same-key pod's phase


CASES: dict[str, list[Case]] = {
    "session-atomic-gate": [
        Case("session-atomic-gate", "live-holder", "live holder", "coordinator-homelab-issue-153", "issue-153", "get-pod-coordinator-homelab-issue-153.txt"),
        Case("session-atomic-gate", "terminal-holder", "terminal holder", "coordinator-homelab-issue-99", "issue-99", "get-pod-coordinator-homelab-issue-99.txt"),
        Case("session-atomic-gate", "no-holder", "no holder", "coordinator-homelab-issue-7", "issue-7", "get-pod-coordinator-homelab-issue-7.txt"),
    ],
    "fu146-resumable-quoted": [Case("fu146-resumable-quoted", "whitespace"), Case("fu146-resumable-quoted", "glob")],
}


def cases(family: str) -> list[Case]:
    return CASES[family]


def rulings_file(family: str) -> Path:
    return RULINGS_DIR / f"{family}.rulings"


def load_rulings(family: str) -> dict[str, tuple[str, str]]:
    f = rulings_file(family)
    return _parse_rulings(f.read_text("utf-8"), {c.name for c in CASES[family]}, f.name)


def table_markers() -> list[str]:
    return [c.marker for c in CASES["session-atomic-gate"]] + ["end"]


def table_pods() -> list[str]:
    return [c.pod for c in CASES["session-atomic-gate"]]


# ── the old side ─────────────────────────────────────────────────────────────────────────────────────

_REACHED = re.compile(r"^OUT REACHED: (.*)$")
_GET = re.compile(r"^CALL kubectl -n agent-coordinator get pod (\S+) ")
_DELETE = re.compile(r"^CALL kubectl -n agent-coordinator delete pod (\S+) --ignore-not-found$")
_LIVE = re.compile(r"^LIVE_HOLDER rc=(\d+)$")


def gate_stream() -> str:
    """The adapter's stream for the fixture as it stands (`run_actions_case`); a stream that moved is red."""
    stream, expected = run_actions_case(GATE_DIR)
    if stream != expected:
        raise AssertionError("the adapter's stream is not the fixture's expected/actions.txt")
    return stream.decode("utf-8")


def legs(stream: str) -> list[tuple[str, list[str]]]:
    """(marker text, the `OUT ` lines after it with the prefix removed, up to the next marker), in stream order."""
    out: list[tuple[str, list[str]]] = []
    for line in stream.splitlines():
        m = _REACHED.match(line)
        if m:
            out.append((m.group(1), []))
        elif out and line.startswith("OUT "):
            out[-1][1].append(line[4:])
    return out


def get_pods(stream: str) -> list[str]:
    return [m.group(1) for m in map(_GET.match, stream.splitlines()) if m]


def control(stream: str, pods: list[str]) -> list[str]:
    """No problems when the stream's `get pod` lines name `pods` (the table's, in the table's order)."""
    got = get_pods(stream)
    return [] if got == pods else [f"the stream's get-pod lines name {got}, the table's pods are {pods}"]


def old_gate_decision(case: Case, stream: str) -> tuple[str, tuple[str, ...]] | str:
    by_marker = dict(legs(stream))
    if case.marker not in by_marker:
        return f"the old leg {case.marker!r} is not in the stream"
    lines = by_marker[case.marker]
    outcome = None
    for ln in lines:
        m = _LIVE.match(ln)
        if m and int(m.group(1)) != 0:
            outcome = f"refused {m.group(1)}"
            break
        if (m and int(m.group(1)) == 0) or ln.endswith("create proceeds"):
            outcome = "proceeds"
            break
    if outcome is None:
        return f"the old leg {case.marker!r} holds no outcome line"
    deletes = tuple(m.group(1) for m in map(_DELETE.match, stream.splitlines()) if m and m.group(1) == case.pod)
    return outcome, deletes


_UWB = re.compile(r"^OUT UWORKBRANCH \[(.*)\]$")
_RC = re.compile(r"^RC (\d+)$")


def old_quoted_stream(row_id: str) -> str:
    fam = load_family(QUOTED_DIR)
    [row] = [r for r in load_rows(fam) if r.id == row_id]
    with tempfile.TemporaryDirectory() as t:
        clause = Path(t) / "clause.sh"
        clause.write_text(compose_actions(fam), "utf-8")
        actual, expected = run_row(fam, row, ["bash", str(clause)])
    if actual != expected:
        raise AssertionError(f"row {row_id}: the adapter's stream is not the row's expected")
    return actual.decode("utf-8")


def old_quoted_decision(stream: str) -> tuple[int, str] | str:
    rcs = [int(m.group(1)) for m in map(_RC.match, stream.splitlines()) if m]
    wbs = [m.group(1) for m in map(_UWB.match, stream.splitlines()) if m]
    if len(rcs) != 1 or len(wbs) != 1:
        return "the old stream lacks its RC line or its UWORKBRANCH line"
    wb = wbs[0].removeprefix(" work-branch=")
    return rcs[0], wb or "none"


# ── the new side ─────────────────────────────────────────────────────────────────────────────────────


def _seed_index() -> int:
    items = json.loads((WORLDS / "kube-sessions" / LIST).read_text("utf-8"))["items"]
    [i] = [i for i, it in enumerate(items) if it["metadata"]["name"] == SEED_POD]
    return i


def _gate_world(case: Case) -> KubeWorld:
    kw = KubeWorld("kube-sessions")
    phase = (GATE_DIR / "world" / "kubectl" / case.phase_file).read_text("utf-8").strip()
    if phase:
        kw.add(LIST, ("items",), copy_of=_seed_index(), changes={("metadata", "name"): case.pod, ("status", "phase"): phase})
    return kw


def new_create(case: Case, subject: list[str] | None = None):
    with tempfile.TemporaryDirectory() as t:
        mf = Path(t) / "manifest.json"
        mf.write_text(json.dumps(MANIFEST), "utf-8")
        item = f"repo=homelab item={case.item_key} {ITEM_CLAUSE}"
        argv = list(subject) if subject is not None else [*ENTRY, "create", "--item", item, "--loop-ns", NS, "--manifest", str(mf)]
        return _gate_world(case).run(argv)


def new_gate_decision(run) -> tuple[str, tuple[str, ...]] | str:
    writes = [c for c in run.calls if c.get("kind") == "write"]
    creates = [c for c in writes if c["op"] == "create-pod"]
    deletes = tuple(c["name"] for c in writes if c["op"] == "delete-pod")
    if run.rc == 0 and len(creates) == 1:
        return "proceeds", deletes
    if run.rc == 3 and not creates:
        return "refused 3", deletes
    return f"the create run exited {run.rc} with {len(creates)} create-pod write(s): no outcome"


def new_argv(branch: str, subject: list[str] | None = None):
    argv = list(subject) if subject is not None else [*ENTRY, *ARGV_BASE, "--work-branch", branch]
    return KubeWorld("kube-workers").run(argv, env={"REPO_MAX_WIP": ""})


def new_quoted_decision(run) -> tuple[int, str] | str:
    if run.rc != 0:
        return f"the argv run exited {run.rc}: {run.stderr.strip()}"
    try:
        out = json.loads(run.stdout)
    except ValueError:
        return "the argv run printed no JSON"
    if not isinstance(out, list):
        return "the argv run printed no JSON array"
    items = [out[i + 1] for i, a in enumerate(out[:-1]) if a == "--item"]
    if len(items) != 1:
        return "the printed array holds no single --item element"
    return 0, items[0].partition(" work-branch=")[2] or "none"


# ── the result ───────────────────────────────────────────────────────────────────────────────────────


def _text(family: str, d: tuple) -> str:
    if family == "session-atomic-gate":
        return f"{d[0]}, " + (", ".join(f"delete {p}" for p in d[1]) or "no delete")
    return f"return {d[0]}, " + ("no work-branch" if d[1] == "none" else f"work-branch={d[1]}")


@dataclass
class Result:
    case: Case
    old: tuple | None
    new: tuple | None
    failure: str | None = None

    @property
    def decided(self) -> bool:
        return self.failure is None

    @property
    def differs(self) -> bool:
        return self.old != self.new

    def decision_text(self) -> str:
        assert self.old is not None and self.new is not None
        return f"old: {_text(self.case.family, self.old)}; new: {_text(self.case.family, self.new)}"


_CACHE: dict[str, str] = {}


def compare(case: Case, subject: list[str] | None = None) -> Result:
    if case.family == "session-atomic-gate":
        if "gate" not in _CACHE:
            _CACHE["gate"] = gate_stream()
        old = old_gate_decision(case, _CACHE["gate"])
        if isinstance(old, str):
            return Result(case, None, None, old)
        try:
            run = new_create(case, subject)
        except UnrecordedCall as e:
            return Result(case, old, None, f"unrecorded: {e}")
        if run.rc not in (0, 3):
            return Result(case, old, None, f"the new side exited {run.rc}: {run.stderr.strip()}")
        new = new_gate_decision(run)
        if isinstance(new, str):
            return Result(case, old, None, new)
        return Result(case, old, new)
    stream = old_quoted_stream(case.name)
    old = old_quoted_decision(stream)
    if isinstance(old, str):
        return Result(case, None, None, old)
    branch = old[1] if old[1] != "none" else ""
    try:
        run = new_argv(branch, subject)
    except UnrecordedCall as e:
        return Result(case, old, None, f"unrecorded: {e}")
    new = new_quoted_decision(run)
    if isinstance(new, str):
        return Result(case, old, None, new)
    return Result(case, old, new)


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
