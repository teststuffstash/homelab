"""RETRO-CELL-PATH (specs/cell.md): which path a cell rides — the gateway hand-off, the old proxy, or a refusal.

Standard library and `retro_island.run_id` only. Writes nothing; the only call it makes is the `handoff` it is given.
"""

from collections.abc import Callable
from dataclasses import dataclass

from retro_island.run_id import task_key

TRANSITION_MODEL = {"claude": "opus", "goose": "deepseek/deepseek-v4-pro"}
FALLBACK_EXIT = 75


@dataclass(frozen=True)
class CellPath:
    gateway: bool  # the gateway hand-off was made
    old_proxy: tuple[str, str] | None  # (harness, model) the cell rides on the old proxy next
    task: str | None  # None when refused before any hand-off
    rc: int


def cell_path(stack: str, cell: str, review: bool, run_id: str, handoff: Callable[[str, str], int], series: str | None = None) -> CellPath:
    """`series` names a named series, whose task key carries it; None = the stack's own."""
    harness, _, model = cell.partition(":")
    task = task_key(run_id, series, review)
    if stack == "platform":
        if model:
            return CellPath(False, None, None, 2)
        rc = handoff(harness, task)
        if rc != FALLBACK_EXIT:
            return CellPath(True, None, task, rc)
        if harness not in TRANSITION_MODEL:
            return CellPath(True, None, task, 2)
        return CellPath(True, (harness, TRANSITION_MODEL[harness]), task, 0)
    if not model:
        model = TRANSITION_MODEL.get(harness, "")
    if not model:
        return CellPath(False, None, None, 2)
    return CellPath(False, (harness, model), task, 0)
