"""RETRO-CELL-RUNID (specs/cell.md): the cell's run id and its task key. Pure; standard library only."""

import re


class RunIdRefused(ValueError):
    """The frozen bundle's run id does not match `r[1-9][0-9]*` as a whole."""


def cell_run_id(bundle_run_id: str | None, counted_run_id: str) -> str:
    """The frozen run id when present (validated), else the counted one."""
    if bundle_run_id is None or bundle_run_id == "":
        return counted_run_id
    if re.fullmatch(r"r[1-9][0-9]*", bundle_run_id) is None:
        raise RunIdRefused(f"invalid frozen run id: {bundle_run_id!r}")
    return bundle_run_id


def task_key(run_id: str, series: str | None, review: bool) -> str:
    """`retro-[<series>-]<run id>[-xrev]`."""
    return "retro-" + (f"{series}-" if series else "") + run_id + ("-xrev" if review else "")
