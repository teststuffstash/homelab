"""The scan's hold-side replay families as a ruled comparison (homelab#4137, Goal #4133).

`pr-cap-per-base` (`mode: actions`, four directories) against `python -m scan_island.scan.holds.pr_cap` (fed by the queued
clause where a case varies the body); `session-belt` (`queued`, `c4c5`) against `scan_island.scan.facts` + `holds.item_session`
and against the ownership entry (`python -m scan_island.scan`); `live-worker-pod` (`mode: table`, nine rows) against
`scan_island.scan.facts`. `tests/replay.py`, `tests/compare.py`, `tests/world.py`, `tests/kube_world.py`,
`tests/compare_scan_queued.py`, `tests/test_scan_*.py` are imported, not edited. Every input value is read from the family's own
files (`bridge.sh`, `cases.sh`, `rows/<id>/vars.sh`, `world/…`) except what stays typed: the cap `"1"` of the `counts-*`
cases (the counts fixture has no cap variable), the unit's issue number `3887` and the entry's `--default-branch` `master`.

The decision is computed from each side's own run, never written:
- `pr-cap-per-base`: `held` / `dispatched` per issue; `counts`: `armed <n>` of the unit's base; `jq-extraction`: `base=<b> <outcome>`.
- `session-belt/queued`: `held` / `dispatched` per issue; `session-belt/c4c5`: the owner per issue.
- `live-worker-pod`: the live count (new: `live_worker_pods` minus the recorded live pod).

A compared case is one BOTH sides decided. Any other new side is a failed comparison no ruling passes. The `subject` parameter
replaces the entry that makes the decision (the last process of the case) with a stand-in.
"""

from __future__ import annotations

import copy
import json
import re
import sys
import tempfile
from pathlib import Path

from . import test_scan_facts as F
from . import test_scan_hold_pr_cap as P
from . import test_scan_ownership as O
from . import test_scan_queued as Q
from .compare import parse_rulings as _parse_rulings
from .compare_scan_queued import DIFFERS, Case, Result, _entry_run, verdict  # noqa: F401  (re-exported)
from .replay import FIXTURES, compose_actions, load_family, load_rows, run_actions_case, run_row
from .world import UnrecordedCall, World

RULINGS_DIR = Path(__file__).resolve().parent / "comparison"
FAMILIES = ("pr-cap-per-base", "session-belt", "live-worker-pod")
FLOOR = {"pr-cap-per-base": 9, "session-belt": 2, "live-worker-pod": 9}
CAP_FAMILY = FIXTURES / "pr-cap-per-base"
BELT_FAMILY = FIXTURES / "session-belt"
POD_FAMILY = FIXTURES / "live-worker-pod"
CAP_DIRS = {
    "849": CAP_FAMILY,
    "collision": CAP_FAMILY / "collision",
    "counts": CAP_FAMILY / "counts",
    "jq": CAP_FAMILY / "jq-extraction",
}
QUEUED_DIR = BELT_FAMILY / "queued"
C4C5_DIR = BELT_FAMILY / "c4c5"
BELT_DIRS = ("queued", "c4c5", "fast-path", "fast-path-probe-fail")
POD_ROWS = [
    "running-agent-alive", "running-agent-terminated-sidecar-held", "pending-schedulable", "pending-unschedulable", "pending-young",
    "unknown-phase", "unset-phase", "succeeded-phase", "failed-phase",
]
QUEUED_NUMBERS = {"153": 3887, "70": 3882, "201": 3883}  # the old issues read as the recorded queued issues
C4C5_NUMBERS = {"70": 3884, "153": 3886}  # …and as the recorded in-progress issues
CASE_NAMES = {
    "pr-cap-per-base": ["849a", "849b", "849c", "collision", "counts-master", "counts-goal", "8491", "8492", "8493"],
    "session-belt": ["queued", "c4c5"],
    "live-worker-pod": POD_ROWS,
}
CASES: dict[str, list[Case]] = {f: [Case(f, n) for n in names] for f, names in CASE_NAMES.items()}
LIVE_POD = 1  # the recorded `agent-homelab-issue-3461-r2`, live in every case
DEFAULT_BRANCH = "master"  # the entry's `--default-branch`, the bridge's `default_branch`
CAP_UNIT = "unit queued-dispatch|homelab|issue-3887|{qclass} {base}\n"


def rulings_file(family: str) -> Path:
    return RULINGS_DIR / f"{family}.rulings"


