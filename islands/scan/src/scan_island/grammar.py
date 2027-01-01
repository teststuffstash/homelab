"""The GitHub grammar reader (specs/github-grammar.md §SCAN-GH-BODY, §SCAN-GH-MARKERS).

    python -m scan_island.grammar body <owner/repo> <issue>
    python -m scan_island.grammar markers <owner/repo> <item>

`body` reads the footprint keys through `item_facts.read_and_parse` (the island's one body reader: same issue read,
same parser run, same `HELD:` / `UNREADABLE:` lines and exits). `markers` reads the item's comments. Both write nothing.
"""

from __future__ import annotations

import json
import re
import sys

from . import gh
from .item_facts import Refusal, read_and_parse

# The old scan's loose probe (agents/coordinator-scan.sh:2853): a Touches-like line, bolded, bulleted, quoted or a heading.
LOOSE_TOUCHES = re.compile(r"^[ \t]*[*_#>\- ]*touches[*_]*:", re.IGNORECASE)
# A marker's target: a number of the item's own repository, or `<owner>/<repo>#<number>` of the repository it names.
_TARGET = r"(?:[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+#)?[0-9]+"
BLOCKED_ON = re.compile(rf"blocked-on: (human|issue={_TARGET}|pr={_TARGET})")
STATE_FP = re.compile(r"🤖 `state-fp:([a-z-]+):([0-9a-f]{6,64})`")
SUMMARY = "<!-- agent-summary -->"
EVENT = re.compile(r"<!-- agent-event kind=([a-z-]+) ts=([^ ]+) -->")


def body(slug: str, n: str) -> int:
    item = f"{slug}#{n}"
    try:
        _data, keys, parser_stderr, text = read_and_parse(slug, n)
    except Refusal as r:
        print(r.line)
        return r.code
    if parser_stderr:
        sys.stderr.write(parser_stderr)
    touches = keys.get("Touches")
    exclusive = False
    if touches is None:
        loose = next((line for line in text.split("\n") if LOOSE_TOUCHES.match(line)), None)
        if loose is not None:
            exclusive = True
            sys.stderr.write(f"TOUCHES-MALFORMED {item} {loose}\n")
    print(json.dumps({"Touches": touches, "Base": keys.get("Base"), "Revert": keys.get("Revert"), "exclusive": exclusive}))
    return 0


def newest_blocked_on(bodies: list[str]) -> tuple[int, str | None] | None:
    """The newest comment body that has a `blocked-on: ` line: its index and the marker of its last such line
    (None: a value outside the grammar). None when no body has such a line."""
    for i in range(len(bodies) - 1, -1, -1):
        lines = [line for line in bodies[i].split("\n") if line.startswith("blocked-on: ")]
        if lines:
            m = BLOCKED_ON.match(lines[-1])
            return i, (m[1] if m else None)
    return None


def state_fps(bodies: list[str]) -> list[dict]:
    """Every `state-fp` marker of the bodies as `{clause, hash}`, in their order; a marker counts at the first characters of a line."""
    return [{"clause": m[1], "hash": m[2]} for text in bodies for line in text.split("\n") if (m := STATE_FP.match(line))]


def events(body: str) -> list[tuple[str, str]]:
    """Every `agent-event` of a comment body as `(kind, ts)`, in their order: none unless the body starts with `<!-- agent-summary -->`; an event counts wherever it stands in such a body."""
    return EVENT.findall(body) if body.startswith(SUMMARY) else []


def markers(slug: str, n: str) -> int:
    result = gh.run("api", f"repos/{slug}/issues/{n}/comments?per_page=100")
    try:
        if result.returncode:
            raise ValueError(result.stderr.strip() or "gh failed")
        comments = json.loads(result.stdout)
        if not isinstance(comments, list):
            raise ValueError("not a list")
        bodies = [c.get("body") or "" for c in comments]
    except (ValueError, AttributeError) as e:
        print(f"UNREADABLE: {slug}#{n} the comments read failed: {' '.join(str(e).split())[-200:]}")
        return 4
    found = newest_blocked_on(bodies)
    blocked_on = found[1] if found else None
    print(json.dumps({"blocked_on": blocked_on, "state_fp": state_fps(bodies)}))
    return 0


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[0] not in ("body", "markers"):
        print("usage: python -m scan_island.grammar body|markers <owner/repo> <issue>", file=sys.stderr)
        return 2
    return {"body": body, "markers": markers}[argv[0]](argv[1], argv[2])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
