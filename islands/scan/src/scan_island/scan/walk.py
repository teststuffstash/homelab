"""`python -m scan_island.scan.walk <owner/repo> --default-branch <name>`: the lane walk (SCAN-LANE-WALK).

Reads unit lines on stdin, `<clause> <item> <base>`, and prints one `spawn <clause> <owner/repo>#<n> base=<base>`
line per (repo, base) lane winner, then `ring <owner/repo>` once when a unit it was fed is not its lane's winner and its item
is not the winner's item. Writes nothing. A line naming a clause outside PRIORITY exits 2.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime

from .. import gh
from .units import Unit

# The fixed clause priority — the one place a dispatching clause is named besides its own module.
PRIORITY = (
    "c4c5-redispatch",
    "arbitrate",
    "changes-requested",
    "merge-conflict",
    "unarmed-major",
    "infra-enrich",
    "ci-red",
    "merged-closeout",
    "goal-checkpoint",
    "goal-decompose",
    "queued-dispatch",
)
CANDIDATES = ("goal-decompose", "queued-dispatch")
ABOVE = PRIORITY[: PRIORITY.index("goal-decompose")]
EVENT = re.compile(r"<!-- agent-event kind=\S+ ts=(\S+) -->")


def parse(line: str, default: str) -> Unit:
    parts = line.split(None, 2)
    if len(parts) < 2 or parts[0] not in PRIORITY or not re.fullmatch(r"(issue|pr)-[0-9]+", parts[1]):
        raise ValueError(line)
    base = parts[2].strip() if len(parts) == 3 else "-"
    if base == "-" or re.search(r"\s", base):
        base = default
    return Unit(parts[0], parts[1], base)


def number(unit: Unit) -> int:
    return int(unit.item.rsplit("-", 1)[1])


def when(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def api(path: str) -> list[dict] | None:
    """Every page of a list read, flattened; None when the read fails or is not a list of lists of pages."""
    result = gh.run("api", "--paginate", "--slurp", path)
    if result.returncode:
        return None
    try:
        pages = json.loads(result.stdout)
    except ValueError:
        return None
    if not isinstance(pages, list) or not all(isinstance(page, list) for page in pages):
        return None
    return [x for page in pages for x in page]


def lost(repo: str, unit: Unit, others: list[Unit]) -> int | None:
    """Lane dispatches lost since the unit's newest `agent/queued` label event, or None when unreadable."""
    n = number(unit)
    events = api(f"repos/{repo}/issues/{n}/events?per_page=100")
    if events is None:
        return None
    try:
        queued = [e["created_at"] for e in events if e.get("event") == "labeled" and (e.get("label") or {}).get("name") == "agent/queued"]
        if not queued:
            return None
        since = max(when(t) for t in queued)
        count = 0
        for item in dict.fromkeys(number(o) for o in others):
            comments = api(f"repos/{repo}/issues/{item}/comments?per_page=100")
            if comments is None:
                return None
            for c in comments:
                if (c.get("body") or "").startswith("<!-- agent-summary -->"):
                    count += sum(1 for ts in EVENT.findall(c["body"]) if when(ts) > since)
        return count
    except (ValueError, TypeError, KeyError, AttributeError):
        return None


def pick(repo: str, lane: list[Unit], threshold: int) -> Unit:
    ordered = sorted(lane, key=lambda u: PRIORITY.index(u.clause))  # stable: input order within a clause
    if any(u.clause in ABOVE for u in lane):
        for unit in lane:
            if unit.clause in CANDIDATES and unit.item.startswith("issue-"):
                count = lost(repo, unit, [o for o in lane if number(o) != number(unit)])
                if count is None:
                    print(f"aging: {repo}#{number(unit)} — no readable `agent/queued` labeled event; ordinary walk this pass", file=sys.stderr)
                elif count >= threshold:
                    return unit
    return ordered[0]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.walk")
    ap.add_argument("repo")
    ap.add_argument("--default-branch", required=True)
    args = ap.parse_args(argv)
    units = []
    for line in sys.stdin.read().splitlines():
        if not line.strip():
            continue
        try:
            units.append(parse(line, args.default_branch))
        except ValueError:
            print(f"ERROR: not a unit line of a known clause: {line}", file=sys.stderr)
            return 2
    lanes: dict[str, list[Unit]] = {}
    for u in units:
        lanes.setdefault(u.base, []).append(u)
    threshold = int(os.environ.get("SCAN_AGING_N", "3"))
    ring = False
    for lane in sorted(lanes.values(), key=lambda ls: min(number(u) for u in ls)):
        w = pick(args.repo, lane, threshold)
        print(f"spawn {w.clause} {args.repo}#{number(w)} base={w.base}")
        ring = ring or any(u.item != w.item for u in lane)
    if ring:
        print(f"ring {args.repo}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
