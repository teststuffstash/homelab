"""`merge-conflict` owns a worker pull request in conflict.

    python -m scan_island.scan.prs.merge_conflict <owner/repo> --facts <file>

The entry (specs/scan-decision.md §SCAN-CLAUSE-PR) prints, per pull request it considers (`considered`: the
`merge-conflict` label and none of `LEFT_OUT`; the clause's scope is the worker App's among them) in number order, one line:
`unit merge-conflict|<repo>|pr-<n> <base>`, or `report merge-conflict-blocked|merge-conflict-seat-authored|
merge-conflict-null-author <owner/repo>#<n>`, or — in the unit's place, while a worker is live or an item session is in
flight for the pull request's source issue, or that issue is open and `agent/blocked` — `report merge-conflict-worker-live|
merge-conflict-session-in-flight|merge-conflict-source-blocked <owner/repo>#<n> source=#<i>` (and, first, while the pull request's
own item session is in flight, `report merge-conflict-session-in-flight <owner/repo>#<n> item=pr-<n>`), or, while the pull request
carries an unresolved `blocked-on:` marker, `report merge-conflict-blocked-on <owner/repo>#<n> <marker>`, or, while its state
fingerprint is the one its newest `state-fp:merge-conflict:` marker records, `report merge-conflict-debounced <owner/repo>#<n> <hash>`
— or nothing. A read
that fails prints `UNREADABLE: …` on standard error and the exit is 4 (an unreadable facts file or open list stops the
entry before any line). Writes nothing to GitHub.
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
from . import currency, marker, source

NAME = "merge-conflict"
VERDICTS = ("APPROVED", "CHANGES_REQUESTED")


LEFT_OUT = {"major/awaiting-human", "agent/error", "agent/arbitrate"}


def considered(pr: dict) -> bool:
    """Whether the entry decides this pull request; the clause's scope is narrower: the worker App's (`decide`)."""
    names = {label["name"] for label in pr["labels"]}
    return NAME in names and not names & LEFT_OUT


def held(repo: str, pr: dict, facts: dict) -> str | None:
    """The `report` line that replaces the unit of a pull request (None: none does): the source issue's holds, the marker, the currency gate."""
    n = pr["number"]
    line = source.hold(repo, n, NAME, facts)
    if line:
        return line
    comments = marker.read(repo, n)
    return marker.hold(repo, n, NAME, comments) or currency.hold(repo, pr, NAME, comments)


def decide(repo: str, pr: dict, worker: str, facts: dict) -> str | None:
    """The one line for a pull request the entry considers (None: no line); raises `LookupError(<what>)` when a read is unreadable."""
    n = pr["number"]
    names = {label["name"] for label in pr["labels"]}
    author = pr["author"]
    if author is None:
        return f"report merge-conflict-null-author {repo}#{n}"
    if author["login"] != worker:
        return None if renovate.is_renovate_login(author["login"]) else f"report merge-conflict-seat-authored {repo}#{n}"
    unit = f"unit {NAME}|{repo.split('/')[-1]}|pr-{n} {pr['baseRefName']}"
    blocked = "agent/blocked" in names
    if pr["reviewDecision"] != "CHANGES_REQUESTED":
        return f"report merge-conflict-blocked {repo}#{n}" if blocked else held(repo, pr, facts) or unit
    if blocked or pr["headRefName"].startswith("goal/"):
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
    return (held(repo, pr, facts) or unit) if again else None


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.prs.merge_conflict")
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
            missing = lacking(prs, [{**review_reflex.OPEN_LIST_ENTRY, "reviews": currency.REVIEWS}])
            what = f"answered {missing}" if missing else ""
    if what:
        print(f"UNREADABLE: {repo} the open pull request list {what}", file=sys.stderr)
        return 4
    rc = 0
    for pr in sorted(prs, key=lambda p: p["number"]):
        if not considered(pr):
            continue
        try:
            line = decide(repo, pr, worker, facts)
        except LookupError as e:
            print(f"UNREADABLE: {repo}#{pr['number']} {e}", file=sys.stderr)
            rc = 4
            continue
        if line:
            print(line)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
