"""The escalation of a no-op round, of exhausted rides and of exhausted rounds (specs/scan-decision.md §SCAN-CLAUSE-PR).

    python -m scan_island.scan.prs.escalate <owner/repo>

Reads an entry's lines on standard input and acts on each line `report changes-requested-noop-round <owner/repo>#<n>`
(the `changes-requested` entry's) and each line `report unarmed-major-rides-exhausted <owner/repo>#<n>` and `report unarmed-major-noop-ride <owner/repo>#<n>` (the
`unarmed-major` entry's) and each line `report ci-red-rounds-exhausted <owner/repo>#<n>` and `report ci-red-noop-round <owner/repo>#<n>` (the `ci-red` entry's) of the repository it is called with; every other line gets no read, no write and no line.
For such a line it makes the comments read of the pull request, creates the label `agent/arbitrate` (a failure is no
fault), adds it, and appends one `arbitrate` event — the line's own event text, `KINDS` — to the pull request's
`agent-summary` comment — the first comment of the read whose body starts with the marker — or writes a new comment
with the marker when the read holds none. Prints `report <clause>-arbitrated <owner/repo>#<n>`, or
`report <clause>-arbitrate-failed <owner/repo>#<n>` when the label add is refused (no event is written then),
`<clause>` being `changes-requested`, `unarmed-major` or `ci-red`, the clause of the line acted on.
A comments read that fails prints `UNREADABLE: …` on standard error, issues no write, and the exit is 4 at the end.

It also acts on a line that is, whole, `report arbitrate-ruled <owner/repo>#<n>` (the `arbitrate` entry's: a ruling by an App answers the ride): it makes
the comments read and the events read of the pull request, and when the newest `labeled` event of `agent/arbitrate` is older than the newest ruling by
an App that carries no `blocked-on:` line it removes the label (`gh api -X DELETE repos/<owner/repo>/issues/<n>/labels/agent%2Farbitrate`) and prints
`report arbitrate-released <owner/repo>#<n>`; a label event as late as the ruling (an escalation labelled it again) writes nothing. A read or the remove that
fails writes nothing more, prints nothing on standard output and one warning on standard error, and the exit stays 0: the next pass retries.

It acts, last, on a line that is, whole, `report unarmed-major-stamp <owner/repo>#<n> review=<id> label=<l>` (the `unarmed-major` entry's stamp repair): the
comments read first (a failure is `UNREADABLE: …`, no write, exit 4); then, for an `<id>` that is not `-`, the reviews read, and the dismissal of the review whose
`node_id` is `<id>` when it is APPROVED; then, for `<l>` `automerge`, the removal of that label (a 404 is removed). Each is tried whatever the other did. With no
failure and one write or more it appends one `repair` event and prints `report unarmed-major-stamp-repaired <owner/repo>#<n>`; a failed read or write is one warning
each, no event, `report unarmed-major-stamp-failed <owner/repo>#<n>`, and the exit stays 0.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from urllib.parse import quote

from ... import gh, renovate, review_reflex
from ...grammar import SUMMARY
from ...strict import Nullable
from . import arbitrate

LABEL = "agent/arbitrate"
COMMENTS = [{"id": int, "body": Nullable(str)}]
TEXT = "**no-op round** — the last completed fix round pushed nothing, so another round on the same findings cannot converge; the label agent/arbitrate is set and a ruling decides what follows."
RIDES_TEXT = "**rides exhausted** — the unarmed-major rides recorded on this pull request since the newest ruling have reached the bound of five, so no further ride is dispatched; the label agent/arbitrate is set, and taking it off buys five more rides."
NOOP_RIDE_TEXT = "**ride changed nothing** — the unarmed-major ride dispatched on this pull request left its state as it found it and a day has passed, so no further ride is dispatched; the label agent/arbitrate is set and a human decides. While the state stays as it is, taking the label off sets it again."
ROUNDS_TEXT = "**rounds exhausted** — five fix rounds or more have completed on this pull request and its head is still red, so no further round is dispatched; the label agent/arbitrate is set and a human decides, and taking the label off does not buy a round."
CI_RED_NOOP_TEXT = "**ci-red no-op round** — two completed rounds pushed no content commit; a human decides"
# The line kinds acted on: the kind as an entry prints it → (the clause that names the printed line, the event text).
KINDS = {"changes-requested-noop-round": ("changes-requested", TEXT), "unarmed-major-rides-exhausted": ("unarmed-major", RIDES_TEXT),
         "unarmed-major-noop-ride": ("unarmed-major", NOOP_RIDE_TEXT), "ci-red-rounds-exhausted": ("ci-red", ROUNDS_TEXT),
         "ci-red-noop-round": ("ci-red", CI_RED_NOOP_TEXT)}


def _warn(repo: str, text: str) -> None:
    print(f"escalate[{repo}]: {text}", file=sys.stderr)


def event(ts: str, text: str = TEXT) -> str:
    """The `arbitrate` event line written at `ts` with the words `text` (a no-op round's by default)."""
    return f"- `{ts}` · {text} <!-- agent-event kind=arbitrate ts={ts} -->"


def _append(repo: str, n: int, comments: list, line: str, what: str) -> None:
    """Append the event `line` to the pull request's `agent-summary` comment (a new comment when the read holds none); a refusal is one warning."""
    summary = next((c for c in comments if (c["body"] or "").startswith(SUMMARY)), None)
    if summary is None:
        written = review_reflex._rest(repo, f"issues/{n}/comments", f"body={SUMMARY}\n{line}")
    else:
        written = gh.run("api", "-X", "PATCH", f"repos/{repo}/issues/comments/{summary['id']}", "-f", f"body={summary['body']}\n{line}")
    if written.returncode:
        _warn(repo, f"the {what} event on #{n} was not written — {written.stderr.strip() or 'gh gave no output'}")


def escalate(repo: str, n: int, kind: str = "changes-requested-noop-round") -> str:
    """The writes for pull request `n`, whose line of kind `kind` is acted on, and the line that reports them; raises `LookupError(<what>)` before any write when the comments read is unreadable."""
    clause, text = KINDS[kind]
    comments = renovate.read("api", f"repos/{repo}/issues/{n}/comments?per_page=100", shape=COMMENTS)
    if comments is None:
        raise LookupError("the comments read")
    review_reflex._rest(repo, "labels", f"name={LABEL}", f"color={review_reflex.ARBITRATE_COLOUR}", f"description={review_reflex.ARBITRATE_DESCRIPTION}")
    added = review_reflex._rest(repo, f"issues/{n}/labels", f"labels[]={LABEL}")
    if added.returncode:
        _warn(repo, f"could not add {LABEL} to #{n} — {added.stderr.strip() or 'gh gave no output'}")
        return f"report {clause}-arbitrate-failed {repo}#{n}"
    _append(repo, n, comments, event(dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), text), "arbitrate")
    return f"report {clause}-arbitrated {repo}#{n}"


