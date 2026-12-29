"""`arbitrate` owns a pull request that wears the label `agent/arbitrate`.

    python -m scan_island.scan.prs.arbitrate <owner/repo>

The entry (specs/scan-decision.md §SCAN-CLAUSE-PR) prints, per open pull request in scope in number order (labelled `agent/arbitrate`, not labelled
`agent/error`) one line; a pull request that is both armed and APPROVED is *landing* and gets the first two lines below or none (`landing`): `report arbitrate-blocked-on <repo>#<n> <marker>` while the pull request carries an
unresolved `blocked-on:` marker (`marker.py`), else `report arbitrate-ruled <repo>#<n>` once the newest ruling by an App — a comment that starts with
`ARBITRATE` — carries no `blocked-on:` line and is newer than the newest `state-fp:arbitrate:` marker and than the newest `arbitrate` event (the escalation
acts on that line and takes the label off), else the currency gate (`report arbitrate-debounced <repo>#<n> <fp>`, equal to the newest
`state-fp:arbitrate:` marker unless a completed round or a `Round deferred (capacity)` comment is newer than it), else `unit arbitrate|<repo>|pr-<n> <base>`.
It takes no facts file: no worker, item-session, source-issue or WIP hold applies. A pull request out of scope gets no line and no read. A read that
fails prints `UNREADABLE: …` on standard error and the exit is 4. Writes nothing to GitHub.
"""

from __future__ import annotations

import argparse
import json
import re
import sys

from ... import gh, review_reflex
from ...grammar import SUMMARY, events, newest_blocked_on, state_fps
from ...strict import lacking
from ...updater import LIST_FIELDS
from . import currency, marker, noop

NAME = "arbitrate"
LABEL = "agent/arbitrate"
DEFERRED = re.compile(r"\**Round deferred \(capacity\)")


def in_scope(pr: dict) -> bool:
    names = {label["name"] for label in pr["labels"]}
    return LABEL in names and "agent/error" not in names


def landing(pr: dict) -> bool:
    """The pull request is armed and APPROVED: the entry makes its comments read and nothing else, and prints no unit and no debounce line."""
    return pr["autoMergeRequest"] is not None and pr["reviewDecision"] == "APPROVED"


def ruling(comments: list) -> str | None:
    """The time of the newest ruling by an App (a comment that starts with `ARBITRATE`, its author's `type` `Bot`; a user's is none) that carries
    no `blocked-on:` line; None when the newest ruling by an App carries one, or there is none."""
    found = [c for c in comments if (c["body"] or "").startswith(noop.DIRECTIVE) and c["user"] is not None and c["user"]["type"] == "Bot"]
    if not found:
        return None
    newest = found[-1]
    return None if newest_blocked_on([newest["body"] or ""]) is not None else newest["created_at"]


def answered(comments: list) -> str | None:
    """The time of the ruling that answers the ride, or None: `ruling`, when it is newer than the newest `state-fp:arbitrate:` marker's comment
    (any ruling when there is none) and than the newest `arbitrate` event of a summary comment (the escalation that labelled the pull request again)."""
    at = ruling(comments)
    if at is None:
        return None
    marked = [c["created_at"] for c in comments if [m for m in state_fps([c["body"] or ""]) if m["clause"] == NAME]]
    arbitrated = [ts for c in comments if (c["body"] or "").startswith(SUMMARY) for kind, ts in events(c["body"]) if kind == "arbitrate"]
    return at if at > max([*marked, *arbitrated], default="") else None


def debounced(repo: str, pr: dict, comments: list) -> str | None:
    """The currency gate: the fingerprint equals the newest `state-fp:arbitrate:` marker, and neither a completed round nor a capacity deferral
    on the pull request is newer than that marker's comment; raises `LookupError(<what>)` when a read is unreadable."""
    marked = [(c["created_at"], m["hash"]) for c in comments for m in state_fps([c["body"] or ""]) if m["clause"] == NAME]
    fp = currency.arbitrate_fingerprint(repo, pr)  # read whether or not a marker exists: the state the ride would read must be readable
    if not marked:
        return None
    at, recorded = marked[-1]
    if fp != recorded:
        return None
    if [ts for ts in noop.round_times(comments) if ts > at]:
        return None
    if [c for c in comments if DEFERRED.match(c["body"] or "") and c["created_at"] > at]:
        return None
    return f"report {NAME}-debounced {repo}#{pr['number']} {fp}"


def decide(repo: str, pr: dict) -> str | None:
    """The one line for a pull request in scope (None: a landing pull request that has neither); raises `LookupError(<what>)` when a read is unreadable."""
    n = pr["number"]
    comments = marker.read(repo, n)
    line = marker.hold(repo, n, NAME, comments)
    if line:
        return line
    if answered(comments) is not None:
        return f"report {NAME}-ruled {repo}#{n}"
    if landing(pr):
        return None
    return debounced(repo, pr, comments) or f"unit {NAME}|{repo.split('/')[-1]}|pr-{n} {pr['baseRefName']}"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.prs.arbitrate")
    ap.add_argument("repo")
    repo = ap.parse_args(argv).repo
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
        if not in_scope(pr):
            continue
        try:
            line = decide(repo, pr)
        except LookupError as e:
            print(f"UNREADABLE: {repo}#{pr['number']} {e}", file=sys.stderr)
            rc = 4
            continue
        if line is not None:
            print(line)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
