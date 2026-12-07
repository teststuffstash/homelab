"""The goal lines of a goal child's card — LAUNCH-CARD-FACTS, the goal lines (specs/context.md).

`goal_card(goal)` takes the parent Goal's issue as GitHub's REST answers it and answers the card's
goal lines: the bullet (`FIRST_LINE`), then the quoted `#<n> — <title>` line and each `Goal` /
`Acceptance` section of the body. It prints nothing and ends no process; an answer that lacks
`number`, `title` or `body` raises `KeyError`.

Not built in this leg: finding the parent Goal (the walk of LAUNCH-PREFLIGHT-GOAL-BUDGET, #4199's), a
Goal that cannot be read, and the card's other lines.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

# `context.schema.json` `card.facts.goal_card` — `x-first-line`.
FIRST_LINE = (
    "- **This issue is one child of a GOAL.** It was split out so a single ride could finish it — "
    "deliver YOUR issue, not the goal. But the goal is what your work is finally judged against, so "
    "if finishing your slice would leave the goal's acceptance unreachable, say so in the PR body "
    "rather than quietly widening scope (a scope change belongs in a new issue for the owning "
    "concern — TRACKS rule 2). The parent, Goal + Acceptance only:"
)

_START = re.compile(r"^#+ +(goal|acceptance)", re.IGNORECASE)
_HEADING = re.compile(r"^#+ ")


def goal_card(goal: Mapping[str, Any]) -> str:
    lines = (goal["body"] or "").split("\n")
    quoted = [f"#{goal['number']} — {goal['title']}"]
    first = True
    for i, line in enumerate(lines):
        if not _START.match(line):
            continue
        j = next((k for k in range(i + 1, len(lines)) if _HEADING.match(lines[k])), len(lines))
        if not first:
            quoted.append("")
        first = False
        quoted.extend(lines[i:j])
    return "\n".join([FIRST_LINE, *("  > " + q for q in quoted)]) + "\n"
