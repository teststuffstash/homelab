"""The relabel stage (specs/scan-decision.md §SCAN-CLAUSE-PHANTOM, §SCAN-LANE-WALK): the label moves a dispatch waits for.

    python -m scan_island.scan.clauses.relabel <owner/repo>

Reads lines on standard input and acts on each that is, whole, one of three for the repository it is called with; every other line gets no write and
no line:

    report c4c5-infeasible <r>#<n> comment=<id> error=<e>   adds agent/blocked, removes agent/in-progress (and agent/error when <e> is not `-`)
    report c4c5-in-review <r>#<n> pr=<m>                    adds agent/review, removes agent/in-progress
    report merged-closeout-done <r>#<n> pr=<m>              adds agent/done, removes agent/in-progress and agent/review

For each line it adds the new label, removes the old ones in that order (a removal that fails, an absent label included, counts as removed), then
reads the labels again (`gh api repos/<r>/issues/<n>/labels`). When that read shows the new label and none of the old ones it writes one comment and
prints `report relabelled <r>#<n> <the new label>`; a refused comment leaves that line and is one `warning:` line on standard error. A refused add stops
there, and a read that fails or shows anything else writes no comment; both print `report relabel-failed <r>#<n> <the new label>`. Exits 0 in every
case: the next pass finishes a half-applied move. Reads nothing but the labels.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from urllib.parse import quote

from ... import gh, renovate, review_reflex

LABELS_SHAPE = [{"name": str}]


@dataclass(frozen=True)
class Move:
    add: str
    remove: tuple[str, ...]
    first: str  # the comment's first line, `{pr}` the pull request number


MOVES = {
    "c4c5-infeasible": Move("agent/blocked", ("agent/in-progress",), "🤖 **agent/blocked** — the ride's verdict: not possible as written."),
    "c4c5-in-review": Move("agent/review", ("agent/in-progress",), "🤖 **agent/review** — pull request #{pr} is open."),
    "merged-closeout-done": Move("agent/done", ("agent/in-progress", "agent/review"), "🤖 **agent/done** — closed, and pull request #{pr} is merged."),
}
UNKNOWN_LATCH = "no AGENT_ERROR: comment, so likely set by a person"


def comment(repo: str, n: str, kind: str, extra: dict[str, str]) -> str:
    move = MOVES[kind]
    paragraphs = [move.first.format(pr=extra.get("pr", ""))]
    if kind == "c4c5-infeasible":
        error = extra["error"]
        if error != "-":
            paragraphs.append(f"Cleared `agent/error`: {UNKNOWN_LATCH if error == 'none' else f'#issuecomment-{error}'}")
        paragraphs.append(
            f"The verdict is [this comment](https://github.com/{repo}/issues/{n}#issuecomment-{extra['comment']}). A person changes the task or does the named part, "
            "reads a latch that is not this ride's crash, then removes `agent/blocked` and queues the issue."
        )
    elif kind == "merged-closeout-done":
        paragraphs.append("Reopen the issue if work is left.")
    return "\n\n".join(paragraphs)


def act(repo: str, n: str, kind: str, extra: dict[str, str]) -> str:
    move = MOVES[kind]
    remove = (*move.remove, *(("agent/error",) if kind == "c4c5-infeasible" and extra["error"] != "-" else ()))
    failed = f"report relabel-failed {repo}#{n} {move.add}"
    if gh.run("api", "-X", "POST", f"repos/{repo}/issues/{n}/labels", "-f", f"labels[]={move.add}").returncode:
        return failed
    for label in remove:
        gh.run("api", "-X", "DELETE", f"repos/{repo}/issues/{n}/labels/{quote(label, safe='')}")
    now = renovate.read("api", f"repos/{repo}/issues/{n}/labels", shape=LABELS_SHAPE)
    if now is None:
        return failed
    names = {x["name"] for x in now}
    if move.add not in names or names & set(remove):
        return failed
    written = review_reflex._rest(repo, f"issues/{n}/comments", f"body={comment(repo, n, kind, extra)}")
    if written.returncode:
        print(f"warning: {repo}#{n}: the comment of {move.add} was refused — {written.stderr.strip() or 'gh gave no output'}", file=sys.stderr)
    return f"report relabelled {repo}#{n} {move.add}"


def main(argv: list[str], stdin: str | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.clauses.relabel")
    ap.add_argument("repo")
    repo = ap.parse_args(argv).repo
    r = re.escape(repo)
    wanted = {
        "c4c5-infeasible": re.compile(rf"report c4c5-infeasible {r}#([0-9]+) comment=(?P<comment>[0-9]+) error=(?P<error>-|none|[0-9]+)"),
        "c4c5-in-review": re.compile(rf"report c4c5-in-review {r}#([0-9]+) pr=(?P<pr>[0-9]+)"),
        "merged-closeout-done": re.compile(rf"report merged-closeout-done {r}#([0-9]+) pr=(?P<pr>[0-9]+)"),
    }
    for line in (sys.stdin.read() if stdin is None else stdin).splitlines():
        for kind, pattern in wanted.items():
            if m := pattern.fullmatch(line):
                print(act(repo, m[1], kind, m.groupdict()))
                break
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
