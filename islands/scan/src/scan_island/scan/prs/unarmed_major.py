"""`unarmed-major` owns an un-armed pull request labelled `major`, and an armed `deps-review` or `automerge` bump that no lane can progress.

    python -m scan_island.scan.prs.unarmed_major <owner/repo> --facts <file>

The entry (specs/scan-decision.md §SCAN-CLAUSE-PR) prints, per pull request in scope in number order — for an un-armed `major` that carries a leaked
`automerge` label or the automerge stamp's approval at its head, in place of every other line and before every other read, `report unarmed-major-stamp
<owner/repo>#<n> review=<id> label=<l>` (`stamp_repair`, the escalation repairs) — (the `major` label,
no auto-merge request, none of `LEFT_OUT`; or an armed bump without `major` that carries `deps-review` or `automerge`, none of
`LEFT_OUT`, whose head is red or, for `automerge`, that is stale (newest time 86400 seconds or more old; `stale`) — or, for `deps-review`, whose review decision is CHANGES_REQUESTED: the class gate, tested on the
check reads before the comments read; any author), one line: `unit unarmed-major|<repo>|pr-<n> <base>` (an armed bump's line ends in one more token, `bump-class=<class>`, `<class>` being `deps-review` or `automerge`), or — in the
unit's place, while the pull request carries an unresolved `blocked-on:` marker — `report unarmed-major-blocked-on
<owner/repo>#<n> <marker>` (`marker.hold`, tested first), or, once five rides are recorded since the newest `arbitrate`
event, `report unarmed-major-rides-exhausted <owner/repo>#<n>`, or — in the unit's place, while `<k>` checks of the head are in
flight and younger than 30 minutes at the time of the run (`currency.settling`, on the check runs read and the status read the
entry makes for every pull request that reaches this test) — `report unarmed-major-settling <owner/repo>#<n> pending=<k>`, or — last,
in the unit's place, while the pull request's state fingerprint (`currency.unarmed_fingerprint`) is the one its newest
`state-fp:unarmed-major:` marker records — `report unarmed-major-debounced <owner/repo>#<n> <hash>`, or, in that line's place, once
the newest comment that holds that marker is a day old at the time of the run (`currency.marker_age`, `currency.NOOP_S`) —
`report unarmed-major-noop-ride <owner/repo>#<n>`: the ride changed nothing. A ride is a comment of the pull request's comments read that has a line starting with an
`unarmed-major` dispatch marker, `state-fp:unarmed-major:<hash>` (the island's one marker grammar, `grammar.state_fps`). A read that fails prints
`UNREADABLE: …` on standard error and the exit is 4 (an unreadable facts file or open list stops the entry before any
line). Writes nothing to GitHub.
"""

from __future__ import annotations

import argparse
import json
import sys
import time

from ... import gh, renovate, review_reflex
from ...grammar import events, state_fps
from ...strict import lacking
from ...updater import LIST_FIELDS
from ..__main__ import read_facts
from . import currency, marker, source

NAME = "unarmed-major"
RIDES = 5
LEFT_OUT = {"major/awaiting-human", "agent/error", "agent/arbitrate", "merge-conflict"}


STALE_S = 86400  # an `automerge` bump whose newest time is this old or older is stale, in seconds
COMMITS_VIEW = {"commits": [{}]}
RED_RUNS = {"failure", "timed_out"}
RED_STATUSES = {"failure", "error"}


def bump_class(pr: dict) -> str | None:
    """The class of a pull request in the clause's scope: `major` (an un-armed `major`), `deps-review` or `automerge` (an armed bump that does not
    carry `major`; `deps-review` when it carries that label, with or without `automerge`); None for a pull request out of scope."""
    names = {label["name"] for label in pr["labels"]}
    if names & LEFT_OUT:
        return None
    if "major" in names:
        return "major" if pr["autoMergeRequest"] is None else None
    if pr["autoMergeRequest"] is None:
        return None
    return "deps-review" if "deps-review" in names else "automerge" if "automerge" in names else None


def in_scope(pr: dict) -> bool:
    return bump_class(pr) is not None


def red(checks: tuple[dict, dict]) -> bool:
    """A head is red when a check run concluded `failure` or `timed_out`, or a status's `state` is `failure` or `error`."""
    runs, statuses = checks
    return any(r["conclusion"] in RED_RUNS for r in runs["check_runs"]) or any(s["state"] in RED_STATUSES for s in statuses["statuses"])


def class_gate(cls: str, pr: dict, checks: tuple[dict, dict]) -> bool:
    """The class gate of an armed bump: a `deps-review` bump is the clause's when red or CHANGES_REQUESTED, an `automerge` bump when red."""
    return red(checks) or (cls == "deps-review" and pr["reviewDecision"] == "CHANGES_REQUESTED")


def _young(times: list, now: float) -> bool:
    """True when one of `times` is a time (`YYYY-MM-DDThh:mm:ssZ`) less than `STALE_S` before `now`; any other value is not a time."""
    return any((at := currency._seconds(t if isinstance(t, str) else None)) is not None and now - at < STALE_S for t in times)


def _any_time(times: list) -> bool:
    return any(isinstance(t, str) and currency._seconds(t) is not None for t in times)


