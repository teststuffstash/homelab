"""The 8 labelled LAUNCH-DISPATCH-EXIT cases, one for each row of "Which code a verdict carries".

id = the row's description cell; each case runs the island component that meets the row's verdict and
asserts the exit code it answers equals the row's `rc?`. "the ride ran" runs the launch run, with stand-ins
for its two runs.
"""

from __future__ import annotations

import tempfile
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
from launch.duplicate import Refusal as DuplicateRefusal
from launch.duplicate import check_duplicate
from launch.gateway_admit import Reply
from launch.launcher_admission import Asked, LauncherAdmission
from launch_run.launch_run_support import created, followed, run_standins
from page import table_under
from test_admit_cases import Gateway
from test_base_read_cases import BODIES, PARSER
from test_duplicate_cases import read_for
from test_launcher_cases import OK_TOKEN
from worlds import load_stack_world, load_world

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
ROWS = table_under("Which code a verdict carries", page=DISPATCH)
CASE_IDS = [
    "the ride ran",
    "the (task, round) is already riding",
    "an unreadable directive defers",
    "a gateway defer",
    "a malformed machine block",
    "an unknown flag",
    "--model on a gateway ride",
    "a second open PR for the issue",
]
ROW_BY_ID = {r.id: r for r in ROWS}
REPO, N = "teststuffstash/homelab", 1622


def _admission(gw, **kwargs) -> LauncherAdmission:
    return LauncherAdmission(gw, lambda _p: OK_TOKEN, lambda _sa: "unused", **kwargs)


def _stack():
    return load_stack_world("stack-platform").get("row")


def _riding() -> int:
    held = {"error": {"code": "held", "message": load_world("gw-error").get("body", "error", "message")}}
    gw = Gateway(None)

    def transport(req):
        gw.requests.append(req)
        return Reply(409, held)

    got = _admission(transport).ask({}, _stack(), "homelab", "issue-42", round="1", run="r")
    assert isinstance(got, Asked) and got.admission.rc == 3
    assert [r.method for r in gw.requests] == ["POST"]  # the gateway is asked; no pod, no session list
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
    got = _admission(gw).ask(
        {}, _stack(), "homelab", "issue-42", round="1", run="r")
    assert isinstance(got, Asked)
    assert got.admission.rc == 1
    assert "GW_DEFER_REASON" in got.admission.outputs
    return got.exit


def _malformed() -> int:
    got = read_base("teststuffstash/homelab#1460", BODIES["block-malformed"], str(PARSER))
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


def _second_open_pr() -> int:
    world = load_gh_world("homelab-open-prs")
    got = check_duplicate("teststuffstash/homelab", 4222, "", read_for("DUPLICATE_PRS", world))
    assert isinstance(got, DuplicateRefusal)
    assert got.stderr.startswith("PREFLIGHT REFUSED: issue #4222 has multiple open PRs")
    return got.rc


def _ride_ran() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        result = run_standins(Path(tmp), [created()], [followed()])
        assert len(result.of("follow")) == 1, result.stderr
        return result.rc


RUN = {
    "the ride ran": _ride_ran,
    "the (task, round) is already riding": _riding,
    "an unreadable directive defers": _unreadable,
    "a gateway defer": _gateway_defer,
    "a malformed machine block": _malformed,
    "an unknown flag": _unknown_flag,
    "--model on a gateway ride": _model_on_gateway,
    "a second open PR for the issue": _second_open_pr,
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
