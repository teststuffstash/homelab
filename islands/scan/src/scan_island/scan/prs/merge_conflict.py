"""`merge-conflict` owns a worker pull request in conflict.

    python -m scan_island.scan.prs.merge_conflict <owner/repo>

The entry (specs/scan-decision.md §SCAN-CLAUSE-PR) prints, per pull request in scope in number order, one line:
`unit merge-conflict|<repo>|pr-<n> <base>`, or `report merge-conflict-blocked <owner/repo>#<n>`, or nothing. A read
that fails prints `UNREADABLE: …` on standard error and the exit is 4 (an unreadable open list stops the entry before
any line). Writes nothing to GitHub.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from ... import gh, renovate, review_reflex
from ...strict import lacking
from ...updater import LIST_FIELDS

NAME = "merge-conflict"
VERDICTS = ("APPROVED", "CHANGES_REQUESTED")


def in_scope(pr: dict, worker: str) -> bool:
    author = pr["author"]
    names = {label["name"] for label in pr["labels"]}
    return (
        NAME in names
        and author is not None
        and author["login"] == worker
        and "major/awaiting-human" not in names
    )


def decide(repo: str, pr: dict) -> str | None:
    """The one line for a pull request in scope (None: no line); raises `LookupError(<what>)` when a read is unreadable."""
    n = pr["number"]
    names = {label["name"] for label in pr["labels"]}
    unit = f"unit {NAME}|{repo.split('/')[-1]}|pr-{n} {pr['baseRefName']}"
    blocked = "agent/blocked" in names
    if pr["reviewDecision"] != "CHANGES_REQUESTED":
        return f"report merge-conflict-blocked {repo}#{n}" if blocked else unit
    if blocked:
        return None
    probe = renovate.commit_probe(repo, n, "commits,reviews", review_reflex.COMMIT_REVIEW_PROBE)
    if probe is None:
        raise LookupError("the commit and review probe")
    content = max((c["committedDate"] for c in probe["commits"] if not c["merge"]), default="")
    verdict = max((r["submittedAt"] for r in probe["reviews"] if r["state"] in VERDICTS), default="")
    again = content > verdict
    if not again:
        edited = review_reflex._last_edited(repo, n)
        if edited is None:
            raise LookupError("the last-edited read")
        again = edited > verdict
    return unit if again else None


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.prs.merge_conflict")
    ap.add_argument("repo")
    args = ap.parse_args(argv)
    repo = args.repo
    worker = os.environ.get("WORKER_AUTHOR", "app/homelab-agents-1234")
    listing = gh.run("pr", "list", "--repo", repo, "--state", "open", "--limit", "100", "--json", LIST_FIELDS)
    if listing.returncode:
        what = "read failed"
    else:
        try:
            prs = json.loads(listing.stdout)
        except ValueError:
            what = "answered no parseable JSON"
        else:
            missing = lacking(prs, [review_reflex.OPEN_LIST_ENTRY])
            what = f"answered {missing}" if missing else ""
    if what:
        print(f"UNREADABLE: {repo} the open pull request list {what}", file=sys.stderr)
        return 4
    rc = 0
    for pr in sorted(prs, key=lambda p: p["number"]):
        if not in_scope(pr, worker):
            continue
        try:
            line = decide(repo, pr)
        except LookupError as e:
            print(f"UNREADABLE: {repo}#{pr['number']} {e}", file=sys.stderr)
            rc = 4
            continue
        if line:
            print(line)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
