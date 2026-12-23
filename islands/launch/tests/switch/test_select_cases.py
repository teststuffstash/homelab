"""LAUNCH-SWITCH-SELECT: the 8 rows of "Which admission answers a call?" and the 11 of "What does the
island's admission hand its caller?" — one case per row, its cells read from `specs/switch-over.md`."""

from __future__ import annotations

import re

import allure
import pytest
from switch_support import (
    Case,
    argv_of,
    gateway,
    other_pull,
    pushgateway,
    rows,
    world_reply,
)

from conftest import rule

IMPL_ROWS = rows("Which admission answers a call?")
HANDS_ROWS = rows("What does the island's admission hand its caller?")
SA = "platform-agents/agentstack-loop"


def _impl(row, tmp_path) -> None:
    case = Case(tmp_path)
    case.default_line = row["default line"]
    if row["flag"] == "empty":
        case.env["LAUNCH_ISLAND_FALLBACK"] = ""
    elif row["flag"] != "unset":
        case.env["LAUNCH_ISLAND_FALLBACK"] = row["flag"]
    if row["caller SA"] != "unset":
        assert row["caller SA"] == SA
        case.env["AGENT_GATEWAY_CALLER_SA"] = SA
    push = pushgateway()
    try:
        with allure.step(f"when launch_island_impl on a {row['call']} call (default line {row['default line']}, flag {row['flag']})"):
            run = case.run("launch_island_impl", argv_of(row["call"], tmp_path), None, push)
        assert run.reached and run.rc == 0
        assert run.stdout.strip() == row["impl?"]
        assert run.pushes == [] and push.requests == []  # choosing sends nothing
    finally:
        push.close()


def _parse_outputs(cell: str) -> dict[str, tuple[str, str]]:
    """`GW_X=v` → ("=", v); `GW_X starts v` → ("starts", v)."""
    if cell == "none":
        return {}
    marks = list(re.finditer(r"(GW_[A-Z_]+)(=| starts )", cell))
    out = {}
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(cell)
        value = cell[m.end():end]
        if i + 1 < len(marks):
            assert value.endswith(", ")
            value = value[:-2]
        out[m.group(1)] = (m.group(2).strip(), value)
    return out


WORLD_REPLY = {
    "gw-dispatch-bound": lambda cell: world_reply("gw-dispatch-bound", other_pull if "s-other" in cell else None),
    "gw-defer": lambda cell: world_reply("gw-defer"),
    "gw-error": lambda cell: world_reply("gw-error"),
}


def _hands(row, tmp_path) -> None:
    case = Case(tmp_path)
    gw_cell = row["gateway"]
    post = None
    dead = False
    if gw_cell.startswith("the world"):
        post = WORLD_REPLY[row["world"]](gw_cell)
    elif gw_cell.startswith("nothing listens"):
        dead = True
    elif gw_cell.startswith("302"):
        post = (302, {"Location": "/elsewhere"}, b"")
    elif gw_cell.startswith("200, body"):
        post = (200, {}, b"<html>")
    elif gw_cell.startswith("not asked; the python3"):
        case.python_exit = int(re.search(r"exits (\d) at once", gw_cell).group(1))
    else:
        assert gw_cell == "not asked"
    if row["token file"] == "no":
        case.token_file.unlink()
    gw, push = gateway(post), pushgateway()
    try:
        with allure.step(f"when launch_island_admit on the bound call; gateway: {gw_cell}"):
            run = case.run("launch_island_admit", argv_of("bound", tmp_path), None if dead else gw, push)
        assert run.reached, "the caller's shell went on"
        assert run.rc == int(row["rc?"])
        want = _parse_outputs(row["outputs?"])
        for name, got in run.outputs.items():
            if name in want:
                how, value = want[name]
                assert (got.startswith(value) if how == "starts" else got == value), (name, got)
            elif run.rc != 0:
                assert got == "", (name, got)
        if run.rc == 0:
            assert run.outputs["GW_PULL_URL"].endswith("/sessions/s-coord-1/env") and run.outputs["GW_PULL_PRELUDE"].strip()
        seen = [] if dead else gw.lines()
        want_lines = [] if row["requests?"] == "none" else row["requests?"].split(", ")
        assert seen == want_lines
        for _m, _p, headers, _b in ([] if dead else gw.requests):
            assert headers.get("Authorization") == "Bearer tok-SECRET-5f3a9c-caller"  # read per request, off argv
        if row.id == "reply-not-json":
            assert "unknown decision" in run.outputs["GW_DEFER_REASON"]
        if row.id.startswith("ends-") or row.id == "ends-0-without-a-verdict":
            assert "→ gateway(sessions): defer — [island-member-failed] retry_after=?s" in run.stderr
    finally:
        gw.close()
        push.close()



IMPL_CASES = {r.id: r for r in IMPL_ROWS}
HANDS_CASES = {r.id: r for r in HANDS_ROWS}


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-SWITCH-SELECT"), id=i) for i in IMPL_CASES])
def test_impl_case(case_id: str, tmp_path) -> None:
    _impl(IMPL_CASES[case_id], tmp_path)


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-SWITCH-SELECT"), id=i) for i in HANDS_CASES])
def test_hands_case(case_id: str, tmp_path) -> None:
    _hands(HANDS_CASES[case_id], tmp_path)


