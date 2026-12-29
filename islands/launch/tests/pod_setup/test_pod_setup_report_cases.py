"""The rows of LAUNCH-SETUP-REPORT — "Who the ride says it is" (11) and "What the ride says it runs on" (4): one case
per row, id = the row's description. Every cell is read from specs/pod-setup.md at collection; what the component
answers validates against `report`, `telemetry` and `annotations` of `pod-setup.schema.json`."""

from __future__ import annotations

from datetime import datetime

import allure
import jsonschema
import pytest
from pod_setup_rows import NOW, RIDE, RUNS_ROWS, SCHEMA, WHO_ROWS, inputs, optional, run

from conftest import rule

STAMPED = "no --task, dispatched at "


def _ride(cell: str) -> tuple[list[str], datetime]:
    """The `ride` cell, as the dispatch's flags and the launcher's clock (`—` = the legend's dispatch)."""
    if cell == "—":
        return list(RIDE), NOW
    if cell.startswith(STAMPED):
        return ["--round", "1", "--recipe", ".agents/fix.yaml"], datetime.fromisoformat(cell.removeprefix(STAMPED))
    flag, value = cell.split(" ", 1)
    return _override(flag, value), NOW


def _override(flag: str, value: str) -> list[str]:
    kept: list[str] = []
    for at in range(0, len(RIDE), 2):
        if RIDE[at] != flag:
            kept += RIDE[at:at + 2]
    return [*kept, flag, value]


def _validate(setup) -> None:
    answer = setup.schema_answer()
    jsonschema.validate({k: answer[k] for k in ("report", "telemetry", "annotations")}, SCHEMA)


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-SETUP-REPORT"), id=i) for i in WHO_ROWS])
def test_who_the_ride_says_it_is(case_id: str) -> None:
    row = WHO_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    flags, now = _ride(row["ride"])
    with allure.step(f"given the dispatch {row['ride']}, base {row['base']}, no_arm {row['no_arm']}"):
        setup = run(inputs(flags=flags, base=row["base"], no_arm=row["no_arm"] == "1"), now=now)
    with allure.step(f"then {row['variable']} is {row['value?']}"):
        assert setup.report.get(row["variable"]) == optional(row["value?"])
    with allure.step("then the answer validates against pod-setup.schema.json"):
        _validate(setup)


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-SETUP-REPORT"), id=i) for i in RUNS_ROWS])
def test_what_the_ride_says_it_runs_on(case_id: str) -> None:
    row = RUNS_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"given the rail {row['rail']}, the harness {row['harness']} and the model {row['model']}"):
        setup = run(inputs(rail=row["rail"], harness=row["harness"], model=row["model"]))
    with allure.step(f"then the rail is {row['rail?']}, the harness {row['harness?']}"):
        assert setup.report["AGENT_RAIL"] == row["rail?"]
        assert setup.report["HARNESS"] == row["harness?"]
    with allure.step(f"then MODEL and the struck-model annotation are {row['model?']}"):
        assert setup.report["MODEL"] == row["model?"]
        assert setup.annotations == {"agent.teststuff.net/struck-model": row["model?"]}
    with allure.step(f"then the telemetry is {row['telemetry?']}"):
        if row["telemetry?"] == "none":
            assert setup.telemetry == {}
        else:
            assert setup.telemetry["OTEL_RESOURCE_ATTRIBUTES"] == row["telemetry?"]
            assert len(setup.telemetry) == 7
    with allure.step("then the answer validates against pod-setup.schema.json"):
        _validate(setup)
