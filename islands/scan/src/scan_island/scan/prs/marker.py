"""The `blocked-on:` marker hold of a pull request's unit (specs/scan-decision.md §SCAN-CLAUSE-PR).

`hold` is called by the `changes-requested` and the `merge-conflict` entry for a pull request whose `unit` line the
entry would print and that no hold on its source issue replaced, and by the `unarmed-major` entry for every pull request
in its scope, before it counts the rides: the entry makes the comments read (`read`), and `hold` takes the marker of the
newest comment that carries one (the island's one marker grammar, `grammar.newest_blocked_on`), tests whether what the
marker names is still unresolved, and answers the `report` line that replaces the unit, or None. Writes nothing.
"""

from __future__ import annotations

from ... import renovate
from ...grammar import newest_blocked_on
from ...strict import Nullable

COMMENTS = [{"body": Nullable(str), "created_at": str, "user": Nullable({"type": str}), "author_association": str}]
TARGET = {"state": str}


def read(repo: str, n: int, what: str = "the comments read") -> list:
    """The comments read of pull request (or issue) `n`; raises `LookupError(<what>)` when it is unreadable."""
    comments = renovate.read("api", f"repos/{repo}/issues/{n}/comments?per_page=100", shape=COMMENTS)
    if comments is None:
        raise LookupError(what)
    return comments


def hold(repo: str, n: int, clause: str, comments: list) -> str | None:
    """The `report` line that replaces the unit of pull request `n`, whose comments read answered `comments` (None: no hold)."""
    found = newest_blocked_on([c["body"] or "" for c in comments])
    if found is None or found[1] is None:
        return None
    at, marker = found
    line = f"report {clause}-blocked-on {repo}#{n} {marker}"
    if marker == "human":
        since = comments[at]["created_at"]
        answered = any(c["created_at"] > since and c["user"] is not None and c["user"]["type"] == "User" for c in comments)
        return None if answered else line
    kind, ref = marker.split("=")
    other, _, number = ref.rpartition("#")  # `<owner>/<repo>#<number>`; a bare number is the pull request's own repository
    target = renovate.read("api", f"repos/{other or repo}/{'issues' if kind == 'issue' else 'pulls'}/{number}", shape=TARGET)
    return line if target is None or target["state"] == "open" else None
