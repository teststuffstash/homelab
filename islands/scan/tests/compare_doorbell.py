"""The replay family `doorbell` as a ruled comparison (homelab#4891, Goal #4885 acceptance 2).

The family is the eight fixture directories of `agents/replay/fixtures/doorbell/`: `collapse`, `fanout`,
`fanout-wiring`, `goal-fast-path`, `switchboard-capacity`, `switchboard-fanout`, `switchboard-routed` and
`switchboard-unit`; a case is one directory. `switchboard-shared` holds no fixture (the bridge and the latch stub three of
them compose), so it is compared as the case that reads its stack universe on both sides. `tests/replay.py`,
`tests/compare.py`, `tests/world.py`, `tests/kube_world.py` and `tests/test_scan_wake_doorbell.py` are imported, not edited.

Old: the directory through the replay adapter (`run_actions_case`; `fanout-wiring` is `mode: table`, its rows through
`run_row`), whose stream must be the directory's expected stream. The stream is cut at the `OUT REACHED: <text>` markers
into legs (a directory with no marker is one leg).

New: `python -m scan_island.scan.wake.collapse` over the recorded world `kube-workflows` and
`python -m scan_island.scan.wake.switchboard` over the stack file the old bridge's `stacks_json` states, one process per
old leg, the ring of the leg lifted onto the component's arguments (`LEGS`). A leg whose gate the page drops (a wake kind, the
latch, report mode) is run as the ring the old leg would have carried without its gate, never skipped. The collapse's list is the
old directory's `world/kubectl/get-workflows.json` laid in place of the recorded list of `kube-workflows`, in the old namespace.

The decision is computed from each side's own run, never written: per leg the ordered effects — `delete <workflow>` and
`ring <body>` (a ring the double refused is not an effect), `held` — and, over the case, the signals — `refused <stack>`,
`ungraduated <stack>`, `unreadable <ns>`, `delete-refused <ns>/<workflow>`. The goal clauses of `goal-fast-path` have no
component (the unit fast path is #4892): its new decision is `not built`. A case counts as compared only when both sides
decided: the old stream is the expected one, the new processes exited 0 and met no unrecorded call. Any other new side is a
failed comparison no ruling passes.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import test_scan_wake_doorbell as D
from .compare import parse_rulings as _parse_rulings
from .kube_world import KubeWorld
from .replay import FIXTURES, ROOT, load_family, load_rows, run_actions_case, run_row
from .world import WORLDS, UnrecordedCall, World

FAMILY = FIXTURES / "doorbell"
RULINGS_FILE = Path(__file__).resolve().parent / "comparison" / "doorbell.rulings"
DIFFERS = "decision differs:"
CASES = (
    "collapse", "fanout", "fanout-wiring", "goal-fast-path", "switchboard-capacity", "switchboard-fanout", "switchboard-routed",
    "switchboard-unit", "switchboard-shared",
)
FLOOR = len(CASES)
RING = re.compile(r"graduated stack \S+(?: rail \S+)? \((\{.*\})\)$")
REACHED = "REACHED: "
OLD_COLLAPSE_NS = "circles-agents"
OLD_SELF = "coordinate-perstack-self1"
WF_FILE = "get.workflows.platform-agents.json"

# the old stack universe of `fanout` and `fanout-wiring` (their bridge.sh) and of `switchboard-*` (switchboard-shared/bridge.sh)
STACKS = {
    "fanout": [D.stack("circles", True, "circles-iac", "circles"), D.stack("sleep", True, "sleep-iac", "sleep-tracking", "snore-recorder")],
    "switchboard": [D.stack("circles", True, "circles-iac", "circles"), D.stack("newborn", False, "newborn-app")],
}
CAPACITY = ["--source", "capacity", "--rail", "go"]
FULL = ["--repo", "all"]
UNIT = ["--unit", "changes-requested|snore-recorder|pr-7"]
ROUTED = ["--repo", "all", "--loop-ns", "circles-agents"]
# the new side's ring for each old leg of `fanout` (drive.sh order): (arguments, stack names in the file, stack the double refuses)
FANOUT_LEGS = [
    (FULL, None, ()), (["--repo", "snore-recorder"], None, ()), (ROUTED, None, ()), (FULL, None, ()), (FULL, None, ()),
    (UNIT, None, ()), (FULL, ["circles"], ("circles",)), (CAPACITY, None, ()), (CAPACITY, None, ()),
    ([*CAPACITY, "--loop-ns", "circles-agents"], None, ()), (CAPACITY, None, ()), (CAPACITY, None, ()), (FULL, None, ()),
]
SWITCHBOARD_LEGS = {
    "switchboard-capacity": CAPACITY,
    "switchboard-fanout": FULL,
    "switchboard-routed": ROUTED,
    "switchboard-unit": ["--unit", "changes-requested|circles|pr-9"],
}
WIRING_LEGS = {"normal": FULL, "capacity": CAPACITY}


@dataclass
class Result:
    case: str
    old: str
    new: str | None
    failure: str | None = None  # the new side did not decide: a failed comparison no ruling passes

    @property
    def decided(self) -> bool:
        return self.failure is None

    @property
    def differs(self) -> bool:
        return self.old != self.new

    def text(self) -> str:
        return f"old: {self.old}; new: {self.new}"


class Undecided(Exception):
    """A side did not decide."""


def load_rulings(ids: set[str]) -> dict[str, tuple[str, str]]:
    return _parse_rulings(RULINGS_FILE.read_text("utf-8"), ids, RULINGS_FILE.name)


def literal(legs: list[list[str]], signals: list[str]) -> str:
    text = " | ".join(f"{i}: {', '.join(effects) or 'none'}" for i, effects in enumerate(legs, 1))
    return text + (f" ; signals: {', '.join(signals)}" if signals else "")


# ── the old side ─────────────────────────────────────────────────────────────────────────────────────


def old_stream(case: str) -> bytes:
    fixture = FAMILY / case
    if case == "fanout-wiring":
        fam = load_family(fixture)
        from .old_subjects_reflex import old_rearm

        out = []
        for row in load_rows(fam):
            actual, expected = run_row(fam, row, old_rearm(fam, row))
            if actual != expected:
                raise Undecided(f"the old member's stream of row {row.id} is not the family's expected stream")
            out.append(b"ROW " + row.id.encode() + b"\n" + actual)
        return b"".join(out)
    actual, expected = run_actions_case(fixture)
    if actual != expected:
        raise Undecided("the old member's stream is not the directory's expected stream")
    return actual


def old_decision(case: str, stream: bytes) -> str:
    """The legs' effects and the case's signals read off the old stream's `OUT ` and `ERR ` lines."""
    legs: list[list[str]] = []
    signals: list[str] = []
    for raw in stream.decode().splitlines():
        if raw.startswith("ROW "):
            legs.append([])
        elif raw.startswith("OUT "):
            line = raw[4:]
            if line.startswith(REACHED):
                if "end" != line.removeprefix(REACHED):
                    legs.append([])
                continue
            if not legs:
                legs.append([])
            if m := RING.search(line):
                legs[-1].append(f"ring {m.group(1)}")
            elif m := re.match(r"doorbell-collapse: absorbed pending ring \S+/(\S+) ", line):
                legs[-1].append(f"delete {m.group(1)}")
            elif "SKIPPED — subscription latched" in line:
                legs[-1].append("held")
            elif m := re.search(r"unit fast-path dispatch for \S+: \S+ (issue-\d+) ", line):
                legs[-1].append(f"dispatch {m.group(1)}")
            elif "refusing to dispatch" in line:
                legs[-1].append("refuse")
            elif "no longer agent/queued" in line:
                legs[-1].append("settle")
        elif raw.startswith("ERR "):
            line = raw[4:]
            if m := re.search(r"RING FAILED for (\S+)", line):
                signals.append(f"refused {m.group(1)}")
            elif m := re.search(r"stack (\S+) is NOT graduated", line):
                signals.append(f"ungraduated {m.group(1)}")
            elif m := re.search(r"workflow list PROBE-FAILED in (\S+)", line):
                signals.append(f"unreadable {m.group(1)}")
            elif m := re.search(r"could not delete (\S+) ", line):
                signals.append(f"delete-refused {m.group(1)}")
    if not legs:
        legs.append([])
    return literal(legs, signals)


