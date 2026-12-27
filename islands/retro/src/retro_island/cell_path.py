"""RETRO-CELL-PATH (specs/cell.md): a cell's one hand-off to the gateway, or a refusal.

Standard library and `retro_island.run_id` only. Writes nothing; the only call it makes is the `handoff` it is given.
"""

from collections.abc import Callable
from dataclasses import dataclass

from retro_island.run_id import task_key


@dataclass(frozen=True)
class CellPath:
    gateway: bool  # the hand-off was made
    task: str | None  # None when refused before any hand-off
    rc: int


def cell_path(stack: str, cell: str, review: bool, run_id: str, handoff: Callable[[str, str], int], series: str | None = None) -> CellPath:
    """`series` names a named series, whose task key carries it; None = the stack's own. Every stack takes the same path."""
    harness, _, model = cell.partition(":")
    if model:
        return CellPath(False, None, 2)
    task = task_key(run_id, series, review)
    return CellPath(True, task, handoff(harness, task))
