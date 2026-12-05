"""The scan's `clause-coverage` replay family as a ruled comparison against the ownership entry (homelab#4179, Goal #4178).

`clause-coverage` (`mode: actions`, one case at the family's root) against `python -m scan_island.scan` (`SCAN-CLAUSE-OWNERSHIP`).
`tests/replay.py`, `tests/compare.py`, `tests/world.py`, `tests/test_scan_ownership.py` are imported, not edited.

The decision is the owner each state gets, computed from each side's own run, never written:
- old: the `<clauses>` of `OUT STATE <id> (#<n>): <k> clause(s) — <clauses>`, or `none` of `OUT LISTED <id> (#<n>): … — none`;
- new: the `<clause|none>` of the stdout line `owner <repo>#900001 <clause|none>`, the state's page row built by `test_scan_ownership.derive`.

A compared case is one BOTH sides decided. Any other new side (exit 3, exit 4, no `owner` line, an unrecorded call) is a
failed comparison no ruling passes.
"""

from __future__ import annotations

import json
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import test_scan_ownership as O
from .compare import parse_rulings as _parse_rulings
from .replay import FIXTURES, run_actions_case
from .world import UnrecordedCall

RULINGS_DIR = Path(__file__).resolve().parent / "comparison"
DIFFERS = "decision differs:"
FAMILY = "clause-coverage"
FAMILY_DIR = FIXTURES / "clause-coverage"
STATES = ["queued", "queued-goal", "in-progress", "review", "review-no-fix", "review-frozen", "blocked", "error", "done"]
FLOOR = 9
ROW_BY_ID = {r.id: r for r in O.ROWS}


@dataclass(frozen=True)
class Case:
    family: str
    name: str


CASES = [Case(FAMILY, s) for s in STATES]


def rulings_file() -> Path:
    return RULINGS_DIR / f"{FAMILY}.rulings"


def load_rulings() -> dict[str, tuple[str, str]]:
    f = rulings_file()
    return _parse_rulings(f.read_text("utf-8"), set(STATES), f.name)


# ── the old side ─────────────────────────────────────────────────────────────────────────────────────

_STATE = re.compile(r"^OUT STATE (\S+) \(#(\d+)\): \d+ clause\(s\) — (.+)$")
_LISTED = re.compile(r"^OUT LISTED (\S+) \(#(\d+)\): no clause owns this by design — (none)$")
_CACHE: dict[str, str] = {}


def old_stream() -> str:
    if "s" not in _CACHE:
        actual, expected = run_actions_case(FAMILY_DIR)
        if actual != expected:
            raise AssertionError("clause-coverage: the adapter's stream is not its expected/actions.txt")
        _CACHE["s"] = actual.decode("utf-8")
    return _CACHE["s"]


def old_lines(stream: str) -> list[tuple[str, int, str]]:
    """(state id, issue number, owners as printed) of every `OUT STATE`/`OUT LISTED` line, in stream order."""
    out = []
    for ln in stream.splitlines():
        m = _STATE.match(ln) or _LISTED.match(ln)
        if m:
            out.append((m[1], int(m[2]), m[3].strip()))
    return out


def old_decision(stream: str, state: str) -> tuple[str, int] | None:
    found = [(o, n) for s, n, o in old_lines(stream) if s == state]
    return found[0] if len(found) == 1 else None


# ── the new side ─────────────────────────────────────────────────────────────────────────────────────


def family_issue(n: int) -> dict:
    [issue] = [i for i in json.loads((FAMILY_DIR / "world" / "gh" / "issue-list.json").read_text("utf-8")) if i["number"] == n]
    return issue


def family_prs() -> list[dict]:
    return json.loads((FAMILY_DIR / "world" / "gh" / "pr-list.json").read_text("utf-8"))


def agent_labels(issue: dict) -> list[str]:
    return sorted(label["name"] for label in issue["labels"] if label["name"].startswith("agent/"))


def new_run(state: str, subject: list[str] | None = None):
    labels, cls, pods, pr_cell = O.ticks(ROW_BY_ID[state].values[1]), ROW_BY_ID[state].values[2], ROW_BY_ID[state].values[3], ROW_BY_ID[state].values[4]
    with tempfile.TemporaryDirectory() as t:
        w, argv = O.derive(labels, cls, pods, pr_cell, Path(t))
        return w.run(list(subject) if subject is not None else argv)


def new_decision(run) -> str | None:
    """None when the new side did not decide: an exit other than 0, or no single `owner` line for the issue."""
    if run.rc != 0:
        return None
    lines = [ln for ln in run.stdout.splitlines() if ln.startswith(f"owner {O.REPO}#{O.ISSUE} ")]
    if len(lines) != 1:
        return None
    return lines[0].split(" ", 2)[2].strip()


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
    state = case.name
    old = old_decision(old_stream(), state)
    if old is None:
        return Result(case, None, None, "the old stream holds no single OUT STATE/OUT LISTED line for the state")
    try:
        run = new_run(state, subject)
    except UnrecordedCall as e:
        return Result(case, old[0], None, f"unrecorded: {e}")
    new = new_decision(run)
    if new is None:
        return Result(case, old[0], None, f"the new side exited {run.rc} or printed no single owner line: {run.stderr.strip()[:200]}")
    return Result(case, old[0], new)


def verdict(result: Result, ruling: tuple[str, str] | None) -> str | None:
    """None when the case passes. A failed comparison never passes; a differing case needs a ruling whose reason starts
    `decision differs:` and states both decisions as computed; a ruling for an equal case fails."""
    if not result.decided:
        return f"failed comparison (no ruling passes it): {result.failure}"
    if not result.differs:
        return None if ruling is None else f"ruling `{ruling[0]}` for a case that does not differ — remove it"
    if ruling is None:
        return f"unruled difference — rule it spec/old/new in {rulings_file().name}: {result.decision_text()}"
    word, reason = ruling
    if not reason.startswith(DIFFERS):
        return f"the decisions differ ({result.decision_text()}) and the ruling's reason does not start `{DIFFERS}`"
    if result.decision_text() not in reason:
        return f"the ruling's reason does not state both decisions as computed: `{result.decision_text()}`"
    return None
