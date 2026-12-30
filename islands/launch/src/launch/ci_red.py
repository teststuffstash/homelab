"""The ci-red item of the bundle — LAUNCH-BUNDLE-CI-RED (specs/context.md).

`read_ci_failure(repo, pr, read, read_text)` takes an injected `read(call)` that answers the parsed
JSON of one REST call and an injected `read_text(call)` that answers the text of one (both raise when
the call fails), and answers a `CiFailure` (`ci-failure.md`, or None, and its `index.txt` line) or a
`Deferral` (exit 0, one line): the failing check runs of the PR's head commit, every page of them, and
the last 200 lines of the log of each failed job of the selected run. It prints nothing, reads no environment variable
and ends no process.

This leg does not build: knowing that a ride is a fix round and which PR is its open PR, and the
delivery of the file (`delivery.py`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from launch.directive import PAGE, Deferral
from launch.fix_round import pr_call

TAIL = 200
NO_LOG = "_(no log: no run of the branch can give one)_"


@dataclass(frozen=True)
class CiFailure:
    ci_failure_md: str | None
    index: str


def check_runs_call(repo: str, sha: str, page: int = 1) -> str:
    call = f"GET /repos/{repo}/commits/{sha}/check-runs?per_page={PAGE}"
    return call if page == 1 else f"{call}&page={page}"


def runs_call(repo: str, branch: str) -> str:
    return f"GET /repos/{repo}/actions/runs?branch={branch}&per_page={PAGE}"


def jobs_call(repo: str, run_id: int) -> str:
    return f"GET /repos/{repo}/actions/runs/{run_id}/jobs?per_page={PAGE}"


def log_call(repo: str, job_id: int) -> str:
    return f"GET /repos/{repo}/actions/jobs/{job_id}/logs"


def _deferral(call: str) -> Deferral:
    return Deferral(0, f"→ dispatch deferred — directive unreadable ({call}) — the next pass retries")


def _missing(reason: str) -> CiFailure:
    return CiFailure(None, f"ci-failure.md  MISSING  {reason}")


def _failing(item: Any) -> bool:
    return isinstance(item, dict) and item.get("conclusion") in ("failure", "timed_out")


def _concluded(run: Any, conclusion: str) -> bool:
    return isinstance(run, dict) and run.get("conclusion") == conclusion


def _nonempty_str(v: Any) -> bool:
    return isinstance(v, str) and v != ""


def read_ci_failure(
    repo: str, pr: int, read: Callable[[str], Any], read_text: Callable[[str], str]
) -> CiFailure | Deferral:
    try:
        p = read(pr_call(repo, pr))
    except Exception:
        return _missing("PR head unreadable")
    head = p.get("head") if isinstance(p, dict) else None
    if not isinstance(head, dict) or not _nonempty_str(head.get("sha")) or not _nonempty_str(head.get("ref")):
        return _missing("PR head unreadable")
    sha, branch = head["sha"], head["ref"]

    checks = _check_runs(repo, sha, read)
    if checks is None:
        return _missing("check runs unreadable")
    failing = [c for c in checks if _failing(c)]
    if not failing:
        return _missing("No failing check runs found")

    rcall = runs_call(repo, branch)
    try:
        runs = read(rcall)
    except Exception:
        return _deferral(rcall)
    if not isinstance(runs, dict) or not isinstance(runs.get("workflow_runs"), list) or not runs["workflow_runs"]:
        return _deferral(rcall)
    wf = runs["workflow_runs"]
    run = next((r for r in wf if _concluded(r, "failure")), None)
    if run is None:
        run = next((r for r in wf if not _concluded(r, "skipped")), None)
    tails: list[str] = []
    if run is not None:
        got = _job_tails(repo, run, rcall, read, read_text)
        if isinstance(got, Deferral):
            return got
        tails = got
        if not tails and any(isinstance(r, dict) and r.get("conclusion") is None for r in wf):
            return _deferral(jobs_call(repo, run["id"]))

    out = [f"## CI Failures (head {sha[:8]})", "", "| Check | Conclusion | URL |", "|---|---|---|"]
    out += [f"| {c.get('name')} | {c.get('conclusion')} | {c.get('html_url')} |" for c in failing]
    out += ["", f"## Log tail (last {TAIL} lines)", *(tails or [NO_LOG])]
    return CiFailure("\n".join(out) + "\n", "ci-failure.md  OK")


def _check_runs(repo: str, sha: str, read: Callable[[str], Any]) -> list[Any] | None:
    """The check runs of every page, in order; None when a page fails or holds no list."""
    found: list[Any] = []
    page = 1
    while True:
        try:
            answer = read(check_runs_call(repo, sha, page))
        except Exception:
            return None
        if not isinstance(answer, dict) or not isinstance(answer.get("check_runs"), list):
            return None
        found.extend(answer["check_runs"])
        if len(answer["check_runs"]) != PAGE:
            return found
        page += 1


def _job_tails(
    repo: str, run: Any, rcall: str, read: Callable[[str], Any], read_text: Callable[[str], str]
) -> list[str] | Deferral:
    """Each failed job's name and fenced tail; empty when the run has ended and can give no log."""
    run_id = run.get("id") if isinstance(run, dict) else None
    if not isinstance(run_id, int) or isinstance(run_id, bool):
        return _deferral(rcall)

    jcall = jobs_call(repo, run_id)
    try:
        jobs = read(jcall)
    except Exception:
        return _deferral(jcall)
    if not isinstance(jobs, dict) or not isinstance(jobs.get("jobs"), list):
        return _deferral(jcall)
    failed_jobs = [j for j in jobs["jobs"] if _failing(j)]
    if not failed_jobs:
        if run.get("conclusion") not in (None, "failure"):
            return []
        return _deferral(jcall)

    out: list[str] = []
    for job in failed_jobs:
        lcall = log_call(repo, job.get("id"))
        try:
            text = read_text(lcall)
        except Exception:
            return _deferral(lcall)
        if not isinstance(text, str):
            return _deferral(lcall)
        tail = text.splitlines()[-TAIL:]
        if not any(line.strip() for line in tail):
            return _deferral(lcall)
        out += [f"### {job.get('name')}", "```", *tail, "```"]
    return out
