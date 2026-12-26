"""RETRO-GUARD-QUIET (specs/guard.md): a quiet week's two outputs, its push under `outcome=quiet` and the step's exit code.

Standard library only. It starts no program and writes no file: a request goes through the caller's sender, the wait through the
caller's wait, the time comes from the caller's clock. Writing the two outputs is the caller's (the guard command), and it writes
both before it calls `quiet_week`, which pushes; their values are fixed (`QUIET`, `EVIDENCE`), so it needs no return
value to write them. The attempt and its retry are RETRO-BELT's (harvest_belt.py).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

from retro_island.harvest_belt import URL, Send, push_sample


# What the two outputs of a quiet week hold.
QUIET = "true"
EVIDENCE = {"quiet": True}


class QuietWeek(NamedTuple):
    """`quiet` and `evidence` are what the two outputs hold, `rc` the guard step's exit code."""

    quiet: str
    evidence: dict[str, bool]
    rc: int
    attempts: int
    landed: bool


def quiet_week(series: str, *, send: Send, wait: Callable[[int], object], clock: Callable[[], float]) -> QuietWeek:
    """Push `series`' quiet-week sample. The outputs are the same whether it lands; a push that never lands exits 1."""
    attempts, landed = push_sample(f"{URL}{series}/outcome/quiet", send=send, wait=wait, clock=clock)
    return QuietWeek(QUIET, dict(EVIDENCE), 0 if landed else 1, attempts, landed)
