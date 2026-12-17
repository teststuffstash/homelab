"""`changes-requested` owns a worker pull request whose review decision is CHANGES_REQUESTED.

    python -m scan_island.scan.prs.changes_requested <owner/repo> --facts <file>

The entry (specs/scan-decision.md §SCAN-CLAUSE-PR) prints, per pull request in scope in number order, one line:
`unit changes-requested|<repo>|pr-<n> <base>`, or `report changes-requested-blocked|changes-requested-rereview-pending
<owner/repo>#<n>`, or — in the unit's place, while a worker is live or an item session is in flight for the pull
request's source issue, or that issue is open and `agent/blocked` — `report changes-requested-worker-live|
changes-requested-session-in-flight|changes-requested-source-blocked <owner/repo>#<n> source=#<i>` (and, first, while the
pull request's own item session is in flight, `report changes-requested-session-in-flight <owner/repo>#<n> item=pr-<n>`), or, while the pull
request carries an unresolved `blocked-on:` marker, `report changes-requested-blocked-on <owner/repo>#<n> <marker>`, or, when its last
completed round pushed nothing (a directive is read on the source issue's comments too — the one read made for a no-op round only), `report changes-requested-noop-round <owner/repo>#<n>` or, for the first such round since a directive, `report changes-requested-noop-rerun <owner/repo>#<n> round=<k>` — or nothing. A read that fails prints `UNREADABLE: …` on standard error and the exit is 4
(an unreadable facts file or open list stops the entry before any line). Writes nothing to GitHub.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from ... import gh, renovate, review_reflex
from ...strict import lacking
from ...updater import LIST_FIELDS
from ..__main__ import read_facts
from . import marker, noop, source

NAME = "changes-requested"
VERDICTS = ("APPROVED", "CHANGES_REQUESTED")


LEFT_OUT = {"major/awaiting-human", "agent/error", "agent/arbitrate"}


def in_scope(pr: dict, worker: str) -> bool:
    author = pr["author"]
    return (
        pr["reviewDecision"] == "CHANGES_REQUESTED"
        and author is not None
        and author["login"] == worker
        and not pr["headRefName"].startswith("goal/")
        and not {label["name"] for label in pr["labels"]} & LEFT_OUT
    )


def decide(repo: str, pr: dict, facts: dict) -> str | None:
    """The one line for a pull request in scope (None: no line); raises `LookupError(<what>)` when a read is unreadable."""
    n = pr["number"]
    names = {label["name"] for label in pr["labels"]}
    item = f"{repo}#{n}"
    if "agent/blocked" in names:
        return f"report changes-requested-blocked {item}"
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
    if again:
        return None if "merge-conflict" in names else f"report changes-requested-rereview-pending {item}"
    line, issue = source.find(repo, n, NAME, facts)
    if line:
        return line
    comments = marker.read(repo, n)
    unit = f"unit {NAME}|{repo.split('/')[-1]}|pr-{n} {pr['baseRefName']}"
    named = None if issue is None else lambda: marker.read(repo, issue, f"the source issue's comments read of #{issue}")
    return marker.hold(repo, n, NAME, comments) or noop.hold(repo, n, NAME, comments, content, named) or unit


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.prs.changes_requested")
    ap.add_argument("repo")
    ap.add_argument("--facts", required=True)
    args = ap.parse_args(argv)
    repo = args.repo
    facts = read_facts(args.facts, source.FACTS_SHAPE)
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
            line = decide(repo, pr, facts)
        except LookupError as e:
            print(f"UNREADABLE: {repo}#{pr['number']} {e}", file=sys.stderr)
            rc = 4
            continue
        if line:
            print(line)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
