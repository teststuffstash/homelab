"""The Renovate rebase tick (specs/scan-decision.md §SCAN-CLAUSE-PR).

    python -m scan_island.scan.prs.renovate_tick <owner/repo>

Reads the open pull request list once and decides, in number order, each pull request that carries `merge-conflict`,
is authored by Renovate and carries neither `agent/error` nor `agent/arbitrate`. A pull request with a commit by another
login prints `report renovate-rebase-adapted`; a body with the rebase box ticked prints `report renovate-rebase-requested`,
one with no box `report renovate-rebase-no-checkbox`. Otherwise it reads the comments, ticks the box (update of the pull
request) and appends one `repair` event to the `agent-summary` comment (or creates the comment) and prints
`report renovate-rebase-ticked`; a refused tick prints `report renovate-rebase-tick-failed` and writes no event. A read
that fails prints `UNREADABLE: …` on standard error and the exit is 4. Writes nothing else.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys

from ... import gh, renovate, review_reflex
from ...grammar import SUMMARY
from ...strict import Nullable, lacking
from ...updater import LIST_FIELDS

NAME = "merge-conflict"
LEFT_OUT = {"agent/error", "agent/arbitrate"}
LIST_ENTRY = {"number": int, "author": Nullable({"login": str}), "labels": [{"name": str}]}
PULL = {"body": Nullable(str)}
COMMENTS = [{"id": int, "body": Nullable(str)}]
TEXT = (
    "**rebase requested** — DIRTY Renovate PR: ticked Renovate's rebase/retry checkbox (a foreign commit had flipped it to "
    "Edited/Blocked, so Renovate would never rebase on its own); its next run rebases, the updater clears `merge-conflict` "
    "(homelab#1977 class)."
)


def _warn(repo: str, text: str) -> None:
    print(f"renovate-rebase-tick[{repo}]: {text}", file=sys.stderr)


def event(ts: str) -> str:
    """The `repair` event line written at `ts`."""
    return f"- `{ts}` · {TEXT} <!-- agent-event kind=repair ts={ts} -->"


def in_scope(pr: dict) -> bool:
    names = {label["name"] for label in pr["labels"]}
    return NAME in names and not names & LEFT_OUT and renovate.author(pr)


def ticked(body: str) -> str:
    """The body with, on each line, the first unticked rebase box ticked (what `renovate.handback` writes)."""
    return "\n".join(line.replace(renovate.BOX_OFF, renovate.BOX_ON, 1) for line in body.split("\n"))


def tick(repo: str, n: int) -> str | None:
    """The line for pull request `n` in scope (None: no line); raises `LookupError(<what>)` before any write when a read is unreadable."""
    probe = renovate.commit_probe(repo, n, "commits", renovate.COMMIT_PROBE)
    if probe is None:
        raise LookupError("the commit probe")
    if not renovate.untouched(probe):
        return f"report renovate-rebase-adapted {repo}#{n}"
    pull = renovate.read("api", f"repos/{repo}/pulls/{n}", shape=PULL)
    if pull is None:
        raise LookupError("the pull read")
    body = pull["body"] or ""
    if renovate.BOX_ON in body:
        return f"report renovate-rebase-requested {repo}#{n}"
    if renovate.BOX_OFF not in body:
        return f"report renovate-rebase-no-checkbox {repo}#{n}"
    comments = renovate.read("api", f"repos/{repo}/issues/{n}/comments?per_page=100", shape=COMMENTS)
    if comments is None:
        raise LookupError("the comments read")
    updated = gh.run("api", "-X", "PATCH", f"repos/{repo}/pulls/{n}", "-f", f"body={ticked(body)}")
    if updated.returncode:
        _warn(repo, f"could not tick the rebase box of #{n} — {updated.stderr.strip() or 'gh gave no output'}")
        return f"report renovate-rebase-tick-failed {repo}#{n}"
    line = event(dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
    summary = next((c for c in comments if (c["body"] or "").startswith(SUMMARY)), None)
    if summary is None:
        written = review_reflex._rest(repo, f"issues/{n}/comments", f"body={SUMMARY}\n{line}")
    else:
        written = gh.run("api", "-X", "PATCH", f"repos/{repo}/issues/comments/{summary['id']}", "-f", f"body={summary['body']}\n{line}")
    if written.returncode:
        _warn(repo, f"the repair event on #{n} was not written — {written.stderr.strip() or 'gh gave no output'}")
    return f"report renovate-rebase-ticked {repo}#{n}"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.prs.renovate_tick")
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
            missing = lacking(prs, [LIST_ENTRY])
            what = f"answered {missing}" if missing else ""
    if what:
        print(f"UNREADABLE: {repo} the open pull request list {what}", file=sys.stderr)
        return 4
    rc = 0
    for pr in sorted(prs, key=lambda p: p["number"]):
        if not in_scope(pr):
            continue
        try:
            line = tick(repo, pr["number"])
        except LookupError as e:
            print(f"UNREADABLE: {repo}#{pr['number']} {e}", file=sys.stderr)
            rc = 4
            continue
        if line:
            print(line)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
