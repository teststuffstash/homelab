"""The goal's one Budget refusal comment — LAUNCH-PREFLIGHT-GOAL-BUDGET (specs/dispatch.md).

`keep_refusal(body, list_comments, create, patch)` creates the refusal comment once, patches it in
place when its body differs, and writes nothing when the body is unchanged or the comment list
cannot be read. It answers the write it sent, "create" or "patch", or "none". A create or a patch that
fails is followed by no other write, and no error of the read or of a write leaves it: the caller's
refusal stands, and the next pass states the comment again. The GitHub calls are injected.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import suppress

MARKER = "<!-- agent-budget-refusal -->"
LEGACY = "AGENT_BUDGET_REFUSED:"


def keep_refusal(
    body: str,
    list_comments: Callable[[], list[tuple[int, str]]],
    create: Callable[[str], None],
    patch: Callable[[int, str], None],
) -> str:
    if not body.startswith(MARKER + "\n" + LEGACY + " "):
        raise ValueError("the refusal body must start with the marker line and the legacy prefix")
    try:
        comments = list_comments()
    except Exception:
        return "none"
    for comment_id, text in comments:
        if text.startswith(MARKER) or text.startswith(LEGACY):
            if text == body:
                return "none"
            with suppress(Exception):
                patch(comment_id, body)
            return "patch"
    with suppress(Exception):
        create(body)
    return "create"
