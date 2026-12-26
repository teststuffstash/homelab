"""The 14 labelled LAUNCH-CARD-FACTS cases of "Which ride has a Docker daemon".

id = the row's description cell; every input cell is read from the page at collection. The row's
`reach` cell is checked against the scan's own predicate (`agents/footprint.sh` `fp_conflict`),
which is also injected into the derivation.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import allure
import pytest

from conftest import REPO, rule
from launch.docker_daemon import docker_daemon
from page import table_under

CONTEXT = Path(__file__).resolve().parent.parent / "specs" / "context.md"
ROWS = table_under("Which ride has a Docker daemon", page=CONTEXT)
CASES = {row.id: row for row in ROWS}


def fp_conflict(touches: str, paths: str) -> bool:
    done = subprocess.run(
        ["bash", "-c", 'source "$1/agents/footprint.sh"; fp_conflict "$2" "$3"', "_", str(REPO), touches, paths],
        capture_output=True, text=True, check=False)
    return done.returncode == 0


def _claim(row) -> dict | None:
    if row["claim_read"] == "fails":
        return None
    assert row["claim_read"] == "answers"
    fixer = {}
    if row["fixer_docker"] != "(not declared)":
        fixer["docker"] = json.loads(row["fixer_docker"])
    if row["docker_paths"] != "(not declared)":
        fixer["dockerPaths"] = json.loads(row["docker_paths"])
    return fixer


@pytest.mark.parametrize("case_id", [pytest.param(row.id, marks=rule("LAUNCH-CARD-FACTS"), id=row.id)
                                      for row in ROWS])
def test_docker_daemon(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    fixer = _claim(row)
    touches = None if row["touches"] in ("(not declared)", "—") else row["touches"]

    with allure.step(f"when the row gives docker={row['docker_flag']}, claim={row['claim_read']}, "
                     f"fixer={row['fixer_docker']}, paths={row['docker_paths']}, task={row['task']}, "
                     f"preflight={row['preflight']} and touches={row['touches']}"):
        result = docker_daemon(row["docker_flag"] == "passed", fixer, row["task"],
                               row["preflight"] == "on", touches, fp_conflict)

    with allure.step(f"then daemon? is {row['daemon?']}"):
        assert result.daemon == (row["daemon?"] == "yes")
    line = row["docker_line?"]
    with allure.step(f"then docker_line? is {line}"):
        if line.startswith("x-line-not-reached: "):
            assert result.line == "x-line-not-reached"
            assert result.paths == tuple(line.removeprefix("x-line-not-reached: ").split(", "))
        else:
            assert result.line == line
            assert result.paths == ()

    reach = row["reach"]
    with allure.step(f"then reach is {reach}"):
        if reach == "—":
            assert (touches is None or fixer is None or not isinstance(fixer.get("dockerPaths"), list)
                    or not any(isinstance(entry, str) for entry in fixer["dockerPaths"]))
        else:
            assert fixer is not None and touches is not None
            entries = [entry for entry in fixer["dockerPaths"] if isinstance(entry, str)]
            assert fp_conflict(touches, ", ".join(entries)) == (reach == "reaches")
