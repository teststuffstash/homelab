"""The scan's three footprint replay families as a ruled comparison (homelab#4136, Goal #4133).

`scan-touches-footprint-hold` (`mode: actions`, the directory of the same name), `footprint-hold-goal-exempt`
(`mode: actions`) and `footprint-hold-writerless` (`mode: table`, six rows) against
`python -m scan_island.scan.holds.footprint`. `tests/replay.py`, `tests/compare.py`, `tests/world.py`,
`tests/test_scan_hold_footprint.py` are imported, not edited.

The decision is computed from each side's own run, never written:
- `scan-touches-footprint-hold`: `overlap` / `disjoint`, one case per sub-test.
- `footprint-hold-goal-exempt`: `dispatched` / `held`, one case per line of `CASES`.
- `footprint-hold-writerless`: `<released|not released>, <dispatched|held|stops>`.

A compared case is one BOTH sides decided. Any other new side is a failed comparison no ruling passes.
"""

from __future__ import annotations

import json
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import test_scan_hold_footprint as F
from .compare import parse_rulings as _parse_rulings
from .replay import FIXTURES, compose_actions, load_family, load_rows, materialise, run_actions_case, run_row
from .world import UnrecordedCall, World

RULINGS_DIR = Path(__file__).resolve().parent / "comparison"
DIFFERS = "decision differs:"
FAMILIES = ("scan-touches-footprint-hold", "footprint-hold-goal-exempt", "footprint-hold-writerless")
FLOOR = {"scan-touches-footprint-hold": 3, "footprint-hold-goal-exempt": 4, "footprint-hold-writerless": 6}
TOUCHES_FAMILY = FIXTURES / "scan-touches-footprint-hold"
TOUCHES_DIR = TOUCHES_FAMILY / "scan-touches-footprint-hold"
EXEMPT_FAMILY = FIXTURES / "footprint-hold-goal-exempt"
WRITERLESS_FAMILY = FIXTURES / "footprint-hold-writerless"
CASE_NAMES = {
    "scan-touches-footprint-hold": ["test-1", "test-2", "test-3"],
    "footprint-hold-goal-exempt": ["822a", "822b", "822c", "822d"],
    "footprint-hold-writerless": [
        "no-writer-releases", "running-worker-holds", "open-pr-holds", "session-probe-fail-holds", "recent-holds", "error-label-holds",
    ],
}
SCRUB = ("C4C5_PERSIST_S", "SCAN_FOOTPRINT_SH", "SCAN_ISSUE_BODY")
OLD_WRITERLESS_ISSUE = 50
OLD_QUEUED_WRITERLESS = 60
HOLD_HEADING = "footprint held (ADR-097"


@dataclass(frozen=True)
class Case:
    family: str
    name: str


CASES: dict[str, list[Case]] = {f: [Case(f, n) for n in names] for f, names in CASE_NAMES.items()}


def rulings_file(family: str) -> Path:
    return RULINGS_DIR / f"{family}.rulings"


def load_rulings(family: str) -> dict[str, tuple[str, str]]:
    f = rulings_file(family)
    return _parse_rulings(f.read_text("utf-8"), {c.name for c in CASES[family]}, f.name)


# ── what the family files hold ───────────────────────────────────────────────────────────────────────


def touches_calls() -> list[tuple[str, list[str]]]:
    """Each `fp_conflict_multi "<queued>" "<in-progress>"` of test.sh: the queued footprint and the in-progress entries
    (the second argument split on its newline, `$IFS` being the shell's newline-bearing separator)."""
    text = (TOUCHES_DIR / "test.sh").read_text("utf-8")
    out = []
    for q, ip in re.findall(r'fp_conflict_multi "([^"]*)" "([^"]*)"', text):
        entries = [e.strip() for e in ip.replace("$IFS", "\n").split("\n") if e.strip()]
        out.append((q, entries))
    return out


