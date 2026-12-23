"""SCAN-CLAUSE-PHANTOM (specs/scan-decision.md): the relabel stage, `#### What does the relabel stage write?`, over the recorded world `closeout`.

One case per row; the description cell is the case id verbatim, every other header cell a parameter read through tests/page.py and decoded
here. The stage runs as a process, `python -m scan_island.scan.clauses.relabel teststuffstash/homelab`, with the row's standard input. The labels
read of #4892 answers the cell's names as the recorded answer's first labels, with its labels replaced by value; the recorded third label
(`task/build`) stays where the cell names two. The writes the world declares are answered by its hand-written files, never performed.
"""

from __future__ import annotations

import sys

import allure
import pytest

from .page import params, tables, ticks
from .rules import SPECS, rule
from .world import World

TABLES = tables(SPECS / "scan-decision.md")
WORLD = "closeout"
REPO = World(WORLD).provenance["repo"]
N = 4892
LABELS = f"api.issues.{N}.labels.json"
ENTRY = [sys.executable, "-m", "scan_island.scan.clauses.relabel", REPO]
ARGS, ROWS = params(TABLES, "What does the relabel stage write?")
FAULTS = {"the label add": ("add-labels", "fail", None), "the comment create": ("create-comment", "status", 403), "a removal answers 404": ("remove-label", "status", 404)}


def top_level(cell: str) -> list[str]:
    """The cell split at the `; ` that stand outside a `comment(…)`."""
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(cell):
        depth += ch == "("
        depth -= ch == ")"
        if ch == ";" and depth == 0:
            parts.append(cell[start:i].strip())
            start = i + 1
    parts.append(cell[start:].strip())
    return parts


def issued(run) -> list[str]:
    """The writes of the run on #4892 in the cell's notation; a comment is `comment(<first line>[; <second paragraph>])` with the added label's header cut."""
    out = []
    for c in run.calls:
        if c["kind"] != "write":
            continue
        argv = c["argv"]
        if c["op"] == "add-labels":
            out.append("+" + argv[argv.index("-f") + 1].removeprefix("labels[]=agent/"))
        elif c["op"] == "remove-label":
            out.append("-" + argv[-1].rsplit("agent%2F", 1)[1])
        else:
            body = argv[argv.index("-f") + 1].removeprefix("body=")
            first, *rest = body.split("\n\n")
            label = first.split("**")[1]
            text = first.removeprefix(f"🤖 **{label}** — ")
            cleared = [p.removeprefix("Cleared `agent/error`: ") for p in rest if p.startswith("Cleared `agent/error`: ")]
            out.append(f"comment({text}{'; ' + cleared[0] if cleared else ''})")
    return out


@rule("SCAN-CLAUSE-PHANTOM")
@pytest.mark.parametrize(ARGS, ROWS)
def test_what_does_the_relabel_stage_write(tmp_path, world, standard_input, fault, labels_read_after, expected_writes, expected_line, expected_warnings):
    assert world == WORLD
    w = World(WORLD)
    line = ticks(standard_input)[0].replace("<r>", REPO)
    if labels_read_after not in ("—", "unreadable"):
        for i, name in enumerate(ticks(labels_read_after)):
            w.set(LABELS, (i, "name"), name)
    if labels_read_after == "unreadable":
        w.fault(LABELS, "fail")
    if fault != "none":
        target, kind, status = FAULTS[fault]
        w.fault(target, kind, occurrence=None if kind == "status" and target == "remove-label" else 1, status=status)
    with allure.step(f"Given the line {line!r} on standard input, the fault {fault!r} and the labels read answering {labels_read_after!r}"):
        pass
    with allure.step("When the relabel stage runs"):
        run = w.run(ENTRY, stdin=f"{line}\n")
    with allure.step(f"Then it writes {expected_writes!r}, prints {expected_line!r} and warns {expected_warnings} time(s)"):
        assert run.rc == 0, run.stderr
        want = [] if expected_writes == "none" else [x.replace("`", "") for x in top_level(expected_writes)]
        assert issued(run) == want
        kind, _, label = expected_line.partition(" ")
        printed = {"none": [], "ok": [f"report relabelled {REPO}#{N} agent/{label}"], "failed": [f"report relabel-failed {REPO}#{N} agent/{label}"]}[kind]
        assert run.stdout.splitlines() == printed
        assert len([x for x in run.stderr.splitlines() if x.startswith("warning:")]) == int(expected_warnings)
        reads = [c["argv"] for c in run.calls if c["kind"] == "read"]
        assert reads == ([] if labels_read_after == "—" else [["api", f"repos/{REPO}/issues/{N}/labels"]])


def test_no_move_adds_or_removes_agent_queued():
    from scan_island.scan.clauses.relabel import MOVES

    assert all("agent/queued" not in (m.add, *m.remove) for m in MOVES.values())
