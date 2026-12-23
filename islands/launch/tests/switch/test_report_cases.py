"""LAUNCH-SWITCH-REPORT: the 15 rows of "What does a run push?" — one case per row."""

from __future__ import annotations

import re
import time

import allure
import pytest
from switch_support import (
    PUSH,
    Case,
    argv_of,
    gateway,
    parse_group,
    pushgateway,
    rows,
    world_reply,
)
from test_shadow_cases import Setup, run_shadow
from test_shadow_cases import build as build_shadow

from conftest import rule

ROWS = {r.id: r for r in rows("What does a run push?")}
MEMBER = PUSH + "admit/stack/platform/role/worker"
SHADOW = PUSH + "admit-shadow/stack/platform/role/worker"
MISS = PUSH + "admit-shadow-miss/stack/platform/role/worker"


def _shadow_setup(tmp_path, row) -> tuple[Setup, int | None]:
    run = row["run"]
    old_side = "—"
    python_exit = None
    if "GW_WIRE_MODEL differs" in run:
        old_side = "GW_WIRE_MODEL=claude/opus"
    elif "request file {" in run:
        old_side = "the request file holds {"
    elif m := re.search(r"exits (\d) at once", run):
        python_exit = int(m.group(1))
    if "LAUNCH_ISLAND_SHADOW=0" in run:
        old_side = "the body also has \"harness\": \"claude\"; LAUNCH_ISLAND_SHADOW=0"
    s = build_shadow(tmp_path, row["world"], "bound", "the world", old_side)
    want_rc = int(re.search(r"old rc (\d)", run).group(1))
    assert s.old_rc == want_rc, "the row's old rc is the world's own answer"
    return s, python_exit


def _check_pushes(row, run) -> None:
    got = {p: b for p, b in run.pushes}
    expect = []
    if row["member group?"] != "—":
        expect.append(MEMBER)
    if row["shadow group?"] != "—":
        expect.append(SHADOW)
    if row["miss group?"] != "—":
        expect.append(MISS)
    assert [p for p, _b in run.pushes] == expect
    now = time.time()
    if MEMBER in got:
        impl, code, erred = row["member group?"].split(", ")
        m = parse_group(got[MEMBER])
        assert m["launch_island_member_last_exit_code"] == (f'{{impl="{impl}"}}', code)
        assert m["launch_island_member_erred"] == (f'{{impl="{impl}"}}', erred)
        labels, ts = m["launch_island_member_last_run_timestamp_seconds"]
        assert labels == f'{{impl="{impl}"}}' and abs(int(ts) - now) < 120
    if SHADOW in got:
        differences, unreadable = row["shadow group?"].split(", ")
        m = parse_group(got[SHADOW])
        assert m["launch_island_shadow_differences"][1] == differences
        assert m["launch_island_shadow_unreadable"][1] == unreadable
        assert abs(int(m["launch_island_shadow_last_run_timestamp_seconds"][1]) - now) < 120
    if MISS in got:
        assert abs(int(parse_group(got[MISS])["launch_island_shadow_last_miss_timestamp_seconds"][1]) - now) < 120


def _case(row, tmp_path) -> None:
    cell = row["Pushgateway"]
    push_status = 500 if cell == "answers 500" else 200
    if row["run"].startswith("launch_island_shadow"):
        s, python_exit = _shadow_setup(tmp_path, row)
        with allure.step(f"when {row['run']}"):
            run = run_shadow(tmp_path, s, python_exit, cell, push_status)
    else:
        case = Case(tmp_path)
        case.pushgateway_cell = cell
        post = None
        if row["world"] != "launcher-vars":
            post = world_reply(row["world"])
        if "no token file" in row["run"]:
            case.token_file.unlink()
        if m := re.search(r"exits (\d) at once", row["run"]):
            case.python_exit = int(m.group(1))
        gw, push = gateway(post), pushgateway(push_status)
        try:
            with allure.step(f"when {row['run']}"):
                run = case.run("launch_island_admit", argv_of("bound", tmp_path), gw, push)
        finally:
            gw.close()
            push.close()
    assert run.reached and run.rc == int(row["returns?"])
    _check_pushes(row, run)
    if cell == "answers 500":
        assert "launch-island: signal push failed" in run.stderr


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-SWITCH-REPORT"), id=i) for i in ROWS])
def test_report_case(case_id: str, tmp_path) -> None:
    _case(ROWS[case_id], tmp_path)
