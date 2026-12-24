"""The assembly pull request's legs, `assembly-cr` and `assembly-ci-red` (specs/scan-decision.md §SCAN-CLAUSE-GOAL, §SCAN-CLAUSE-DEBOUNCE).

    python -m scan_island.scan.prs.assembly <owner/repo>

Takes the open pull requests whose head is a `goal/**` branch, in number order, and prints for each the `goal-checkpoint` unit of its Goal
— the Goal is the one its line-anchored `Assembly-for: #<n>` trailer names — or the report line that holds it:

- `assembly-cr`: the review decision is CHANGES_REQUESTED. `unit goal-checkpoint|<repo>|issue-<g> <head> assembly=pr-<n>`, or
  `report assembly-cr-no-trailer <owner/repo>#<n>`, `report assembly-cr-error|assembly-cr-blocked <owner/repo>#<n> goal=#<g>`
  (`agent/error`, `agent/blocked`), or `report assembly-cr-debounced <owner/repo>#<n> <fp>` while the newest `state-fp:assembly-cr:`
  marker of the pull request equals the state fingerprint, or `report assembly-cr-rereview-pending <owner/repo>#<n>` (no unit, and the
  `assembly-ci-red` leg is still evaluated) while the newest change — the newest content commit or the body's last edit — is newer than the newest
  CHANGES_REQUESTED review of any reviewer and at most 60 minutes old.
- `assembly-ci-red` (only when `assembly-cr` printed no unit; the repository the checkout guards): a `ci` check run of the head
  concluded `failure` or `timed_out`, every changed file `machine-merge`. `unit goal-checkpoint|<repo>|issue-<g> <head> assembly-ci-red=pr-<n>`, or
  `report assembly-ci-red-settling <owner/repo>#<n>` while a check run is in flight, or `report assembly-ci-red-no-trailer <owner/repo>#<n>`, or
  `report assembly-ci-red-debounced <owner/repo>#<n> <fp>` while the newest `state-fp:assembly-ci-red:` marker of the pull request equals the
  `ci-red` fingerprint of the head (`ci_red_fp`; a re-run of a check moves it) — tested after the settle test and the changed-files test.

Before either leg prints a unit it reads the Goal's issue: a Goal that carries `goal/validated`, `goal/reverted` or `goal/abandoned` is ruled, and
`report assembly-goal-ruled <owner/repo>#<n> goal=#<g>` takes the unit's place.

A read of a pull request that fails prints one `UNREADABLE: <owner/repo>#<n> …` line on standard error, gives that pull request no line, and
makes the exit 4 (an unreadable open list stops the entry). Writes nothing to GitHub.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sys

from ... import gh, renovate, review_reflex
from ...checkpoint_b import OPEN_FIELDS
from ...grammar import state_fps
from ...strict import Nullable, lacking
from ..holds.footprint import footprint_script
from ..holds.structural import HOMELAB, bash
from . import currency, marker

NAME = "goal-checkpoint"
CLAUSE = "assembly-cr"
RED_CLAUSE = "assembly-ci-red"
LEFT_OUT = {"agent/error": "error", "agent/blocked": "blocked"}
VERDICTS = ("APPROVED", "CHANGES_REQUESTED")
RED = ("failure", "timed_out")
FILES_PAGE = 100
HOLD = dt.timedelta(minutes=60)  # the re-review hold ends this long after the newest change
VIEW_FIELDS = "commits,reviews,statusCheckRollup"
TRAILER = re.compile(r"^Assembly-for: #([0-9]+)[ \t]*$", re.M)
ENTRY = {
    "number": int,
    "headRefName": str,
    "headRefOid": str,
    "baseRefName": str,
    "reviewDecision": str,
    "body": str,
    "labels": [{"name": str}],
}
VIEW = {"reviews": [{"state": str, "submittedAt": str}]}
RED_VIEW = {"reviews": currency.REVIEWS_BY}  # the `assembly-ci-red` fingerprint also reads who wrote a review
RULED = frozenset(f"goal/{x}" for x in ("validated", "reverted", "abandoned"))
CHECKS = {"check_runs": [{"name": str, "status": str, "conclusion": Nullable(str)}]}


def open_list(repo: str) -> list | None:
    """The open pull request list, or None when it is unreadable."""
    listing = gh.run("pr", "list", "--repo", repo, "--state", "open", "--limit", "100", "--json", OPEN_FIELDS)
    if listing.returncode:
        return None
    try:
        prs = json.loads(listing.stdout)
    except ValueError:
        return None
    return None if lacking(prs, [ENTRY]) else prs


def is_assembly(pr: dict) -> bool:
    return pr["headRefName"].startswith("goal/")


def goal_of(pr: dict) -> int | None:
    """The Goal the line-anchored `Assembly-for: #<n>` trailer of the body names (the first); None without one."""
    m = TRAILER.search(pr["body"].replace("\r\n", "\n").replace("\r", "\n"))
    return None if m is None else int(m[1])


def checks_read(repo: str, pr: dict) -> list[dict]:
    """The check runs of the head; raises `LookupError(<what>)` when the read is unreadable."""
    runs = renovate.read("api", f"repos/{repo}/commits/{pr['headRefOid']}/check-runs?per_page=100", shape=CHECKS)
    if runs is None:
        raise LookupError("the check runs read")
    return runs["check_runs"]


def state_fp(repo: str, pr: dict, runs: list[dict]) -> str:
    """The glossary's state fingerprint of the pull request, 12 hex characters; raises `LookupError(<what>)` when the reviews read is unreadable."""
    view = renovate.read("pr", "view", str(pr["number"]), "--repo", repo, "--json", VIEW_FIELDS, shape=VIEW)
    if view is None:
        raise LookupError("the reviews read")
    checks = sorted(f"{r['name']}={'PENDING' if r['conclusion'] is None else r['conclusion'].upper()}" for r in runs)
    verdict = max((r["submittedAt"] for r in view["reviews"] if r["state"] in VERDICTS), default="")
    state = f"head={pr['headRefOid']}|review={pr['reviewDecision']}|checks={','.join(checks)}|verdict={verdict}"
    return hashlib.sha256(state.encode()).hexdigest()[:12]


