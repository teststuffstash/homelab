"""The ground-rules block of the environment card — LAUNCH-CARD-GROUND-RULES (specs/context.md).

`ground_rules(path, read)` takes the ground-rules file's path (the caller's `GROUND_RULES_FILE`) and an
injected read call (path -> bytes, raising `OSError` when the file cannot be read), and answers the
card's block and at most one stderr line. It ends no process and prints nothing.

A non-empty file is answered verbatim. A missing, empty or unreadable file — and, loudly rather than
silently, one whose bytes do not decode as UTF-8 — degrades to the one card line below and a WARN line.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

Read = Callable[[str], bytes]

# `context.schema.json` `card.ground_rules` — the `const`.
UNAVAILABLE = ("- WARN: the platform ground-rules block is unavailable this ride "
               "(launcher-side gap, not yours) — follow the recipe conservatively.")


@dataclass(frozen=True)
class GroundRules:
    block: str
    stderr: str | None = None


def ground_rules(path: str, read: Read) -> GroundRules:
    try:
        data = read(path)
        text = data.decode("utf-8") if data else ""
    except (OSError, UnicodeDecodeError):
        text = ""
    if text:
        return GroundRules(text)
    return GroundRules(
        UNAVAILABLE, f"WARN: ground-rules file missing/empty/unreadable: {path} — env card degraded (FU-117)")