# ── the new side ─────────────────────────────────────────────────────────────────────────────────────


def ring_leg(args: list[str], stacks: list[dict], refuse: tuple[str, ...], tmp: Path) -> tuple[list[str], list[str]]:
    p, bodies = D.run_switchboard(args, stacks, tmp, refuse)
    if p.returncode != 0:
        raise Undecided(f"the switchboard exited {p.returncode}: {p.stderr.strip()}")
    effects = [f"ring {json.dumps({k: v for k, v in b.items() if k != 'path'}, separators=(',', ':'), ensure_ascii=False)}"
               for b in bodies if b["stack"] not in refuse]
    signals = []
    for line in p.stdout.splitlines():
        if m := re.fullmatch(r"report switchboard-ring-refused (\S+)", line):
            signals.append(f"refused {m.group(1)}")
        elif m := re.fullmatch(r"report switchboard-unrouted (\S+)", line):
            signals.append(f"unrouted {m.group(1)}")
    signals += [f"ungraduated {m.group(1)}" for m in re.finditer(r"stack (\S+) is NOT graduated", p.stderr)]
    return effects, signals


def collapse_world(tmp: Path) -> KubeWorld:
    """`kube-workflows` with the old directory's workflow list in place of the recorded one, in the old namespace."""
    root = Path(tempfile.mkdtemp(prefix="doorbell-world-", dir=tmp))
    shutil.copytree(WORLDS / "kube-workflows", root / "kube-workflows")
    shutil.copy(FAMILY / "collapse" / "world" / "kubectl" / "get-workflows.json", root / "kube-workflows" / WF_FILE)
    prov = root / "kube-workflows" / "provenance.yaml"
    prov.write_text(prov.read_text("utf-8").replace('"-n", "platform-agents"', f'"-n", "{OLD_COLLAPSE_NS}"'), "utf-8")
    return KubeWorld("kube-workflows", root=root)


