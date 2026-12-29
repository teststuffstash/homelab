"""RETRO-GUARD-QUIET (specs/guard.md) — no world. One case per row of the page's two tables: the cells are read from the page,
the sender, the wait and the clock are stand-ins."""

import json
import re

import allure
import pytest
from conftest import SPECS, rule
from switch_support import rows
from test_harvest_belt import World, answer, yes_no
from test_harvest_name import thread

from retro_island.guard_quiet import quiet_week

pytestmark = rule("RETRO-GUARD-QUIET")

PAGE = SPECS / "guard.md"
ATTEMPTS = rows("How often does the guard push, and what does it exit with?", PAGE)
SENT = rows("What is sent?", PAGE)
SCHEMA = json.loads((SPECS / "guard.schema.json").read_text(encoding="utf-8"))
PUSH = SCHEMA["$defs"]["quiet_push"]["properties"]


def run(world: World, series: str):
    with allure.step("When: the quiet week is handled"):
        week = quiet_week(series, send=world.send, wait=world.wait, clock=world.clock)
        allure.attach(f"sent {world.sent!r}\nwaited {world.waits!r}\n{week!r}", "the requests, the waits and the result")
    return week


@pytest.mark.parametrize("row", ATTEMPTS, ids=[r["id"] for r in ATTEMPTS])
def test_the_push_is_retried_once(row):
    thread(row)
    answers = [answer(row[c]) for c in ("answer 1", "answer 2") if row[c] != "—"]
    world = World(answers, [1798002384, 1798002387])
    week = run(world, "platform")

    with allure.step(f"Then: expected_push_attempts = {row['push_attempts?']}"):
        assert len(world.sent) == week.attempts == int(row["push_attempts?"])
        assert PUSH["attempts"]["minimum"] <= week.attempts <= PUSH["attempts"]["maximum"]
    with allure.step(f"Then: expected_waited = {row['waited?']}"):
        assert ([f"{s} s" for s in world.waits] or ["—"]) == [row["waited?"]]
        assert world.events == ["send", "wait", "send"][: len(world.events)]
    with allure.step(f"Then: expected_landed = {row['landed?']}"):
        assert yes_no(week.landed) == row["landed?"]
    with allure.step(f"Then: expected_QUIET = {row['QUIET?']}"):
        assert week.quiet == row["QUIET?"]
        assert week.quiet in SCHEMA["properties"]["outputs"]["properties"]["quiet"]["enum"]
    with allure.step(f"Then: expected_evidence = {row['evidence?']}"):
        assert week.evidence == json.loads(row["evidence?"])
    with allure.step(f"Then: expected_rc = {row['rc?']}"):
        assert week.rc == int(row["rc?"])
        assert week.rc in SCHEMA["properties"]["exit"]["enum"]
    with allure.step("Then: every request carries the limit of 10 seconds"):
        assert [t for *_, t in world.sent] == [10] * len(world.sent)


@pytest.mark.parametrize("row", SENT, ids=[r["id"] for r in SENT])
def test_what_is_sent(row):
    thread(row)
    times = [int(row[c]) for c in ("time 1", "time 2") if row[c] != "—"]
    world = World([200] if len(times) == 1 else [None, 200], times)
    run(world, row["series"])

    with allure.step(f"Then: expected_url = {row['url?']}"):
        assert [(m, u) for m, u, _b, _t in world.sent] == [("POST", row["url?"])] * len(times)
        assert re.search(PUSH["url"]["pattern"], row["url?"])
    bodies = [b for _m, _u, b, _t in world.sent]
    for number in (1, 2):
        cell = row[f"body {number}?"]
        with allure.step(f"Then: expected_body {number} = {cell}"):
            if cell == "—":
                assert len(bodies) < number
            else:
                assert bodies[number - 1] == f"{cell}\n"
                assert re.search(PUSH["body"]["pattern"], bodies[number - 1])
