"""The 26 labelled LAUNCH-BUNDLE-CI-RED cases of "An answer that fails, is odd or holds two", run over
the recorded world `homelab-3147-ci-red`.

id = the row's description cell. Every recorded answer is served by the strict reader; a varied answer is
a copy, the world's own answer is never changed. The world holds no log (a log is text), so each row's
`log` cell is the answer of its log reads.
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
from launch.fix_round import pr_call
from page import table_under

CONTEXT = Path(__file__).resolve().parent.parent / "specs" / "context.md"
ROWS = table_under("An answer that fails, is odd or holds two", page=CONTEXT)
CASES = {r.id: r for r in ROWS}
CASE_IDS = [r.id for r in ROWS]
REPO, PR = "teststuffstash/homelab", 3147
SHA = "dd452d85dc02f12d0fbfd5c794eeec51bbe96770"
BRANCH = "spike/agent-loop-subcut"
RUN, JOB = 42514820511, 128835415197
OTHER = 42514817988
SUCCESS_ABOVE = (f"run {RUN} has its conclusion replaced by success and its job {JOB} has its conclusion replaced by "
                 "success; ")
EARLIER = (42509882186, 42418628791)  # the CI runs of f0d7d45f and f07fd57d, both concluded failure


def _named_read(call: str) -> str:
    """A call as the `reads?` cell names it; a call the legend has no name for stays whole."""
    names = {pr_call(REPO, PR): "PR", check_runs_call(REPO, SHA): "check runs", runs_call(REPO, BRANCH): "run list"}
    names[check_runs_call(REPO, SHA, 2)] = "check runs page 2"
    if call in names:
        return names[call]
    for pattern, name in ((r"/actions/runs/(\d+)/jobs\?", "jobs"), (r"/actions/jobs/(\d+)/logs$", "log")):
        m = re.search(pattern, call)
        if m:
            built = jobs_call if name == "jobs" else log_call
            if call == built(REPO, int(m.group(1))):
                return f"{name} {m.group(1)}"
    return call


def _only(items: list, key: str, value: object) -> dict:
    named = [x for x in items if x[key] == value]
    assert len(named) == 1
    return named[0]


def _run(answer: dict, run_id: int) -> dict:
    return _only(answer["workflow_runs"], "id", run_id)


def _earlier_failed(answer: dict) -> list[dict]:
    """The two runs of earlier commits the world records as concluded failure."""
    runs = [_run(answer, i) for i in EARLIER]
    assert [(r["head_sha"][:8], r["conclusion"]) for r in runs] == [("f0d7d45f", "failure"), ("f07fd57d", "failure")]
    return runs


def _stated_jobs(varied: str) -> dict | None:
    """The jobs answer of the further run, which the world does not hold: the `varied` cell states it whole."""
    m = re.search(rf"the jobs read of run {OTHER} answers (one job|two jobs): (.+)$", varied)
    if not m:
        return None
    job = r"id (\d+), name (\w+), status (\w+), conclusion (\w+)"
    jobs = [
        {"id": int(i), "name": n, "status": s, "conclusion": None if c == "null" else c}
        for i, n, s, c in re.findall(job, m[2])
    ]
    assert len(jobs) == {"one job": 1, "two jobs": 2}[m[1]]
    assert re.fullmatch(rf"{job}(, and {job})?", m[2]), m[2]
    return {"total_count": len(jobs), "jobs": jobs}


def _vary(varied: str, call: str, answer: dict) -> None:
    """Apply the `varied` cell to `answer` (a copy) if it names this read; raise if it fails the read."""
    read = _named_read(call)
    if varied == "nothing":
        return
    if varied == "the PR read fails":
        if read == "PR":
            raise RuntimeError("boom")
    elif m := re.fullmatch(r"the PR answer's head\.(sha|ref) is removed", varied):
        if read == "PR":
            del answer["head"][m[1]]
    elif varied == "the check-runs answer's check_runs is removed":
        if read == "check runs":
            del answer["check_runs"]
    elif m := re.fullmatch(r"the conclusion of the check run (.+) is replaced by (\w+)", varied):
        if read == "check runs":
            _only(answer["check_runs"], "name", m[1])["conclusion"] = m[2]
    elif varied == "the check-runs answer is two pages: 100 copies of approve / approve, then ci":
        if read == "check runs":
            answer["check_runs"] = [_only(answer["check_runs"], "name", "approve / approve")] * 100
        elif read == "check runs page 2":
            answer["check_runs"] = [_only(answer["check_runs"], "name", "ci")]
    elif varied == ("the check-runs answer's first page is 100 copies of approve / approve, "
                    "and the read of its second page fails"):
        if read == "check runs":
            answer["check_runs"] = [_only(answer["check_runs"], "name", "approve / approve")] * 100
        elif read == "check runs page 2":
            raise RuntimeError("boom")
    elif varied == ("the three runs of the run list concluded failure each have their conclusion replaced by success, "
                    f"and the conclusion of job {JOB} is replaced by success"):
        if read == "run list":
            failed = [r for r in answer["workflow_runs"] if r["conclusion"] == "failure"]
            assert len(failed) == 3
            for r in failed:
                r["conclusion"] = "success"
        elif read == f"jobs {RUN}":
            _only(answer["jobs"], "id", JOB)["conclusion"] = "success"
    elif varied == ("of the three runs concluded failure, 42514820511 has its conclusion replaced by success and the "
                    "CI runs of f0d7d45f and f07fd57d have their status replaced by in_progress and their conclusion "
                    f"by null, and the conclusion of job {JOB} is replaced by success"):
        if read == "run list":
            _run(answer, RUN)["conclusion"] = "success"
            for run in _earlier_failed(answer):
                run["status"], run["conclusion"] = "in_progress", None
        elif read == f"jobs {RUN}":
            _only(answer["jobs"], "id", JOB)["conclusion"] = "success"
    elif varied.startswith(SUCCESS_ABOVE):
        rest = varied.removeprefix(SUCCESS_ABOVE)
        if read == "run list":
            _run(answer, RUN)["conclusion"] = "success"
            other = _run(answer, OTHER)
            if rest.startswith(f"run {OTHER} has its conclusion replaced by timed_out, "):
                other["conclusion"] = "timed_out"
            else:
                assert rest.startswith(f"run {OTHER} has its status replaced by in_progress and its conclusion by null, ")
                other["status"], other["conclusion"] = "in_progress", None
        elif read == f"jobs {RUN}":
            _only(answer["jobs"], "id", JOB)["conclusion"] = "success"
        elif read == f"jobs {OTHER}" and rest.endswith(f"the jobs read of run {OTHER} fails"):
            raise RuntimeError("boom")
    elif varied == (f"run {RUN} has its status replaced by in_progress and its conclusion by null, and its job {JOB} "
                    "has its status replaced by in_progress and its conclusion by null; the CI runs of f0d7d45f and "
                    "f07fd57d stay concluded failure"):
        if read == "run list":
            _earlier_failed(answer)
            run = _run(answer, RUN)
            run["status"], run["conclusion"] = "in_progress", None
        elif read == f"jobs {RUN}":
            job = _only(answer["jobs"], "id", JOB)
            job["status"], job["conclusion"] = "in_progress", None
    elif varied == (f"run {RUN} has its conclusion replaced by timed_out; the CI runs of f0d7d45f and f07fd57d "
                    "stay concluded failure"):
        if read == "run list":
            _earlier_failed(answer)
            _run(answer, RUN)["conclusion"] = "timed_out"
    elif varied == f"the run-list answer holds its last eight runs only: runs {RUN} and {OTHER} are removed":
        if read == "run list":
            assert [r["id"] for r in answer["workflow_runs"][:2]] == [RUN, OTHER]
            del answer["workflow_runs"][:2]
            assert len(answer["workflow_runs"]) == 8
    elif varied == f"the id of run {RUN} is removed":
        if read == "run list":
            del _run(answer, RUN)["id"]
    elif varied == "every run of the run list has its conclusion replaced by skipped":
        if read == "run list":
            for r in answer["workflow_runs"]:
                r["conclusion"] = "skipped"
    elif varied == "the run-list answer's workflow_runs is an empty list":
        if read == "run list":
            answer["workflow_runs"] = []
    elif m := re.fullmatch(r"the jobs read of run (\d+) fails", varied):
        if read == f"jobs {m[1]}":
            raise RuntimeError("boom")
    elif m := re.fullmatch(r"the conclusion of job (\d+) is replaced by (\w+)", varied):
        if read == f"jobs {RUN}":
            _only(answer["jobs"], "id", int(m[1]))["conclusion"] = m[2]
    elif m := re.fullmatch(r"the jobs answer holds a second job after the recorded one: id (\d+), name (\w+), "
                           r"concluded (\w+)", varied):
        if read == f"jobs {RUN}":
            assert len(answer["jobs"]) == 1
            answer["jobs"].append({"id": int(m[1]), "name": m[2], "conclusion": m[3]})
    else:
        pytest.fail(f"unknown varied cell {varied!r}")


def _log_answers(cell: str) -> list[str | None]:
    """The `log` cell as the answers of the log reads, in order; None = that read fails."""
    if cell == "—":
        return []
    answers: list[str | None] = []
    for part in cell.split(", then "):
        if part == "the read fails":
            answers.append(None)
        elif part == "white space":
            answers.append("  \t \n\t  \n")
        else:
            m = re.fullmatch(r"(\d+) lines", part)
            assert m, cell
            answers.append("".join(f"line {i}\n" for i in range(1, int(m[1]) + 1)))
    return answers


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-BUNDLE-CI-RED"), id=i) for i in CASE_IDS])
def test_ci_red_answer(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    world = load_gh_world(row["world"])
    varied, log_cell = row["varied"], row["log"]
    logs = _log_answers(log_cell)
    asked: list[str] = []

    def read(call: str):
        asked.append(call)
        # the world holds one page: a further page is a copy of the first, which `_vary` replaces or fails
        recorded = check_runs_call(REPO, SHA) if call == check_runs_call(REPO, SHA, 2) else call
        stated = _stated_jobs(varied) if call == jobs_call(REPO, OTHER) else None
        if call == jobs_call(REPO, OTHER) and stated is None:
            answer = {}  # the row says the read fails; `_vary` raises
            _vary(varied, call, answer)
            pytest.fail(f"a jobs read the row states no answer for: {call}")
        answer = stated if stated is not None else copy.deepcopy(world.answer(recorded))
        _vary(varied, call, answer)
        return answer

    def read_text(call: str) -> str:
        asked.append(call)
        assert logs, f"a log read the row states no answer for: {call}"
        text = logs.pop(0)
        if text is None:
            raise RuntimeError("boom")
        return text

    with allure.step(f"when the varied answers are {varied} and the log is {log_cell}"):
        result = read_ci_failure(REPO, PR, read, read_text)

    reads_cell = row["reads?"]
    with allure.step(f"then the reads are {reads_cell}"):
        assert ", ".join(_named_read(c) for c in asked) == reads_cell
        assert logs == []

    rc_cell, item_cell, call_cell = row["rc?"], row["item?"], row["call?"]
    with allure.step(f"then the dispatch ends with {rc_cell} and the call {call_cell}"):
        if rc_cell == "—":
            assert call_cell == "—"
            assert isinstance(result, CiFailure)
        else:
            assert rc_cell == "0 (deferred)"
            assert item_cell == "—"
            assert result == Deferral(0, f"→ dispatch deferred — directive unreadable ({call_cell}) — the next pass retries")

    with allure.step(f"then the item is {item_cell}"):
        if item_cell == "—":
            assert isinstance(result, Deferral)
            return
        assert isinstance(result, CiFailure)
        index, *stated = item_cell.split("; ")
        assert result.index == index
        if not index.endswith("  OK"):
            assert stated == []
            assert result.ci_failure_md is None
            return
        table_cell, *tail_cells = stated
        lines = result.ci_failure_md.splitlines()
        rows = [ln.split(" | ") for ln in lines if ln.startswith("| ") and not ln.startswith("| Check ")]
        assert table_cell.startswith("table: ")
        assert [f"{r[0].removeprefix('| ')} / {r[1]}" for r in rows] == table_cell.removeprefix("table: ").split(", ")
        below = lines[lines.index("## Log tail (last 200 lines)") + 1:]
        if tail_cells[0].startswith("no tail: "):
            assert below == [tail_cells[0].removeprefix("no tail: ")]
            return
        tails = _tails(below)
        if tail_cells[0].startswith("tail: "):
            assert len(tails) == 1
            tails = {"tail": next(iter(tails.values()))}
        stated_tails = [re.fullmatch(r"(.+): (.+) to (.+)", c).groups() for c in tail_cells]
        assert [(n, t[0], t[-1]) for n, t in tails.items()] == stated_tails


def _tails(below: list[str]) -> dict[str, list[str]]:
    """Each `### <job>` line and its fenced block, in the file's order; nothing else stands there."""
    tails: dict[str, list[str]] = {}
    while below:
        assert below[0].startswith("### ") and below[1] == "```", below[:2]
        end = below.index("```", 2)
        tails[below[0].removeprefix("### ")] = below[2:end]
        below = below[end + 1:]
    return tails
