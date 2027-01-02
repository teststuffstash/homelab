"""The decision tables of a spec page: the header is the parameter list, the description the case id."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Table:
    rule_id: str  # the `###` heading the table stands under
    question: str  # its `####` heading
    argnames: list[str]
    rows: list[list[str]]  # description first


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _argname(cell: str) -> str:
    name = re.sub(r"[^a-z0-9]+", "_", cell.lower()).strip("_")
    return f"expected_{name}" if cell.endswith("?") else name


def tables(page: Path) -> dict[str, Table]:
    """Every table under a `####` question, by that question."""
    out: dict[str, Table] = {}
    rule_id, question = "", None
    for line in page.read_text("utf-8").splitlines():
        if line.startswith("### "):
            rule_id, question = line[4:].strip(), None
        elif line.startswith("#### "):
            question = line[5:].strip()
        elif question and line.startswith("|"):
            cells = _cells(line)
            if question not in out:
                if cells[0] != "description":
                    raise ValueError(f"{page.name}: the table under {question!r} has no description column")
                out[question] = Table(rule_id, question, [_argname(c) for c in cells[1:]], [])
            elif not set(line) <= set("|-: "):
                if len(cells) != len(out[question].argnames) + 1:
                    raise ValueError(f"{page.name}: a row of the wrong width: {line}")
                out[question].rows.append(cells)
    return out
