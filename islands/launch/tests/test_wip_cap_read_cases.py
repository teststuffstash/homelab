"""The 23 labelled LAUNCH-PREFLIGHT-DUPLICATE cases of the pod list and the limit.

The 23 `launcher-vars` rows of "The pod list and the limit", each stating the value of `AGENT_WIP_LIMIT` and
the whole answer of the one pod read, against `launch.wip_cap.read_wip_cap`.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.directive import Deferral
from launch.duplicate import Clear, Refusal
from launch.wip_cap import pods_call, read_wip_cap
from page import table_under

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
NOW = datetime(2026, 12, 12, 12, 0, 0, tzinfo=UTC)
NAMESPACE = "test-project"
ROWS = table_under("The pod list and the limit", page=DISPATCH)
CASE_IDS = [r.id for r in ROWS]


def _pod(age: timedelta, phase: str, conditions: list, state: str | None) -> dict:
    pod: dict = {
        "metadata": {"creationTimestamp": (NOW - age).strftime("%Y-%m-%dT%H:%M:%SZ")},
        "status": {"phase": phase, "conditions": conditions},
    }
    if state is not None:
        pod["status"]["containerStatuses"] = [{"name": "agent", "state": {state: {}}}]
    return pod


_SCHEDULED = [{"type": "PodScheduled", "status": "True"}]
_UNSCHEDULABLE = [{"type": "PodScheduled", "status": "False", "reason": "Unschedulable"}]
STATED = {
    "R": _pod(timedelta(minutes=10), "Running", _SCHEDULED, "running"),
    "P": _pod(timedelta(minutes=10), "Pending", _SCHEDULED, "waiting"),
    "S": _pod(timedelta(hours=1), "Succeeded", _SCHEDULED, "terminated"),
    "W": _pod(timedelta(minutes=20), "Pending", _UNSCHEDULABLE, None),
}


def _limit(cell: str) -> str | None:
    if cell == "(not set)":
        return None
    if cell == "٣":
        return "\u0663"
    if cell == "(3 between spaces)":
        return " 3 "
    return "" if cell == "(empty)" else cell


@pytest.mark.parametrize(
    "case_id", [pytest.param(i, marks=rule("LAUNCH-PREFLIGHT-DUPLICATE"), id=i) for i in CASE_IDS]
)
def test_the_pod_list_and_the_limit(case_id: str) -> None:
    row = next(r for r in ROWS if r.id == case_id)
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    calls: list[str] = []
    pod_read = row["pod_read"]

    def read(call: str):
        calls.append(call)
        if pod_read == "the read fails":
            raise RuntimeError("the read fails")
        if pod_read == "no items list":
            return {}
        if pod_read == "no pod":
            return {"items": []}
        if pod_read == "a JSON list":
            return []
        if pod_read == "text that is not JSON":
            raise ValueError("not json")
        if pod_read == "items is null":
            return {"items": None}
        extra = {"null": None, '"text"': "text", "7": 7, "E": {}}
        return {"items": [extra[x] if x in extra else STATED[x] for x in pod_read.split(", ")]}

    with allure.step(f"when the cap reads the pods with AGENT_WIP_LIMIT {row['agent_wip_limit']}"):
        result = read_wip_cap(NAMESPACE, _limit(row["agent_wip_limit"]), read, NOW)
    with allure.step("then it made the one pod read"):
        assert calls == [pods_call(NAMESPACE)]
    rc, line = row["rc?"], row["line?"]
    with allure.step(f"then the cap answers {rc}"):
        if rc == "continues":
            assert line == "—"
            assert result == Clear(None)
        elif rc == "0 (deferred)":
            assert result == Deferral(0, line)
        else:
            assert result == Refusal(int(rc), line)
