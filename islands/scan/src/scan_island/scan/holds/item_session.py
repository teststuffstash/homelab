"""The item-session hold (SCAN-HOLD-TRANSIENT, specs/scan-decision.md).

    python -m scan_island.scan.holds.item_session <owner/repo> --facts <file>

Reads `unit <unit> <base>` lines on standard input and prints each one unchanged, or — for a `queued-dispatch`
unit whose issue is in the facts file's `session_pods` — the `hold` line that replaces it. A `queued-dispatch`, `arbitrate`,
`merged-closeout`, `goal-checkpoint` or `goal-decompose` unit is tested: an `issue-<n>` item against `session_pods`, a `pr-<n>` item against
`pr_session_pods`, whatever follows the unit string. Makes no GitHub
read. An unreadable facts file: nothing on standard output, `UNREADABLE: ` on standard error, exit 4.
"""

from __future__ import annotations

import argparse
import re
import sys

from ..__main__ import FACTS_SHAPE, read_facts

CLAUSES = ("queued-dispatch", "arbitrate", "merged-closeout", "goal-checkpoint", "goal-decompose")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.holds.item_session")
    ap.add_argument("repo")
    ap.add_argument("--facts", required=True)
    args = ap.parse_args(argv)
    facts = read_facts(args.facts, {**FACTS_SHAPE, "pr_session_pods": [int]})
    sessions = {"issue": set(facts["session_pods"]), "pr": set(facts["pr_session_pods"])}
    out: list[str] = []
    for raw in sys.stdin.read().splitlines():
        parts = raw.split(" ")
        if len(parts) < 3 or parts[0] != "unit" or parts[1].split("|")[0] not in CLAUSES:
            out.append(raw)
            continue
        issue = re.search(r"(?:^|\|)(issue|pr)-([0-9]+)(?:\||$)", parts[1])
        if issue and int(issue[2]) in sessions[issue[1]]:
            out.append(f"hold transient item-session-in-flight {args.repo}#{issue[2]}")
        else:
            out.append(raw)
    for line in out:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