def load_rulings(family: str) -> dict[str, tuple[str, str]]:
    f = rulings_file(family)
    return _parse_rulings(f.read_text("utf-8"), {c.name for c in CASES[family]}, f.name)


# ── the old side ─────────────────────────────────────────────────────────────────────────────────────

_STREAMS: dict[Path, str] = {}


def actions_stream(d: Path) -> str:
    if d not in _STREAMS:
        actual, expected = run_actions_case(d)
        if actual != expected:
            raise AssertionError(f"{d.parent.name}/{d.name}: the adapter's stream is not its expected/actions.txt")
        _STREAMS[d] = actual.decode("utf-8")
    return _STREAMS[d]


def pod_stream(row_id: str) -> str:
    fam = load_family(POD_FAMILY)
    [row] = [r for r in load_rows(fam) if r.id == row_id]
    with tempfile.TemporaryDirectory() as t:
        clause = Path(t) / "clause.sh"
        clause.write_text(compose_actions(fam), "utf-8")
        actual, expected = run_row(fam, row, ["bash", str(clause)])
    if actual != expected:
        raise AssertionError(f"live-worker-pod/{row_id}: the adapter's stream is not the row's expected")
    return actual.decode("utf-8")


_HELD_HEADING = re.compile(r"(PR budget|BLOCKPARK budget|held \(item session in flight\))")


def issue_states(stream: str) -> dict[str, str] | None:
    """`held` / `dispatched` per old issue id; None when the run did not reach its end."""
    if "OUT REACHED: end" not in stream.splitlines() or not stream.rstrip().endswith("RC 0"):
        return None
    states: dict[str, str] = {}
    heading = ""
    for ln in stream.splitlines():
        if m := re.match(r"^OUT DISPATCH #(\w+)", ln):
            states[m[1]] = "dispatched"
        elif m := re.match(r"^OUT ORPHAN \[[^\]]*\] \S+ (.*)$", ln):
            heading = m[1]
        elif (m := re.match(r"^OUT ORPHAN   issue #(\w+) — ", ln)) and _HELD_HEADING.match(heading):
            states[m[1]] = "held"
    return states


def old_cap_decision(case: str) -> str | None:
    if case in ("849a", "849b", "849c"):
        states = issue_states(actions_stream(CAP_DIRS["849"]))
        return states.get(case) if states else None
    if case == "collision":
        states = issue_states(actions_stream(CAP_DIRS["collision"]))
        return states.get("849d") if states else None
    if case.startswith("counts-"):
        stream = actions_stream(CAP_DIRS["counts"])
        if "OUT REACHED: end" not in stream.splitlines():
            return None
        base = counts_base(case)
        n = [int(m[1]) for m in (re.match(rf"^OUT ARMED {re.escape(base)}\|(\d+)$", ln) for ln in stream.splitlines()) if m]
        return f"armed {n[0] if n else 0}"
    stream = actions_stream(CAP_DIRS["jq"])
    if "OUT JQ_EXTRACTION: OK (all 3 rows emit, bases correct)" not in stream.splitlines():
        return None
    states = issue_states(stream)
    base = jq_bases().get(case)
    if not states or base is None or case not in states:
        return None
    return f"base={base or '-'} {states[case]}"


def old_belt_decision(case: str) -> str | None:
    if case == "queued":
        states = issue_states(actions_stream(QUEUED_DIR))
        if not states or any(q not in states for q in QUEUED_NUMBERS):
            return None
        return "; ".join(f"{n} {states[q]}" for q, n in QUEUED_NUMBERS.items())
    stream = actions_stream(C4C5_DIR)
    if "OUT REACHED: end" not in stream.splitlines():
        return None
    owners: dict[str, str] = {}
    for ln in stream.splitlines():
        if m := re.match(r"^OUT UNIT c4c5-redispatch\|homelab\|issue-(\d+)\|", ln):
            owners[m[1]] = "c4c5-redispatch"
        elif m := re.match(r"^OUT SESS_NUMS (\d+)\s*$", ln):
            owners[m[1]] = "none"
    if set(owners) != set(C4C5_NUMBERS):
        return None
    return "; ".join(f"{n} {owners[q]}" for q, n in C4C5_NUMBERS.items())


def old_pod_decision(row_id: str) -> str | None:
    outs = [ln[4:] for ln in pod_stream(row_id).splitlines() if ln.startswith("OUT ")]
    return outs[0] if len(outs) == 1 and outs[0].isdigit() else None


