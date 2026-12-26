"""The footprint overlap hold (SCAN-HOLD-TRANSIENT, specs/scan-decision.md).

    python -m scan_island.scan.holds.footprint <owner/repo> --facts <file>

Reads `unit <unit> <base>` lines on standard input and prints each one unchanged, or — for a `queued-dispatch`
unit of a class other than `goal` whose issue's footprint overlaps that of an in-progress issue that still has a
writer — the `hold` line that replaces it. One `report footprint-released <owner/repo>#<n>` line per in-progress
issue whose footprint does not hold comes first. Footprints are the `Touches` of the open issue list's bodies
(the one parser, `scan_island.item_facts.parse_body`); overlap is `fp_conflict` of `agents/footprint.sh`, run in
bash. Writes nothing to GitHub. An unreadable read: nothing on standard output, `UNREADABLE: ` on standard
error, exit 4.
"""

from __future__ import annotations

import argparse
import calendar
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from ...item_facts import Refusal, parse_body
from ...strict import Nullable, lacking
from ..__main__ import read_facts
from ..snapshot import label_names, read_or_exit, strongly_links

CLAUSE = "queued-dispatch"
PERSIST_DEFAULT = 900
IN_PROGRESS_SHAPE = {"body": Nullable(str), "updatedAt": str}
UNIT_ISSUE_SHAPE = {"body": Nullable(str)}


def unreadable(repo: str, why: str) -> SystemExit:
    print(f"UNREADABLE: {repo} {why}", file=sys.stderr)
    return SystemExit(4)


def persist_from_env(repo: str) -> int:
    raw = os.environ.get("C4C5_PERSIST_S")
    if raw is None:
        return PERSIST_DEFAULT
    if not re.fullmatch(r"[0-9]+", raw):
        raise unreadable(repo, f"C4C5_PERSIST_S is not an integer: {raw!r}")
    return int(raw)


def footprint_script() -> Path:
    """`SCAN_FOOTPRINT_SH` when set, else `agents/footprint.sh` under the checkout's root (the directory holding `islands/`)."""
    named = os.environ.get("SCAN_FOOTPRINT_SH")
    if named:
        return Path(named)
    here = Path(__file__).resolve()
    root = next((p for p in here.parents if (p / "islands").is_dir()), here.parents[5])
    return root / "agents" / "footprint.sh"


def footprint_of(repo: str, issue: dict) -> str:
    """The `Touches` of the issue's list-entry body; no key, an empty value, or a refused block, is `*`."""
    n = issue["number"]
    try:
        keys, _stderr = parse_body(f"{repo}#{n}", issue["body"] or "")
    except Refusal as r:
        if r.code == 3:
            return "*"
        raise unreadable(repo, r.line.removeprefix(f"UNREADABLE: {repo}#{n} ")) from None
    touches = keys.get("Touches")
    return "*" if not (touches or "").strip() else str(touches)


def overlaps(repo: str, script: Path, a: str, b: str) -> bool:
    try:
        r = subprocess.run(
            ["bash", "-c", '. "$1"; fp_conflict "$2" "$3"', "bash", str(script), a, b], capture_output=True, text=True, check=False
        )
    except OSError as e:
        raise unreadable(repo, f"fp_conflict could not run: {e}") from e
    if r.returncode not in (0, 1):
        raise unreadable(repo, f"fp_conflict exited {r.returncode}")
    return r.returncode == 0


def has_writer(repo: str, issue: dict, snapshot, facts: dict, persist: int) -> bool:
    n = issue["number"]
    if n in facts["live_workers"] or n in facts["session_pods"]:
        return True
    if any(strongly_links(pr, n) for pr in snapshot.prs):
        return True
    try:
        updated = calendar.timegm(time.strptime(issue["updatedAt"], "%Y-%m-%dT%H:%M:%SZ"))
    except ValueError:
        raise unreadable(repo, f"#{n} updatedAt is not a timestamp: {issue['updatedAt']!r}") from None
    if time.time() - updated < persist:
        return True
    return bool(label_names(issue) & {"agent/error", "agent/blocked"})


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.holds.footprint")
    ap.add_argument("repo")
    ap.add_argument("--facts", required=True)
    args = ap.parse_args(argv)
    repo = args.repo
    facts = read_facts(args.facts)
    snapshot = read_or_exit(repo)
    persist = persist_from_env(repo)
    by_number = {i["number"]: i for i in snapshot.issues}

    in_progress = [i for i in snapshot.issues if (names := label_names(i)) >= {"agent/in-progress"} and "task/goal" not in names]
    for issue in in_progress:
        missing = lacking(issue, IN_PROGRESS_SHAPE)
        if missing:
            raise unreadable(repo, f"the open issue list entry #{issue['number']} answered {missing}")
    held = {i["number"]: has_writer(repo, i, snapshot, facts, persist) for i in in_progress}
    prints = {i["number"]: footprint_of(repo, i) for i in in_progress}

    lines = sys.stdin.read().splitlines()
    script = footprint_script()
    cache: dict[tuple[str, str], bool] = {}
    out: list[str] = []
    for raw in lines:
        parts = raw.split(" ")
        unit = parts[1].split("|") if len(parts) == 3 and parts[0] == "unit" else []
        if len(unit) < 4 or unit[0] != CLAUSE or unit[3] == "goal":
            out.append(raw)
            continue
        found = re.fullmatch(r"issue-([0-9]+)", unit[2])
        if not found:
            raise unreadable(repo, f"the unit {parts[1]!r} names no issue-<n>")
        n = int(found[1])
        issue = by_number.get(n)
        if issue is None:
            out.append(raw)
            continue
        missing = lacking(issue, UNIT_ISSUE_SHAPE)
        if missing:
            raise unreadable(repo, f"the open issue list entry #{n} answered {missing}")
        mine = footprint_of(repo, issue)
        hits = []
        for other in in_progress:
            key = (mine, prints[other["number"]])
            if key not in cache:
                cache[key] = overlaps(repo, script, *key)
            if cache[key] and held[other["number"]]:
                hits.append(other["number"])
        if hits:
            out.append(f"hold transient footprint {repo}#{n} overlaps=" + ",".join(f"#{h}" for h in hits))
        else:
            out.append(raw)
    for issue in in_progress:
        if not held[issue["number"]]:
            print(f"report footprint-released {repo}#{issue['number']}")
    for line in out:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
