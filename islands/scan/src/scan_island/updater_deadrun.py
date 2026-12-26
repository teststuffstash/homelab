"""Leg 4 of the updater: start again a workflow run that died at an armed pull request's head (SCAN-UPDATER-DEADRUN, ADR-162).

A run that died is no verdict on the diff: no step of it failed. The leg reads the runs at the head of each armed,
not-CLEAN, unparked entry of the updater's snapshot and re-runs the dead ones (a `startup_failure`, which GitHub will not
re-run, by re-firing the `labeled` event), at most `UPDATER_DEADRUN_MAX` times a head, counted by the `ci-retry` events
of the pull request's `agent-summary` comment. Every call, the reads included, rides `UPDATER_LABEL_TOKEN` and no other
token. `UPDATER_DEADRUN=0` turns the leg off. It changes no exit code.
"""

import datetime as dt
import json
import os
import sys

from . import gh
from .grammar import EVENT, SUMMARY
from .strict import Nullable, lacking

PARKED = ("major/awaiting-human", "agent/error", "agent/arbitrate", "merge-conflict")
SATISFIED = ("success", "skipped", "neutral")
DIED = ("failure", "timed_out", "cancelled", "startup_failure")
KIND = "ci-retry"  # the event's kind, and the label whose add and remove re-fire `labeled`

# The fields updater.schema.json requires of each read: `/properties/<name>`.
WORKFLOW_RUNS_READ = {"workflow_runs": [{"id": int, "workflow_id": int, "name": str, "status": str, "conclusion": Nullable(str), "created_at": str, "updated_at": str}]}
RUN_JOBS_READ = {"jobs": [{"conclusion": Nullable(str), "steps": [{"conclusion": Nullable(str)}]}]}
COMMENTS_READ = [{"id": int, "body": str}]


def _at(stamp: str) -> dt.datetime:
    return dt.datetime.fromisoformat(stamp)


def _read(token: str, path: str, shape: object, pages: bool = False) -> object | None:
    """One `gh api` read, strict: None when the call failed, the body is not JSON, or it lacks a field `shape` requires.
    `pages`: every page of a list read, as one list."""
    result = gh.run("api", path, *(["--paginate", "--slurp"] if pages else []), token=token)
    if result.returncode:
        return None
    try:
        data = json.loads(result.stdout)
    except ValueError:
        return None
    if pages:
        if not isinstance(data, list) or not all(isinstance(page, list) for page in data):
            return None
        data = [item for page in data for item in page]
    return None if lacking(data, shape) else data


def _hold(slug: str, n: int, what: str) -> None:
    print(f"updater[{slug}]: #{n} {what} unreadable — HOLDING, not re-run (rule #6; the */15 cron retries)")


def _asked(pr: dict, moved: set[int]) -> bool:
    return (pr["autoMergeRequest"] is not None and pr["mergeStateStatus"] != "CLEAN" and pr["number"] not in moved
            and not any(label["name"] in PARKED for label in pr["labels"]))


def candidates(runs: list[dict], now: dt.datetime, grace_s: int) -> list[tuple[dict, bool]]:
    """`(run, has a twin)` for each workflow of one head whose runs are all completed and whose newest run (by
    `created_at`, then `id`) died. A twin is a successful run of the same workflow; a candidate without one waits until
    its `updated_at` is `grace_s` old."""
    groups: dict[int, list[dict]] = {}
    for run in runs:
        groups.setdefault(run["workflow_id"], []).append(run)
    out = []
    for group in groups.values():
        if any(run["status"] != "completed" for run in group):
            continue
        newest = max(group, key=lambda r: (r["created_at"], r["id"]))
        if newest["conclusion"] not in DIED:
            continue
        twin = any(run["conclusion"] == "success" for run in group)
        if twin or (now - _at(newest["updated_at"])).total_seconds() >= grace_s:
            out.append((newest, twin))
    return out


def _dead(slug: str, n: int, token: str, found: list[tuple[dict, bool]]) -> list[tuple[dict, bool]] | None:
    """The candidates no step of which failed (a `startup_failure` has no jobs: no read); None when a jobs read holds."""
    out = []
    for run, twin in found:
        if run["conclusion"] != "startup_failure":
            read = _read(token, f"repos/{slug}/actions/runs/{run['id']}/jobs?per_page=100", RUN_JOBS_READ)
            if read is None:
                _hold(slug, n, f"jobs of run {run['id']}")
                return None
            if any(step["conclusion"] == "failure" for job in read["jobs"] for step in job["steps"]):
                continue  # a failed step is the diff's red: ci-red's and unarmed-major's (SCAN-CLAUSE-PR)
        out.append((run, twin))
    return out


def _tries(comments: list[dict], head: str) -> list[str]:
    """The `ts` of each `ci-retry` event of an `agent-summary` comment whose line names this head."""
    at = f"at head `{head}`"
    return [ts for c in comments if c["body"].startswith(SUMMARY) for line in c["body"].split("\n") if at in line
            for kind, ts in EVENT.findall(line) if kind == KIND]