# ── the lift: input values read from the family's own files ──────────────────────────────────────────


def counts_base(case: str) -> str:
    """The base of the counts case, read from the bases of the fixture's own `prsjson`: the default branch, or the other one."""
    text = (CAP_DIRS["counts"] / "bridge.sh").read_text("utf-8")
    bases = dict.fromkeys(re.findall(r'"baseRefName": "([^"]*)"', text))
    [other] = [b for b in bases if b != DEFAULT_BRANCH]
    return DEFAULT_BRANCH if case == "counts-master" else other


def cap_class() -> str:
    """The class the cap family's own `cases.sh` lines parse to (one class across them)."""
    [cls] = {c["class"] for d in (CAP_DIRS["849"], CAP_DIRS["collision"]) for c in cases_lines(d).values()}
    return cls


def bridge_table(d: Path, name: str) -> list[tuple[str, int]]:
    text = (d / "bridge.sh").read_text("utf-8")
    m = re.search(rf'^{name}="([^"]*)"', text, re.MULTILINE)
    rows = [ln.split("|") for ln in (m[1] if m else "").splitlines() if ln.strip()]
    return [(b, int(n)) for b, n in rows]


def bridge_cap(d: Path) -> str:
    [cap] = re.findall(r'^REPO_PR_CAP="\$\{REPO_PR_CAP:-(\d+)\}"', (d / "bridge.sh").read_text("utf-8"), re.MULTILINE)
    return cap


def cases_lines(d: Path) -> dict[str, dict[str, str]]:
    text = (d / "cases.sh").read_text("utf-8")
    [raw] = re.findall(r'^CASES="(.*?)"$', text, re.MULTILINE | re.DOTALL)
    out = {}
    for ln in raw.splitlines():
        f = ln.split("|")
        out[f[1]] = {"class": f[3], "base": f[5]}
    return out


def cell_of(d: Path) -> str:
    armed = [f"{n} on `{b}`" for b, n in bridge_table(d, "per_base_armed")]
    parked = [f"{n} on `{b}` armed, `REVIEW_REQUIRED`" for b, n in bridge_table(d, "per_base_blockpark")]
    return "; ".join(armed + parked)


def counts_world() -> World:
    """Six pull requests of the bridge's `prsjson`, each added as a copy of the recorded armed or unarmed one."""
    text = (CAP_DIRS["counts"] / "bridge.sh").read_text("utf-8")
    [raw] = re.findall(r"^prsjson='(.*?)'$", text, re.MULTILINE | re.DOTALL)
    w = P.build("0 on `master`")
    for pr in json.loads(raw):
        w.add(
            "pr-list.json", (), copy_of=P.ARMED if pr["autoMergeRequest"] is not None else P.UNARMED,
            changes={("number",): pr["number"], ("baseRefName",): pr["baseRefName"], ("reviewDecision",): pr["reviewDecision"]},
        )
    return w


def jq_issues() -> dict[str, dict]:
    text = (CAP_DIRS["jq"] / "bridge.sh").read_text("utf-8")
    [raw] = re.findall(r"^queued='(.*?)'$", text, re.MULTILINE | re.DOTALL)
    return {str(e["number"]): e for e in json.loads(raw)}


def jq_bases() -> dict[str, str]:
    text = (CAP_DIRS["jq"] / "bridge.sh").read_text("utf-8")
    return {m[1]: m[2] for m in re.finditer(r'^\s*(\d{4})\) \[ "\$base" = "([^"]*)" \]', text, re.MULTILINE)}


# ── the new side ─────────────────────────────────────────────────────────────────────────────────────


def _units_run(w: World, unit_line: str, cap: str, subject: list[str] | None):
    with tempfile.TemporaryDirectory() as t:
        units = Path(t) / "units.txt"
        units.write_text(unit_line)
        entry = list(subject) if subject is not None else [sys.executable, "-m", "scan_island.scan.holds.pr_cap", P.REPO, "--default-branch", DEFAULT_BRANCH]
        return w.run(["sh", "-c", 'exec "$@" < "$UNITS"', "sh", *entry], env={"UNITS": str(units), "REPO_PR_CAP": cap})


