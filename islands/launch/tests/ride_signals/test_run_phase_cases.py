"""The labelled LAUNCH-OUTCOME-PHASES cases (homelab#5128): one per row of "What each close publishes".
id = the row's description; the cells are read from the page at collection.
"""

from __future__ import annotations

import re
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.run_phase import Push, RunPhase
from page import Row, table_under

OUTCOME = Path(__file__).resolve().parents[2] / "specs" / "outcome.md"
ROWS = table_under("What each close publishes", page=OUTCOME)
CASES = {r.id: r for r in ROWS}
# the world `launcher-vars`
REPO, ROUND, PGW = "openrouter-operator", 2, "http://pushgateway.test"


def closes_of(row: Row) -> list[tuple[str, int]]:
    return [(m[1], int(m[2])) for part in row["closes"].split(", ") if (m := re.fullmatch(r"(\S+) at (\d+) s", part))]


def pushgateway_of(row: Row) -> str:
    return "" if row["gateway"] == "off" else PGW


def play(row: Row) -> tuple[list[Push], list[str], RunPhase]:
    clock = [0]
    pushes: list[Push] = []
    lines: list[str] = []

    def send(p: Push) -> None:
        pushes.append(p)
        if row["gateway"] == "refuses":
            raise OSError("connection refused")

    run = RunPhase(now=lambda: clock[0], send=send, say=lines.append, repo=REPO, task=row["task"],
                   round=ROUND, pushgateway=pushgateway_of(row))
    for phase, at in closes_of(row):
        clock[0] = at
        run.close(phase)
    return pushes, lines, run


def samples(push: Push) -> str:
    return ", ".join(f"{m[1]} {m[2]}" for ln in push.body.splitlines() if (m := re.fullmatch(r'\S+\{phase="(\S+)"\} (\d+)', ln)))


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-OUTCOME-PHASES"), id=i) for i in CASES])
def test_phases(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"when the phases close: {row['closes']}"):
        pushes, lines, _ = play(row)
    with allure.step("then the pushes and the warning lines are the row's"):
        assert len(lines) == int(row["lines?"])
        if row["pushes?"] == "none":
            assert pushes == [] and row["group?"] == "—"
            return
        assert " / ".join(samples(p) for p in pushes) == row["pushes?"]
        for p in pushes:
            assert p.url == f"{PGW}/metrics/job/agent_run_phase/project/{REPO}/{row['group?']}/round/{ROUND}/role/worker"
            assert p.timeout == 5
