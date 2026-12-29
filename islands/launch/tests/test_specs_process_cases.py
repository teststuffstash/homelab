"""The 6 labelled LAUNCH-CARD-SPECS-PROCESS cases: one per row of "Mounted, unmounted, or nothing".

id = the row's description cell; every input cell is read from the page at collection. `reaches` runs
the scan's own predicate (`agents/footprint.sh` `fp_conflict`) in place.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import allure
import pytest

from conftest import REPO, rule
from launch.specs_process import specs_process
from page import table_under

CONTEXT = Path(__file__).resolve().parent.parent / "specs" / "context.md"
ROWS = table_under("Mounted, unmounted, or nothing", page=CONTEXT)
CASES = {r.id: r for r in ROWS}
PIN_PATH = "gateway/scripts/lib/snippets.sh"
DIGEST = "sha256:" + "a" * 64
FIELD = {"root": "gateway/specs", "tests": "gateway/tests"}
FIELD_CELL = "{root: gateway/specs, tests: gateway/tests}"
TOUCHES = {
    "reaches": "gateway/specs/endpoints/sessions.md, gateway/src/gateway/app.py",
    "does not reach": "gateway/src/gateway/app.py",
    "—": "gateway/src/gateway/app.py",
}
WHEEL = ("SNIPPETS_WHEEL=https://github.com/teststuffstash/allure-behavior-snippets/releases/download/"
         "v{v}/allure_behavior_snippets-{v}-py3-none-any.whl\n")


def fp_conflict(touches: str, roots: str) -> bool:
    done = subprocess.run(
        ["bash", "-c", 'source "$1/agents/footprint.sh"; fp_conflict "$2" "$3"', "_", str(REPO), touches, roots],
        capture_output=True, text=True, check=False)
    return done.returncode == 0


def _read_pin(cell: str):
    def read(path: str) -> str:
        if cell == "—":
            pytest.fail(f"read_pin called ({path}) though the footprint does not reach")
        if cell == "no readable SNIPPETS_WHEEL=":
            raise FileNotFoundError(path)
        if path != PIN_PATH:
            pytest.fail(f"read_pin called with {path}, want {PIN_PATH}")
        if cell == "a file with no SNIPPETS_WHEEL= line":
            return "# the pin file\nSNIPPETS_VERSION=0.6.5\n"
        if cell == "v0.6.5, image published":
            return WHEEL.format(v="0.6.5")
        assert cell == "a version with no published image", cell
        return WHEEL.format(v="0.0.0-unpublished")
    return read


def _manifest(image: str) -> str | None:
    return DIGEST if image == "ghcr.io/teststuffstash/allure-behavior-snippets-process:v0.6.5" else None


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-CARD-SPECS-PROCESS"), id=i) for i in CASES])
def test_specs_process(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    cell = row["specs_field"]
    specs = None if cell == "absent" else dict(FIELD)
    assert cell in ("absent", "the same", FIELD_CELL)
    with allure.step(f"when specs is {cell}, the footprint {row['touches']} and the pin is {row['pin']}"):
        result = specs_process(specs, TOUCHES[row["touches"]], fp_conflict, _read_pin(row["pin"]), _manifest)
    want = row["specs_process?"]
    expected = "" if want == '"" (no line)' else want
    with allure.step(f"then the switch is {want}"):
        assert result.state == expected
        if expected == "mounted":
            assert result.image == f"ghcr.io/teststuffstash/allure-behavior-snippets-process:v0.6.5@{DIGEST}"
        else:
            assert result.image is None