def new_cap_run(case: str, subject: list[str] | None = None) -> tuple[object, str]:
    """(the run, the unit line fed)."""
    if case in ("849a", "849b", "849c"):
        d = CAP_DIRS["849"]
        base, w, unit = cases_lines(d)[case]["base"], P.build(cell_of(d)), None
        cap = bridge_cap(d)
    elif case == "collision":
        d = CAP_DIRS["collision"]
        [(_q, c)] = cases_lines(d).items()
        base, w, cap = c["base"], P.build(cell_of(d)), bridge_cap(d)
    elif case.startswith("counts-"):
        base, w, cap = counts_base(case), counts_world(), "1"
    else:
        d = CAP_DIRS["jq"]
        issue = jq_issues()[case]
        k = Q.board(["agent-fix", "agent/queued"])
        k.set(Q.ISSUE_READ, ("body",), issue["body"])
        k.set(Q.ISSUE_READ, ("parent_issue_url",), None)
        k.set(Q.ISSUE_READ, ("issue_dependencies_summary", "total_blocked_by"), 0)
        clause = _entry_run(k, None)
        lines = [ln for ln in clause.stdout.splitlines() if ln.startswith("unit queued-dispatch|")]
        if clause.rc != 0 or len(lines) != 1:
            return clause, ""
        return _units_run(P.build(cell_of(d)), lines[0] + "\n", bridge_cap(d), subject), lines[0] + "\n"
    unit = CAP_UNIT.format(qclass=cap_class(), base=base)
    return _units_run(w, unit, cap, subject), unit


_HOLD = re.compile(rf"^hold transient pr-cap-per-base {re.escape(P.REPO)}#3887 base=(\S+) armed=(\d+) cap=(\d+)$")


def new_cap_decision(case: str, run, unit: str) -> str | None:
    if run.rc != 0 or not unit:
        return None
    out = run.stdout
    if out == unit:
        held, armed = False, 0
    elif m := _HOLD.match(out.rstrip("\n")):
        held, armed = True, int(m[2])
        unit_base = unit.rstrip("\n").rsplit(" ", 1)[1]
        if m[1] != (DEFAULT_BRANCH if unit_base == "-" else unit_base):  # no `Base:` line: the hold counts the default branch
            return None
    else:
        return None
    if case.startswith("counts-"):
        return f"armed {armed}"
    if case in ("8491", "8492", "8493"):
        base = unit.rstrip("\n").rsplit(" ", 1)[1]
        return f"base={base} {'held' if held else 'dispatched'}"
    return "held" if held else "dispatched"


def _write_facts(stdout: str, tmp: Path) -> Path:
    path = tmp / "facts.json"
    path.write_text(stdout)
    return path


def new_queued_run(subject: list[str] | None = None):
    w, k = F.worlds()
    [name] = {f"coordinator-homelab-issue-{n}" for n in re.findall(r"coordinator-homelab-issue-(\d+)", (QUEUED_DIR / "world" / "kubectl" / "get-pods.json").read_text("utf-8"))}
    n = name.rsplit("-", 1)[1]
    F.plus(k, F.SESSIONS, f"plus `coordinator-homelab-issue-{QUEUED_NUMBERS[n]}` `Running`")
    facts = F.run(w, k)
    if facts.rc != 0:
        return facts
    with tempfile.TemporaryDirectory() as t:
        path = _write_facts(facts.stdout, Path(t))
        units = Path(t) / "units.txt"
        units.write_text("".join(f"unit queued-dispatch|homelab|issue-{n}|build -\n" for n in QUEUED_NUMBERS.values()))
        entry = list(subject) if subject is not None else [sys.executable, "-m", "scan_island.scan.holds.item_session", P.REPO, "--facts", str(path)]
        return World("issue-board").run(["sh", "-c", 'exec "$@" < "$UNITS"', "sh", *entry], env={"UNITS": str(units)})


def new_queued_decision(run) -> str | None:
    if run.rc != 0:
        return None
    states = {}
    for ln in run.stdout.splitlines():
        if m := re.fullmatch(rf"hold transient item-session-in-flight {re.escape(P.REPO)}#(\d+)", ln):
            states[int(m[1])] = "held"
        elif m := re.fullmatch(r"unit queued-dispatch\|homelab\|issue-(\d+)\|build -", ln):
            states[int(m[1])] = "dispatched"
        else:
            return None
    if set(states) != set(QUEUED_NUMBERS.values()):
        return None
    return "; ".join(f"{n} {states[n]}" for n in QUEUED_NUMBERS.values())


