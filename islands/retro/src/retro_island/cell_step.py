"""RETRO-CELL-SELFCHECK (specs/cell.md): the cell step's phase, from the ride's exit code and its own log.

Starts nothing but the `ride` it is given; writes nothing.
"""

from __future__ import annotations

from dataclasses import dataclass

from retro_island.report_floor import is_reason, report_floor


@dataclass(frozen=True)
class CellStep:
    phase: str
    rode: bool
    reason: str | None


def cell_step(cell: str, ride) -> CellStep:
    """`ride()` returns `(exit code, ride log text)`; it is called once, and not at all for an empty `cell`."""
    if cell == "":
        return CellStep("Succeeded", False, None)
    rc, log = ride()
    if rc != 0:
        return CellStep("Failed", True, None)
    result = report_floor(log, "log")
    if is_reason(result):
        return CellStep("Failed", True, result)
    return CellStep("Succeeded", True, None)
