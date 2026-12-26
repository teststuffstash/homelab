"""The rows of LAUNCH-SETUP-TOOLS, -REPORT and -DISK, read from specs/pod-setup.md at collection (rule 1), the cells'
own notations turned into values, and the check that every row has a case and every case a row."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from conftest import SPECS
from launch.pod_setup import PodSetup, SetupInputs, pod_setup
from page import Row, table_under

PAGE = SPECS / "pod-setup.md"
SCHEMA = json.loads((SPECS / "pod-setup.schema.json").read_text(encoding="utf-8"))
NOW = datetime(2026, 12, 24, 0, 0, 0, tzinfo=UTC)
RIDE = ["--task", "issue-42", "--round", "1", "--recipe", ".agents/fix.yaml"]
PROCESS_IMAGE = "ghcr.io/teststuffstash/allure-behavior-snippets-process:v0.6.9@sha256:" + "a" * 64

TOOLS_ROWS = {r.id: r for r in table_under("What every ride has", PAGE)}
PYTHON_ROWS = {r.id: r for r in table_under("The Python package index", PAGE)}
WHO_ROWS = {r.id: r for r in table_under("Who the ride says it is", PAGE)}
RUNS_ROWS = {r.id: r for r in table_under("What the ride says it runs on", PAGE)}
MOUNT_ROWS = {r.id: r for r in table_under("What the pod mounts", PAGE)}
CLONE_ROWS = {r.id: r for r in table_under("Which repos are cloned beside the ride's own", PAGE)}


def inputs(**changes) -> SetupInputs:
    base = {"repo": "homelab", "stack": "platform", "namespace": "homelab", "pod": "agent-homelab-issue-42-r1",
            "base": "master", "rail": "anthropic", "harness": "claude", "model": "claude/sonnet", "flags": RIDE}
    return SetupInputs(**{**base, **changes})


def run(i: SetupInputs, uv: bool | Exception = False, served: bool = False, now: datetime = NOW) -> PodSetup:
    def uv_claim(_ns: str) -> bool:
        if isinstance(uv, Exception):
            raise uv
        return uv

    return pod_setup(i, uv_claim, lambda _image: "sha256:" + "b" * 64 if served else None, lambda: now)


def given(cell: str) -> tuple[list[str], dict[str, str]]:
    """The `given` cell: a flag with its value, or `NAME=value` of a launcher variable (`''` = empty); `—` = none."""
    if cell == "—":
        return [], {}
    if cell.startswith("--"):
        flag, value = cell.split(" ", 1)
        return [flag, value], {}
    name, value = cell.split("=", 1)
    return [], {name: "" if value == "''" else value}


def text(cell: str) -> str:
    """A value cell: `''` = empty, `⏎` = a line break."""
    return "" if cell == "''" else cell.replace("⏎", "\n")


def optional(cell: str) -> str | None:
    """`—` and `absent` = the pod does not have it."""
    return None if cell in ("—", "absent") else text(cell)


def missing_and_extra(rows: dict[str, Row], cases: set[str]) -> tuple[set[str], set[str]]:
    """(rows without a case, cases without a row)."""
    return set(rows) - cases, cases - set(rows)


def assert_row_per_case(rows: dict[str, Row], cases: set[str]) -> None:
    without_case, without_row = missing_and_extra(rows, cases)
    assert not without_case, f"rows without a case: {sorted(without_case)}"
    assert not without_row, f"cases without a row: {sorted(without_row)}"


def case_ids(test) -> set[str]:
    marks = [m for m in test.pytestmark if m.name == "parametrize"]
    return {p.id for p in marks[0].args[1]}
