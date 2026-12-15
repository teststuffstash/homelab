"""The scan's `cr-merge-conflict-deadlock` replay family as a ruled comparison against the two pull request entries (`SCAN-CLAUSE-PR`).

The family holds one case directory per clause of the old member: `merge-conflict-side` runs its `merge-conflict` gate and is compared
with `python -m scan_island.scan.prs.merge_conflict`, `changes-requested-side` runs its `changes-requested` gate and is compared with
`python -m scan_island.scan.prs.changes_requested` (`SIDES`). A case is one pull request of a directory's list.

Old: the directory (`mode: actions`) replayed through the adapter (`replay.run_actions_case`), read by the decision reader of its side's
own comparison (`compare_scan_pr_merge_conflict.old_decision`, `compare_scan_pr_changes_requested.old_decision`).
New: the side's entry as `<owner/repo> --facts <file>`, run by `World.run` (`WORKER_AUTHOR` scrubbed) on the recorded world `pr-board` with
the case's one pull request lifted onto it by the `changes-requested` comparison's `lift`: the list entry carries the case's number, review
decision, head, author and labels, the commit and review probe and the pull-commits read the commits and reviews of the case's PR view (none
where the directory holds no view of it), the last-edited read the directory's `api-graphql.json` answer, the pull read the body of the
case's list entry (null where it holds none) and the comments read the view's comments. The facts file names no live worker and no item
session. The lifted list entry keeps #3557's recorded `headRefOid` and `reviews`: no view of the family holds a comment, so neither entry
finds a `state-fp:` marker and the `merge-conflict` entry's currency gate reads neither (a test asserts the comments are empty).
`tests/compare_scan_pr_changes_requested.py` and `tests/compare_scan_pr_merge_conflict.py` are imported, not edited.

The decision is computed from each side's own run, never written. A compared case is one BOTH sides decided.
"""

from __future__ import annotations

import json
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from . import compare_scan_pr_changes_requested as cr
from . import compare_scan_pr_merge_conflict as mc
from .compare import parse_rulings as _parse_rulings
from .compare_scan_pr_changes_requested import DIFFERS, NO_ONE, NotLifted, Result
from .replay import FIXTURES, ReplayRed, run_actions_case
from .world import UnrecordedCall

RULINGS_DIR = Path(__file__).resolve().parent / "comparison"
FAMILY = FIXTURES / "cr-merge-conflict-deadlock"
SIDES = {"merge-conflict-side": mc, "changes-requested-side": cr}
DIRECTORIES = tuple(SIDES)
FLOOR = 7
RULINGS_NAME = "cr-merge-conflict-deadlock.rulings"


@dataclass(frozen=True)
class Case:
    directory: str
    number: int

    @property
    def name(self) -> str:
        return f"{self.directory}/{self.number}"

    @property
    def dir(self) -> Path:
        return FAMILY / self.directory


def _pr_list(directory: str) -> list[dict]:
    return json.loads((FAMILY / directory / "world" / "gh" / "pr-list.json").read_text("utf-8"))


def family_cases() -> list[Case]:
    return [Case(d, e["number"]) for d in DIRECTORIES for e in _pr_list(d)]


CASES = family_cases()


def rulings_file() -> Path:
    return RULINGS_DIR / RULINGS_NAME


def load_rulings() -> dict[str, tuple[str, str]]:
    f = rulings_file()
    return _parse_rulings(f.read_text("utf-8"), {c.name for c in CASES}, f.name)


def old_stream(case: Case) -> tuple[bytes, bytes]:
    return run_actions_case(case.dir)


def new_run(case: Case, tmp: Path, subject: Sequence[str] | None = None):
    facts = tmp / "facts.json"
    facts.write_text(json.dumps(NO_ONE))
    return cr.lift(case, tmp).run([*(subject or SIDES[case.directory].NEW), "--facts", str(facts)], scrub=("WORKER_AUTHOR",))


def compare(case: Case, subject: Sequence[str] | None = None) -> Result:
    side = SIDES[case.directory]
    try:
        stream, expected = old_stream(case)
    except ReplayRed as e:
        return Result(case, None, None, f"the old member did not replay: {e}")
    if stream != expected:
        return Result(case, None, None, "the old member's stream is not its expected/actions.txt")
    old = side.old_decision(case, stream)
    if old is None:
        return Result(case, None, None, "the old stream holds no decision")
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        try:
            run = new_run(case, tmp, subject)
        except (NotLifted, UnrecordedCall) as e:
            return Result(case, old, None, f"not lifted or unrecorded: {e}")
    new = side.new_decision(case, run)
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
        return f"unruled difference — rule it spec/old/new in {RULINGS_NAME}: {result.decision_text()}"
    _, reason = ruling
    if not reason.startswith(DIFFERS):
        return f"the decisions differ ({result.decision_text()}) and the ruling's reason does not start `{DIFFERS}`"
    if result.decision_text() not in reason:
        return f"the ruling's reason does not state both decisions as computed: `{result.decision_text()}`"
    return None
