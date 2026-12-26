"""The labelled LAUNCH-CARD-SPECS-PROCESS cases of "A further root": one per row of the page's table."""

from __future__ import annotations

import allure
import pytest

from conftest import rule
from launch.specs_process import specs_process
from page import table_under
from test_specs_process_cases import CONTEXT, DIGEST, WHEEL, fp_conflict

ROWS = table_under("A further root", page=CONTEXT)
PIN_PATH = "gateway/scripts/lib/snippets.sh"
IMAGE = "ghcr.io/teststuffstash/allure-behavior-snippets-process"
SPECS = {
    "{root: gateway/specs, tests: gateway/tests}": {"root": "gateway/specs", "tests": "gateway/tests"},
    "absent": None,
}
EXTRA = {
    "[{root: islands/scan/specs}, {root: islands/launch/specs}]":
        [{"root": "islands/scan/specs"}, {"root": "islands/launch/specs"}],
    "[{root: islands/launch/specs}]": [{"root": "islands/launch/specs"}],
    "[{root: islands/launch/specs, tests: islands/launch/tests}]":
        [{"root": "islands/launch/specs", "tests": "islands/launch/tests"}],
}
LINK = ("[RULES.md @ v{v}](https://github.com/teststuffstash/allure-behavior-snippets/blob/v{v}/"
        "allure_behavior_snippets/process/RULES.md)\n")


def _read(readme: str, pin: str):
    def read(path: str) -> str:
        if path.endswith("/README.md"):
            head, sep, tail = readme.partition(": ")
            if not sep or head != path:
                pytest.fail(f"read called with {path}, readme cell {readme!r}")
            if tail == "no link":
                return "# specs\n"
            assert tail.startswith("v"), tail
            return LINK.format(v=tail[1:])
        if path == PIN_PATH:
            if pin == "v0.6.5":
                return WHEEL.format(v="0.6.5")
            if pin == "no readable SNIPPETS_WHEEL=":
                raise FileNotFoundError(path)
            pytest.fail(f"read called with the pin file, pin cell {pin!r}")
        pytest.fail(f"read called with {path}")
    return read


@pytest.mark.parametrize("case_id", [pytest.param(r.id, marks=rule("LAUNCH-CARD-SPECS-PROCESS"), id=r.id)
                                     for r in ROWS])
def test_specs_process_extra(case_id: str) -> None:
    row = next(r for r in ROWS if r.id == case_id)
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    assert row["specs_field"] in SPECS and row["extra_specs"] in EXTRA, row.cells
    specs, extra = SPECS[row["specs_field"]], EXTRA[row["extra_specs"]]
    with allure.step(f"when specs is {row['specs_field']}, extraSpecs {row['extra_specs']} and the footprint "
                     f"{row['touches']}"):
        result = specs_process(specs, row["touches"], fp_conflict, _read(row["readme"], row["pin"]),
                               lambda image: DIGEST, extra)
    want = row["specs_process?"]
    expected = "" if want == '"" (no line)' else want
    with allure.step(f"then the switch is {want}"):
        assert result.state == expected
    version = row["version?"]
    with allure.step(f"and the version is {version}"):
        if version == "—":
            assert result.image is None
        else:
            assert result.image == f"{IMAGE}:v{version}@{DIGEST}"