def collapse_leg(args: list[str], tmp: Path, fault: str | None = None) -> tuple[list[str], list[str]]:
    w = collapse_world(tmp)
    if fault:
        w.fault(WF_FILE, "fail")
    run = w.run([*D.COLLAPSE, OLD_COLLAPSE_NS, "--self", OLD_SELF, *args], gh=World("pr-board"))
    if run.rc != 0 or run.gh_run.calls:  # type: ignore[attr-defined]
        raise Undecided(f"the collapse exited {run.rc} or read GitHub: {run.stderr.strip()}")
    effects, signals = [], []
    for line in run.stdout.splitlines():
        if m := re.fullmatch(r"report doorbell-collapse-deleted \S+ (\S+)", line):
            effects.append(f"delete {m.group(1)}")
        elif m := re.fullmatch(r"report doorbell-collapse-unreadable (\S+)", line):
            signals.append(f"unreadable {m.group(1)}")
        elif m := re.fullmatch(r"report doorbell-collapse-refused (\S+) (\S+)", line):
            signals.append(f"delete-refused {m.group(1)}/{m.group(2)}")
    return effects, signals


def new_decision(case: str, tmp: Path) -> str:
    legs: list[list[str]] = []
    signals: list[str] = []

    def add(res: tuple[list[str], list[str]]) -> None:
        legs.append(res[0])
        signals.extend(res[1])

    if case == "collapse":
        add(collapse_leg([], tmp))  # full scan
        add(collapse_leg(["--unit", "changes-requested|circles|pr-5"], tmp))  # unit scan
        legs.append([])  # report mode: the caller does not run the collapse; no counterpart
        add(collapse_leg([], tmp, fault="list"))  # unreadable list
        legs.append([])  # jail run: no workflow identity or no real namespace; the caller passes both; no counterpart
    elif case == "fanout":
        for args, names, refuse in FANOUT_LEGS:
            file = STACKS["fanout"] if names is None else [s for s in STACKS["fanout"] if s["name"] in names]
            add(ring_leg(args, file, refuse, tmp))
    elif case == "fanout-wiring":
        for args in WIRING_LEGS.values():
            add(ring_leg(args, STACKS["fanout"], (), tmp))
    elif case == "goal-fast-path":
        return "not built"
    elif case in SWITCHBOARD_LEGS:
        add(ring_leg(SWITCHBOARD_LEGS[case], STACKS["switchboard"], (), tmp))
    elif case == "switchboard-shared":
        f = tmp / "stacks.json"
        f.write_text(json.dumps({"stacks": STACKS["switchboard"]}))
        os.environ["SCAN_ISLAND_STACKS_FILE"] = str(f)
        try:
            from scan_island.scan.wake.switchboard import graduated, load_stacks

            return literal([[f"{s['name']} {'graduated' if graduated(s) else 'ungraduated'}" for s in load_stacks()]], [])
        finally:
            del os.environ["SCAN_ISLAND_STACKS_FILE"]
    else:
        raise Undecided(f"no new side for {case}")
    return literal(legs, signals)


