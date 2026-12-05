"""The 6 labelled LAUNCH-DISPATCH-EXIT cases: 6 of the 8 rows of "Which code a verdict carries".

id = the row's description cell; each case runs the island component that meets the row's verdict and
asserts the exit code it answers equals the row's `rc?`. The rows "the ride ran" and "a second open PR
for the issue" have no case (no pod create or follow is built in the island; the open-PR list is not
recorded into it).
"""

from __future__ import annotations

from pathlib import Path

import allure
import pytest

from conftest import rule
from gh_worlds import load_gh_world
from launch import argv as argv_mod
from launch import base_read, launcher_admission
from launch.argv import parse_argv
from launch.base_read import read_base
from launch.directive import Deferral, comments_call, read_directive
from launch.launcher_admission import Asked, LauncherAdmission, Riding
from page import table_under
from test_admit_cases import Gateway
from test_base_read_cases import BODIES, parse_in_place
from test_launcher_cases import OK_TOKEN
from worlds import load_stack_world, load_world

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
ROWS = table_under("Which code a verdict carries", page=DISPATCH)
CASE_IDS = [
    "the (task, round) is already riding",
    "an unreadable directive defers",
    "a gateway defer",
    "a malformed machine block",
    "an unknown flag",
    "--model on a gateway ride",
]
ROW_BY_ID = {r.id: r for r in ROWS}
REPO, N = "teststuffstash/homelab", 1622


def _admission(gw, **kwargs) -> LauncherAdmission:
    return LauncherAdmission(gw, lambda _p: OK_TOKEN, lambda _sa: "unused", **kwargs)


def _stack():
    return load_stack_world("stack-platform").get("row")


def _riding() -> int:
    gw = Gateway(None)
    got = _admission(gw, read_pod=lambda _ns, _name: "Running").ask(
        {}, _stack(), "homelab", "issue-42", round="1", run="r")
    assert isinstance(got, Riding)
    assert gw.requests == []
    return got.exit


def _unreadable() -> int:
    world = load_gh_world("homelab-1622-issue")

    def read(call: str):
        if call == comments_call(REPO, N):
            raise RuntimeError("boom")
        return world.answer(call)

    got = read_directive(REPO, N, read)
    assert isinstance(got, Deferral)
    assert got.line.startswith("→ dispatch deferred — directive unreadable (" + comments_call(REPO, N))
    return got.rc


def _gateway_defer() -> int:
    gw = Gateway(load_world("gw-defer"))
    got = _admission(gw, read_pod=lambda _ns, _name: None).ask(
        {}, _stack(), "homelab", "issue-42", round="1", run="r")
    assert isinstance(got, Asked)
    assert got.admission.rc == 1
    assert "GW_DEFER_REASON" in got.admission.outputs
    return got.exit


def _malformed() -> int:
    got = read_base("teststuffstash/homelab#1460", BODIES["block-malformed"], parse_in_place)
    assert isinstance(got, base_read.Refusal)
    return got.rc


def _unknown_flag() -> int:
    got = parse_argv(["--bogus-flag"])
    assert isinstance(got, argv_mod.Refusal)
    return got.rc


def _model_on_gateway() -> int:
    gw = Gateway(None)
    got = _admission(gw).admit({}, _stack(), "homelab", "issue-42", model="x", run="r")
    assert isinstance(got, launcher_admission.Refusal)
    assert gw.requests == []
    return got.rc


RUN = {
    "the (task, round) is already riding": _riding,
    "an unreadable directive defers": _unreadable,
    "a gateway defer": _gateway_defer,
    "a malformed machine block": _malformed,
    "an unknown flag": _unknown_flag,
    "--model on a gateway ride": _model_on_gateway,
}


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-DISPATCH-EXIT"), id=i) for i in CASE_IDS])
def test_exit_vocabulary(case_id: str) -> None:
    row = ROW_BY_ID[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    allure.dynamic.parameter("pod?", row["pod?"])
    with allure.step(f"when the launcher meets: {row['verdict']}"):
        code = RUN[case_id]()
    with allure.step(f"then it exits {row['rc?']}"):
        assert code == int(row["rc?"])
