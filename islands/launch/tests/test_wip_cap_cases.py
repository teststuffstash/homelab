"""The 27 labelled LAUNCH-PREFLIGHT-DUPLICATE cases of the WIP cap.

The 2 `launcher-vars` rows of "Duplicates and the cap" (the count of live agent pods and the limit) and the
25 rows of "Which pods hold a slot" (one pod each), against `launch.wip_cap`.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.duplicate import Clear, Refusal
from launch.wip_cap import check_wip_cap, holds_slot
from page import table_under

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
NOW = datetime(2026, 12, 12, 12, 0, 0, tzinfo=UTC)
CAP_ROWS = [r for r in table_under("Duplicates and the cap", page=DISPATCH) if r["world"] == "launcher-vars"]
CAP_IDS = [r.id for r in CAP_ROWS]
POD_ROWS = table_under("Which pods hold a slot", page=DISPATCH)
POD_IDS = [r.id for r in POD_ROWS]
_UNIT = {"s": 1, "min": 60, "h": 3600}


def pod_of(row) -> dict:
    meta: dict = {}
    if row["age"] == "(not a time)":
        meta["creationTimestamp"] = "yesterday"
    elif row["age"] == "in 5 min":
        meta["creationTimestamp"] = (NOW + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    elif row["age"] != "(unreadable)":
        n, unit = row["age"].split(" ")
        created = NOW - timedelta(seconds=int(n) * _UNIT[unit])
        meta["creationTimestamp"] = created.strftime("%Y-%m-%dT%H:%M:%SZ")
    status: dict = {}
    if row["phase"] != "(none)":
        status["phase"] = row["phase"]
    scheduled = row["scheduled"]
    unsched = {"type": "PodScheduled", "status": "False", "reason": "Unschedulable"}
    ok = {"type": "PodScheduled", "status": "True"}
    if scheduled == "True, Unschedulable":
        status["conditions"] = [ok, unsched]
    elif scheduled == "Unschedulable, True":
        status["conditions"] = [unsched, ok]
    elif scheduled == "True":
        status["conditions"] = [{"type": "PodScheduled", "status": "True"}]
    elif scheduled == "Unschedulable":
        status["conditions"] = [{"type": "PodScheduled", "status": "False", "reason": "Unschedulable"}]
    elif scheduled == "False (SchedulerError)":
        status["conditions"] = [{"type": "PodScheduled", "status": "False", "reason": "SchedulerError"}]
    elif scheduled != "—":
        pytest.fail(f"unknown scheduled cell {scheduled!r}")
    container = row["agent_container"]
    if container in ("running", "waiting", "terminated"):
        status["containerStatuses"] = [{"name": "agent", "state": {container: {}}}]
    elif container == "— (sidecar terminated)":
        status["containerStatuses"] = [{"name": "sidecar", "state": {"terminated": {}}}]
    elif container == "running, terminated":
        status["containerStatuses"] = [
            {"name": "agent", "state": {"running": {}}},
            {"name": "agent", "state": {"terminated": {}}},
        ]
    elif container == "terminated null":
        status["containerStatuses"] = [{"name": "agent", "state": {"terminated": None}}]
    elif container == "— (init agent terminated)":
        status["initContainerStatuses"] = [{"name": "agent", "state": {"terminated": {}}}]
    elif container != "—":
        pytest.fail(f"unknown agent_container cell {container!r}")
    return {"metadata": meta, "status": status}


@pytest.mark.parametrize(
    "case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-DUPLICATE"), id=i) for i in CAP_IDS]
)
def test_the_cap(case_id: str) -> None:
    row = next(r for r in CAP_ROWS if r.id == case_id)
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    assert row["open_prs"] == "none" and row["work_branch"] == "—"
    live, limit = (int(x) for x in row["running"].split(" / "))
    with allure.step(f"when {live} live agent pods meet a limit of {limit}"):
        result = check_wip_cap(row["issue"], live, limit)
    rc_cell = row["rc?"]
    with allure.step(f"then the cap answers {rc_cell}"):
        if rc_cell == "continues":
            assert row["line?"] == "—"
            assert result == Clear(None)
        else:
            assert result == Refusal(int(rc_cell), row["line?"])


@pytest.mark.parametrize(
    "case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-DUPLICATE"), id=i) for i in POD_IDS]
)
def test_which_pods_hold_a_slot(case_id: str) -> None:
    row = next(r for r in POD_ROWS if r.id == case_id)
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    assert row["holds_slot?"] in ("yes", "no")
    with allure.step(f"when the pod is {row['phase']}, {row['age']} old"):
        got = holds_slot(pod_of(row), NOW)
    with allure.step(f"then it holds a slot: {row['holds_slot?']}"):
        assert got is (row["holds_slot?"] == "yes")
