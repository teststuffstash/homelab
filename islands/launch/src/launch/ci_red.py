"""The ci-red item of the bundle — LAUNCH-BUNDLE-CI-RED (specs/context.md).

`read_ci_failure(repo, pr, read, read_text)` takes an injected `read(call)` that answers the parsed
JSON of one REST call and an injected `read_text(call)` that answers the text of one (both raise when
the call fails), and answers a `CiFailure` (`ci-failure.md`, or None, and its `index.txt` line) or a
`Deferral` (exit 0, one line): the failing check runs of the PR's head commit and the last 200 lines
of the log of the failed jobs of the selected run. It prints nothing, reads no environment variable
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


@dataclass(frozen=True)
class CiFailure:
    ci_failure_md: str | None
    index: str


def check_runs_call(repo: str, sha: str) -> str:
    return f"GET /repos/{repo}/commits/{sha}/check-runs?per_page={PAGE}"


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

    try:
        checks = read(check_runs_call(repo, sha))
    except Exception:
        return _missing("check runs unreadable")
    if not isinstance(checks, dict) or not isinstance(checks.get("check_runs"), list):
        return _missing("check runs unreadable")
    failing = [c for c in checks["check_runs"] if _failing(c)]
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
    run = next((r for r in wf if isinstance(r, dict) and r.get("conclusion") == "failure"), wf[0])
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
        return _deferral(jcall)

    lines: list[str] = []
    lcall = jcall
    for job in failed_jobs:
        lcall = log_call(repo, job.get("id"))
        try:
            text = read_text(lcall)
        except Exception:
            return _deferral(lcall)
        if not isinstance(text, str):
            return _deferral(lcall)
        lines.extend(text.splitlines())
    tail = lines[-TAIL:]
    if not any(line.strip() for line in tail):
        return _deferral(lcall)

    out = [f"## CI Failures (head {sha[:8]})", "", "| Check | Conclusion | URL |", "|---|---|---|"]
    out += [f"| {c.get('name')} | {c.get('conclusion')} | {c.get('html_url')} |" for c in failing]
    out += ["", f"## Log tail (last {TAIL} lines)", "```", *tail, "```"]
    return CiFailure("\n".join(out) + "\n", "ci-failure.md  OK")
