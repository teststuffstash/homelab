"""`python -m scan_island.scan <owner/repo> --facts <file>`: which clause owns each open issue.

Prints, per open issue in number order, `owner <owner/repo>#<n> <clause>` (or `none`). An issue two clauses
own prints `OWNERSHIP-CONFLICT #<n> <clause> <clause>` instead, every other line prints as usual, and the
exit is 3 at the end. A missing or unparsable facts file, or an unreadable snapshot, exits 4. Writes nothing.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..strict import lacking
from . import clauses, snapshot

FACTS_SHAPE = {"live_workers": [int], "session_pods": [int]}


def read_facts(path: str, shape: dict = FACTS_SHAPE) -> dict:
    try:
        facts = json.loads(Path(path).read_text("utf-8"))
    except (OSError, ValueError) as e:
        print(f"UNREADABLE: the facts file {path}: {e}", file=sys.stderr)
        raise SystemExit(4) from None
    missing = lacking(facts, shape)
    if missing:
        print(f"UNREADABLE: the facts file {path} is {missing}", file=sys.stderr)
        raise SystemExit(4)
    return facts


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan")
    ap.add_argument("repo")
    ap.add_argument("--facts", required=True)
    args = ap.parse_args(argv)
    facts = read_facts(args.facts)
    snap = snapshot.read_or_exit(args.repo)
    found = clauses.load()
    conflict = False
    for issue in snap.issues:
        n = issue["number"]
        owners = [name for name, module in found.items() if module.owns(issue, snap, facts)]
        if len(owners) > 1:
            print(f"OWNERSHIP-CONFLICT #{n} {' '.join(owners)}")
            conflict = True
        else:
            print(f"owner {args.repo}#{n} {owners[0] if owners else 'none'}")
    return 3 if conflict else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
