"""LAUNCH-SWITCH-RIDE-REPORT: the rows of "What does a ride push?" — one case per row."""

from __future__ import annotations

import allure
import pytest
from ride_support import ARGV, Case, group, rows
from test_ride_shadow_cases import ROWS as SHADOW
from test_ride_shadow_cases import build

from card_switch.card_support import Server
from conftest import rule

ROWS = {r.id: r for r in rows("What does a ride push?")}
# a `run` cell of the shadow → the shadow row that brings it about
SHADOWS = {
    "result=match": "same-pod",
    "result=match ruled=labels": "the-old-rail-labels",
    "result=differs facts=image,env": "another-image",
    "result=no-plan": "no-plan",
    "result=unreadable": "the-old-manifest-is-no-yaml",
    "LAUNCH_ISLAND_RIDE_SHADOW=0": "switched-off",
    "GW_SESSION_ID is empty": "no-session-no-comparison",
}
TWO_FACTS = "result=differs facts=image,env"


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-SWITCH-RIDE-REPORT"), id=i) for i in ROWS])
def test_what_a_ride_pushes(case_id: str, tmp_path) -> None:
    row = ROWS[case_id]
    fn, said = row["run"].split(", ", 1)
    case = Case(tmp_path)
    if fn == "launch_island_ride":
        case.exit = int(said.removeprefix("the launch run exits "))
        args = ARGV
    else:
        args = build(case, SHADOW[SHADOWS[said]])
        if said == TWO_FACTS:  # the shadow rows have no pod that differs in two facts
            path = tmp_path / "old.yaml"
            path.write_text(path.read_text().replace('"100"', '"100"}, {"name": "X", "value": "1"'), encoding="utf-8")
    push = Server()
    try:
        with allure.step(f"when {row['run']}"):
            run = case.run(fn, args, push)
    finally:
        push.close()
    if said.startswith("result="):
        assert f" {said}" in run.stderr, run.stderr
    ride, shadow, miss = group(run, "ride"), group(run, "ride-shadow"), group(run, "ride-shadow-miss")
    with allure.step(f"then the ride group is {row['ride group?']}"):
        if row["ride group?"] == "—":
            assert ride is None
        else:
            labels, value = ride["launch_island_ride_last_run_timestamp_seconds"]
            assert labels == f'{{impl="{row["ride group?"]}"}}' and int(value) > 0
    with allure.step(f"then the shadow group is {row['shadow group?']}"):
        if row["shadow group?"] == "—":
            assert shadow is None
        else:
            assert [shadow[f"launch_island_ride_shadow_{n}"][1] for n in ("differences", "uncompared")] \
                == row["shadow group?"].split(", ")
    with allure.step(f"then the miss group is pushed: {row['miss group?']}"):
        assert (miss is not None) == (row["miss group?"] == "yes")
