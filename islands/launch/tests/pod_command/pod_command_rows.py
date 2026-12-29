"""The rows of LAUNCH-POD-HARNESS-CMD's four tables, read from specs/pod.md at collection (rule 1), the
prompts the page fixes, and the readers that take a built command apart again (a case compares what it
DECODES from the command with the row, never what the component says it built)."""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass

from conftest import SPECS
from page import Row, table_under

POD_PAGE = SPECS / "pod.md"
COMMAND_ROWS = {r.id: r for r in table_under("The command per harness", POD_PAGE)}
ORDER_ROWS = {r.id: r for r in table_under("The order of the pod's command", POD_PAGE)}
WHICH_ROWS = {r.id: r for r in table_under("Which harness runs", POD_PAGE)}

RUN_ROWS = {r.id: r for r in table_under("The command of a command ride", POD_PAGE)}

RECIPE = "recipe: text\nwith 'quotes' and — a dash\n"
ISSUE = "19"
WRITE = re.compile(r"printf '%s' '([A-Za-z0-9+/=]*)' \| base64 -d > (\S+); ")
GROUP_END = " ; } 2>&1 | tee /tmp/run.log; "


def missing_and_extra(rows: dict[str, Row], cases: set[str]) -> tuple[set[str], set[str]]:
    """(rows without a case, cases without a row)."""
    return set(rows) - cases, cases - set(rows)


def assert_row_per_case(rows: dict[str, Row], cases: set[str]) -> None:
    without_case, without_row = missing_and_extra(rows, cases)
    assert not without_case, f"rows without a case: {sorted(without_case)}"
    assert not without_row, f"cases without a row: {sorted(without_row)}"


def case_ids(test) -> set[str]:
    marks = [m for m in test.pytestmark if m.name == "parametrize"]
    return {p.id for p in marks[0].args[1]}


def prompt(harness: str, n: str = ISSUE) -> str:
    """The fixed prompt of a harness, as the page prints it (`<N>` = the issue)."""
    key = "claude" if harness == "claude" else "opencode and codex"
    text = POD_PAGE.read_text(encoding="utf-8")
    m = re.search(rf"^- {key}: `(.*)`$", text, re.MULTILINE)
    assert m, f"the page has no prompt line for {key}"
    return m.group(1).replace("<N>", n)


def word(text: str) -> str:
    """`<P>`'s shape: one single-quoted word, a `'` in it as `'\\''`."""
    return "'" + text.replace("'", "'\\''") + "'"


@dataclass(frozen=True)
class Parts:
    writes: list[tuple[str, str]]  # (path, decoded content) of every file write, in order
    harness_cmd: str  # between the recipe write and the end of the group
    group: str  # whatever is inside the braces
    pr_open_base: str | None  # the word PR_OPEN_BASE is exported as, as written


def parts(command: str) -> Parts:
    start = command.index("set +e; { ") + len("set +e; { ")
    end = command.index(GROUP_END)
    group = command[start:end]
    writes = [(m[2], base64.b64decode(m[1]).decode("utf-8")) for m in WRITE.finditer(group)]
    recipe_at = [m for m in WRITE.finditer(group) if m[2] == "/tmp/fix-recipe.yaml"][-1]
    harness_cmd = group[recipe_at.end():]
    base = re.search(r"PR_OPEN_BASE=('(?:[^']|'\\'')*'); ", group)
    return Parts(writes, harness_cmd, group, base[1] if base else None)


def harness_of(command: str) -> str:
    """The harness whose command is in the pod's command, read from that command."""
    cmd = parts(command).harness_cmd
    found = [h for h, pat in (("claude", r"claude -p "), ("goose", r"goose run "), ("opencode", r"opencode run "),
                              ("codex", r"agent-codex ")) if re.search(pat, cmd)]
    assert len(found) == 1, (found, cmd)
    return found[0]