def exempt_cases() -> dict[str, tuple[str, str, str]]:
    """`{id: (title, qclass, qtouches)}` from `CASES` of cases.sh."""
    text = (EXEMPT_FAMILY / "cases.sh").read_text("utf-8")
    [raw] = re.findall(r'^CASES="(.*?)"$', text, re.MULTILINE | re.DOTALL)
    out = {}
    for ln in raw.splitlines():
        _repo, qnum, qtitle, qclass, qtouches = ln.split("|")
        out[qnum] = (qtitle, qclass, qtouches)
    return out


def exempt_holder_body() -> str:
    """#999's body from bridge.sh's `inprog`."""
    text = (EXEMPT_FAMILY / "bridge.sh").read_text("utf-8")
    [raw] = re.findall(r"^inprog='(\[.*?\])'$", text, re.MULTILINE | re.DOTALL)
    [e] = [x for x in json.loads(raw) if x["number"] == 999]
    return e["body"]


def writerless_queued_touches() -> str:
    text = (WRITERLESS_FAMILY / "cases.sh").read_text("utf-8")
    [raw] = re.findall(r'^CASES="(.*)"$', text, re.MULTILINE)
    return raw.split("|")[4]


# ── the old side ─────────────────────────────────────────────────────────────────────────────────────


def actions_stream(family_dir: Path) -> str:
    actual, expected = run_actions_case(family_dir)
    if actual != expected:
        raise AssertionError(f"{family_dir.name}: the adapter's stream is not its expected/actions.txt")
    return actual.decode("utf-8")


def writerless_stream(row_id: str) -> str:
    fam = load_family(WRITERLESS_FAMILY)
    [row] = [r for r in load_rows(fam) if r.id == row_id]
    with tempfile.TemporaryDirectory() as t:
        clause = Path(t) / "clause.sh"
        clause.write_text(compose_actions(fam), "utf-8")
        actual, expected = run_row(fam, row, ["bash", str(clause)])
    if actual != expected:
        raise AssertionError(f"footprint-hold-writerless/{row_id}: the adapter's stream is not the row's expected")
    return actual.decode("utf-8")


def old_touches_decision(stream: str, name: str) -> str | None:
    """The decision is the PASS line's own text: the test asserts the call's exit, so each PASS line says what it found."""
    k = name.removeprefix("test-")
    for ln in stream.splitlines():
        if ln.startswith(f"OUT TEST {k} PASS"):
            if "non-overlapping" in ln or "disjoint" in ln:
                return "disjoint"
            if "overlapping touches detected" in ln or "conflicts with everything" in ln:
                return "overlap"
    return None


def _lines(stream: str) -> list[str]:
    return [ln[4:] for ln in stream.splitlines() if ln.startswith("OUT ")]


def _old_outcome(stream: str, qnum: str) -> str | None:
    lines = _lines(stream)
    if any(ln.startswith(f"DISPATCH #{qnum} ") for ln in lines):
        return "dispatched"
    heading = [i for i, ln in enumerate(lines) if ln.startswith("ORPHAN ") and HOLD_HEADING in ln]
    if heading and any(ln.startswith(f"ORPHAN   issue #{qnum} — ") for ln in lines[heading[0] + 1 :]):
        return "held"
    return None


def old_exempt_decision(stream: str, qnum: str) -> str | None:
    return _old_outcome(stream, qnum)


def old_writerless_decision(stream: str) -> str | None:
    outcome = _old_outcome(stream, str(OLD_QUEUED_WRITERLESS))
    if outcome is None:
        return None
    released = any(
        ln.startswith("ORPHAN ") and f"footprint NOT holding siblings — in-progress issue #{OLD_WRITERLESS_ISSUE} " in ln for ln in _lines(stream)
    )
    return f"{'released' if released else 'not released'}, {outcome}"


# ── the new side ─────────────────────────────────────────────────────────────────────────────────────


