"""The `c9-rearm` replay family as a comparison (goal #3878 child 4; the mechanism of tests/compare.py, one more family).

`compare.py` is not edited: the family is one more `Spec` over the same lift, the same streams and the same rulings
grammar. Old: the C9 block run through the replay adapter. New: the tick `scan_island.review_reflex <owner/repo>` over
the recorded world `pr-board`, on the row's open list lifted onto it. The floor is here: a comparison in which fewer
rows than the family holds produced a stream on both sides compared nothing it can claim.
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
from pathlib import Path

from .compare import SPECS as BASE_SPECS
from .compare import NotLiftable, Outcome, Spec, call_lines, lift_row, old_stream
from .old_subjects_reflex import C9_REARM_DIR, old_rearm
from .replay import ReplayRed, Row, build_stream, load_rows
from .world import WORLDS, UnrecordedCall

REPO = "teststuffstash/sleep-iac"  # c9-rearm/bridge.sh: slug
FLOOR = 3  # the family's rows: worker-unarmed, major-not-armed, awaiting-human-not-armed

SPEC = Spec(
    "c9-rearm",
    C9_REARM_DIR,
    "pr-board",
    lambda fam, row: REPO,
    old_rearm,
    lambda fam, row: [sys.executable, "-m", "scan_island.review_reflex", REPO],
)
assert "c9-rearm" not in BASE_SPECS  # a family compare.py already compares is not compared twice


def rows() -> list[Row]:
    return load_rows(SPEC.family)


def ran_on_both_sides(outcomes: list[Outcome]) -> int:
    """How many rows produced a stream on both sides (a not-liftable row produced none on the new side)."""
    return sum(1 for o in outcomes if o.reason is None and o.new is not None and o.old)


def floor_verdict(outcomes: list[Outcome]) -> str | None:
    n = ran_on_both_sides(outcomes)
    return None if n >= FLOOR else f"only {n} of the family's rows produced a stream on both sides; the floor is {FLOOR}"


def _serve_pulls(lifted, fam_world: Path, repo: str) -> None:
    """The draft read of every pull request of the family's open list (`api repos/<repo>/pulls/<n>`): the family's `gh pr list`
    answer carries `isDraft`, a field outside the recorded list read's `--json` list, so the lift drops it. The recorded pull
    answer, its `number` and `draft` the family element's, is served for the read the component makes of that pull request."""
    recorded = json.loads((WORLDS / "pr-board" / "api.pulls.3147.json").read_text("utf-8"))
    for element in json.loads((fam_world / "gh" / "pr-list.json").read_text("utf-8")):
        body = copy.deepcopy(recorded)
        body["number"], body["draft"] = element["number"], element["isDraft"]
        name = f"lifted.pull.{element['number']}.json"
        (lifted.dir / name).write_text(json.dumps(body, ensure_ascii=False) + "\n", "utf-8")
        lifted.world.provenance["reads"].append({"argv": ["api", f"repos/{repo}/pulls/{element['number']}"], "file": name, "auth": "token"})


def new_stream(row: Row) -> tuple[bytes | None, str | None]:
    fam = SPEC.family
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        try:
            lifted = lift_row(SPEC, fam, row, tmp)
            _serve_pulls(lifted, lifted.family, REPO)
        except (NotLiftable, ReplayRed) as e:
            return None, f"not liftable: {e}"
        try:
            run = lifted.world.run(SPEC.new(fam, row), env=lifted.env)
        except UnrecordedCall as e:
            return None, f"unrecorded: {e}"
        calls = call_lines(run.argvs, tmp)
        return build_stream(fam, calls, run.stdout.encode(), run.stderr.encode(), run.rc, tmp), None


def compare(row: Row) -> Outcome:
    new, reason = new_stream(row)
    return Outcome(old_stream(SPEC, row), new, reason)


__all__ = ["SPEC", "compare", "rows", "floor_verdict", "ran_on_both_sides"]
