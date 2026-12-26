"""The scan's `c4c5-open-pr-link` and `c4c5-pod-liveness` replay families as a ruled comparison against the `c4c5-redispatch` entry (homelab#4290).

Both families (`mode: table`) against `python -m scan_island.scan.clauses.c4c5_redispatch` (`SCAN-CLAUSE-PHANTOM`), run by
`test_scan_c4c5.run_entry` on the recorded world `issue-board`, #3887 standing for the family's issue.
`tests/replay.py`, `tests/compare.py`, `tests/compare_scan_queued.py`, `tests/world.py`, `tests/test_scan_c4c5.py` are imported, not edited.

The decision is computed from each side's own run, never written:
- `c4c5-open-pr-link`: `unit <class>`, `no unit`, or (the new side only) `in review`, the line `report c4c5-in-review` of the first open pull request.
- `c4c5-pod-liveness`: `abandoned` or `not abandoned`.

A compared case is one BOTH sides decided. Any other new side is a failed comparison no ruling passes.
"""

from __future__ import annotations

import json
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import test_scan_c4c5 as C
from .compare import parse_rulings as _parse_rulings
from .compare_scan_queued import old_table_stream
from .replay import FIXTURES, load_family, load_rows, materialise
from .world import UnrecordedCall

RULINGS_DIR = Path(__file__).resolve().parent / "comparison"
DIFFERS = "decision differs:"
FAMILIES = ("c4c5-open-pr-link", "c4c5-pod-liveness")
FLOOR = {"c4c5-open-pr-link": 4, "c4c5-pod-liveness": 2}
LINK_FAMILY = FIXTURES / "c4c5-open-pr-link"
POD_FAMILY = FIXTURES / "c4c5-pod-liveness"
FAMILY_DIR = {"c4c5-open-pr-link": LINK_FAMILY, "c4c5-pod-liveness": POD_FAMILY}
OLD_ISSUE = 100


@dataclass(frozen=True)
class Case:
    family: str
    name: str
    row: str
    issue: int


CASES: dict[str, list[Case]] = {
    "c4c5-open-pr-link": [Case("c4c5-open-pr-link", r, r, OLD_ISSUE) for r in ("bare-mention", "strong-link", "trailer", "no-pr")],
    "c4c5-pod-liveness": [Case("c4c5-pod-liveness", f"both-issues/{n}", "both-issues", n) for n in (100, 101)],
}


def rulings_file(family: str) -> Path:
    return RULINGS_DIR / f"{family}.rulings"


def load_rulings(family: str) -> dict[str, tuple[str, str]]:
    f = rulings_file(family)
    return _parse_rulings(f.read_text("utf-8"), {c.name for c in CASES[family]}, f.name)


# ── the family's world ───────────────────────────────────────────────────────────────────────────────


def world_dir(case: Case, tmp: Path) -> Path:
    fam_dir = FAMILY_DIR[case.family]
    fam = load_family(fam_dir)
    [row] = [r for r in load_rows(fam) if r.id == case.row]
    return materialise(fam, row, tmp) / "world"


def family_issue(case: Case, tmp: Path) -> dict:
    [e] = [i for i in json.loads((world_dir(case, tmp) / "gh" / "issue-list-inprog.json").read_text("utf-8")) if i["number"] == case.issue]
    return e


def has_pod(case: Case, tmp: Path) -> bool:
    items = json.loads((world_dir(case, tmp) / "kubectl" / "get-pods.json").read_text("utf-8"))["items"]
    return any(f"issue-{case.issue}-" in i["metadata"]["name"] for i in items)


# ── the old side ─────────────────────────────────────────────────────────────────────────────────────

_UNIT = re.compile(r"^OUT UNIT c4c5-redispatch\|homelab\|issue-100\|([^|\s]*)$")
_CANDIDATES = re.compile(r"^OUT CANDIDATES: (.*)$")


def old_decision(case: Case, stream: str) -> str | None:
    lines = stream.splitlines()
    if case.family == "c4c5-open-pr-link":
        units = [ln for ln in lines if ln.startswith("OUT UNIT ")]
        if not units:
            return "no unit"
        [m] = [_UNIT.match(u) for u in units[:1]]
        return f"unit {m.group(1)}" if m else None
    for ln in lines:
        m = _CANDIDATES.match(ln)
        if m:
            nums = [] if m.group(1).strip() == "(empty)" else [int(x) for x in re.split(r"[,\s]+", m.group(1).strip()) if x]
            return "abandoned" if case.issue in nums else "not abandoned"
    return None


# ── the new side ─────────────────────────────────────────────────────────────────────────────────────


def new_run(case: Case, subject: list[str] | None = None):
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        issue = family_issue(case, tmp / "a")
        w = C.board([x["name"] for x in issue["labels"]])
        w.set(C.ISSUE_READ, ("body",), issue.get("body", ""))
        w.set(C.ISSUE_READ, ("parent_issue_url",), None)
        if case.family == "c4c5-open-pr-link":
            bodies = json.loads((world_dir(case, tmp / "b") / "gh" / "pr-list-open.json").read_text("utf-8"))
            for k, text in enumerate(bodies):
                w.add("pr-list.json", (), copy_of=0, changes={("number",): 900002 + k, ("body",): text.replace("#100", f"#{C.N}")})
            facts = {"live_workers": [], "session_pods": [], "pr_session_pods": []}
        else:
            facts = {"live_workers": [C.N] if has_pod(case, tmp / "c") else [], "session_pods": [], "pr_session_pods": []}
        if subject is not None:
            return w.run(list(subject))
        return C.run_entry(w, tmp, facts)


_NEW_UNIT = re.compile(rf"^unit c4c5-redispatch\|homelab\|issue-{C.N}\|([^|\s]*) \S+$")


def new_decision(case: Case, run) -> str | None:
    """None when the new side did not decide: an exit other than 0, or standard output that is not one of the two shapes."""
    if run.rc != 0:
        return None
    lines = run.stdout.splitlines()
    if case.family == "c4c5-open-pr-link":
        if not lines:
            return "no unit"
        if len(lines) == 1 and re.fullmatch(rf"report c4c5-in-review {re.escape(C.REPO)}#{C.N} pr=[0-9]+", lines[0]):  # the relabel stage's move (SCAN-CLAUSE-PHANTOM)
            return "in review"
        m = _NEW_UNIT.match(lines[0]) if len(lines) == 1 else None
        return f"unit {m.group(1)}" if m else None
    if not lines:
        return "not abandoned"
    return "abandoned" if len(lines) == 1 and lines[0].startswith("unit c4c5-redispatch|") else None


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


def compare(case: Case, subject: list[str] | None = None) -> Result:
    old = old_decision(case, old_table_stream(FAMILY_DIR[case.family], case.row))
    if old is None:
        return Result(case, None, None, "the old stream holds no line the decision reads")
    try:
        run = new_run(case, subject)
    except UnrecordedCall as e:
        return Result(case, old, None, f"unrecorded: {e}")
    new = new_decision(case, run)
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
