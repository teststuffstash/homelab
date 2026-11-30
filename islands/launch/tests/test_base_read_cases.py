"""The 3 labelled LAUNCH-PREFLIGHT-BODY cases (homelab#3963): one per row of "The `Base:` read".

id = the row's description cell; `arm?`, `meter?` and `rc?` are read from the page at collection.
The `body` cell is prose: the case with the row's id sets up the body it describes. The injected
parser call runs the shared parser in the checkout, in place.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.base_read import BaseRead, Refusal, read_base
from page import table_under

HERE = Path(__file__).resolve().parent
DISPATCH = HERE.parent / "specs" / "dispatch.md"
PARSER = HERE.parent.parent.parent / "agents" / "issue_body.py"
REF = "teststuffstash/homelab#1460"
ROWS = table_under("The `Base:` read", page=DISPATCH)
CASES = {r.id: r for r in ROWS}

BODIES = {
    "block-authored": "---\nBase: goal/12-slug\n---\n\nFix it.\n",
    "legacy-line": "Fix it.\n\nBase: goal/12-slug\n",
    "block-malformed": "---\nBase: goal/12-slug\nNope: x\n---\n\nFix it.\n",
}


def parse_in_place(key: str, ref: str, body: str) -> tuple[int, str, str]:
    p = subprocess.run(["python3", str(PARSER), "get", key, "--ref", ref], input=body,
                       capture_output=True, text=True, check=False)
    return p.returncode, p.stdout, p.stderr


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-BODY"), id=i) for i in CASES])
def test_base_read(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    body = BODIES[case_id]
    with allure.step(f"when the launcher reads Base: from {row['body']} on {REF}"):
        result = read_base(REF, body, parse_in_place)
    with allure.step(f"then exit {row['rc?']}"):
        assert (result.rc if isinstance(result, Refusal) else 0) == int(row["rc?"])
    with allure.step(f"then arm {row['arm?']}"):
        if row["arm?"] == "—":
            assert isinstance(result, Refusal)
        else:
            assert isinstance(result, BaseRead) and result.arm == (row["arm?"] == "armed")
    with allure.step(f"then meter {row['meter?']}"):
        if row["meter?"] == "—":
            assert isinstance(result, Refusal)
        else:
            assert isinstance(result, BaseRead)
            assert result.meter == ([] if row["meter?"] == "none" else [row["meter?"].strip("`")])
    if isinstance(result, Refusal):
        with allure.step("then stderr starts PREFLIGHT REFUSED: malformed machine block"):
            assert result.stderr.startswith(f"PREFLIGHT REFUSED: malformed machine block on {REF}")
            assert "\n" not in result.stderr