def new_c4c5_run(subject: list[str] | None = None):
    pods = re.findall(r"coordinator-homelab-issue-(\d+)", (C4C5_DIR / "world" / "kubectl" / "get-pods.json").read_text("utf-8"))
    facts = {"live_workers": [], "session_pods": sorted(C4C5_NUMBERS[p] for p in set(pods))}
    with tempfile.TemporaryDirectory() as t:
        path = Path(t) / "facts.json"
        path.write_text(json.dumps(facts))
        argv = list(subject) if subject is not None else [*O.COMPONENT, "--facts", str(path)]
        return World("issue-board").run(argv)


def new_c4c5_decision(run) -> str | None:
    if run.rc != 0:
        return None
    owners = {}
    for n in C4C5_NUMBERS.values():
        mine = [ln for ln in run.stdout.splitlines() if ln.startswith(f"owner {P.REPO}#{n} ")]
        if len(mine) != 1:
            return None
        owners[n] = mine[0].split(" ")[2]
    return "; ".join(f"{n} {owners[n]}" for n in C4C5_NUMBERS.values())


def pod_vars(row_id: str) -> dict:
    text = (POD_FAMILY / "rows" / row_id / "vars.sh").read_text("utf-8")
    [raw] = re.findall(r"^TEST_PODS_JSON='(.*)'$", text, re.MULTILINE)
    [pod] = json.loads(raw)["items"]
    return pod


def lay_pod(w, pod: dict) -> None:
    """The row's pod laid over item 1 of the worker pod read, by the rules of tests/world.py: a field set, a key added, an element added."""
    base = (F.WORKERS, ("items", 1))
    recorded = w._answer(F.WORKERS)["items"][1]
    status = pod.get("status", {})
    w.set(F.WORKERS, (*base[1], "status", "phase"), status.get("phase"))
    for cs in status.get("containerStatuses", []):
        statuses = recorded["status"]["containerStatuses"]
        i = next((j for j, s in enumerate(statuses) if s["name"] == cs["name"]), None)
        if i is None:
            agent = next(j for j, s in enumerate(statuses) if s["name"] == "agent")
            w.add(F.WORKERS, (*base[1], "status", "containerStatuses"), copy_of=agent, changes={("name",): cs["name"]})
            i = len(statuses) - 1
        state = copy.deepcopy(statuses[i]["state"])
        for k, v in cs.get("state", {}).items():
            state.setdefault(k, v)
        w.set(F.WORKERS, (*base[1], "status", "containerStatuses", i, "state"), state)
    for cond in status.get("conditions", []):
        conds = recorded["status"]["conditions"]
        i = next(j for j, c in enumerate(conds) if c["type"] == cond["type"])
        w.set(F.WORKERS, (*base[1], "status", "conditions", i), {**conds[i], **cond})
    stamp = pod.get("metadata", {}).get("creationTimestamp")
    if stamp:
        w.set(F.WORKERS, (*base[1], "metadata", "creationTimestamp"), stamp)


def new_pod_run(row_id: str, subject: list[str] | None = None):
    w, k = F.worlds()
    lay_pod(w, pod_vars(row_id))
    return w.run(list(subject) if subject is not None else [sys.executable, "-m", F.MODULE, F.REPO], kube=k)


def new_pod_decision(run) -> str | None:
    if run.rc != 0:
        return None
    try:
        return str(json.loads(run.stdout)["live_worker_pods"] - LIVE_POD)
    except (ValueError, KeyError, TypeError):
        return None


# ── the comparison ───────────────────────────────────────────────────────────────────────────────────


def compare(case: Case, subject: list[str] | None = None) -> Result:
    fam, name = case.family, case.name
    unit = ""
    try:
        if fam == "pr-cap-per-base":
            old = old_cap_decision(name)
            run, unit = new_cap_run(name, subject) if old is not None else (None, "")
            new = new_cap_decision(name, run, unit) if run else None
        elif fam == "session-belt":
            old = old_belt_decision(name)
            if name == "queued":
                run = new_queued_run(subject) if old is not None else None
                new = new_queued_decision(run) if run else None
            else:
                run = new_c4c5_run(subject) if old is not None else None
                new = new_c4c5_decision(run) if run else None
        else:
            old = old_pod_decision(name)
            run = new_pod_run(name, subject) if old is not None else None
            new = new_pod_decision(run) if run else None
    except UnrecordedCall as e:
        return Result(case, None, None, f"unrecorded: {e}")
    if old is None:
        return Result(case, None, None, "the old stream holds no line the decision reads")
    if new is None:
        return Result(case, old, None, f"the new side exited {run.rc} or printed a line no decision reads: {run.stderr.strip()[:200]}")
    return Result(case, old, new)
