"""The 4 labelled LAUNCH-BUNDLE-DELIVERY cases: one per row of "How the bundle arrives"."""

from __future__ import annotations

from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.delivery import deliver
from page import table_under

CONTEXT = Path(__file__).resolve().parent.parent / "specs" / "context.md"
ROWS = table_under("How the bundle arrives", page=CONTEXT)
CASES = {r.id: r for r in ROWS}

FIX_INDEX = ["index.txt  OK", "issue.md  OK", "pr.md  OK", "reviews.md  OK",
             "arbitration.md  MISSING  no ARBITRATE comment", "ci-failure.md  MISSING  no failing check"]
REFUSED_INDEX = ("index.txt  OK", "issue.md  OK",
                 "pr.md  MISSING  argv fallback (ConfigMap create refused)",
                 "reviews.md  MISSING  argv fallback (ConfigMap create refused)",
                 "arbitration.md  MISSING  no ARBITRATE comment", "ci-failure.md  MISSING  no failing check")


def _ride(cell: str) -> str:
    if cell.startswith("fix round"):
        return "fix-round"
    return {"interactive": "interactive", "AGENT_PREFLIGHT=0": "preflight-off"}[cell]


def _create(cell: str):
    if cell == "created":
        return lambda: True
    if cell == "refused":
        return lambda: False
    assert cell == "not attempted"

    def never() -> bool:
        pytest.fail("create_configmap was called")
    return never


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-BUNDLE-DELIVERY"), id=i) for i in CASES])
def test_how_the_bundle_arrives(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    ride = _ride(row["ride"])
    index = FIX_INDEX if ride == "fix-round" else []
    with allure.step(f"when the ride is {row['ride']} and the ConfigMap create is {row['cm_create']}"):
        result = deliver(ride, list(index), _create(row["cm_create"]))
    mount = row["mount?"]
    with allure.step(f"then the bundle mounts from {mount}"):
        if mount == "the ConfigMap":
            assert result.mode == "configmap" and result.argv_files == ()
        elif mount.startswith("none — argv"):
            assert result.mode == "argv-fallback" and result.argv_files == ("index.txt", "issue.md")
        else:
            assert mount == "none (empty)"
            assert result.mode == "none" and result.argv_files == ()
    with allure.step(f"then the index reads {row['index?']}"):
        if case_id == "context-prefetch/fix-round-cm-refused":
            assert result.index == REFUSED_INDEX
        elif row["index?"] == "as fetched":
            assert result.index == tuple(index)
        else:
            assert row["index?"] == "—"
            assert result.index == ()
