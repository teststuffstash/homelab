"""LAUNCH-CARD-SWITCH-SELECT: the 6 rows of "Whose card does a ride get?", the 5 of "What does the island's
card hand its launcher?" and the 5 of "What does the card run get?" — one case per row, its cells read
from `specs/card-switch.md`."""

from __future__ import annotations

import re

import allure
import pytest
from card_support import Case, Server, answer, rows

from conftest import rule

IMPL_CASES = {r.id: r for r in rows("Whose card does a ride get?")}
HANDS_CASES = {r.id: r for r in rows("What does the island's card hand its launcher?")}
GETS_CASES = {r.id: r for r in rows("What does the card run get?")}
ARGV = ["homelab", "--round", "2"]


def _impl(row, tmp_path) -> None:
    case = Case(tmp_path)
    case.default_line = row["default line"]
    if row["flag"] == "empty":
        case.env["LAUNCH_ISLAND_CARD_FALLBACK"] = ""
    elif row["flag"] != "unset":
        case.env["LAUNCH_ISLAND_CARD_FALLBACK"] = row["flag"]
    if row["admission flag"] != "unset":
        case.env["LAUNCH_ISLAND_FALLBACK"] = row["admission flag"]
    push = Server()
    try:
        with allure.step(f"when launch_island_card_impl (default line {row['default line']}, flag {row['flag']}, admission flag {row['admission flag']})"):
            run = case.run("launch_island_card_impl", [], push)
        assert run.reached and run.rc == 0
        assert run.stdout.strip() == row["impl?"]
        assert run.pushes == []  # choosing sends nothing
    finally:
        push.close()


def _run_cell(cell: str) -> bytes | None:
    """`LINE = x + CARD = y and a line break + OUTCOME = card` → the run's records; `nothing` → no file."""
    if cell == "nothing":
        return None
    pairs = []
    for item in cell.split(" + "):
        name, value = item.split(" = ", 1)
        value = value.replace(" and a line break", "\n")
        pairs.append(f"{name}\0{value}\0")
    return "".join(pairs).encode()


def _hands(row, tmp_path) -> None:
    case = Case(tmp_path)
    case.stub_records = _run_cell(row["run"])
    push = Server()
    try:
        with allure.step(f"when launch_island_card and the run leaves: {row['run']}"):
            run = case.run("launch_island_card", [str(case.card_file), "", "claude", "claude/opus", *ARGV], push)
        assert run.reached and run.rc == int(row["rc?"])
        want_card = "" if row["card file?"] == "nothing" else row["card file?"].replace(" and a line break", "\n")
        assert case.card_file.read_text(encoding="utf-8") == want_card
        want_err = [] if row["stderr?"] == "—" else row["stderr?"].split(" + ")
        assert run.stderr.splitlines() == want_err
    finally:
        push.close()


def _gets(row, tmp_path) -> None:
    case = Case(tmp_path)
    if row["launcher"] != "none":
        name, value = row["launcher"].split("=", 1)
        case.preset[name] = value
    case.stub_records = answer("the card\n")
    claims = "" if row["claims file"] == "the empty word" else row["claims file"]
    push = Server()
    try:
        with allure.step(f"when launch_island_card with launcher {row['launcher']} and claims file {row['claims file']}"):
            run = case.run("launch_island_card", [str(case.card_file), claims, "claude", "claude/opus", *ARGV], push)
        assert run.reached and run.rc == 0 and run.ran
        line = " ".join(run.args)
        for item in row["run sees?"].split("; "):
            if m := re.fullmatch(r"([A-Z_]+) unset", item):
                assert m.group(1) not in run.env, item
            elif m := re.fullmatch(r"([A-Z_]+)=(.*)", item):
                value = m.group(2).replace("<checkout>", str(run.root))
                assert run.env.get(m.group(1)) == value, item
            elif item == "no --claims":
                assert "--claims" not in run.args
            else:
                assert item in line, item
        assert run.args[:2] == ["-m", "launch.card_run"]
        assert run.args[-4:] == ["--", *ARGV]
    finally:
        push.close()


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-CARD-SWITCH-SELECT"), id=i) for i in IMPL_CASES])
def test_impl_case(case_id: str, tmp_path) -> None:
    _impl(IMPL_CASES[case_id], tmp_path)


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-CARD-SWITCH-SELECT"), id=i) for i in HANDS_CASES])
def test_hands_case(case_id: str, tmp_path) -> None:
    _hands(HANDS_CASES[case_id], tmp_path)


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-CARD-SWITCH-SELECT"), id=i) for i in GETS_CASES])
def test_gets_case(case_id: str, tmp_path) -> None:
    _gets(GETS_CASES[case_id], tmp_path)
