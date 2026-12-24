"""RETRO-HARVEST-PARTIAL (specs/harvest.md): stage each leg's report under its file name and name the dead cell.

Standard library only. The caller reads the ride logs (a log that was never written is None) and makes the directory;
a report is what the floor says (`report_floor`), a leg's name is what the naming says (`harvest_name`).
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from retro_island.harvest_name import Leg, name_legs, report_file_name
from retro_island.report_floor import is_reason, report_floor


class Staged(NamedTuple):
    """The staged files' names in leg order, and the served value of the dead cell of a harvest that goes on."""

    files: tuple[str, ...]
    dead_cell: str | None

    @property
    def failed(self) -> bool:
        """No leg gave a report."""
        return not self.files

    @property
    def note(self) -> str | None:
        """The PR body's note on the dead cell, or None."""
        if self.dead_cell is None:
            return None
        return f"⚠ **PARTIAL RUN — no report from: {self.dead_cell}.** Read this as one cell's view, not the cross-checked pair."


def stage_reports(leg_a: Leg, leg_b: Leg | None, *, prepared_at: str, series: str, run_id: str, directory: Path) -> Staged:
    """Write each leg's report, and nothing else, into `directory`: A then B. No leg B as in `name_legs`."""
    files: list[str] = []
    dead: list[str] = []
    for leg, named in zip((leg_a, leg_b), name_legs(leg_a, leg_b)):
        if named is None:
            continue
        report = None if leg.log is None else report_floor(leg.log, "log")
        if report is None or is_reason(report):
            dead.append(named.served)
            continue
        name = report_file_name(prepared_at, series, run_id, named.slug)
        if Path(name).name != name:
            raise ValueError(f"a report's file name must not hold a path: {name!r}")
        with open(directory / name, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
            f.write(report)
        files.append(name)
    return Staged(tuple(files), dead[0] if files and dead else None)
