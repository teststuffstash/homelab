"""One scan pass (SCAN-LANE-WALK, specs/scan-decision.md).

    python -m scan_island.scan.run <owner/repo> --default-branch <name> --facts <file> [--context-only]

Runs, each as its own process: the ownership entry, then the clause entries in the walk's clause order (`c4c5-redispatch`, `arbitrate`,
`changes-requested`, `merge-conflict`, `unarmed-major`, `ci-red`, `merged-closeout`, the assembly entry, the goal entry, the queued clause;
the facts file goes to the ones that read it, `<owner/repo>` alone to the others, and `--default-branch` to `merged-closeout` too), the structural hold (fed every entry's lines), the footprint
hold, the WIP ceiling, the item-session hold and the per-base PR cap (each fed the one before), the walk, then the escalation (fed the
`changes-requested`, `unarmed-major`, `ci-red` and `arbitrate` entries' lines), the midpoint stage (fed the goal entry's
`report goal-assembly-complete` and `report goal-validated` lines, in their order), the relabel stage (fed the `c4c5-redispatch` entry's `report c4c5-infeasible` and `report c4c5-in-review` lines,
then the `merged-closeout` entry's `report merged-closeout-done` lines, bar those of an issue the pass spawns a `merged-closeout` session for,
and its `report merged-closeout-review-stale` lines), the Renovate rebase tick and the marker stage (fed the goal entry's `report goal-checkpoint-due` lines, then
the `spawn` lines).
With `--context-only` (a repository that runs no workers) an entry's `unit` line of a clause that starts one (`CONTEXT_ONLY`) goes to no hold and is
printed, after the holds' lines, as `report context-only <owner/repo>#<n> <clause>`.
A second `unit` line of one clause and one item is dropped and printed as `report <clause>-doubled`. One last token of a unit
(`bump-class=<c>`, `assembly=pr-<n>`, `assembly-ci-red=pr-<n>`, `work-branch=<branch>`) is the last token of its `spawn` line. An entry, the escalation or the tick that exits 4
with every `UNREADABLE:` line naming an item is skipped for that item (`report item-unreadable <owner/repo>#<n>`); any other stage that exits other
than 0 stops the pass. `ring <owner/repo>` is the last line when the walk printed it or the escalation printed an `-arbitrated` line.
The stages before the writers share the pass's kept list reads (scan_island.gh), so each list read is sent once; the writers send their own.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile

from scan_island import gh

UNIT = re.compile(r"unit (([^|\s]+)\|[^|\s]*\|((?:issue|pr)-[0-9]+)(?:\|\S*)?) ?(.*)$")
TOKEN = re.compile(r"(.*?) ?(bump-class=(?:deps-review|automerge)|assembly(?:-ci-red)?=pr-[0-9]+|work-branch=[A-Za-z0-9._/=-]+)$")
TOKEN_CLAUSE = {"bump-class": "unarmed-major", "assembly": "goal-checkpoint", "assembly-ci-red": "goal-checkpoint", "work-branch": "c4c5-redispatch"}
# The clause entries, in the walk's clause order; (module, takes the facts file).
ENTRY_LIST = (
    ("scan_island.scan.clauses.c4c5_redispatch", True),
    ("scan_island.scan.prs.arbitrate", False),
    ("scan_island.scan.prs.changes_requested", True),
    ("scan_island.scan.prs.merge_conflict", True),
    ("scan_island.scan.prs.unarmed_major", True),
    ("scan_island.scan.prs.ci_red", True),
    ("scan_island.scan.clauses.merged_closeout", True),
    ("scan_island.scan.prs.assembly", False),
    ("scan_island.scan.clauses.goal_lane", False),
    ("scan_island.scan.clauses.queued_dispatch", True),
)
ENTRIES = ("scan_island.scan", *(m for m, _ in ENTRY_LIST))
SPAWN = re.compile(r"spawn (\S+) \S+#([0-9]+) base=(.+)$")
RING = re.compile(r"report \S+-arbitrated \S+#[0-9]+$")
UNREADABLE = re.compile(r"UNREADABLE: ([^\s#]+/[^\s#]+#[0-9]+)(?:\s|$)")
ARBITRATE = "scan_island.scan.prs.arbitrate"
CHANGES_REQUESTED = "scan_island.scan.prs.changes_requested"
UNARMED_MAJOR = "scan_island.scan.prs.unarmed_major"
CI_RED = "scan_island.scan.prs.ci_red"
CLOSEOUT = "scan_island.scan.clauses.merged_closeout"
GOAL = "scan_island.scan.clauses.goal_lane"
ESCALATED = (CHANGES_REQUESTED, UNARMED_MAJOR, CI_RED, ARBITRATE)  # the escalation's feed, in this order
ESCALATE = "scan_island.scan.prs.escalate"
MIDPOINT = "scan_island.scan.clauses.goal_midpoint"
RELABEL = "scan_island.scan.clauses.relabel"
C4C5 = "scan_island.scan.clauses.c4c5_redispatch"
RELABELLED = ("report c4c5-infeasible ", "report c4c5-in-review ")  # the c4c5-redispatch entry's lines the relabel stage is fed
DONE = "report merged-closeout-done "
STALE = "report merged-closeout-review-stale "  # an issue left in review: no unit of it can be in this pass
DONE_ITEM = re.compile(r"report merged-closeout-done \S+#([0-9]+)(?: |$)")
SPAWNED_CLOSEOUT = re.compile(r"spawn merged-closeout\|[^|\s]*\|issue-([0-9]+) ")
TICK = "scan_island.scan.prs.renovate_tick"
MARKER = "scan_island.scan.prs.conflict_marker"
HOLDS = (
    ("scan_island.scan.holds.structural", "none"),
    ("scan_island.scan.holds.footprint", "facts"),
    ("scan_island.scan.holds.wip", "facts"),
    ("scan_island.scan.holds.item_session", "facts"),
    ("scan_island.scan.holds.pr_cap", "branch"),
)
DUE = "report goal-checkpoint-due "
CONTEXT_ONLY = ("c4c5-redispatch", "goal-decompose", "queued-dispatch")  # the clauses whose session starts a worker on an issue
ASSEMBLED = ("report goal-assembly-complete ", "report goal-validated ")  # the midpoint stage's feed (a Goal built, a Goal ruled)


def stage(module: str, args: list[str], stdin: str, kept: str | None) -> subprocess.CompletedProcess:
    """`kept` is the pass's directory of kept list reads; None (a writer) sends every read."""
    env = {k: v for k, v in os.environ.items() if k != gh.KEPT}
    if kept:
        env[gh.KEPT] = kept
    return subprocess.run([sys.executable, "-m", module, *args], input=stdin, capture_output=True, text=True, check=False, env=env)


