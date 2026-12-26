"""The WIP-ceiling hold (SCAN-HOLD-TRANSIENT, specs/scan-decision.md).

    python -m scan_island.scan.holds.wip <owner/repo> --facts <file>

Reads `unit <unit> <base>` lines on standard input and prints each one unchanged, or — for a `queued-dispatch`
unit whose item is an issue, while the facts file's `live_worker_pods` is at least the ceiling — the `hold`
line that replaces it. Makes no GitHub read. An unreadable facts file, or one without a whole-number
`live_worker_pods`: nothing on standard output, `UNREADABLE: ` on standard error, exit 4.
"""

from __future__ import annotations

import argparse
import re
import sys

from ...dispatch import ceiling
from ...strict import lacking
from ..__main__ import read_facts

CLAUSE = "queued-dispatch"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.holds.wip")
    ap.add_argument("repo")
    ap.add_argument("--facts", required=True)
    args = ap.parse_args(argv)
    facts = read_facts(args.facts)
    missing = lacking(facts, {"live_worker_pods": int})
    if missing:
        print(f"UNREADABLE: the facts file {args.facts} is {missing}", file=sys.stderr)
        return 4
    live = facts["live_worker_pods"]
    limit = ceiling()
    out: list[str] = []
    for raw in sys.stdin.read().splitlines():
        parts = raw.split(" ")
        if len(parts) != 3 or parts[0] != "unit" or parts[1].split("|")[0] != CLAUSE:
            out.append(raw)
            continue
        issue = re.search(r"(?:^|\|)issue-([0-9]+)(?:\||$)", parts[1])
        if issue and live >= limit:
            out.append(f"hold transient wip-ceiling {args.repo}#{issue[1]} live={live} ceiling={limit}")
        else:
            out.append(raw)
    for line in out:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
