"""RETRO-GUARD-LEDGER (specs/guard.md): the exit code of the guard's own `prepare` → the guard step's decision.

Pure: no program started, no network read, no file written. The floor on the window's ledger tasks is
`prepare`'s (`prepare.py`), not repeated here.
"""

from __future__ import annotations

from dataclasses import dataclass

from retro_island.guard_expr import FAIL, FIRE, QUIET


@dataclass(frozen=True)
class Decision:
    verdict: int  # 0 FIRE / 3 QUIET / 1 FAIL
    quiet: bool | None  # the `quiet` output; None = this decision writes none
    rc: int | None  # the guard STEP's exit code; None on a quiet week, which RETRO-GUARD-QUIET decides


def decide(prepare_exit: int) -> Decision:
    """The decision for `prepare`'s exit code; every code but 0 and 3 is a failed run."""
    if prepare_exit == FIRE:
        return Decision(FIRE, False, 0)
    if prepare_exit == QUIET:
        return Decision(QUIET, None, None)
    return Decision(FAIL, None, 1)
