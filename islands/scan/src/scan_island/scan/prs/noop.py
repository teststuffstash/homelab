"""The no-op-round check of a `changes-requested` unit (specs/scan-decision.md §SCAN-CLAUSE-PR).

`hold` is called by the `changes-requested` entry for a pull request whose `unit` line the entry would print and that no
hold on its source issue and no `blocked-on:` marker replaced. From the comments the entry read it takes the completed
rounds — one per `stats` event of an `agent-summary` comment (the island's one marker grammar, `grammar.events`), one
per other comment that holds the text `Agent run stats` — and the arbitrations, and answers the `report` line that
replaces the unit when two or more rounds are later than the newest content commit and no arbitration is as late as the
latest of them, or None. That line is `<clause>-noop-rerun … round=<k>` when the no-op round is the first since the newest
directive — a trusted comment that starts with `ARBITRATE` — and no `noop-rerun` event is later than that directive; for
any other no-op round it is `<clause>-noop-round`. A directive is also one of the source issue's comments (`source`, a function
the entry gives that makes the comments read of the source issue and is called for a no-op round only; only directives are
taken from it, never rounds, arbitrations or re-runs). Makes no read of its own and writes nothing.
"""

from __future__ import annotations

from collections.abc import Callable

from ...grammar import SUMMARY, events

STATS = "Agent run stats"
DIRECTIVE = "ARBITRATE"
TRUSTED = ("OWNER", "MEMBER", "COLLABORATOR")


def trusted(c: dict) -> bool:
    by_app = c["user"] is not None and c["user"]["type"] == "Bot"
    return (c["body"] or "").startswith(DIRECTIVE) and (by_app or c["author_association"] in TRUSTED)


def rounds(comments: list) -> int:
    """The completed rounds the comments hold: one per `stats` event of an `agent-summary` comment, one per other comment that holds `Agent run stats`."""
    count = 0
    for c in comments:
        body = c["body"] or ""
        if body.startswith(SUMMARY):
            count += len([1 for kind, _ in events(body) if kind == "stats"])
        elif STATS in body:
            count += 1
    return count


def round_times(comments: list) -> list[str]:
    """The time each completed round the comments hold completed at: the `ts` of a `stats` event, the `created_at` of a comment that holds `Agent run stats`."""
    out: list[str] = []
    for c in comments:
        body = c["body"] or ""
        if body.startswith(SUMMARY):
            out += [ts for kind, ts in events(body) if kind == "stats"]
        elif STATS in body:
            out.append(c["created_at"])
    return out


def hold(repo: str, n: int, clause: str, comments: list, content: str, source: Callable[[], list] | None = None) -> str | None:
    """The `report` line that replaces the unit of pull request `n` (None: no hold); `content` is the time of its newest content commit, empty without one;
    `source` makes the comments read of the source issue (None: the pull request names none) and raises `LookupError(<what>)` when it is unreadable."""
    rounds: list[str] = []
    rulings: list[str] = []
    directives: list[str] = []
    reruns: list[str] = []
    for c in comments:
        body = c["body"] or ""
        if body.startswith(SUMMARY):
            found = events(body)
            rounds += [ts for kind, ts in found if kind == "stats"]
            rulings += [ts for kind, ts in found if kind == "arbitrate"]
            reruns += [ts for kind, ts in found if kind == "noop-rerun"]
        elif STATS in body:
            rounds.append(c["created_at"])
        if trusted(c):
            rulings.append(c["created_at"])
            directives.append(c["created_at"])
    after = [ts for ts in rounds if ts > content]
    if len(after) < 2 or (rulings and max(rulings) >= max(after)):
        return None
    if source is not None:
        directives += [c["created_at"] for c in source() if trusted(c)]
    directive = max(directives, default="")
    if directive and len([ts for ts in rounds if ts > directive]) == 1 and not [ts for ts in reruns if ts > directive]:
        return f"report {clause}-noop-rerun {repo}#{n} round={len(rounds)}"
    return f"report {clause}-noop-round {repo}#{n}"
