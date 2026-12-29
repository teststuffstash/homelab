"""The card shadow's comparison — LAUNCH-CARD-SWITCH-SHADOW (specs/card-switch.md).

Run by `islands/launch/bin/card.sh` as
`python3 -m launch.card_compare --out FILE --no-arm VALUE OLD_CARD_FILE NEW_CARD_FILE`.
Written for CPython 3.11: the standard library and this island only.

Each card is split into its parts, named as the page names them, and the parts are compared by fact.
The result goes back in the `--out` file as records `NAME NUL VALUE NUL`: `RESULT` (`match`, `differs`
or `unreadable`), `FACTS` (the counted facts, comma-joined), `RULED` (the ruled facts, comma-joined),
any number of `LINE` (a `difference` line each), and `END` last. A file without `END` is no answer.
"""

from __future__ import annotations

import os
import sys

from launch.card import HEADING
from launch.card_facts import BASE_ARMED, BASE_NOT_ARMED
from launch.goal_card import FIRST_LINE

FACTS = (
    "heading", "ground_rules", "package_proxies", "context_repos", "docker", "egress", "web_research",
    "round", "write_scope", "base", "goal", "issue_context", "image_volumes", "specs_process",
    "feedback_tool", "version_skew", "other",
)

# line start → fact (the start of each fact's line in context.schema.json)
_STARTS = (
    ("- **Package proxies (", "package_proxies"),
    ("- **Context repos:**", "context_repos"),
    ("- **Docker: ", "docker"),
    ("- **Egress: ", "egress"),
    ("- **Web research: ", "web_research"),
    ("- **Round ", "round"),
    ("- **Write scope:**", "write_scope"),
    ("- **Base branch: ", "base"),
    ("- **This issue is one child of a GOAL.**", "goal"),
    ("- **Issue context:**", "issue_context"),
    ("- **Data volume `", "image_volumes"),
    ("- **A second claim entry", "image_volumes"),
    ("- **Data volumes:", "image_volumes"),
    ("- **Spec process: ", "specs_process"),
    ("- **Feedback tool: ", "feedback_tool"),
    ("- **Version skew:**", "version_skew"),
)
_HUMAN_GATED = "This PR is human-gated: it will NOT auto-merge"
_ARMED = "This PR is armed to auto-merge"


def _fact_of(line: str) -> str | None:
    for start, fact in _STARTS:
        if line.startswith(start):
            return fact
    return None


def split_card(text: str) -> tuple[dict[str, str], list[str]]:
    """The parts of a card (fact → its lines joined by a line break) and the order the lines came in."""
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    parts: dict[str, list[str]] = {}
    order: list[str] = []

    def put(fact: str, line: str) -> None:
        parts.setdefault(fact, []).append(line)
        if not order or order[-1] != fact:
            order.append(fact)

    i = 0
    if lines and lines[0] == HEADING:
        put("heading", lines[0])
        i = 1
    if i < len(lines) and lines[i] == "":
        i += 1
    first_fact = next((k for k in range(i, len(lines)) if _fact_of(lines[k]) == "package_proxies"), None)
    if first_fact is None:
        first_fact = next((k for k in range(i, len(lines)) if _fact_of(lines[k]) is not None), len(lines))
    for line in lines[i:first_fact]:
        put("ground_rules", line)
    in_goal = False
    for line in lines[first_fact:]:
        fact = _fact_of(line)
        if fact is not None:
            in_goal = fact == "goal"
            put(fact, line)
        elif in_goal and line.startswith("  >"):
            put("goal", line)
        else:
            in_goal = False
            put("other", line)
    return {k: "\n".join(v) for k, v in parts.items()}, order


def _base_name(line: str) -> str:
    start = line.find("`")
    end = line.find("`", start + 1)
    return line[start + 1:end] if start >= 0 and end > start else ""


def _ruled_base(old: str, new: str, armed: bool) -> bool:
    """The old line says human-gated where the island's says armed, for the same base, on an armed ride."""
    base = _base_name(new)
    return armed and new == BASE_ARMED.replace("<base>", base) and old == BASE_NOT_ARMED.replace("<base>", base)


def _wrong_arming(new: str, armed: bool) -> bool:
    """The island's base line says the other arming than the old launcher's."""
    if armed:
        return _ARMED not in new
    return _HUMAN_GATED not in new


def _ruled_goal(old: str, new: str) -> bool:
    """The island's quote ends with empty quoted lines the old one leaves out; otherwise the same."""
    new_lines = new.split("\n")
    while new_lines and not new_lines[-1][3:].strip() and new_lines[-1].startswith("  >"):
        new_lines.pop()
    return len(new_lines) < len(new.split("\n")) and "\n".join(new_lines) == old and old.startswith(FIRST_LINE)


def compare(old: str, new: str, no_arm: str) -> tuple[list[str], list[str], dict[str, tuple[str, str]]]:
    """(counted facts, ruled facts, fact → (old text, new text) of each counted one)."""
    old_parts, old_order = split_card(old)
    new_parts, new_order = split_card(new)
    armed = no_arm == ""
    counted: list[str] = []
    ruled: list[str] = []
    for fact in FACTS:
        o, n = old_parts.get(fact), new_parts.get(fact)
        if fact == "base" and n is not None and _wrong_arming(n, armed):
            counted.append(fact)
        elif o == n:
            continue
        elif fact == "base" and o is not None and n is not None and _ruled_base(o, n, armed):
            ruled.append(fact)
        elif fact == "goal" and o is not None and n is not None and _ruled_goal(o, n):
            ruled.append(fact)
        else:
            counted.append(fact)
    detail = {f: (old_parts.get(f, ""), new_parts.get(f, "")) for f in counted}
    if not counted and (old_order != new_order or (not ruled and old != new)):
        counted.append("order")
        detail["order"] = (",".join(old_order), ",".join(new_order))
    return counted, ruled, detail


def _one_line(text: str) -> str:
    return text.replace("\n", " ⏎ ")[:300]


def run(out: str, no_arm: str, old_file: str, new_file: str) -> None:
    records: list[tuple[str, str]] = []
    try:
        with open(old_file, encoding="utf-8") as fh:
            old = fh.read()
        with open(new_file, encoding="utf-8") as fh:
            new = fh.read()
    except (OSError, UnicodeDecodeError):
        old = ""
        new = ""
    if not old.strip():
        records.append(("RESULT", "unreadable"))
    else:
        counted, ruled, detail = compare(old, new, no_arm)
        records.append(("RESULT", "differs" if counted else "match"))
        records.append(("FACTS", ",".join(counted)))
        records.append(("RULED", ",".join(ruled)))
        for fact in counted:
            o, n = detail[fact]
            records.append(("LINE", f"launch-shadow: difference {fact} old={_one_line(o)} new={_one_line(n)}"))
    records.append(("END", "1"))
    part = out + ".part"
    with open(part, "wb") as fh:
        for name, value in records:
            fh.write(name.encode() + b"\0" + value.encode() + b"\0")
    os.replace(part, out)


def main(argv: list[str]) -> int:
    args = list(argv)
    if len(args) != 6 or args[0] != "--out" or args[2] != "--no-arm":
        print("usage: card_compare --out FILE --no-arm VALUE OLD NEW", file=sys.stderr)
        return 2
    run(args[1], args[3], args[4], args[5])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
