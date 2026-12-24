"""Command-line shim from the `strike-retry` replay family's doorbell clause to `doorbell.ring`.

  <task> <repo> <webhook> <stacks.json>   the launcher's own values; the stack row is the one of `stacks.json`
                                          that lists the repo (a file that is absent or unreadable names none)

The transport stands where the old launcher's `curl` stands: it appends the call to `$REPLAY_ACTIONS` as the
replay harness records it. It translates: it holds the text of no body and makes no choice a row of the page makes.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from launch.doorbell import Ring, StackRow, ring


def stack_row(path: str, repo: str) -> StackRow | None:
    try:
        rows = json.loads(Path(path).read_text(encoding="utf-8"))["stacks"]
    except (OSError, ValueError, KeyError):
        return None
    for row in rows:
        if repo in row.get("repos", []):
            return StackRow(row["name"], bool(row.get("graduated", False)))
    return None


def post(sent: Ring) -> None:
    with open(os.environ["REPLAY_ACTIONS"], "a", encoding="utf-8") as out:
        out.write(f"CALL curl -m {sent.timeout} -s -X POST -H Content-Type: application/json -d {sent.body} {sent.url}\n")


def main(argv: list[str]) -> int:
    task, repo, webhook, stacks = argv
    ring(post, task, repo, stack_row(stacks, repo), webhook or None)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
