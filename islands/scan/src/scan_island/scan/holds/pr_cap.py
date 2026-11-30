"""The per-base PR cap (SCAN-HOLD-TRANSIENT, specs/scan-decision.md).

    python -m scan_island.scan.holds.pr_cap <owner/repo> --default-branch <name>

Reads `unit <unit> <base>` lines on standard input and prints each one unchanged, or — for a `queued-dispatch`
unit whose base carries the cap's worth of armed, APPROVED open pull requests — the `hold` line that replaces
it. Reads the open pull request list; writes nothing to GitHub. An unreadable list: nothing on standard output,
`UNREADABLE: ` on standard error, exit 4.
"""

from __future__ import annotations

import argparse
import os
import re
import sys

from ...strict import lacking
from ..snapshot import read_or_exit

CAP_DEFAULT = 3
CLAUSE = "queued-dispatch"


def unreadable(repo: str, why: str) -> SystemExit:
    print(f"UNREADABLE: {repo} {why}", file=sys.stderr)
    return SystemExit(4)


def cap_from_env(repo: str) -> int:
    raw = os.environ.get("REPO_PR_CAP")
    if raw is None:
        return CAP_DEFAULT
    if not re.fullmatch(r"[0-9]+", raw):
        raise unreadable(repo, f"REPO_PR_CAP is not an integer: {raw!r}")
    return int(raw)


def armed_on(prs: list[dict], base: str) -> int:
    return sum(
        1
        for pr in prs
        if pr["baseRefName"] == base and pr["autoMergeRequest"] is not None and pr["reviewDecision"] == "APPROVED"
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.holds.pr_cap")
    ap.add_argument("repo")
    ap.add_argument("--default-branch", required=True)
    args = ap.parse_args(argv)
    repo = args.repo
    snapshot = read_or_exit(repo)
    missing = lacking(snapshot.prs, [{"baseRefName": str}])
    if missing:
        raise unreadable(repo, f"the open pull request list answered {missing}")
    cap = cap_from_env(repo)
    out: list[str] = []
    for raw in sys.stdin.read().splitlines():
        parts = raw.split(" ")
        if len(parts) != 3 or parts[0] != "unit" or parts[1].split("|")[0] != CLAUSE:
            out.append(raw)
            continue
        issue = re.search(r"(?:^|\|)issue-([0-9]+)(?:\||$)", parts[1])
        if not issue:
            raise unreadable(repo, f"the unit {parts[1]!r} names no issue-<n>")
        base = args.default_branch if parts[2] == "-" else parts[2]
        k = armed_on(snapshot.prs, base)
        if k >= cap:
            out.append(f"hold transient pr-cap-per-base {repo}#{issue[1]} base={base} armed={k} cap={cap}")
        else:
            out.append(raw)
    for line in out:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
