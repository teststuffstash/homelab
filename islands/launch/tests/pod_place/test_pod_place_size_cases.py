"""The rows of LAUNCH-PLACE-SIZE "A ride's class and what it asks for" — one case per row, id = the row's description."""

from __future__ import annotations

import json

import allure
import jsonschema
import pytest
from pod_place_rows import SIZE_ROWS, claim, parts, text, triple, yes

from conftest import SPECS, rule
from launch.pod_place import pod_place

SCHEMA = json.loads((SPECS / "pod-place.schema.json").read_text(encoding="utf-8"))


def _asks(resources: dict) -> tuple[str, str, str]:
    assert resources["requests"]["memory"] == resources["limits"]["memory"], "a memory request is the memory limit"
    return resources["requests"]["cpu"], resources["limits"]["cpu"], resources["requests"]["memory"]


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PLACE-SIZE"), id=i) for i in SIZE_ROWS])
def test_a_rides_class_and_what_it_asks_for(case_id: str) -> None:
    row = SIZE_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"given --size {row['--size']}, rideSize {row['rideSize']}, docker {row['docker']}"):
        place = pod_place(text(row["--size"]), claim(row["rideSize"], ride_memory=row["rideMemory"]), "claude",
                          yes(row["docker"]))
    with allure.step(f"then the class is {row['class?']}"):
        assert place.size == row["class?"]
    with allure.step(f"then the agent asks for {row['agent?']}"):
        assert _asks(place.resources["agent"]) == triple(row["agent?"])
    with allure.step(f"then the dind container asks for {row['dind?']}"):
        dind = triple(row["dind?"])
        assert (_asks(place.resources["dind"]) if "dind" in place.resources else None) == dind
        assert ("dind" in place.resources) == yes(row["docker"])
    with allure.step("then the lines printed are " + row["lines?"]):
        assert list(place.lines) == parts(row["lines?"], " + ")
    with allure.step("then the answer validates against pod-place.schema.json"):
        answer = place.schema()
        jsonschema.validate({k: answer[k] for k in ("size", "resources", "lines")}, SCHEMA)