def stale(repo: str, pr: dict, checks: tuple[dict, dict], now: float) -> tuple[bool, list | None]:
    """The stale test of an `automerge` bump whose head is not red: (stale?, the comments read when it was made). The times are taken in the
    order of the spec (the open list, the two check reads, the PR view of `commits`, the comments read) and the reads stop at the first
    time that is less than `STALE_S` before `now`; raises `LookupError(<what>)` when the PR view of `commits` or the comments read is unreadable."""
    runs, statuses = checks
    seen = [(pr["autoMergeRequest"] or {}).get("enabledAt")] + [r.get("submittedAt") for r in pr["reviews"]]
    for r in runs["check_runs"]:
        seen += [r.get("started_at"), r.get("completed_at")]
    for s in statuses["statuses"]:
        seen += [s.get("created_at"), s.get("updated_at")]
    if _young(seen, now):
        return False, None
    view = renovate.read("pr", "view", str(pr["number"]), "--repo", repo, "--json", "commits", shape=COMMITS_VIEW)
    if view is None:
        raise LookupError("the PR view of `commits`")
    seen += [c.get("committedDate") for c in view["commits"]]
    if _young(seen, now):
        return False, None
    comments = marker.read(repo, pr["number"])
    seen += [c["created_at"] for c in comments]
    return (not _young(seen, now) and _any_time(seen)), comments


STAMP_TEXT = "(in-cluster automerge stamp"  # `agents/automerge-stamp.sh` writes it into the stamp's body


def is_stamp(review: dict) -> bool:
    """An APPROVED review whose author is the bot reviewer's and whose body holds the in-cluster stamp's text; a review without an author or a body is none."""
    author, body = review.get("author"), review.get("body")
    return (review["state"] == "APPROVED" and isinstance(author, dict) and isinstance(author.get("login"), str) and currency.is_reviewer(author["login"])
            and isinstance(body, str) and STAMP_TEXT in body)


def stamp_repair(repo: str, pr: dict) -> str | None:
    """The `report unarmed-major-stamp` line of an un-armed `major` that carries the label `automerge` or a stamp at its head, else None. The two commits
    reads are made only when the open list holds a stamp; raises `LookupError(<what>)` when one is unreadable or a stamp at head has no `id`."""
    label = "automerge" if any(label["name"] == "automerge" for label in pr["labels"]) else "-"
    stamps = [r for r in pr["reviews"] if is_stamp(r)]
    review = "-"
    if stamps:
        probe = renovate.commit_probe(repo, pr["number"], "commits", renovate.COMMIT_PROBE)
        if probe is None:
            raise LookupError("the commits read")
        newest = [c for c in probe["commits"] if not c["merge"]] or probe["commits"]
        head = newest[-1]["committedDate"] if newest else ""
        at_head = [r for r in stamps if r["submittedAt"] >= head]
        if at_head:
            newest_stamp = max(at_head, key=lambda r: r["submittedAt"])
            if not isinstance(newest_stamp.get("id"), str) or not newest_stamp["id"]:
                raise LookupError("a stamp at head has no id")
            review = newest_stamp["id"]
    if label == "-" and review == "-":
        return None
    return f"report {NAME}-stamp {repo}#{pr['number']} review={review} label={label}"


def rides(comments: list) -> int:
    """The comments with an `unarmed-major` dispatch marker created later than the newest `arbitrate` event (every one, without such an event)."""
    since = max((ts for c in comments for kind, ts in events(c["body"] or "") if kind == "arbitrate"), default="")
    return sum(1 for c in comments if c["created_at"] > since and any(m["clause"] == NAME for m in state_fps([c["body"] or ""])))


def decide(repo: str, pr: dict) -> str | None:
    """The one line for a pull request in scope (None: an armed bump the class gate does not pass); raises `LookupError(<what>)` when the comments
    read, the check runs read or the status read is unreadable."""
    n = pr["number"]
    checks = None
    comments = None
    cls = bump_class(pr)
    if cls == "major":
        repair = stamp_repair(repo, pr)
        if repair:
            return repair
    if cls != "major":
        checks = currency.checks_read(repo, pr["headRefOid"])
        if not class_gate(cls, pr, checks):
            if cls != "automerge":
                return None
            is_stale, comments = stale(repo, pr, checks, time.time())
            if not is_stale:
                return None
    if comments is None:
        comments = marker.read(repo, n)
    held = marker.hold(repo, n, NAME, comments)
    if held:
        return held
    if rides(comments) >= RIDES:
        return f"report {NAME}-rides-exhausted {repo}#{n}"
    checks = checks or currency.checks_read(repo, pr["headRefOid"])
    pending = currency.settling(checks, time.time())
    if pending:
        return f"report {NAME}-settling {repo}#{n} pending={pending}"
    gate = currency.hold(repo, pr, NAME, comments, lambda r, p: currency.unarmed_fingerprint(r, p, checks))
    if gate:
        age = currency.marker_age(comments, NAME, gate.rsplit(" ", 1)[1], time.time())
        if age is not None and age >= currency.NOOP_S:
            return f"report {NAME}-noop-ride {repo}#{n}"
        return gate
    token = "" if cls == "major" else f" bump-class={cls}"
    return f"unit {NAME}|{repo.split('/')[-1]}|pr-{n} {pr['baseRefName']}{token}"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.prs.unarmed_major")
    ap.add_argument("repo")
    ap.add_argument("--facts", required=True)
    args = ap.parse_args(argv)
    repo = args.repo
    read_facts(args.facts, source.FACTS_SHAPE)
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
