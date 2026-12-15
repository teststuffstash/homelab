"""The no-op-round check of a `changes-requested` unit (specs/scan-decision.md §SCAN-CLAUSE-PR).

`hold` is called by the `changes-requested` entry for a pull request whose `unit` line the entry would print and that no
hold on its source issue and no `blocked-on:` marker replaced. From the comments the entry read it takes the completed
rounds — one per `stats` event of an `agent-summary` comment (the island's one marker grammar, `grammar.events`), one
per other comment that holds the text `Agent run stats` — and the arbitrations, and answers the `report` line that
replaces the unit when two or more rounds are later than the newest content commit and no arbitration is as late as the
latest of them, or None. That line is `<clause>-noop-rerun … round=<k>` when the no-op round is the first since the newest
directive — a trusted comment that starts with `ARBITRATE` — and no `noop-rerun` event is later than that directive; for
any other no-op round it is `<clause>-noop-round`. Makes no read and writes nothing.
"""

from __future__ import annotations

from ...grammar import SUMMARY, events

STATS = "Agent run stats"
DIRECTIVE = "ARBITRATE"
TRUSTED = ("OWNER", "MEMBER", "COLLABORATOR")


def hold(repo: str, n: int, clause: str, comments: list, content: str) -> str | None:
    """The `report` line that replaces the unit of pull request `n` (None: no hold); `content` is the time of its newest content commit, empty without one."""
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
        by_app = c["user"] is not None and c["user"]["type"] == "Bot"
        if body.startswith(DIRECTIVE) and (by_app or c["author_association"] in TRUSTED):
            rulings.append(c["created_at"])
            directives.append(c["created_at"])
    after = [ts for ts in rounds if ts > content]
    if len(after) < 2 or (rulings and max(rulings) >= max(after)):
        return None
    directive = max(directives, default="")
    if directive and len([ts for ts in rounds if ts > directive]) == 1 and not [ts for ts in reruns if ts > directive]:
        return f"report {clause}-noop-rerun {repo}#{n} round={len(rounds)}"
    return f"report {clause}-noop-round {repo}#{n}"
