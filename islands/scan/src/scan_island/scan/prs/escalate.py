"""The escalation of a no-op round (specs/scan-decision.md §SCAN-CLAUSE-PR).

    python -m scan_island.scan.prs.escalate <owner/repo>

Reads the `changes-requested` entry's lines on standard input and acts on each line
`report changes-requested-noop-round <owner/repo>#<n>` of the repository it is called with; every other line gets no
read, no write and no line. For such a line it makes the comments read of the pull request, creates the label
`agent/arbitrate` (a failure is no fault), adds it, and appends one `arbitrate` event to the pull request's
`agent-summary` comment — the first comment of the read whose body starts with the marker — or writes a new comment
with the marker when the read holds none. Prints `report changes-requested-arbitrated <owner/repo>#<n>`, or
`report changes-requested-arbitrate-failed <owner/repo>#<n>` when the label add is refused (no event is written then).
A comments read that fails prints `UNREADABLE: …` on standard error, issues no write, and the exit is 4 at the end.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys

from ... import gh, renovate, review_reflex
from ...grammar import SUMMARY
from ...strict import Nullable

LABEL = "agent/arbitrate"
COMMENTS = [{"id": int, "body": Nullable(str)}]
TEXT = "**no-op round** — the last completed fix round pushed nothing, so another round on the same findings cannot converge; the label agent/arbitrate is set and a ruling decides what follows."


def _warn(repo: str, text: str) -> None:
    print(f"escalate[{repo}]: {text}", file=sys.stderr)


def event(ts: str) -> str:
    """The `arbitrate` event line written at `ts`."""
    return f"- `{ts}` · {TEXT} <!-- agent-event kind=arbitrate ts={ts} -->"


def escalate(repo: str, n: int) -> str:
    """The writes for pull request `n` and the line that reports them; raises `LookupError(<what>)` before any write when the comments read is unreadable."""
    comments = renovate.read("api", f"repos/{repo}/issues/{n}/comments?per_page=100", shape=COMMENTS)
    if comments is None:
        raise LookupError("the comments read")
    review_reflex._rest(repo, "labels", f"name={LABEL}", f"color={review_reflex.ARBITRATE_COLOUR}", f"description={review_reflex.ARBITRATE_DESCRIPTION}")
    added = review_reflex._rest(repo, f"issues/{n}/labels", f"labels[]={LABEL}")
    if added.returncode:
        _warn(repo, f"could not add {LABEL} to #{n} — {added.stderr.strip() or 'gh gave no output'}")
        return f"report changes-requested-arbitrate-failed {repo}#{n}"
    line = event(dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
    summary = next((c for c in comments if (c["body"] or "").startswith(SUMMARY)), None)
    if summary is None:
        written = review_reflex._rest(repo, f"issues/{n}/comments", f"body={SUMMARY}\n{line}")
    else:
        written = gh.run("api", "-X", "PATCH", f"repos/{repo}/issues/comments/{summary['id']}", "-f", f"body={summary['body']}\n{line}")
    if written.returncode:
        _warn(repo, f"the arbitrate event on #{n} was not written — {written.stderr.strip() or 'gh gave no output'}")
    return f"report changes-requested-arbitrated {repo}#{n}"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.prs.escalate")
    ap.add_argument("repo")
    repo = ap.parse_args(argv).repo
    noop = re.compile(rf"report changes-requested-noop-round {re.escape(repo)}#([0-9]+)")
    rc = 0
    for text in sys.stdin.read().splitlines():
        m = noop.fullmatch(text)
        if not m:
            continue
        try:
            print(escalate(repo, int(m[1])))
        except LookupError as e:
            print(f"UNREADABLE: {repo}#{m[1]} {e}", file=sys.stderr)
            rc = 4
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
