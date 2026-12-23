"""The midpoint stage (specs/scan-decision.md §SCAN-CLAUSE-GOAL, §SCAN-LANE-WALK): the label of a Goal whose assembly pull request has merged.

    python -m scan_island.scan.clauses.goal_midpoint <owner/repo>

Reads lines on standard input and acts on each that is, whole, `report goal-assembly-complete <owner/repo>#<g> pr=<m>` for the
repository it is called with; every other line gets no write and no line. It adds the label `goal/post-launch` to Goal `<g>` (no create
before it), then — only after a label that was added — creates one comment on it whose first line is
`🤖 **assembly-complete** — assembly PR #<m> merged.`, and prints `report goal-post-launch <owner/repo>#<g>`. A refused label add prints
`report goal-post-launch-failed <owner/repo>#<g>` and writes no comment; a refused comment leaves the `report goal-post-launch …` line and
prints one `warning:` line on standard error. Exits 0 in every case: the next pass tries again. Reads nothing from GitHub.
"""

from __future__ import annotations

import argparse
import re
import sys

from ... import gh, review_reflex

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


def main(argv: list[str], stdin: str | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.clauses.goal_midpoint")
    ap.add_argument("repo")
    repo = ap.parse_args(argv).repo
    want = re.compile(rf"report goal-assembly-complete {re.escape(repo)}#([0-9]+) pr=([0-9]+)")
    for line in (sys.stdin.read() if stdin is None else stdin).splitlines():
        if m := want.fullmatch(line):
            print(act(repo, m[1], m[2]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