def unreadable_items(p: subprocess.CompletedProcess) -> list[str] | None:
    """The items an exit-4 stage could not read, when every `UNREADABLE:` line of its standard error names one."""
    if p.returncode != 4:
        return None
    lines = [x for x in p.stderr.splitlines() if x.startswith("UNREADABLE:")]
    found = [UNREADABLE.match(x) for x in lines]
    if not lines or not all(found):
        return None
    return list(dict.fromkeys(m[1] for m in found if m))


def without_worker_units(repo: str, text: str) -> tuple[str, list[str]]:
    """The entries' lines without the `unit` lines of a clause that starts a worker, and one report line for each of those, in their order."""
    rest, reports = [], []
    for line in text.splitlines():
        if (m := UNIT.fullmatch(line)) and m[2] in CONTEXT_ONLY:
            reports.append(f"report context-only {repo}#{m[3].split('-', 1)[1]} {m[2]}")
        else:
            rest.append(line)
    return "".join(f"{x}\n" for x in rest), reports


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.run")
    ap.add_argument("repo")
    ap.add_argument("--default-branch", required=True)
    ap.add_argument("--facts", required=True)
    ap.add_argument("--context-only", action="store_true")
    args = ap.parse_args(argv)
    with tempfile.TemporaryDirectory(prefix="scan-pass-") as kept:  # its owner's only; removed when the pass returns
        return one_pass(args, kept)