def fingerprint(repo: str, pr: dict) -> str:
    """`state_fp` with the check runs read here; raises `LookupError(<what>)`."""
    return state_fp(repo, pr, checks_read(repo, pr))


def ci_red_fp(repo: str, pr: dict) -> str:
    """The `ci-red` fingerprint (§SCAN-CLAUSE-DEBOUNCE) of the pull request, which the `assembly-ci-red` leg's gate and marker share; the reviews are
    the PR view's (the open list holds none). Raises `LookupError(<what>)` when the reviews, check runs or status read is unreadable."""
    view = renovate.read("pr", "view", str(pr["number"]), "--repo", repo, "--json", VIEW_FIELDS, shape=RED_VIEW)
    if view is None:
        raise LookupError("the reviews read")
    return currency.ci_red_fingerprint({**pr, "reviews": view["reviews"]}, currency.checks_read(repo, pr["headRefOid"]))


def changed_files(repo: str, n: int) -> list[str]:
    """The changed files' names, read page by page; raises `LookupError(<what>)` when a page is unreadable."""
    names: list[str] = []
    page = 1
    while True:
        read = renovate.read("api", f"repos/{repo}/pulls/{n}/files?per_page={FILES_PAGE}&page={page}", shape=[{"filename": str}])
        if read is None:
            raise LookupError("the files read")
        names += [f["filename"] for f in read]
        if len(read) < FILES_PAGE:
            return names
        page += 1


def machine_merged(repo: str, names: list[str]) -> bool:
    """Every file `machine-merge` by `classify_touches_repo` (`agents/footprint.sh`); raises `LookupError(<what>)` when the classifier fails."""
    if not names:
        return False
    r = bash(repo, "classify_touches_repo", '. "$1"; classify_touches_repo "$2" "$3"', str(footprint_script()), repo, ",".join(names))
    if r.returncode != 0:
        raise LookupError(f"classify_touches_repo exited {r.returncode}")
    return r.stdout.strip() == "machine-merge"


def goal_ruled(repo: str, goal: int) -> bool:
    """Whether the Goal's issue carries a verdict label; raises `LookupError(<what>)` when the read is unreadable."""
    read = renovate.read("api", f"repos/{repo}/issues/{goal}", shape={"labels": [{"name": str}]})
    if read is None:
        raise LookupError("the Goal's issue read")
    return bool({x["name"] for x in read["labels"]} & RULED)


