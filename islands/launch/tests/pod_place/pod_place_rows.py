"""The rows of LAUNCH-PLACE-SIZE, -NODES and -DOCKER, read from specs/pod-place.md at collection (rule 1), the cells'
own notations turned into values, and the check that every row has a case and every case a row."""

from __future__ import annotations

from conftest import SPECS
from page import Row, table_under

PAGE = SPECS / "pod-place.md"
SIZE_ROWS = {r.id: r for r in table_under("A ride's class and what it asks for", PAGE)}
NODE_ROWS = {r.id: r for r in table_under("Which nodes, and which names stay home", PAGE)}
DOCKER_ROWS = {r.id: r for r in table_under("What a Docker ride adds", PAGE)}
KMSG_ROWS = {r.id: r for r in table_under("What the kernel log reader copies", PAGE)}
LARGE_DEFAULT = "nx-01"


def text(cell: str) -> str | None:
    """`—` = none, `''` = the empty text, any other cell as it stands."""
    if cell == "—":
        return None
    return "" if cell == "''" else cell


def yes(cell: str) -> bool:
    return cell == "yes"


def flag(cell: str) -> bool | None:
    """`true` / `false`, `—` = not declared."""
    return None if cell == "—" else cell == "true"


def pairs(cell: str) -> dict[str, str]:
    """`A=x, B=y` → {A: x, B: y}; `—` = none; `''` = the empty text."""
    if cell == "—":
        return {}
    return {k: ("" if v == "''" else v) for k, v in (kv.split("=", 1) for kv in cell.split(", "))}


def parts(cell: str, sep: str = ", ") -> list[str]:
    return [("" if p == "''" else p) for p in cell.split(sep)]


def triple(cell: str) -> tuple[str, str, str] | None:
    """`<request> / <limit> / <memory>`; `—` = none."""
    if cell == "—":
        return None
    request, limit, memory = cell.split(" / ")
    return request, limit, memory


def claim(rows_size: str, enforce: str = "—", profile: str = "—", ride_memory: str = "—") -> dict:
    """The fixer a row's cells describe: rideSize (`—` none, `''` empty), egress.enforce, egress.profile and
    rideMemory (`—` none; else `<container>=<value>` pairs joined by `, `)."""
    fixer: dict = {}
    value = text(rows_size)
    if value is not None:
        fixer["rideSize"] = value
    if ride_memory != "—":
        fixer["rideMemory"] = dict(p.split("=", 1) for p in ride_memory.split(", "))
    egress: dict = {}
    if flag(enforce) is not None:
        egress["enforce"] = flag(enforce)
    if text(profile) is not None:
        egress["profile"] = profile
    if egress:
        fixer["egress"] = egress
    return fixer


def missing_and_extra(rows: dict[str, Row], cases: set[str]) -> tuple[set[str], set[str]]:
    """(rows without a case, cases without a row)."""
    return set(rows) - cases, cases - set(rows)


def assert_row_per_case(rows: dict[str, Row], cases: set[str]) -> None:
    without_case, without_row = missing_and_extra(rows, cases)
    assert not without_case, f"rows without a case: {sorted(without_case)}"
    assert not without_row, f"cases without a row: {sorted(without_row)}"