def old_shared() -> str:
    """The stack universe the shared bridge's `stacks_json` states, read as the old member reads it."""
    bridge = FAMILY / "switchboard-shared" / "bridge.sh"
    script = f'REPLAY_FIXTURE=/x/y; . "{bridge}"; stacks_json | jq -r \'.stacks[]|"\\(.name) \\(if .graduated then "graduated" else "ungraduated" end)"\''
    p = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=False, cwd=ROOT)
    if p.returncode != 0:
        raise Undecided(f"the shared bridge did not answer: {p.stderr.strip()}")
    return literal([p.stdout.split("\n")[:-1]], [])


def compare(case: str) -> Result:
    try:
        old = old_shared() if case == "switchboard-shared" else old_decision(case, old_stream(case))
    except Undecided as e:
        return Result(case, "", None, str(e))
    except Exception as e:  # the old member's own red: the harness's
        return Result(case, "", None, f"the old member did not replay: {e}")
    with tempfile.TemporaryDirectory() as t:
        try:
            new = new_decision(case, Path(t).resolve())
        except Undecided as e:
            return Result(case, old, None, str(e))
        except UnrecordedCall as e:
            return Result(case, old, None, f"unrecorded: {e}")
    return Result(case, old, new)


def verdict(result: Result, ruling: tuple[str, str] | None) -> str | None:
    """None when the case passes: both sides decided, and a differing case ruled — the reason starts `decision differs:` and
    states both decisions as computed; an equal case carries no ruling."""
    if not result.decided:
        return f"failed comparison (no ruling passes it): {result.failure}"
    if not result.differs:
        return None if ruling is None else f"ruling `{ruling[0]}` for a case that does not differ — remove it"
    if ruling is None:
        return f"unruled difference — rule it spec/old/new in {RULINGS_FILE.name}: {result.text()}"
    reason = ruling[1]
    if not reason.startswith(DIFFERS):
        return f"the decisions differ ({result.text()}) and the ruling's reason does not start `{DIFFERS}`"
    if result.text() not in reason:
        return f"the ruling's reason does not state both decisions as computed: `{result.text()}`"
    return None


def floor_verdict(results: list[Result]) -> str | None:
    n = sum(1 for r in results if r.decided)
    return None if n >= FLOOR else f"only {n} of the family's cases were decided on both sides; the floor is {FLOOR}"