def one_pass(args: argparse.Namespace, kept: str) -> int:
    repo, facts, branch = args.repo, ["--facts", args.facts], ["--default-branch", args.default_branch]
    stderrs: list[str] = []
    skipped: list[str] = []  # entries' items that could not be read
    out: dict[str, str] = {}
    p = stage("scan_island.scan", [repo, *facts], "", kept)
    items = unreadable_items(p)
    if p.returncode != 0 and items is None:
        sys.stderr.write(p.stderr)
        return p.returncode
    stderrs.append(p.stderr)
    skipped += items or []
    for module, takes_facts in ENTRY_LIST:
        argv = [repo, *facts] if takes_facts else [repo]
        p = stage(module, [*argv, *branch] if module == CLOSEOUT else argv, "", kept)
        items = unreadable_items(p) if module != CLOSEOUT else None
        if p.returncode != 0 and items is None:
            sys.stderr.write(p.stderr)
            return p.returncode
        stderrs.append(p.stderr)
        skipped += items or []
        out[module] = p.stdout
    text = "".join(out.values())
    no_workers: list[str] = []
    if args.context_only:
        text, no_workers = without_worker_units(repo, text)
    for module, kind in HOLDS:
        p = stage(module, [repo, *(facts if kind == "facts" else branch if kind == "branch" else [])], text, kept)
        if p.returncode != 0:
            sys.stderr.write(p.stderr)
            return p.returncode
        stderrs.append(p.stderr)
        text = p.stdout
    units: dict[tuple[str, str], tuple[str, str]] = {}
    walk_in: list[str] = []
    printed: list[str] = []
    doubled: list[str] = []
    for line in text.splitlines():
        if not line.startswith("unit "):
            printed.append(line)
            continue
        m = UNIT.fullmatch(line)
        if not m:
            continue
        unit, clause, item, base = m[1], m[2], m[3], m[4].strip()
        token = ""
        if (t := TOKEN.fullmatch(base)) and TOKEN_CLAUSE[t[2].split("=")[0]] == clause:
            base, token = t[1].strip(), f" {t[2]}"
        base = base or "-"
        key = (clause, item.split("-", 1)[1])
        if key in units:
            doubled.append(f"report {clause}-doubled {repo}#{key[1]} {base}")
            continue
        units[key] = (unit, token)
        walk_in.append(f"{clause} {item} {base}")
    w = stage("scan_island.scan.walk", [repo, *branch], "".join(f"{x}\n" for x in walk_in), kept)
    if w.returncode != 0:
        sys.stderr.write(w.stderr)
        return w.returncode
    stderrs.append(w.stderr)
    spawns = []
    ring = False
    for line in w.stdout.splitlines():
        if line == f"ring {repo}":
            ring = True
        elif (m := SPAWN.fullmatch(line)) and (m[1], m[2]) in units:
            unit, token = units[(m[1], m[2])]
            spawns.append(f"spawn {unit} {m[3]}{token}")
    printed += no_workers + doubled + [f"report item-unreadable {x}" for x in dict.fromkeys(skipped)]
    due = "".join(f"{x}\n" for x in out[GOAL].splitlines() if x.startswith(DUE))
    assembled = "".join(f"{x}\n" for x in out[GOAL].splitlines() if x.startswith(ASSEMBLED))
    fed_escalation = "".join(out[m] for m in ESCALATED)
    closing = {m[1] for x in spawns if (m := SPAWNED_CLOSEOUT.match(x))}  # an issue a `merged-closeout` session starts on is that session's to relabel
    relabel_in = "".join(f"{x}\n" for x in out[C4C5].splitlines() if x.startswith(RELABELLED))
    relabel_in += "".join(
        f"{x}\n" for x in out[CLOSEOUT].splitlines() if x.startswith(STALE) or (x.startswith(DONE) and (m := DONE_ITEM.match(x)) and m[1] not in closing)
    )
    marker_in = due + "".join(f"{x}\n" for x in spawns)
    for module, fed in ((ESCALATE, fed_escalation), (MIDPOINT, assembled), (RELABEL, relabel_in), (TICK, ""), (MARKER, marker_in)):
        last = stage(module, [repo], fed, None)
        items = unreadable_items(last) if module != MARKER else None
        if last.returncode != 0 and items is None:
            sys.stderr.write(last.stderr)
            return last.returncode
        stderrs.append(last.stderr)
        printed += last.stdout.splitlines()
        printed += [f"report item-unreadable {x}" for x in items or []]
        if module == ESCALATE and any(RING.fullmatch(x) for x in last.stdout.splitlines()):
            ring = True
    for e in stderrs:
        sys.stderr.write(e)
    for line in printed:
        print(line)
    for line in spawns:
        print(line)
    if ring:
        print(f"ring {repo}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
