"""RETRO-SWITCH-REPORT (specs/switch-over.md) — no world. One case per row of the three tables the entry point
answers; the alert table's rows are the cases of `retro-island-member.promtool-test`. The Pushgateway is a stand-in
that records each request; the started command is a stand-in `python3`."""

import shlex
import time

import allure
import pytest
from conftest import rule
from switch_support import Pushgateway, dead_url, parse_group, rows, run_entry

pytestmark = rule("RETRO-SWITCH-REPORT")

PUSH = rows("What does a run push?")
WHICH = rows("Which gateway does a run push to?")
FAILED = rows("What does a failed push change?")


def flag_of(cell):
    return {"unset": None, "set, empty": ""}.get(cell, cell)


@pytest.mark.parametrize("row", PUSH, ids=[r["id"] for r in PUSH])
def test_what_a_run_pushes(tmp_path, row):
    allure.dynamic.parameter("world", row["world"])
    gw = Pushgateway(200)
    try:
        exits = row["the command exits"]
        run = run_entry(tmp_path, shlex.split(row["arguments"]), flag=flag_of(row["RETRO_ISLAND_FALLBACK"]),
                        python_exit=None if exits == "—" else int(exits), push_url=gw.url, push_default=dead_url())
        requests = list(gw.requests)
    finally:
        gw.close()
    assert run.rc == int(row["exit?"])
    expect = row["request?"]
    if expect == "none":
        assert requests == []
        return
    assert [f"{m} {p}" for m, p, _b in requests] == [expect]
    impl = row["impl?"]
    m = parse_group(requests[0][2].decode())
    assert m["retro_island_member_last_exit_code"] == (f'{{impl="{impl}"}}', row["exit code sample?"])
    assert m["retro_island_member_erred"] == (f'{{impl="{impl}"}}', row["erred sample?"])
    labels, stamp = m["retro_island_member_last_run_timestamp_seconds"]
    assert labels == f'{{impl="{impl}"}}' and abs(int(stamp) - time.time()) < 120
    assert run.stderr.splitlines() == [f"retro-island: member={shlex.split(row['arguments'])[0]} impl={impl}"]


@pytest.mark.parametrize("row", WHICH, ids=[r["id"] for r in WHICH])
def test_which_gateway(tmp_path, row):
    allure.dynamic.parameter("world", row["world"])
    gw = Pushgateway(200)
    try:
        cell = row["AGENT_PUSHGATEWAY_URL"]
        url = {"unset": None, "set, empty": "", "the stand-in gateway": gw.url}[cell]
        run = run_entry(tmp_path, ["reconcile"], python_exit=0, push_url=url, push_default=gw.url, pod=row["in a pod"] == "yes")
        requests = list(gw.requests)
    finally:
        gw.close()
    assert len(requests) == {"one": 1, "none": 0}[row["requests?"]]
    assert run.rc == int(row["exit?"])
    assert not any("signal push failed" in ln for ln in run.stderr.splitlines())


@pytest.mark.parametrize("row", FAILED, ids=[r["id"] for r in FAILED])
def test_failed_push(tmp_path, row):
    allure.dynamic.parameter("world", row["world"])
    gw = Pushgateway(500) if row["the gateway"] == "answers 500" else None
    try:
        url = gw.url if gw else dead_url()
        run = run_entry(tmp_path, ["reconcile"], python_exit=int(row["the command exits"]), push_url=url, push_default=url)
    finally:
        if gw:
            gw.close()
    assert run.stderr.splitlines()[-1] == row["last stderr line?"].replace("<gateway>", url)
    assert run.rc == int(row["exit?"])
