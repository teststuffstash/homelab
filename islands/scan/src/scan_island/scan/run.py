"""One scan pass (SCAN-LANE-WALK, specs/scan-decision.md).

    python -m scan_island.scan.run <owner/repo> --default-branch <name> --facts <file>

Runs, each as its own process with the standard output of the one before as standard input: the ownership
entry, the queued clause, the structural hold (called with the repository alone), the footprint hold, the WIP ceiling,
the item-session hold, the per-base PR cap, then the walk. Prints the PR cap's lines that are not `unit` lines, then `spawn <unit> <lane>` per walk winner.
A stage that exits other than 0 stops the pass: nothing on standard output, its standard error, its exit code.
Writes nothing to GitHub.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys

UNIT = re.compile(r"unit (([^|\s]+)\|[^|\s]*\|(issue-[0-9]+)(?:\|\S*)?) ?(.*)$")
SPAWN = re.compile(r"spawn \S+ \S+#([0-9]+) base=(.+)$")


def stage(module: str, args: list[str], stdin: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", module, *args], input=stdin, capture_output=True, text=True, check=False)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.run")
    ap.add_argument("repo")
    ap.add_argument("--default-branch", required=True)
    ap.add_argument("--facts", required=True)
    args = ap.parse_args(argv)
    repo, facts, branch = args.repo, ["--facts", args.facts], ["--default-branch", args.default_branch]
    stages = [
        ("scan_island.scan", facts),
        ("scan_island.scan.clauses.queued_dispatch", facts),
        ("scan_island.scan.holds.structural", []),
        ("scan_island.scan.holds.footprint", facts),
        ("scan_island.scan.holds.wip", facts),
        ("scan_island.scan.holds.item_session", facts),
        ("scan_island.scan.holds.pr_cap", branch),
    ]
    text, stderrs = "", []
    for module, extra in stages:
        p = stage(module, [repo, *extra], text)
        if p.returncode != 0:
            sys.stderr.write(p.stderr)
            return p.returncode
        stderrs.append(p.stderr)
        text = p.stdout
    lines = text.splitlines()
    units: dict[str, str] = {}
    walk_in: list[str] = []
    printed: list[str] = []
    for line in lines:
        if not line.startswith("unit "):
            printed.append(line)
            continue
        m = UNIT.fullmatch(line)
        if not m:
            continue
        unit, clause, item, base = m[1], m[2], m[3], m[4].strip() or "-"
        units[item.removeprefix("issue-")] = unit
        walk_in.append(f"{clause} {item} {base}")
    w = stage("scan_island.scan.walk", [repo, *branch], "".join(f"{x}\n" for x in walk_in))
    if w.returncode != 0:
        sys.stderr.write(w.stderr)
        return w.returncode
    stderrs.append(w.stderr)
    for e in stderrs:
        sys.stderr.write(e)
    for line in printed:
        print(line)
    for line in w.stdout.splitlines():
        m = SPAWN.fullmatch(line)
        if m and m[1] in units:
            print(f"spawn {units[m[1]]} {m[2]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