STAMP = "report unarmed-major-stamp"
REVIEWS = [{"id": int, "node_id": str, "state": str}]
DISMISS_MESSAGE = "stamp repair: this approval is the automerge stamp's, on an un-armed major pull request; it is dismissed so that the migration lens can review."


def repair_event(ts: str, what: str) -> str:
    """The `repair` event line written at `ts`; `what` is the words of the writes made."""
    return f"- `{ts}` · **stamp repair** — {what}; the migration lens can review this un-armed major pull request now. <!-- agent-event kind=repair ts={ts} -->"


def repair(repo: str, n: int, review: str, label: str) -> str | None:
    """The line that reports the stamp repair of pull request `n` (None: nothing named, or nothing to write); raises `LookupError(<what>)` before any write when the comments read is unreadable."""
    comments = renovate.read("api", f"repos/{repo}/issues/{n}/comments?per_page=100", shape=COMMENTS)
    if comments is None:
        raise LookupError("the comments read")
    failed = False
    done: list[str] = []
    if review != "-":
        reviews = renovate.read("api", f"repos/{repo}/pulls/{n}/reviews?per_page=100", shape=REVIEWS)
        if reviews is None:
            _warn(repo, f"the reviews read of #{n} cannot be read — the stamp's approval stays")
            failed = True
        else:
            target = next((r for r in reviews if r["node_id"] == review and r["state"] == "APPROVED"), None)
            if target is not None:
                dismissed = gh.run("api", "-X", "PUT", f"repos/{repo}/pulls/{n}/reviews/{target['id']}/dismissals", "-f", f"message={DISMISS_MESSAGE}", "-f", "event=DISMISS")
                if dismissed.returncode:
                    _warn(repo, f"could not dismiss review {target['id']} of #{n} — {dismissed.stderr.strip() or 'gh gave no output'}")
                    failed = True
                else:
                    done.append("the automerge stamp's approval was dismissed")
    if label == "automerge":
        removed = gh.run("api", "-X", "DELETE", f"repos/{repo}/issues/{n}/labels/automerge")
        if removed.returncode and "(HTTP 404)" not in removed.stderr:
            _warn(repo, f"could not remove automerge from #{n} — {removed.stderr.strip() or 'gh gave no output'}")
            failed = True
        else:  # an absent label (404) is a label removed: the repair's end is a pull request without it
            done.append("the label automerge was removed")
    if failed:
        return f"{STAMP}-failed {repo}#{n}"
    if not done:
        return None
    _append(repo, n, comments, repair_event(dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), " and ".join(done)), "repair")
    return f"{STAMP}-repaired {repo}#{n}"


