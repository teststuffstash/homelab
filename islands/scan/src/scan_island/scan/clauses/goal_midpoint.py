"""The midpoint stage (specs/scan-decision.md §SCAN-CLAUSE-GOAL, §SCAN-LANE-WALK): the label of a Goal whose assembly pull request has merged.

    python -m scan_island.scan.clauses.goal_midpoint <owner/repo>

Reads lines on standard input and acts on each that is, whole, `report goal-assembly-complete <owner/repo>#<g> pr=<m>` for the
repository it is called with; every other line gets no write and no line. It adds the label `goal/post-launch` to Goal `<g>` (no create
before it), then — only after a label that was added — creates one comment on it whose first line is
`🤖 **assembly-complete** — assembly PR #<m> merged.`, and prints `report goal-post-launch <owner/repo>#<g>`. A refused label add prints
`report goal-post-launch-failed <owner/repo>#<g>` and writes no comment; a refused comment leaves the `report goal-post-launch …` line and
prints one `warning:` line on standard error. Exits 0 in every case: the next pass tries again. For that line it reads nothing from GitHub.

It also acts on each line that is, whole, `report goal-validated <owner/repo>#<g> bucket=<b>` (`<b>` a number or `-`): it reads the Goal's issue again
(and the bucket's), and unless the Goal is open, carries `goal/validated` and has as many open sub-issues as the line names buckets, and the bucket
is open and empty, it writes nothing and prints `report goal-close-held …`. Otherwise it closes the bucket, then the Goal (state reason `completed`),
writes one comment on the Goal and prints `report goal-closed …`; a refused close prints `report goal-close-failed …` and stops there.
"""

from __future__ import annotations

import argparse
import json
import re
import sys

from ... import gh, review_reflex
from ...strict import lacking

LABEL = "goal/post-launch"
FIRST = "🤖 **assembly-complete** — assembly PR #{m} merged."
REST = (
    "This goal is built as specified. That is a MIDPOINT, not a verdict (ADR-102): it says nothing about whether the idea works, and the goal "
    "STAYS OPEN.\n\n"
    "**Where post-launch work goes:** under this goal's `post-launch:` sub-issue. Children there base `master` and carry NO `Base:` line — the goal "
    "branch dies at the assembly squash. An open descendant still carrying a `Base: goal/**` line is retargeted to `master`.\n\n"
    "**It closes only on a VERDICT**, a label applied by a human: `goal/validated`, `goal/reverted` or `goal/abandoned`. Before `goal/reverted`, "
    "roll the change back and name it in a `Revert:` line on this issue."
)


def comment(m: str) -> str:
    return f"{FIRST.format(m=m)}\n\n{REST}"


def act(repo: str, g: str, m: str) -> str:
    """The line for one `goal-assembly-complete` line: label first, then the comment only after a label that was added."""
    added = gh.run("api", "-X", "POST", f"repos/{repo}/issues/{g}/labels", "-f", f"labels[]={LABEL}")
    if added.returncode:
        return f"report goal-post-launch-failed {repo}#{g}"
    written = review_reflex._rest(repo, f"issues/{g}/comments", f"body={comment(m)}")
    if written.returncode:
        print(f"warning: {repo}#{g}: the comment of {LABEL} was refused — {written.stderr.strip() or 'gh gave no output'}", file=sys.stderr)
    return f"report goal-post-launch {repo}#{g}"


VALIDATED_FIRST = "🤖 **validated** — closed on the verdict a person gave."
READ = {"state": str, "labels": [{"name": str}], "sub_issues_summary": {"total": int, "completed": int}}


def _read(repo: str, n: str) -> dict | None:
    """The issue read of `n`; None when it fails or lacks what the stage tests."""
    got = gh.run("api", f"repos/{repo}/issues/{n}")
    if got.returncode:
        return None
    try:
        data = json.loads(got.stdout)
    except ValueError:
        return None
    return None if lacking(data, READ) else data


def _open_below(issue: dict) -> int:
    return issue["sub_issues_summary"]["total"] - issue["sub_issues_summary"]["completed"]


def _close(repo: str, n: str) -> bool:
    return gh.run("api", "-X", "PATCH", f"repos/{repo}/issues/{n}", "-f", "state=closed", "-f", "state_reason=completed").returncode == 0


def close_validated(repo: str, g: str, b: str) -> str:
    """The line for one `goal-validated` line: read again, then close the bucket, the Goal, and comment last."""
    held = f"report goal-close-held {repo}#{g}"
    goal = _read(repo, g)
    if goal is None or goal["state"] != "open" or "goal/validated" not in {x["name"] for x in goal["labels"]} or _open_below(goal) != (0 if b == "-" else 1):
        return held
    if b != "-":
        bucket = _read(repo, b)
        if bucket is None or bucket["state"] != "open" or _open_below(bucket):
            return held
    failed = f"report goal-close-failed {repo}#{g}"
    if b != "-" and not _close(repo, b):
        return failed
    if not _close(repo, g):
        return failed
    first = VALIDATED_FIRST + ("" if b == "-" else f" Its empty bucket #{b} is closed too.")
    written = review_reflex._rest(repo, f"issues/{g}/comments", f"body={first}")
    if written.returncode:
        print(f"warning: {repo}#{g}: the comment of the close was refused — {written.stderr.strip() or 'gh gave no output'}", file=sys.stderr)
    return f"report goal-closed {repo}#{g}"


def main(argv: list[str], stdin: str | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.clauses.goal_midpoint")
    ap.add_argument("repo")
    repo = ap.parse_args(argv).repo
    want = re.compile(rf"report goal-assembly-complete {re.escape(repo)}#([0-9]+) pr=([0-9]+)")
    closing = re.compile(rf"report goal-validated {re.escape(repo)}#([0-9]+) bucket=([0-9]+|-)")
    for line in (sys.stdin.read() if stdin is None else stdin).splitlines():
        if m := want.fullmatch(line):
            print(act(repo, m[1], m[2]))
        elif m := closing.fullmatch(line):
            print(close_validated(repo, m[1], m[2]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
