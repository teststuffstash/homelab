"""One scan pass (SCAN-LANE-WALK, specs/scan-decision.md).

    python -m scan_island.scan.run <owner/repo> --default-branch <name> --facts <file>

Runs, each as its own process: the ownership entry, the c4c5-redispatch entry, the changes-requested entry, the
merge-conflict entry, the unarmed-major entry, the queued clause (none of the six reads its standard input; each is called with the
repository and the facts file), then the structural hold (called with the repository alone;
fed the c4c5-redispatch lines, then the changes-requested entry's, then the merge-conflict entry's, then the unarmed-major entry's, then the queued clause's; a `unit` line whose item is `pr-<n>` is read as one whose item is `issue-<n>` is), the footprint hold, the WIP ceiling, the item-session hold, the per-base PR cap (each
fed the standard output of the one before), then the walk. Then, once every stage before it has exited 0, the escalation (called with the repository alone, fed the changes-requested entry's lines, then the unarmed-major entry's), the Renovate rebase tick (called with the repository alone, fed nothing), and last the conflict marker (called with the repository alone, fed the `spawn` lines).
Prints the PR cap's lines that are not `unit` lines, then the escalation's lines, then the tick's lines, then the conflict marker's lines, then `spawn <unit> <lane>` per walk winner (an `unarmed-major` winner whose `unit` line ended in `bump-class=<class>` gets that token last).
A stage that exits other than 0 stops the pass: nothing on standard output, its standard error, its exit code.
The escalation's, the tick's and the conflict marker's writes are the pass's only writes to GitHub.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys

UNIT = re.compile(r"unit (([^|\s]+)\|[^|\s]*\|((?:issue|pr)-[0-9]+)(?:\|\S*)?) ?(.*)$")
CLASS = re.compile(r"(.*?) ?bump-class=(deps-review|automerge)$")
ENTRIES = (
    "scan_island.scan",
    "scan_island.scan.clauses.c4c5_redispatch",
    "scan_island.scan.prs.changes_requested",
    "scan_island.scan.prs.merge_conflict",
    "scan_island.scan.prs.unarmed_major",
    "scan_island.scan.clauses.queued_dispatch",
)
SPAWN = re.compile(r"spawn (\S+) \S+#([0-9]+) base=(.+)$")
CHANGES_REQUESTED = "scan_island.scan.prs.changes_requested"
UNARMED_MAJOR = "scan_island.scan.prs.unarmed_major"
ESCALATE = "scan_island.scan.prs.escalate"
TICK = "scan_island.scan.prs.renovate_tick"
MARKER = "scan_island.scan.prs.conflict_marker"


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
        ("scan_island.scan.clauses.c4c5_redispatch", facts),
        ("scan_island.scan.prs.changes_requested", facts),
        ("scan_island.scan.prs.merge_conflict", facts),
        (UNARMED_MAJOR, facts),
        ("scan_island.scan.clauses.queued_dispatch", facts),
        ("scan_island.scan.holds.structural", []),
        ("scan_island.scan.holds.footprint", facts),
        ("scan_island.scan.holds.wip", facts),
        ("scan_island.scan.holds.item_session", facts),
        ("scan_island.scan.holds.pr_cap", branch),
    ]
    text, held, noop, stderrs = "", "", "", []
    for module, extra in stages:
        entry = module in ENTRIES
        p = stage(module, [repo, *extra], "" if entry else text)
        if p.returncode != 0:
            sys.stderr.write(p.stderr)
            return p.returncode
        stderrs.append(p.stderr)
        if module in ENTRIES[1:]:
            held += p.stdout
        if module in (CHANGES_REQUESTED, UNARMED_MAJOR):
            noop += p.stdout
        text = held if module == ENTRIES[-1] else p.stdout
    lines = text.splitlines()
    units: dict[tuple[str, str], tuple[str, str]] = {}
    walk_in: list[str] = []
    printed: list[str] = []
    for line in lines:
        if not line.startswith("unit "):
            printed.append(line)
            continue
        m = UNIT.fullmatch(line)
        if not m:
            continue
        unit, clause, item, base = m[1], m[2], m[3], m[4].strip()
        bump = ""
        if clause == "unarmed-major" and (c := CLASS.fullmatch(base)):
            base, bump = c[1].strip(), f" bump-class={c[2]}"
        base = base or "-"
        units[(clause, item.split("-", 1)[1])] = (unit, bump)
        walk_in.append(f"{clause} {item} {base}")
    w = stage("scan_island.scan.walk", [repo, *branch], "".join(f"{x}\n" for x in walk_in))
    if w.returncode != 0:
        sys.stderr.write(w.stderr)
        return w.returncode
    stderrs.append(w.stderr)
    spawns = []
    for m in map(SPAWN.fullmatch, w.stdout.splitlines()):
        if m and (m[1], m[2]) in units:
            unit, bump = units[(m[1], m[2])]
            spawns.append(f"spawn {unit} {m[3]}{bump}")
    for module, fed in ((ESCALATE, noop), (TICK, ""), (MARKER, "".join(f"{x}\n" for x in spawns))):
        last = stage(module, [repo], fed)
        if last.returncode != 0:
            sys.stderr.write(last.stderr)
            return last.returncode
        stderrs.append(last.stderr)
        printed += last.stdout.splitlines()
    for e in stderrs:
        sys.stderr.write(e)
    for line in printed:
        print(line)
    for line in spawns:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
