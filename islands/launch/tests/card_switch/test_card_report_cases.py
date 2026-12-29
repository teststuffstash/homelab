"""LAUNCH-CARD-SWITCH-REPORT: the 8 rows of "What does a card run push?" — one case per row."""

from __future__ import annotations

import time

import allure
import pytest
from card_support import PUSH, Case, Server, answer, k_lines, k_text, parse_group, rows
from test_card_shadow_cases import HUMAN_BASE, _swap, _text

from conftest import rule
from launch.card_facts import DOCKER_YES, round_line

ROWS = {r.id: r for r in rows("What does a card run push?")}
CARD = PUSH + "card/repo/homelab"
SHADOW = PUSH + "card-shadow/repo/homelab"
MISS = PUSH + "card-shadow-miss/repo/homelab"
ARGV = ["homelab", "--task", "issue-291", "--round", "1"]


def _setup(case: Case, run_cell: str) -> str:
    """Prepare the row's run; returns the function to call."""
    fn, _, what = run_cell.partition(", ")
    new = k_text()
    case.old_card.write_text(k_text(), encoding="utf-8")
    if fn == "launch_island_card":
        case.stub_records = answer(new) if what == "a card" else answer(None, outcome="no-card")
        return fn
    assert fn == "launch_island_card_shadow"
    case.stub_records = answer(new)
    if what == "result=match":
        pass
    elif what == "result=match ruled=base":
        case.old_card.write_text(_text(_swap(k_lines(), "- **Base branch: ", HUMAN_BASE)), encoding="utf-8")
    elif what == "result=differs facts=docker,round":
        old = _swap(_swap(k_lines(), "- **Docker: ", DOCKER_YES), "- **Round ", round_line(2, "5"))
        case.old_card.write_text(_text(old), encoding="utf-8")
    elif what == "result=no-card":
        case.stub_records = answer(None, outcome="no-card")
    elif what == "result=unreadable":
        case.old_card.write_text("", encoding="utf-8")
    elif what == "LAUNCH_ISLAND_CARD_SHADOW=0":
        case.env["LAUNCH_ISLAND_CARD_SHADOW"] = "0"
    else:
        raise AssertionError(what)
    return fn


def _case(row, tmp_path) -> None:
    case = Case(tmp_path)
    fn = _setup(case, row["run"])
    args = ([str(case.card_file), "", "claude", "claude/opus", *ARGV] if fn == "launch_island_card"
            else [str(case.old_card), "", "", "claude", "claude/opus", *ARGV])
    push = Server()
    try:
        with allure.step(f"when {row['run']}"):
            run = case.run(fn, args, push)
    finally:
        push.close()
    assert run.reached
    got = dict(run.pushes)
    expect = []
    if row["card group?"] != "—":
        expect.append(CARD)
    if row["shadow group?"] != "—":
        expect.append(SHADOW)
    if row["miss group?"] != "—":
        expect.append(MISS)
    assert [p for p, _b in run.pushes] == expect
    now = time.time()
    if CARD in got:
        impl, erred = row["card group?"].split(", ")
        m = parse_group(got[CARD])
        assert m["launch_island_card_erred"] == (f'{{impl="{impl}"}}', erred)
        labels, ts = m["launch_island_card_last_run_timestamp_seconds"]
        assert labels == f'{{impl="{impl}"}}' and abs(int(ts) - now) < 120
    if SHADOW in got:
        differences, uncompared = row["shadow group?"].split(", ")
        m = parse_group(got[SHADOW])
        assert m["launch_island_card_shadow_differences"][1] == differences
        assert m["launch_island_card_shadow_uncompared"][1] == uncompared
        assert abs(int(m["launch_island_card_shadow_last_run_timestamp_seconds"][1]) - now) < 120
    if MISS in got:
        assert abs(int(parse_group(got[MISS])["launch_island_card_shadow_last_miss_timestamp_seconds"][1]) - now) < 120
    # the admission's gauges are never pushed by a card run
    assert "launch_island_shadow_" not in "".join(b for _p, b in run.pushes)
    assert "launch_island_member_" not in "".join(b for _p, b in run.pushes)


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-CARD-SWITCH-REPORT"), id=i) for i in ROWS])
def test_report_case(case_id: str, tmp_path) -> None:
    _case(ROWS[case_id], tmp_path)