def rereview_pending(repo: str, pr: dict) -> bool:
    """Whether the change request is answered and its re-review still to come (§SCAN-CLAUSE-GOAL): the newest change is newer than the newest
    CHANGES_REQUESTED review of any reviewer and at most 60 minutes old; raises `LookupError(<what>)` when a read is unreadable."""
    n = pr["number"]
    # the view the fingerprint reads (one recorded answer), then the pull-commits read, as `renovate.commit_probe` does
    probe = renovate.commit_probe(repo, n, VIEW_FIELDS, review_reflex.COMMIT_REVIEW_PROBE)
    if probe is None:
        raise LookupError("the commit and review probe")
    edited = review_reflex._last_edited(repo, n)
    if edited is None:
        raise LookupError("the last-edited read")
    content = max((c["committedDate"] for c in probe["commits"] if not c["merge"]), default="")
    asked = max((r["submittedAt"] for r in probe["reviews"] if r["state"] == "CHANGES_REQUESTED"), default="")
    change = max(content, edited)
    cutoff = (dt.datetime.now(dt.UTC) - HOLD).strftime("%Y-%m-%dT%H:%M:%SZ")
    return change > asked and change >= cutoff


def cr_leg(repo: str, pr: dict) -> tuple[str | None, bool]:
    """(the line of the `assembly-cr` leg, whether the pull request has no more lines)."""
    n, item = pr["number"], f"{repo}#{pr['number']}"
    goal = goal_of(pr)
    if goal is None:
        return f"report {CLAUSE}-no-trailer {item}", True
    names = {label["name"] for label in pr["labels"]}
    for label, word in LEFT_OUT.items():
        if label in names:
            return f"report {CLAUSE}-{word} {item} goal=#{goal}", True
    fp = fingerprint(repo, pr)
    recorded = [m["hash"] for m in state_fps([c["body"] or "" for c in marker.read(repo, n)]) if m["clause"] == CLAUSE]
    if recorded and recorded[-1] == fp:
        return f"report {CLAUSE}-debounced {item} {fp}", False
    if goal_ruled(repo, goal):
        return f"report assembly-goal-ruled {item} goal=#{goal}", True
    if rereview_pending(repo, pr):
        return f"report {CLAUSE}-rereview-pending {item}", False
    return f"unit {NAME}|{repo.split('/')[-1]}|issue-{goal} {pr['headRefName']} assembly=pr-{n}", True


def red_leg(repo: str, pr: dict) -> str | None:
    """The line of the `assembly-ci-red` leg (None: no line)."""
    if repo != HOMELAB:
        return None
    runs = checks_read(repo, pr)
    if not any(r["name"] == "ci" and r["conclusion"] in RED for r in runs):
        return None
    if not machine_merged(repo, changed_files(repo, pr["number"])):
        return None
    item = f"{repo}#{pr['number']}"
    goal = goal_of(pr)
    if goal is None:
        return f"report {RED_CLAUSE}-no-trailer {item}"
    if any(r["conclusion"] is None for r in runs):
        return f"report {RED_CLAUSE}-settling {item}"
    fp = ci_red_fp(repo, pr)
    recorded = [m["hash"] for m in state_fps([c["body"] or "" for c in marker.read(repo, pr["number"])]) if m["clause"] == RED_CLAUSE]
    if recorded and recorded[-1] == fp:
        return f"report {RED_CLAUSE}-debounced {item} {fp}"
    if goal_ruled(repo, goal):
        return f"report assembly-goal-ruled {item} goal=#{goal}"
    return f"unit {NAME}|{repo.split('/')[-1]}|issue-{goal} {pr['headRefName']} {RED_CLAUSE}=pr-{pr['number']}"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.prs.assembly")
    ap.add_argument("repo")
    repo = ap.parse_args(argv).repo
    prs = open_list(repo)
    if prs is None:
        print(f"UNREADABLE: {repo} the open pull request list is unreadable", file=sys.stderr)
        return 4
    rc = 0
    for pr in sorted(prs, key=lambda p: p["number"]):
        if not is_assembly(pr):
            continue
        lines: list[str] = []
        try:
            if pr["reviewDecision"] == "CHANGES_REQUESTED":
                line, done = cr_leg(repo, pr)
                lines.append(line)  # type: ignore[arg-type]
                if done:
                    print("\n".join(lines))
                    continue
            red = red_leg(repo, pr)
            if red:
                lines.append(red)
        except LookupError as e:
            print(f"UNREADABLE: {repo}#{pr['number']} {e}", file=sys.stderr)
            rc = 4
            continue
        for line in lines:
            print(line)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