EVENTS = [{"event": str, "created_at": str}]
RULED = "report arbitrate-ruled"


def release(repo: str, n: int) -> str | None:
    """The line that reports the release of pull request `n`, whose `arbitrate-ruled` line is acted on; None, with one warning, when nothing is written or a read or the remove fails."""
    comments = renovate.read("api", f"repos/{repo}/issues/{n}/comments?per_page=100", shape=[{"body": Nullable(str), "created_at": str, "user": Nullable({"type": str})}])
    if comments is None:
        _warn(repo, f"the comments read of #{n} cannot be read — {LABEL} stays")
        return None
    at = arbitrate.ruling(comments)
    if at is None:
        return None
    found = renovate.read("api", "--paginate", f"repos/{repo}/issues/{n}/events?per_page=100", shape=EVENTS)
    if found is None:
        _warn(repo, f"the events read of #{n} cannot be read — {LABEL} stays")
        return None
    labelled = max((e["created_at"] for e in found if e["event"] == "labeled" and (e.get("label") or {}).get("name") == LABEL), default="")
    if not labelled or labelled >= at:
        return None
    removed = gh.run("api", "-X", "DELETE", f"repos/{repo}/issues/{n}/labels/{quote(LABEL, safe='')}")
    if removed.returncode:
        _warn(repo, f"could not remove {LABEL} from #{n} — {removed.stderr.strip() or 'gh gave no output'}")
        return None
    return f"report arbitrate-released {repo}#{n}"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.prs.escalate")
    ap.add_argument("repo")
    repo = ap.parse_args(argv).repo
    acted = re.compile(rf"report ({'|'.join(KINDS)}) {re.escape(repo)}#([0-9]+)")
    rc = 0
    ruled = re.compile(rf"{RULED} {re.escape(repo)}#([0-9]+)")
    stamp = re.compile(rf"{STAMP} {re.escape(repo)}#([0-9]+) review=(\S+) label=(\S+)")
    for text in sys.stdin.read().splitlines():
        sm = stamp.fullmatch(text)
        if sm:
            try:
                line = repair(repo, int(sm[1]), sm[2], sm[3])
            except LookupError as e:
                print(f"UNREADABLE: {repo}#{sm[1]} {e}", file=sys.stderr)
                rc = 4
                continue
            if line:
                print(line)
            continue
        r = ruled.fullmatch(text)
        if r:
            line = release(repo, int(r[1]))
            if line:
                print(line)
            continue
        m = acted.fullmatch(text)
        if not m:
            continue
        try:
            print(escalate(repo, int(m[2]), m[1]))
        except LookupError as e:
            print(f"UNREADABLE: {repo}#{m[2]} {e}", file=sys.stderr)
            rc = 4
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