def _board(holder_labels: list[str], holder_body: str, queued_touches: str, holder_updated: str | None = None, extra: dict[int, tuple[list[str], str]] | None = None) -> World:
    w = World(F.WORLD)
    for i, entry in enumerate(F.RECORDED):
        names = [x["name"] for x in entry["labels"]]
        if "agent/in-progress" in names:
            w.set("issue-list.json", (i, "labels"), F.labelled(entry, ["agent/blocked" if x == "agent/in-progress" else x for x in names]))
    h = F.INDEX[F.HOLDER]
    w.set("issue-list.json", (h, "labels"), F.labelled(F.RECORDED[h], holder_labels))
    w.set("issue-list.json", (h, "body"), holder_body)
    if holder_updated is not None:
        w.set("issue-list.json", (h, "updatedAt"), holder_updated)
    for n, (labels, body) in (extra or {}).items():
        i = F.INDEX[n]
        w.set("issue-list.json", (i, "labels"), F.labelled(F.RECORDED[i], labels))
        w.set("issue-list.json", (i, "body"), body)
    w.set("issue-list.json", (F.INDEX[F.QUEUED], "body"), F.body_of(None if queued_touches == "*" else queued_touches))
    return w


def _unit(qclass: str) -> str:
    return f"unit queued-dispatch|homelab|issue-{F.QUEUED}|{qclass} -"


def _run(w: World, qclass: str, facts: dict, subject: list[str] | None):
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        units = t / "units.txt"
        units.write_text(_unit(qclass) + "\n", "utf-8")
        f = t / "facts.json"
        f.write_text(json.dumps(facts), "utf-8")
        if subject is not None:
            return w.run(list(subject), scrub=SCRUB)
        argv = ["sh", "-c", 'exec "$@" < "$UNITS"', "sh", F.sys.executable, "-m", "scan_island.scan.holds.footprint", F.REPO, "--facts", str(f)]
        return w.run(argv, env={"UNITS": str(units)}, scrub=SCRUB)


def new_touches_run(name: str, subject: list[str] | None = None):
    queued, entries = touches_calls()[int(name.removeprefix("test-")) - 1]
    extra = {}
    workers = [F.HOLDER]
    if len(entries) == 2:
        extra[3884] = (["agent-fix", "agent/in-progress"], F.body_of(entries[1]))
        workers.append(3884)
    w = _board(["agent-fix", "agent/in-progress"], F.body_of(entries[0]), queued, extra=extra)
    return _run(w, "build", {"live_workers": workers, "session_pods": []}, subject)


def new_exempt_run(qnum: str, subject: list[str] | None = None):
    _title, qclass, qtouches = exempt_cases()[qnum]
    w = _board(["agent-fix", "agent/in-progress"], exempt_holder_body(), qtouches)
    return _run(w, qclass, {"live_workers": [F.HOLDER], "session_pods": []}, subject), qclass


def _writerless_world(row_id: str) -> tuple[Path, dict, dict, list, bool, list[dict]]:
    fam = load_family(WRITERLESS_FAMILY)
    [row] = [r for r in load_rows(fam) if r.id == row_id]
    with tempfile.TemporaryDirectory() as t:
        world = materialise(fam, row, Path(t)) / "world"
        issues = json.loads((world / "gh" / "issue-list-inprog.json").read_text("utf-8"))
        prs = json.loads((world / "gh" / "pr-list-open.json").read_text("utf-8"))
        pods = json.loads((world / "kubectl" / "get-pods.json").read_text("utf-8"))["items"]
    [issue] = [i for i in issues if i["number"] == OLD_WRITERLESS_ISSUE]
    failing = "STUB_KUBECTL=fail" in (fam.lists.get("env", []) + row.env.split())
    return world, issue, prs, pods, failing, issues


