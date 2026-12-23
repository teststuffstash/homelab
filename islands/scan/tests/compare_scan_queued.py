"""The scan's queued and walk replay families as a ruled comparison (homelab#4135, Goal #4133).

`queued-body-tsv` (`mode: table`, rows `block-authored`, `legacy-line`, `block-malformed`) and `queued-derivation`
(`mode: actions`, the directory `no-agent-fix`) against `python -m scan_island.scan.clauses.queued_dispatch`;
`scan-lane-walk` (`mode: table`, four rows) against `python -m scan_island.scan.walk`.
`tests/replay.py`, `tests/compare.py`, `tests/world.py`, `tests/test_scan_queued.py`, `tests/test_scan_walk.py` are imported, not edited.

The decision is computed from each side's own run, never written:
- `queued-body-tsv`: `unit <class> <base>`, `fail-closed`, or (new only) `no line`.
- `queued-derivation`: `queued` / `not queued`.
- `scan-lane-walk`: the winners in order, each `<clause> <item>`.

A compared case is one BOTH sides decided. Any other new side is a failed comparison no ruling passes.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import test_scan_queued as Q
from . import test_scan_walk as W
from .compare import parse_rulings as _parse_rulings
from .page import table
from .replay import FIXTURES, compose_actions, load_family, load_rows, run_actions_case, run_row
from .world import UnrecordedCall, World

RULINGS_DIR = Path(__file__).resolve().parent / "comparison"
DIFFERS = "decision differs:"
FAMILIES = ("queued-body-tsv", "queued-derivation", "scan-lane-walk")
FLOOR = {"queued-body-tsv": 3, "queued-derivation": 1, "scan-lane-walk": 4}
BODY_FAMILY = FIXTURES / "queued-body-tsv"
DERIVATION_FAMILY = FIXTURES / "queued-derivation"
DERIVATION_DIR = DERIVATION_FAMILY / "no-agent-fix"
WALK_FAMILY = FIXTURES / "scan-lane-walk"
WALK_QUESTION = "What does a pass dispatch?"
WALK_ENTRY = [sys.executable, "-m", "scan_island.scan.walk"]
OLD_ITEMS = {"pr-500": "pr-3448", "issue-600": "issue-3461"}
CASE_NAMES = {
    "queued-body-tsv": ["block-authored", "legacy-line", "block-malformed"],
    "queued-derivation": ["no-agent-fix"],
    "scan-lane-walk": ["two-lanes", "aged", "not-yet", "probe-unreadable"],
}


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


# ── the old side ─────────────────────────────────────────────────────────────────────────────────────


def old_table_stream(family_dir: Path, row_id: str) -> str:
    fam = load_family(family_dir)
    [row] = [r for r in load_rows(fam) if r.id == row_id]
    with tempfile.TemporaryDirectory() as t:
        clause = Path(t) / "clause.sh"
        clause.write_text(compose_actions(fam), "utf-8")
        actual, expected = run_row(fam, row, ["bash", str(clause)])
    if actual != expected:
        raise AssertionError(f"{family_dir.name}/{row_id}: the adapter's stream is not the row's expected")
    return actual.decode("utf-8")


def derivation_stream() -> str:
    actual, expected = run_actions_case(DERIVATION_DIR)
    if actual != expected:
        raise AssertionError("queued-derivation/no-agent-fix: the adapter's stream is not its expected/actions.txt")
    return actual.decode("utf-8")


def old_body_decision(stream: str) -> str | None:
    outs = [ln[4:] for ln in stream.splitlines() if ln.startswith("OUT ")]
    if len(outs) != 1:
        return None
    f = outs[0].split("\t")
    if len(f) < 8:
        return None
    return "fail-closed" if f[2] == "!" else f"unit {f[5]} {f[7]}"


_QUEUED = re.compile(r"^(?:OUT )?RESULT queued=\[([^\]]*)\]")


def old_derivation_decision(stream: str) -> str | None:
    for ln in stream.splitlines():
        m = _QUEUED.match(ln)
        if m:
            return "queued" if m.group(1).strip() else "not queued"
    return None


_LANE = re.compile(r"^OUT   lane \S+@\S+: \d+ units, walk → ([^|]+)\|([^|\s]+)")


def old_walk_decision(stream: str) -> str | None:
    wins = [f"{m.group(1)} {OLD_ITEMS.get(m.group(2), m.group(2))}" for m in map(_LANE.match, stream.splitlines()) if m]
    return "; ".join(wins) if wins else None


# ── the new side ─────────────────────────────────────────────────────────────────────────────────────


def _row_input(row_id: str) -> tuple[list[str], str]:
    [e] = json.loads((BODY_FAMILY / "rows" / row_id / "queued.json").read_text("utf-8"))
    return [x["name"] for x in e["labels"]], e["body"]


def _derivation_labels() -> list[str]:
    text = (DERIVATION_DIR / "bridge.sh").read_text("utf-8")
    [raw] = re.findall(r"^openall='(.*)'$", text, re.MULTILINE)
    [e] = json.loads(raw)
    return [x["name"] for x in e["labels"]]


def _entry_run(w: World, subject: list[str] | None):
    if subject is not None:
        return w.run(list(subject))
    with tempfile.TemporaryDirectory() as t:
        return Q.run_entry(w, Path(t))


def new_body_run(row_id: str, subject: list[str] | None = None):
    labels, body = _row_input(row_id)
    w = Q.board(labels)
    w.set(Q.ISSUE_READ, ("body",), body)
    w.set(Q.ISSUE_READ, ("parent_issue_url",), None)
    w.set(Q.ISSUE_READ, ("issue_dependencies_summary", "total_blocked_by"), 0)
    return _entry_run(w, subject)


def new_derivation_run(subject: list[str] | None = None):
    w = Q.board(_derivation_labels())
    w.set(Q.ISSUE_READ, ("parent_issue_url",), None)
    w.set(Q.ISSUE_READ, ("issue_dependencies_summary", "total_blocked_by"), 0)
    return _entry_run(w, subject)


_UNIT = re.compile(rf"^unit queued-dispatch\|homelab\|issue-{Q.N}\|(.*)$")
_HOLD = f"hold fail-closed body-block-malformed {Q.REPO}#{Q.N}"


def new_body_decision(run) -> str | None:
    """None when the new side did not decide (exit not 0)."""
    if run.rc != 0:
        return None
    lines = run.stdout.splitlines()
    for ln in lines:
        m = _UNIT.match(ln)
        if m:
            return f"unit {m.group(1)}"
    return "fail-closed" if _HOLD in lines else "no line"


def new_derivation_decision(run) -> str | None:
    if run.rc != 0:
        return None
    return "queued" if any(_UNIT.match(ln) for ln in run.stdout.splitlines()) else "not queued"


def walk_row(case_id: str) -> dict[str, str]:
    header, rows = table(W.TABLES, WALK_QUESTION)
    [row] = [r for r in rows if r[0] == case_id]
    return dict(zip(header, row, strict=True))


def walk_row_ids() -> list[str]:
    return [r[0] for r in table(W.TABLES, WALK_QUESTION)[1]]


def new_walk_run(case_id: str, subject: list[str] | None = None):
    row = walk_row(case_id)
    w = World(W.WORLD)
    lost = row["lost dispatches"]
    if lost not in ("—", ""):
        body = "<!-- agent-summary -->\n" + "".join(f"- run <!-- agent-event kind=dispatch ts={W.NEWER} -->\n" for _ in range(int(lost)))
        w.set(W.COMMENTS_3448, (0, "body"), body)
    if row["fault"] != "—":
        w.fault(W.EVENTS_3461, "fail", occurrence=None)
    units_text = W.decode_units(row["units, in input order (clause item → base)"])
    with tempfile.TemporaryDirectory() as t:
        units = Path(t) / "units.txt"
        units.write_text(units_text, "utf-8")
        argv = list(subject) if subject is not None else ["sh", "-c", 'exec "$@" < "$UNITS"', "sh", *WALK_ENTRY, W.REPO, "--default-branch", "master"]
        return w.run(argv, env={"UNITS": str(units)}), units_text


def new_walk_decision(run, units_text: str) -> str | None:
    if run.rc != 0:
        return None
    items = {}
    for ln in units_text.splitlines():
        clause, item, _base = ln.split(" ", 2)
        items[(clause, item.rsplit("-", 1)[1])] = item
    wins = []
    for ln in run.stdout.splitlines():
        if ln.startswith("ring "):  # a `ring` line is no decision of its own (SCAN-LANE-WALK)
            continue
        m = re.fullmatch(r"spawn (\S+) \S+#(\d+) base=\S+", ln)
        if not m or (m[1], m[2]) not in items:
            return None
        wins.append(f"{m[1]} {items[(m[1], m[2])]}")
    return "; ".join(wins) if wins else "no spawn"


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
        return f"old: {self.old}; new: {self.new}"


_CACHE: dict[str, str] = {}


def compare(case: Case, subject: list[str] | None = None) -> Result:
    fam, name = case.family, case.name
    try:
        if fam == "queued-body-tsv":
            old = old_body_decision(old_table_stream(BODY_FAMILY, name))
            run = new_body_run(name, subject) if old is not None else None
            new = new_body_decision(run) if run else None
        elif fam == "queued-derivation":
            if "d" not in _CACHE:
                _CACHE["d"] = derivation_stream()
            old = old_derivation_decision(_CACHE["d"])
            run = new_derivation_run(subject) if old is not None else None
            new = new_derivation_decision(run) if run else None
        else:
            old = old_walk_decision(old_table_stream(WALK_FAMILY, name))
            run, units_text = new_walk_run(name, subject) if old is not None else (None, "")
            new = new_walk_decision(run, units_text) if run else None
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
