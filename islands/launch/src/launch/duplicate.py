"""The duplicate-PR guard — LAUNCH-PREFLIGHT-DUPLICATE (specs/dispatch.md).

`check_duplicate(repo, issue, work_branch, read)` takes an injected `read(call)` that answers the
parsed JSON of one REST call (raising on failure) and answers `Clear` (the launch goes on; `line` is
the one resume line, or `None`), `Refusal` (exit 3, one stderr line) or `Deferral` (exit 0, one line).
It prints nothing, reads no environment variable and ends no process.

Not built here: the WIP cap (wip_cap.py holds it), the refusal for a pod that already exists and the pod-create race.
The caller decides which stream the resume line is printed on.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from launch.directive import PAGE, Deferral

Read = Callable[[str], Any]


@dataclass(frozen=True)
class Refusal:
    rc: int
    stderr: str


@dataclass(frozen=True)
class Clear:
    line: str | None


def open_prs_call(repo: str, page: int = 1) -> str:
    call = f"GET /repos/{repo}/pulls?state=open&per_page={PAGE}"
    return call if page == 1 else f"{call}&page={page}"


def strongly_links(body: Any, issue: int) -> bool:
    if not isinstance(body, str):
        return False
    return re.search(rf"(?i)\b(?:implements|close[sd]?|fix(?:e[sd])?|resolve[sd]?):? #{issue}\b", body) is not None


def _is_pr_number(n: Any) -> bool:
    """A PR the launcher can name has a `number` that is a whole number of 1 or more (not a JSON `true`)."""
    return isinstance(n, int) and not isinstance(n, bool) and n >= 1


def _deferral(call: str) -> Deferral:
    return Deferral(
        0,
        f"→ dispatch deferred — open-PR list unreadable ({call}), cannot run the duplicate-PR guard (FU-042)"
        " — the next pass retries",
    )


def read_open_prs(repo: str, read: Read) -> tuple[list[Any], str | None]:
    """Every page of the open-PR list, and `None`; or what was read so far and the failed call's text."""
    pairs, failed = read_open_pr_pages(repo, read)
    return [pr for pr, _call in pairs], failed


def read_open_pr_pages(
    repo: str, read: Read, objects_only: bool = False
) -> tuple[list[tuple[Any, str]], str | None]:
    """`read_open_prs`, each PR paired with the call of the page that holds it.

    With `objects_only`, a page that holds an item that is not a JSON object is unreadable: it is the failed call.
    """
    prs: list[tuple[Any, str]] = []
    page = 1
    while True:
        call = open_prs_call(repo, page)
        try:
            answer = read(call)
        except Exception:
            return prs, call
        if not isinstance(answer, list):
            return prs, call
        if objects_only and not all(isinstance(item, dict) for item in answer):
            return prs, call
        prs.extend((item, call) for item in answer)
        if len(answer) != PAGE:
            return prs, None
        page += 1


def check_duplicate(repo: str, issue: int, work_branch: str, read: Read) -> Clear | Refusal | Deferral:
    prs, failed = read_open_pr_pages(repo, read, objects_only=True)
    if failed is not None:
        return _deferral(failed)

    linked = [(p, c) for p, c in prs if strongly_links(p.get("body"), issue)]
    if len(linked) > 1:
        return Refusal(
            3,
            f"PREFLIGHT REFUSED: issue #{issue} has multiple open PRs — resolve duplicates before dispatching (FU-042).",
        )
    if not linked:
        return Clear(None)
    found, page_call = linked[0]
    pr, head = found.get("number"), (found["head"].get("ref") if isinstance(found.get("head"), dict) else None)
    if not _is_pr_number(pr) or not isinstance(head, str):
        return _deferral(page_call)
    if work_branch == "":
        return Refusal(
            3,
            f"PREFLIGHT REFUSED: issue #{issue} already has open PR #{pr} ({repo}, branch {head})"
            f" — resume it with --work-branch {head}, don't fork it (FU-042).",
        )
    if work_branch != head:
        return Refusal(
            3,
            f"PREFLIGHT REFUSED: --work-branch {work_branch} does not match open PR #{pr}'s branch {head}"
            " — a resume must land on the PR's own branch (FU-042).",
        )
    return Clear(f"→ pre-flight: resuming open PR #{pr} on its branch {head} (fix round)")
