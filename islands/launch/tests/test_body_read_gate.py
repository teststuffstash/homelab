"""Gate checks of the body read cases — carry no rule() label."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from launch import base_read, card_run
from launch.base_read import BaseRead, KeyRead, Refusal, read_base, read_key, refusal, timeout_refusal
from page import table_under
from test_base_read_cases import DISPATCH, PARSER, REF
from test_body_read_cases import (
    ANSWER_BODIES,
    ANSWERS,
    MALFORMED,
    MALFORMED_BODIES,
    STAND_IN_THAT_SLEEPS,
    UNUSABLE,
    UNUSABLE_BODIES,
    block,
)


def test_every_row_has_a_case_and_every_case_a_row() -> None:
    assert set(MALFORMED) == set(MALFORMED_BODIES) and len(MALFORMED) == 10
    assert set(ANSWERS) == set(ANSWER_BODIES) and len(ANSWERS) == 62
    assert set(UNUSABLE) == set(UNUSABLE_BODIES) and len(UNUSABLE) == 12


def test_every_stderr_and_meter_line_matches_a_pattern_of_this_requirement() -> None:
    anyof = json.loads((DISPATCH.parent / "dispatch.schema.json").read_text(encoding="utf-8"))["properties"]["stderr"]["anyOf"]
    pats = [re.compile(a["pattern"]) for a in anyof if "LAUNCH-PREFLIGHT-BODY" in a["x-requirements"]]
    lines = [r["stderr?"] for rows in (MALFORMED, UNUSABLE) for r in rows.values()]
    lines += [r["meter?"] for r in ANSWERS.values() if r["meter?"] != "none"]
    base = table_under("The `Base:` read", page=DISPATCH)
    lines += [r["meter?"] for r in base if r["meter?"] not in ("none", "—")]
    assert lines and all(any(p.search(line) for p in pats) for line in lines), lines


def test_the_parser_is_decided_before_it_is_started() -> None:
    started: list[object] = []
    got = read_key("Base", REF, "", "/nonexistent/issue_body.py", lambda a, s: started.append(a) or (2, "", ""))
    assert isinstance(got, KeyRead) and got.value is None and started == []


def test_an_interpreter_the_reads_own_starter_cannot_start_refuses(monkeypatch) -> None:
    monkeypatch.setattr("launch.base_read.sys.executable", "/nonexistent/python")
    assert read_key("Base", REF, "", str(PARSER)) == refusal(REF)


def test_the_legacy_form_is_asked_for_base_only() -> None:
    argvs: list[list[str]] = []

    def run(argv, _stdin):
        argvs.append(list(argv))
        return 0, "", ""

    for key in ("Base", "Touches", "Budget"):
        read_key(key, REF, "", str(PARSER), run)
    assert [("--legacy" in a) for a in argvs] == [True, False, False]
    assert argvs[0][-2:] == ["--legacy", "agent-session"]


def test_a_base_read_of_a_degrade_is_master_and_arms() -> None:
    r = read_base(REF, block("Base: goal/12-slug"), "/nonexistent/issue_body.py")
    assert isinstance(r, BaseRead) and r.base == "master" and r.arm and len(r.warn) == 1


def test_the_refusal_is_a_function_of_the_issue_alone() -> None:
    assert refusal(REF) == Refusal(1, f"PREFLIGHT REFUSED: malformed machine block on {REF}")


def test_both_starters_of_a_launch_bound_the_parser_at_10_s() -> None:
    assert base_read.PARSER_TIMEOUT == 10 and card_run.PROCESS_TIMEOUT == 10


def test_the_card_runs_touches_read_of_a_parser_that_does_not_end_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parser = tmp_path / "issue_body.py"
    parser.write_text(STAND_IN_THAT_SLEEPS, encoding="utf-8")
    monkeypatch.setattr("launch.card_run.PROCESS_TIMEOUT", 0.2)
    assert read_key("Touches", REF, "", str(parser), card_run.run_process) == timeout_refusal(REF)