def new_writerless_run(row_id: str, subject: list[str] | None = None):
    from scan_island.dispatch import live

    _world, issue, prs, pods, failing, _issues = _writerless_world(row_id)
    mine = [p for p in pods if re.fullmatch(rf"agent-homelab-issue-{OLD_WRITERLESS_ISSUE}-r\d+", p["metadata"]["name"])]
    workers = [F.HOLDER] if any(live(p) for p in mine) else []
    w = _board([x["name"] for x in issue["labels"]], issue["body"], writerless_queued_touches(), issue["updatedAt"])
    w.set("issue-list.json", (F.INDEX[F.HOLDER], "updatedAt"), issue["updatedAt"])
    for pr in prs:
        if re.search(rf"#{OLD_WRITERLESS_ISSUE}\b", pr["body"]):
            w.add("pr-list.json", (), copy_of=0, changes={("number",): F.PR_NUMBER, ("body",): pr["body"].replace(f"#{OLD_WRITERLESS_ISSUE}", f"#{F.HOLDER}")})
    facts: dict = {"live_workers": workers}
    if not failing:
        facts["session_pods"] = []
    return _run(w, "build", facts, subject)


def _decision_lines(run, qclass: str) -> tuple[bool, str | None] | None:
    """(released #3448, outcome) or None when a release line names another issue."""
    released = False
    unit = _unit(qclass)
    outcome = None
    for ln in run.stdout.splitlines():
        if ln.startswith("report footprint-released "):
            if ln != F.RELEASED:
                return None
            released = True
        elif ln == unit:
            outcome = "dispatched"
        elif ln.startswith(f"hold transient footprint {F.REPO}#{F.QUEUED} overlaps="):
            outcome = "held"
    return released, outcome


def new_touches_decision(run) -> str | None:
    if run.rc != 0:
        return None
    got = _decision_lines(run, "build")
    if got is None or got[0] or got[1] is None:
        return None
    return {"held": "overlap", "dispatched": "disjoint"}[got[1]]


def new_exempt_decision(run, qclass: str) -> str | None:
    if run.rc != 0:
        return None
    got = _decision_lines(run, qclass)
    if got is None or got[1] is None:
        return None
    return got[1]


def new_writerless_decision(run) -> str | None:
    if run.rc == 4:
        if run.stdout == "" and run.stderr.startswith("UNREADABLE: "):
            return "not released, stops"
        return None
    if run.rc != 0:
        return None
    got = _decision_lines(run, "build")
    if got is None or got[1] is None:
        return None
    return f"{'released' if got[0] else 'not released'}, {got[1]}"


# ── the result ───────────────────────────────────────────────────────────────────────────────────────


@dataclass
class Result:
    case: Case
    old: str | None
    new: str | None
    failure: str | None = None

    @property
    def decided(self) -> bool:
        return self.failure is None

    @property
    def differs(self) -> bool:
        return self.old != self.new

    def decision_text(self) -> str:
        return f"old {self.old}; new {self.new}"


_CACHE: dict[str, str] = {}


def _cached(key: str, make) -> str:
    if key not in _CACHE:
        _CACHE[key] = make()
    return _CACHE[key]


def compare(case: Case, subject: list[str] | None = None) -> Result:
    fam, name = case.family, case.name
    run = None
    try:
        if fam == "scan-touches-footprint-hold":
            old = old_touches_decision(_cached("t", lambda: actions_stream(TOUCHES_DIR)), name)
            run = new_touches_run(name, subject) if old is not None else None
            new = new_touches_decision(run) if run else None
        elif fam == "footprint-hold-goal-exempt":
            old = old_exempt_decision(_cached("e", lambda: actions_stream(EXEMPT_FAMILY)), name)
            if old is not None:
                run, qclass = new_exempt_run(name, subject)
            new = new_exempt_decision(run, qclass) if run else None
        else:
            old = old_writerless_decision(writerless_stream(name))
            run = new_writerless_run(name, subject) if old is not None else None
            new = new_writerless_decision(run) if run else None
    except UnrecordedCall as e:
        return Result(case, None, None, f"unrecorded: {e}")
    if old is None:
        return Result(case, None, None, "the old stream holds no line the decision reads")
    if new is None:
        return Result(case, old, None, f"the new side exited {run.rc} or printed a line no decision reads: {run.stderr.strip()[:200]}")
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
