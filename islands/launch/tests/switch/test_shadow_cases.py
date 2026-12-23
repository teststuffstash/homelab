"""LAUNCH-SWITCH-SHADOW: the 17 rows of "What does a shadow run say?" — one case per row.

The old side starts from the island's own answer to the call and the reply (`switch_support.island_answer`)
and is changed only as the row's `old side` cell says."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import allure
import pytest
from switch_support import (
    OUTPUTS,
    Case,
    argv_of,
    gateway,
    island_answer,
    other_pull,
    pushgateway,
    rows,
    world_reply,
)

from conftest import rule

ROWS = {r.id: r for r in rows("What does a shadow run say?")}


@dataclass
class Setup:
    argv: list[str]
    old_rc: int
    request_file: str
    status: str
    reply_file: str
    old: dict[str, str]
    env: dict[str, str] = field(default_factory=dict)
    python_exit: int | None = None
    island: object = None


def _reply_for(world: str, cell: str) -> tuple[str, bytes] | None:
    """(status, body) handed over, None = no answer."""
    if cell == "none":
        return None
    if cell.startswith("status 200, body"):
        return "200", b"<html>"
    change = other_pull if "s-other" in cell else None
    status, _h, body = world_reply(world, change)
    return str(status), body


def build(tmp: Path, world: str, call: str, reply_cell: str, old_side: str) -> Setup:
    argv = argv_of(call, tmp)
    reply = _reply_for(world, reply_cell) if world != "launcher-vars" or reply_cell != "none" else None
    if world == "launcher-vars" and reply_cell.startswith("status"):
        reply = ("200", b"<html>")
    isl = island_answer(argv, None if reply is None else (int(reply[0]), reply[1]))
    request = None if isl.request is None else json.loads(json.dumps(isl.request))
    rc, old = isl.rc, dict(isl.outputs)
    env: dict[str, str] = {}
    send_nothing = "request file holds {" in old_side
    raw_request = None
    for part in [] if old_side == "—" else old_side.split("; "):
        if m := re.fullmatch(r'the body also has "(\w+)": "(\w+)"', part):
            request = {**request, m.group(1): m.group(2)}
        elif part == "GW_RAIL empty":
            old["GW_RAIL"] = ""
        elif part == "LAUNCH_ISLAND_SHADOW=0":
            env["LAUNCH_ISLAND_SHADOW"] = "0"
        elif part == "no request was sent":
            request = None
        elif part == "the request file holds {":
            raw_request = "{"
        elif m := re.fullmatch(r"rc (\d), (GW_[A-Z_]+)=(.*)", part):
            rc = int(m.group(1))
            old[m.group(2)] = m.group(3)
        elif m := re.fullmatch(r"(GW_[A-Z_]+)=(.*?)(?: kept beside rc (\d))?", part):
            old[m.group(1)] = m.group(2)
            if m.group(3):
                assert rc == int(m.group(3))
        else:
            raise AssertionError(f"old side not understood: {part!r}")
    assert send_nothing == (raw_request is not None)
    req_path = tmp / "old-request.json"
    if raw_request is not None:
        req_path.write_text(raw_request)
        request_file = str(req_path)
    elif request is None:
        request_file = ""
    else:
        req_path.write_text(json.dumps(request))
        request_file = str(req_path)
    reply_path = tmp / "reply.json"
    status = "000"
    if reply is not None:
        status = reply[0]
        reply_path.write_bytes(reply[1])
    return Setup(argv, rc, request_file, status, str(reply_path), old, env)


def run_shadow(tmp: Path, s: Setup, python_exit: int | None, pushgateway_cell: str = "set", push_status: int = 200):
    case = Case(tmp)
    case.env.update(s.env)
    case.python_exit = python_exit
    case.pushgateway_cell = pushgateway_cell
    gw, push = gateway(None), pushgateway(push_status)
    try:
        run = case.run("launch_island_shadow", [str(s.old_rc), s.request_file, s.status, s.reply_file, *s.argv], gw, push, s.old)
        assert run.reached and run.rc == 0, "always 0, the caller's shell goes on"
        assert gw.requests == [], "the shadow sends the gateway nothing"
        for n in OUTPUTS:  # nothing changed in the caller's shell
            assert run.outputs[n] == s.old.get(n, "")
        assert "tok-SECRET" not in run.argv_log
        return run
    finally:
        gw.close()
        push.close()


def _case(row, tmp_path) -> None:
    s = build(tmp_path, row["world"], row["call"], row["reply"], row["old side"])
    python_exit = None
    if m := re.search(r"exits (\d) at once", row["reply"]):
        python_exit = int(m.group(1))
    with allure.step(f"when launch_island_shadow on the {row['call']} call, reply {row['reply']}, old side {row['old side']}"):
        run = run_shadow(tmp_path, s, python_exit)
    lines = [ln for ln in run.stderr.splitlines() if ln.startswith("launch-shadow:")]
    if row["result?"] == "no line":
        assert lines == []
        return
    want = row["result?"]
    head = [ln for ln in lines if ln.startswith("launch-shadow: admit ")]
    assert len(head) == 1 and head[0].startswith("launch-shadow: admit stack=platform role=")
    assert head[0].split(" result=", 1)[1] == want.removeprefix("result=")
    diffs = [ln for ln in lines if ln.startswith("launch-shadow: difference ")]
    fields = want.split("fields=")[1].split(",") if "fields=" in want else []
    assert [ln.split()[2] for ln in diffs] == fields
    assert lines == head + diffs  # the result line first, then one line per field
    assert all(" old=" in ln and " new=" in ln for ln in diffs)


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-SWITCH-SHADOW"), id=i) for i in ROWS])
def test_shadow_case(case_id: str, tmp_path) -> None:
    _case(ROWS[case_id], tmp_path)


