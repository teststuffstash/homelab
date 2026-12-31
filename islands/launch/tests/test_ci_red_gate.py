"""Gate checks of the ci-red cases — carries no rule() label."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

import test_ci_red_answers_cases as answer_cases
from gh_worlds import load_gh_world
from launch.ci_red import CiFailure, check_runs_call, jobs_call, log_call, read_ci_failure, runs_call
from launch.directive import Deferral
from launch.fix_round import pr_call
from test_ci_red_cases import BRANCH, CASE_IDS, CASES, JOB, PR, REPO, ROWS, SHA

WORLD = "homelab-3147-ci-red"
SCHEMA = json.loads((Path(__file__).resolve().parent.parent / "specs" / "context.schema.json").read_text(encoding="utf-8"))
FENCE = "```"


def test_every_row_has_a_case() -> None:
    assert len(ROWS) == 11
    assert len({r.id for r in ROWS}) == 11
    from test_ci_red_cases import test_ci_red_item
    params = test_ci_red_item.pytestmark[0].args[1]
    assert [p.id for p in params] == [r.id for r in ROWS] == CASE_IDS
    assert all(any(m.name == "rule" for m in p.marks) for p in params)
    assert all(CASES[i]["world"] == WORLD for i in CASE_IDS)


def test_every_answer_row_has_a_case() -> None:
    assert len(answer_cases.ROWS) == 26
    assert len({r.id for r in answer_cases.ROWS}) == 26
    params = answer_cases.test_ci_red_answer.pytestmark[0].args[1]
    assert [p.id for p in params] == [r.id for r in answer_cases.ROWS]
    assert all(any(m.name == "rule" for m in p.marks) for p in params)
    assert all(r["world"] == WORLD for r in answer_cases.ROWS)


def test_the_recorded_world_unvaried() -> None:
    world = load_gh_world(WORLD)
    asked: list[str] = []
    texts: list[str] = []

    def read(call):
        asked.append(call)
        return world.answer(call)

    def read_text(call):
        texts.append(call)
        return "a\nb\n"

    result = read_ci_failure(REPO, PR, read, read_text)
    assert asked == [pr_call(REPO, 3147), check_runs_call(REPO, SHA), runs_call(REPO, BRANCH), jobs_call(REPO, 42514820511)]
    assert texts == [log_call(REPO, JOB)]
    text = (
        "## CI Failures (head dd452d85)\n\n| Check | Conclusion | URL |\n|---|---|---|\n"
        "| ci | failure | https://github.com/teststuffstash/homelab/actions/runs/42514820511/job/128835415197 |\n\n"
        f"## Log tail (last 200 lines)\n### ci\n{FENCE}\na\nb\n{FENCE}\n"
    )
    assert result == CiFailure(text, "ci-failure.md  OK")
    assert re.search(SCHEMA["properties"]["bundle"]["properties"]["ci_failure_md"]["pattern"], text)
    pat = SCHEMA["properties"]["bundle"]["properties"]["index"]["items"]["pattern"]
    for line in (
        "ci-failure.md  OK",
        "ci-failure.md  MISSING  No failing check runs found",
        "ci-failure.md  MISSING  PR head unreadable",
        "ci-failure.md  MISSING  check runs unreadable",
    ):
        assert re.search(pat, line), line


R_, N_ = "o/r", 7
P, C = pr_call(R_, N_), check_runs_call(R_, "abcdef0123")
R, J = runs_call(R_, "b"), jobs_call(R_, 5)
LOG = log_call(R_, 9)
def head_run(run_id, conclusion):
    return {"id": run_id, "conclusion": conclusion, "head_sha": "abcdef0123"}


BASE = {
    P: {"head": {"sha": "abcdef0123", "ref": "b"}},
    C: {"check_runs": [{"name": "t", "conclusion": "failure", "html_url": "u"}]},
    R: {"workflow_runs": [{"id": 5, "conclusion": "failure", "head_sha": "abcdef0123"}]},
    J: {"jobs": [{"id": 9, "conclusion": "failure"}]},
}


def run(answers, texts=None, repo=R_, pr=N_):
    calls: list[str] = []
    texts = {} if texts is None else texts

    def read(call):
        calls.append(call)
        return answers[call]

    def read_text(call):
        calls.append(call)
        return texts[call]

    return read_ci_failure(repo, pr, read, read_text), calls


def without(key):
    return {k: v for k, v in BASE.items() if k != key}


def defer(call):
    return Deferral(0, f"→ dispatch deferred — directive unreadable ({call}) — the next pass retries")


@pytest.mark.parametrize("p", [None, [], {}, {"head": {"sha": "abcdef0123"}}, {"head": {"ref": "b"}}, {"head": {"sha": "", "ref": "b"}}])
def test_pr_head_unreadable(p) -> None:
    answers = without(P) if p is None else {**BASE, P: p}
    result, calls = run(answers)
    assert result == CiFailure(None, "ci-failure.md  MISSING  PR head unreadable")
    assert calls == [P]


@pytest.mark.parametrize("c", [None, [], {}, {"check_runs": None}])
def test_check_runs_unreadable(c) -> None:
    answers = without(C) if c is None else {**BASE, C: c}
    result, calls = run(answers)
    assert result == CiFailure(None, "ci-failure.md  MISSING  check runs unreadable")
    assert calls == [P, C]


def test_no_failing_check_run() -> None:
    answers = {**BASE, C: {"check_runs": [{"name": "t", "conclusion": "success"}, {"name": "u", "conclusion": None}, "x"]}}
    result, calls = run(answers)
    assert result == CiFailure(None, "ci-failure.md  MISSING  No failing check runs found")
    assert calls == [P, C]


@pytest.mark.parametrize("r", [None, [], {}, {"workflow_runs": []}, {"workflow_runs": [{"conclusion": "failure", "head_sha": "abcdef0123"}]}])
def test_run_list_defers(r) -> None:
    answers = without(R) if r is None else {**BASE, R: r}
    result, calls = run(answers)
    assert result == defer(R)
    assert calls == [P, C, R]


@pytest.mark.parametrize("j", [None, [], {"jobs": []}, {"jobs": [{"id": 9, "conclusion": "success"}]}])
def test_jobs_defer(j) -> None:
    answers = without(J) if j is None else {**BASE, J: j}
    result, calls = run(answers)
    assert result == defer(J)
    assert calls == [P, C, R, J]


@pytest.mark.parametrize(
    "runs",
    [
        [head_run(4, "skipped"), head_run(5, "failure"), head_run(6, "failure")],
        [head_run(5, None), head_run(6, "success")],
    ],
)
def test_run_selection(runs) -> None:
    result, calls = run({**BASE, R: {"workflow_runs": runs}}, {LOG: "x\n"})
    assert isinstance(result, CiFailure)
    assert J in calls


def _md_tail(md: str) -> list[str]:
    lines = md.splitlines()
    return lines[lines.index(FENCE) + 1:-1]


def test_two_failed_jobs_in_order() -> None:
    jobs = {"jobs": [{"id": 9, "name": "x", "conclusion": "timed_out"}, {"id": 8, "conclusion": "success"},
                     {"id": 7, "name": "y", "conclusion": "failure"}]}
    texts = {LOG: "".join(f"a{i}\n" for i in range(150)), log_call(R_, 7): "".join(f"b{i}\n" for i in range(150))}
    result, calls = run({**BASE, J: jobs}, texts)
    assert calls[-2:] == [log_call(R_, 9), log_call(R_, 7)]
    lines = result.ci_failure_md.splitlines()
    assert lines[lines.index("## Log tail (last 200 lines)") + 1:] == [
        "### x", FENCE, *[f"a{i}" for i in range(150)], FENCE,
        "### y", FENCE, *[f"b{i}" for i in range(150)], FENCE,
    ]
    del texts[log_call(R_, 7)]
    result, _ = run({**BASE, J: jobs}, texts)
    assert result == defer(log_call(R_, 7))


@pytest.mark.parametrize("conclusion", ["success", "cancelled", "timed_out"])
def test_ended_run_without_a_failed_job_gives_no_log(conclusion) -> None:
    answers = {**BASE, R: {"workflow_runs": [head_run(5, conclusion)]}, J: {"jobs": []}}
    result, calls = run(answers)
    assert result.ci_failure_md.endswith("## Log tail (last 200 lines)\n_(no log: no run of the branch can give one)_\n")
    assert calls == [P, C, R, J]


def test_running_run_without_a_failed_job_defers() -> None:
    answers = {**BASE, R: {"workflow_runs": [head_run(5, None)]}, J: {"jobs": []}}
    result, _ = run(answers)
    assert result == defer(J)


@pytest.mark.parametrize("other", ["x", {"id": 5, "conclusion": "failure"}, {"id": 5, "conclusion": None, "head_sha": "old"}])
def test_a_run_not_of_the_head_commit_is_neither_asked_nor_waited_for(other) -> None:
    result, calls = run({**BASE, R: {"workflow_runs": [other]}})
    assert result.ci_failure_md.endswith("_(no log: no run of the branch can give one)_\n")
    assert calls == [P, C, R]


def test_a_third_run_of_the_head_commit_is_asked() -> None:
    runs = {"workflow_runs": [head_run(3, "success"), head_run(4, "cancelled"), head_run(5, None)]}
    empty = {jobs_call(R_, 3): {"jobs": []}, jobs_call(R_, 4): {"jobs": []}}
    result, calls = run({**BASE, R: runs, **empty}, {LOG: "x\n"})
    assert result.index == "ci-failure.md  OK"
    assert calls[3:] == [jobs_call(R_, 3), jobs_call(R_, 4), J, LOG]


def test_a_further_run_with_no_id_names_the_run_list() -> None:
    runs = {"workflow_runs": [head_run(3, "success"), {"conclusion": "timed_out", "head_sha": "abcdef0123"}]}
    result, _ = run({**BASE, R: runs, jobs_call(R_, 3): {"jobs": []}})
    assert result == defer(R)


def test_further_runs_with_no_failed_job_and_none_running_give_no_log() -> None:
    runs = {"workflow_runs": [head_run(3, "success"), head_run(5, "cancelled")]}
    result, calls = run({**BASE, R: runs, jobs_call(R_, 3): {"jobs": []}, J: {"jobs": []}})
    assert result.ci_failure_md.endswith("_(no log: no run of the branch can give one)_\n")
    assert calls[3:] == [jobs_call(R_, 3), J]


def test_third_page_of_check_runs() -> None:
    full = {"check_runs": [{"name": "s", "conclusion": "success"}] * 100}
    pages = {C: full, check_runs_call(R_, "abcdef0123", 2): full, check_runs_call(R_, "abcdef0123", 3): BASE[C]}
    result, calls = run({**BASE, **pages}, {LOG: "x\n"})
    assert result.index == "ci-failure.md  OK"
    assert calls[1:4] == list(pages)


def test_tail_is_200_lines() -> None:
    result, _ = run(BASE, {LOG: "".join(f"l{i}\n" for i in range(1, 201))})
    assert _md_tail(result.ci_failure_md) == [f"l{i}" for i in range(1, 201)]
    result, _ = run(BASE, {LOG: "".join(f"l{i}\n" for i in range(1, 202))})
    tail = _md_tail(result.ci_failure_md)
    assert len(tail) == 200 and tail[0] == "l2" and tail[-1] == "l201"


@pytest.mark.parametrize("log", ["", "\n", " \n\t\n", None, "missing"])
def test_empty_log_defers(log) -> None:
    texts = {} if log == "missing" else {LOG: log}
    result, _ = run(BASE, texts)
    assert result == defer(LOG)


def test_several_failing_checks_in_order() -> None:
    checks = {"check_runs": [
        {"name": "a", "conclusion": "timed_out", "html_url": "u1"},
        {"name": "b", "conclusion": "skipped", "html_url": "u2"},
        {"name": "c", "conclusion": "failure", "html_url": "u3"},
    ]}
    result, _ = run({**BASE, C: checks}, {LOG: "x\n"})
    assert "|---|---|---|\n| a | timed_out | u1 |\n| c | failure | u3 |\n\n## Log tail" in result.ci_failure_md


def test_no_environment_no_output(monkeypatch, capsys) -> None:
    monkeypatch.setattr("os.environ", {})
    result, _ = run(BASE, {LOG: "x\n"})
    assert result.index == "ci-failure.md  OK"
    out = capsys.readouterr()
    assert out.out == "" and out.err == ""
