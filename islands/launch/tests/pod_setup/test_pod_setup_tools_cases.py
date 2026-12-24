"""The rows of LAUNCH-SETUP-TOOLS — "What every ride has" (22) and "The Python package index" (4): one case per row,
id = the row's description. Every cell is read from specs/pod-setup.md at collection; what the component answers
validates against `tools` of `pod-setup.schema.json`."""

from __future__ import annotations

import allure
import jsonschema
import pytest
from pod_setup_rows import PYTHON_ROWS, SCHEMA, TOOLS_ROWS, given, inputs, optional, run, text

from conftest import rule


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-SETUP-TOOLS"), id=i) for i in TOOLS_ROWS])
def test_what_every_ride_has(case_id: str) -> None:
    row = TOOLS_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    flags, knobs = given(row["given"])
    with allure.step(f"given a ride with {row['given']}"):
        setup = run(inputs(flags=[*inputs().flags, *flags], knobs=knobs))
    with allure.step(f"then {row['variable']} is {row['value?']}"):
        assert setup.tools[row["variable"]] == text(row["value?"])
    with allure.step("then the tools validate against pod-setup.schema.json"):
        jsonschema.validate(setup.schema_answer()["tools"], SCHEMA["properties"]["tools"])


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-SETUP-TOOLS"), id=i) for i in PYTHON_ROWS])
def test_the_python_package_index(case_id: str) -> None:
    row = PYTHON_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    profile = None if row["profile"] == "—" else row["profile"]
    knobs = {} if row["cache"] == "—" else {"AGENT_PYPI_CACHE_URL": row["cache"]}
    with allure.step(f"given a ride of the profile {row['profile']} and the cache {row['cache']}"):
        setup = run(inputs(egress_profile=profile, knobs=knobs))
    for name in ("UV_DEFAULT_INDEX", "PIP_INDEX_URL", "PIP_TRUSTED_HOST", "UV_FROZEN"):
        with allure.step(f"then {name} is {row[name + '?']}"):
            assert setup.tools.get(name) == optional(row[name + "?"])
    with allure.step("then the tools validate against pod-setup.schema.json"):
        jsonschema.validate(setup.schema_answer()["tools"], SCHEMA["properties"]["tools"])
