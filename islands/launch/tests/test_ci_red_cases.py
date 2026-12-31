"""The 11 labelled LAUNCH-BUNDLE-CI-RED cases: the rows of "Which run's log", run over the recorded
world `homelab-3147-ci-red`.

id = the row's description cell. The world holds no log (a log is text), so each row's `log` cell is the
whole answer of the one log read; a varied answer is a copy, the world's own answer is never changed.
"""

from __future__ import annotations

import copy
import re
from pathlib import Path

import allure
import pytest

from conftest import rule
from gh_worlds import load_gh_world
from launch.ci_red import CiFailure, check_runs_call, jobs_call, log_call, read_ci_failure, runs_call
from launch.directive import Deferral
from page import table_under

CONTEXT = Path(__file__).resolve().parent.parent / "specs" / "context.md"
ROWS = table_under("Which run's log", page=CONTEXT)
CASES = {r.id: r for r in ROWS}
CASE_IDS = [r.id for r in ROWS]
REPO, PR = "teststuffstash/homelab", 3147
SHA = "dd452d85dc02f12d0fbfd5c794eeec51bbe96770"
BRANCH = "spike/agent-loop-subcut"
JOB = 128835415197


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-BUNDLE-CI-RED"), id=i) for i in CASE_IDS])
def test_ci_red_item(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    world = load_gh_world(row["world"])
    asked: list[str] = []
    asked_text: list[str] = []
    checks_cell, runs_cell, log_cell = row["checks"], row["runs"], row["log"]

    def read(call: str):
        asked.append(call)
        if call == check_runs_call(REPO, SHA):
            answer = copy.deepcopy(world.answer(call))
            if checks_cell == "as recorded":
                return answer
            m = re.fullmatch(r"the conclusion of ci replaced by (\w+)", checks_cell)
            assert m, checks_cell
            named = [c for c in answer["check_runs"] if c["name"] == "ci"]
            assert len(named) == 1
            named[0]["conclusion"] = m.group(1)
            return answer
        if call == runs_call(REPO, BRANCH):
            assert runs_cell != "—"
            if runs_cell == "the read fails":
                raise RuntimeError("boom")
            answer = copy.deepcopy(world.answer(call))
            if runs_cell == "as recorded":
                return answer
            runs = answer["workflow_runs"]
            if runs_cell.startswith("the first two runs change places"):
                runs[0], runs[1] = runs[1], runs[0]
            elif runs_cell.startswith("the three runs concluded failure"):
                failed = [r for r in runs if r["conclusion"] == "failure"]
                assert len(failed) == 3
                if runs_cell.endswith("conclusion replaced by timed_out"):
                    for r in failed:
                        r["conclusion"] = "timed_out"
                else:
                    assert "status replaced by in_progress and their conclusion by null" in runs_cell
                    for r in failed:
                        r["status"], r["conclusion"] = "in_progress", None
                    if "the first two runs change places" in runs_cell:
                        runs[0], runs[1] = runs[1], runs[0]
            elif runs_cell == "workflow_runs replaced by an empty list":
                answer["workflow_runs"] = []
            else:
                pytest.fail(f"unknown runs cell {runs_cell!r}")
            return answer
        return world.answer(call)

    def read_text(call: str) -> str:
        asked_text.append(call)
        assert call == log_call(REPO, JOB)
        assert log_cell != "—"
        if log_cell == "the read fails":
            raise RuntimeError("boom")
        if log_cell == "empty":
            return ""
        m = re.fullmatch(r"(\d+) lines", log_cell)
        assert m, log_cell
        return "".join(f"line {i}\n" for i in range(1, int(m.group(1)) + 1))

    with allure.step(f"when the checks are {checks_cell}, the runs {runs_cell} and the log {log_cell}"):
        result = read_ci_failure(REPO, PR, read, read_text)

    sel = row["selected?"]
    with allure.step(f"then the run whose jobs are read is {sel}"):
        jobs_asked = [c for c in asked if "/jobs?" in c]
        assert jobs_asked == ([] if sel == "—" else [jobs_call(REPO, int(sel))])
        assert (runs_call(REPO, BRANCH) in asked) == (runs_cell != "—")
        assert bool(asked_text) == (log_cell != "—")

    rc_cell, item_cell = row["rc?"], row["item?"]
    with allure.step(f"then the dispatch ends with {rc_cell}"):
        if rc_cell == "—":
            assert isinstance(result, CiFailure)
        else:
            assert rc_cell == "0 (deferred)"
            assert item_cell == "—"
            assert isinstance(result, Deferral)
            assert result.rc == 0
            assert result.line.startswith("→ dispatch deferred — directive unreadable (GET /repos/")
            assert result.line.endswith(") — the next pass retries")

    with allure.step(f"then the item is {item_cell}"):
        if item_cell != "—":
            assert isinstance(result, CiFailure)
            parts = item_cell.split("; ")
            assert len(parts) in (1, 3)
            assert result.index == parts[0]
            if parts[0].endswith("  OK"):
                assert len(parts) == 3
                md = result.ci_failure_md
                assert md is not None and md.startswith("## CI Failures (head dd452d85)\n")
                name, conclusion = re.fullmatch(r"table: (.+) / (.+)", parts[1]).groups()
                lines = md.splitlines()
                table = [ln for ln in lines if ln.startswith("| ") and not ln.startswith("| Check ")]
                assert len(table) == 1
                assert table[0].startswith(f"| {name} | {conclusion} | https://")
                first, last = re.fullmatch(r"tail: (.+) to (.+)", parts[2]).groups()
                assert lines[-1] == "```"
                fence = lines.index("```")
                assert lines[fence - 1] == "### ci"
                tail = lines[fence + 1:-1]
                assert tail[0] == first and tail[-1] == last and len(tail) <= 200
            else:
                assert len(parts) == 1
                assert result.ci_failure_md is None
