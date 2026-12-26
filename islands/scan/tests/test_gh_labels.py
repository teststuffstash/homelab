"""The label writes of the island's two built writers (specs/github-grammar.md §SCAN-GH-LABELS), rows read from the page.

Every row of the table that names a recorded world is one case: the description cell is the case id verbatim, every
other header cell a parameter whose value is the row's cell verbatim (tests/page.py). The state is built by overrides
on the row's world (the updater's `pr-board` through its own decoders, the handoff's `pr-handoff` through its own);
the existing component runs as a process against the island's fake `gh`, and the case asserts from the call log: the
label writes of the `expect?` cell, in their order, each a `gh api` call on a labels path, and no `gh pr edit`, no
`gh issue edit`, no `gh api graphql`. No fault is injected: the fake refuses any write its world does not declare and
neither world declares a GraphQL write, so a component that issued one fails its case.
"""

from __future__ import annotations

import re
import sys
from urllib.parse import unquote

import allure
import pytest

from . import test_major_handoff as handoff
from . import test_updater as updater
from .page import params, tables
from .rules import SPECS, rule
from .world import Run

PAGE = SPECS / "github-grammar.md"
QUESTION = "Does a label write land while GraphQL is drained?"
ARGS, ROWS = params(tables(PAGE), QUESTION)
BUILT = [r for r in ROWS if r.values[0] != "—"]  # the four rows whose world is — have no writer here
FAULT = "every GraphQL write fails"
UPDATER_STATE = {
    "an armed PR gone DIRTY, no `merge-conflict` label": "armed ∧ DIRTY, no `merge-conflict` label",
    "a CLEAN PR still carrying `merge-conflict`": "carries `merge-conflict`, no longer armed ∧ DIRTY",
}


def _writes(run: Run) -> list[tuple]:
    """The label writes and re-reads in call order: (verb, label-or-file) from the fake's recorded calls."""
    out: list[tuple] = []
    for c in run.calls:
        argv = c["argv"]
        if c["kind"] == "write":
            assert argv[0] == "api", f"a write that is not a `gh api` call: gh {' '.join(argv)}"
            path = next(a for a in argv[1:] if a.startswith("repos/"))
            assert "/labels" in path or path.endswith("/labels"), f"a write off the labels paths: {path}"
            if c["op"] == "create-label":
                out.append(("create", next(a.removeprefix("name=") for a in argv if a.startswith("name="))))
            elif c["op"] == "add-labels":
                out.append(("add", [a.removeprefix("labels[]=") for a in argv if a.startswith("labels[]=")]))
            elif c["op"] == "remove-label":
                out.append(("remove", unquote(path.rsplit("/", 1)[1])))
            else:
                raise AssertionError(f"a write the row does not name: {c}")
        elif c.get("file") == handoff.LABEL_READ:
            out.append(("reread",))
    return out


def _no_graphql_or_edit(run: Run) -> None:
    for argv in run.argvs:
        assert argv[:2] != ["pr", "edit"] and argv[:2] != ["issue", "edit"], f"gh {' '.join(argv)}"
        assert argv[:2] != ["api", "graphql"] and "graphql" not in argv, f"gh {' '.join(argv)}"


def _expected(cell: str) -> list[tuple]:
    """The `expect?` cell of a built row as the writes it names, in order."""
    out: list[tuple] = []
    for step in cell.removesuffix(", over REST").split(", then "):
        if m := re.fullmatch(r"`([^`]+)` created with its colour", step):
            out.append(("create", m[1]))
        elif m := re.fullmatch(r"`([^`]+)` added", step):
            out.append(("add", [m[1]]))
        elif step == "added":  # "created with its colour, then added": the label just created
            assert out and out[-1][0] == "create", cell
            out.append(("add", [out[-1][1]]))
        elif m := re.fullmatch(r"`([^`]+)` removed", step):
            out.append(("remove", m[1]))
        elif step == "the labels re-read":
            out.append(("reread",))
        else:
            raise ValueError(f"expect? cell {cell!r}: no decoder for {step!r}")
    return out


@rule("SCAN-GH-LABELS")
@pytest.mark.parametrize(ARGS, BUILT)
def test_label_write(world, pr_issue_state, fault, expected_expect):
    assert fault == FAULT, fault
    want = _expected(expected_expect)
    with allure.step(f"Given {world}: {pr_issue_state}; fault: {fault} (no call of the island can meet it)"):
        if world == "pr-board":
            b = updater.Board()
            updater.pr90(b, UPDATER_STATE[pr_issue_state])
            w, argv, env = b.w, [*updater.COMPONENT, updater.REPO], b.env
        elif world == "pr-handoff":
            w = handoff._handoff_world(world)
            argv, env = [sys.executable, "-m", "scan_island.major_handoff", handoff.REPO, str(handoff.PR)], {}
        else:
            raise ValueError(f"world {world!r}: the page's World line names pr-board and pr-handoff")
    with allure.step(f"When the component runs: {' '.join(argv[1:])}"):
        run = w.run(argv, env=env)
        allure.attach(run.stdout + run.stderr, "output", allure.attachment_type.TEXT)
    with allure.step(f"Then it writes {expected_expect}, and no `gh pr edit`, `gh issue edit` or `gh api graphql`"):
        _no_graphql_or_edit(run)
        got = _writes(run)
        assert run.rc == 0, f"rc {run.rc}\n{run.stdout}{run.stderr}"
        assert got == want, f"label writes {got}, want {want}\ncalls: {run.argvs}"
