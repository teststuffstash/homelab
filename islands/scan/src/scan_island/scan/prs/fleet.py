"""The fleet hold of a `ci-red` unit (specs/scan-decision.md §SCAN-CLAUSE-PR): a red the pull request did not cause holds the unit.

`hold` reads the pull request's own failed `<job>/<step>` — the newest failed `ci` run of its head commit
(`gh run list --repo <r> --commit <oid> --workflow ci --status failure --json databaseId,conclusion,createdAt,headSha,status`, the newest by `createdAt`) and that run's jobs
(`gh run view <id> --repo <r> --json jobs`) — then holds it when `master`'s newest completed `ci` run
(`gh run list --repo <r> --branch master --workflow ci --status completed --limit 1 --json databaseId,conclusion,createdAt,headSha,status`, and its jobs) failed at the same
`<job>/<step>` (`master-red`), or when another open pull request's comment by an App holds the line
`ci-cause: <job>/<step> class=infra|environment basis=<basis>` (whitespace runs folded) created 24 hours or less before the run (`fleet-class`).
Fail-open: an unreadable read holds nothing and `unreadable` is set. Writes nothing.
"""

from __future__ import annotations

import re

from ... import renovate
from ...strict import Nullable
from . import currency, marker

WINDOW_S = 86400
RUN_FIELDS = "databaseId,conclusion,createdAt,headSha,status"
RUNS = [{"databaseId": int, "createdAt": str}]
MASTER_RUNS = [{"databaseId": int, "conclusion": str}]
JOBS = {"jobs": [{"name": str, "conclusion": Nullable(str), "steps": [{"name": str, "conclusion": renovate.Nullable(str)}]}]}
FAILED = ("failure", "timed_out")


def failed_steps(repo: str, run: int) -> list[str] | None:
    """Every `<job>/<step>` whose step concluded failure in the run, in order; None when the jobs read is unreadable."""
    read = renovate.read("run", "view", str(run), "--repo", repo, "--json", "jobs", shape=JOBS)
    if read is None:
        return None
    return [f"{j['name']}/{s['name']}" for j in read["jobs"] for s in j["steps"] if s["conclusion"] in FAILED]


def own(repo: str, oid: str) -> tuple[str, str] | None | bool:
    """`(<job>/<step>, the run's createdAt)` of the newest failed `ci` run of the commit; None when there is none; False when unreadable."""
    runs = renovate.read("run", "list", "--repo", repo, "--commit", oid, "--workflow", "ci", "--status", "failure",
                         "--json", RUN_FIELDS, shape=RUNS)
    if runs is None:
        return False
    if not runs:
        return None
    newest = max(runs, key=lambda r: r["createdAt"])
    steps = failed_steps(repo, newest["databaseId"])
    if steps is None:
        return False
    return (steps[0], newest["createdAt"]) if steps else None


def master_red(repo: str, step: str) -> bool | None:
    """Whether master's newest completed `ci` run failed at `step`; None when unreadable."""
    runs = renovate.read("run", "list", "--repo", repo, "--branch", "master", "--workflow", "ci", "--status", "completed", "--limit", "1",
                         "--json", RUN_FIELDS, shape=MASTER_RUNS)
    if runs is None:
        return None
    if not runs or runs[0]["conclusion"] not in FAILED:
        return False
    steps = failed_steps(repo, runs[0]["databaseId"])
    return None if steps is None else step in steps


def fleet_class(repo: str, n: int, others: list[int], step: str, run_at: str) -> bool | None:
    """Whether another open pull request holds a `ci-cause:` marker of an App for `step`, class `infra` or `environment`, within a day of `run_at`; None when unreadable."""
    want = re.compile(rf"ci-cause: {re.escape(step)} class=(?:infra|environment) basis=.+")
    ran = currency._seconds(run_at)
    for m in others:
        try:
            comments = marker.read(repo, m)
        except LookupError:
            return None
        for c in comments:
            at = currency._seconds(c["created_at"])
            if c["user"] is None or c["user"]["type"] != "Bot" or ran is None or at is None or not 0 <= ran - at <= WINDOW_S:
                continue
            if any(want.fullmatch(" ".join(line.split())) for line in (c["body"] or "").splitlines()):
                return True
    return False


def hold(repo: str, pr: dict, others: list[int]) -> tuple[str | None, bool]:
    """`(the report line, unreadable)`: `report ci-red-held <repo>#<n> <arm> <job>/<step>` or None, and whether a read was unreadable (it holds nothing)."""
    n = pr["number"]
    found = own(repo, pr["headRefOid"])
    if found is False:
        return None, True
    if found is None:
        return None, False
    step, run_at = found
    unreadable = False
    red = master_red(repo, step)
    if red:
        return f"report ci-red-held {repo}#{n} master-red {step}", False
    unreadable = red is None
    cls = fleet_class(repo, n, others, step, run_at)
    if cls:
        return f"report ci-red-held {repo}#{n} fleet-class {step}", False
    return None, unreadable or cls is None


