"""The rows of LAUNCH-POD-ENV-PULL and LAUNCH-POD-CRED, read from specs/pod.md at collection (rule 1), the
cells' own notations turned into values, and the check that every row has a case and every case a row."""

from __future__ import annotations

from conftest import SPECS
from page import Row, table_under

POD_PAGE = SPECS / "pod.md"
GATEWAY = "http://agent-gateway.agent-egress.svc.cluster.local:8080"
SLOT_ROWS = {r.id: r for r in table_under("The LLM env slot", POD_PAGE)}
PULL_ROWS = {r.id: r for r in table_under("What the pull does before the harness", POD_PAGE)}
CRED_ROWS = {r.id: r for r in table_under("What the pod holds for git and for the model", POD_PAGE)}


def pull_url(cell: str) -> str:
    return cell.replace("<gw>", GATEWAY)


def pairs(cell: str) -> dict[str, str]:
    """`A=x, B=y` → {A: x, B: y}; `—` = none."""
    if cell == "—":
        return {}
    return dict(kv.split("=", 1) for kv in cell.split(", "))


def knob(cell: str) -> dict[str, str]:
    """The AGENT_GIT_BROKER cell: `—` = not set, `''` = set and empty."""
    if cell == "—":
        return {}
    return {"AGENT_GIT_BROKER": "" if cell == "''" else cell}


def missing_and_extra(rows: dict[str, Row], cases: set[str]) -> tuple[set[str], set[str]]:
    """(rows without a case, cases without a row)."""
    return set(rows) - cases, cases - set(rows)


def assert_row_per_case(rows: dict[str, Row], cases: set[str]) -> None:
    without_case, without_row = missing_and_extra(rows, cases)
    assert not without_case, f"rows without a case: {sorted(without_case)}"
    assert not without_row, f"cases without a row: {sorted(without_row)}"