def _refire(slug: str, n: int, token: str) -> bool:
    """Add the label `ci-retry` and remove it: one `labeled` event. An already absent label counts as removed."""
    added = gh.run("api", "-X", "POST", f"repos/{slug}/issues/{n}/labels", "-f", f"labels[]={KIND}", token=token)
    if added.returncode:
        sys.stderr.write(added.stderr)
        return False
    removed = gh.run("api", "-X", "DELETE", f"repos/{slug}/issues/{n}/labels/{KIND}", token=token)
    if removed.returncode and not ("Label does not exist" in removed.stderr and "(HTTP 404)" in removed.stderr):
        sys.stderr.write(removed.stderr)
        return False
    return True


def _act(slug: str, n: int, token: str, dead: list[tuple[dict, bool]]) -> list[str]:
    """Start each dead run again; returns the name of each act GitHub accepted, and prints a line for each it refused."""
    done: list[str] = []
    refired: bool | None = None  # once for a pull request in a pass, however many workflows died at startup
    for run, twin in dead:
        name, run_id, conclusion = run["name"], run["id"], run["conclusion"]
        if conclusion == "startup_failure":
            if refired is None:
                refired = _refire(slug, n, token)
            ok, act = refired, "re-fire"
            said = f"`{name}` (startup_failure, run {run_id} — `labeled` event re-fired)"
        else:
            result = gh.run("run", "rerun", str(run_id), "--repo", slug, *([] if twin else ["--failed"]), token=token)
            ok, act = result.returncode == 0, "re-run"
            if not ok:
                sys.stderr.write(result.stderr)
            said = f"`{name}` ({conclusion}, run {run_id} re-run)"
        if ok:
            done.append(said)
        else:
            print(f"updater[{slug}]: #{n} ci-retry: {act} of {name} run {run_id} REFUSED — human check")
    return done


def _record(slug: str, n: int, token: str, comments: list[dict], line: str) -> None:
    """Append `line` to the `agent-summary` comment, or write that comment when the read holds none."""
    summary = next((c for c in comments if c["body"].startswith(SUMMARY)), None)
    if summary is None:
        written = gh.run("api", "-X", "POST", f"repos/{slug}/issues/{n}/comments", "-f", f"body={SUMMARY}\n{line}", token=token)
    else:
        written = gh.run("api", "-X", "PATCH", f"repos/{slug}/issues/comments/{summary['id']}", "-f", f"body={summary['body']}\n{line}", token=token)
    if written.returncode:
        sys.stderr.write(f"updater[{slug}]: #{n} ci-retry event not written, the bound undercounts this pass — {written.stderr}")


def _one(slug: str, pr: dict, token: str, now: dt.datetime, grace_s: int, limit: int) -> None:
    n = pr["number"]
    runs = _read(token, f"repos/{slug}/actions/runs?head_sha={pr['headRefOid']}&per_page=100", WORKFLOW_RUNS_READ)
    if runs is None:
        _hold(slug, n, "workflow runs")
        return
    dead = _dead(slug, n, token, candidates(runs["workflow_runs"], now, grace_s))  # type: ignore[index]
    if not dead:
        return
    comments = _read(token, f"repos/{slug}/issues/{n}/comments?per_page=100", COMMENTS_READ, pages=True)
    if comments is None:
        _hold(slug, n, "comments")
        return
    head = pr["headRefOid"][:12]
    stamps = _tries(comments, head)  # type: ignore[arg-type]
    if len(stamps) >= limit:  # the bound is tested first
        print(f"updater[{slug}]: #{n} ci-retry EXHAUSTED — {len(stamps)} re-runs at head {head} and a workflow run still dies without a failed step (ADR-162)")
        return
    if stamps:  # one death is acted on at most once in `grace_s`
        newest = max(map(_at, stamps))
        if (now - newest).total_seconds() < grace_s:
            dead = [(run, twin) for run, twin in dead if _at(run["updated_at"]) > newest]
    done = _act(slug, n, token, dead)
    if not done:
        return
    k, acts, ts = len(stamps) + 1, ", ".join(done), now.strftime("%Y-%m-%dT%H:%M:%SZ")
    _record(slug, n, token, comments, f"- `{ts}` · CI-RETRY {k}/{limit} at head `{head}` — {acts}: the run died with no failed step, "  # type: ignore[arg-type]
            f"which is not a verdict on this diff (ADR-162). <!-- agent-event kind={KIND} ts={ts} -->")
    print(f"updater[{slug}]: #{n} ci-retry {k}/{limit} — {acts}")


def leg(slug: str, prs: list[dict], moved: set[int], now: dt.datetime) -> None:
    """Leg 4 over the pass's snapshot, oldest first; `moved` are the entries this pass updated or handed back."""
    if os.environ.get("UPDATER_DEADRUN", "1") == "0":
        return
    token = os.environ.get("UPDATER_LABEL_TOKEN")
    if not token:  # no fallback to GH_TOKEN: the merge App cannot re-run a run
        print(f"updater[{slug}]: dead-run leg skipped — UPDATER_LABEL_TOKEN unset")
        return
    grace_s = int(os.environ.get("UPDATER_DEADRUN_GRACE_S", "3600"))
    limit = int(os.environ.get("UPDATER_DEADRUN_MAX", "3"))
    for pr in sorted((p for p in prs if _asked(p, moved)), key=lambda p: p["createdAt"]):
        _one(slug, pr, token, now, grace_s, limit)
