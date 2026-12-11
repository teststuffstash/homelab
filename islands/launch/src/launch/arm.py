"""Auto-merge arming — LAUNCH-PREFLIGHT-ARM (specs/dispatch.md).

`derive_no_arm(base, recipe)` answers the derived `NO_ARM`: `""` (the PR arms) or `"1"` (it does
not). A research recipe arms into a `goal/**` base only; any other recipe arms when
`base_read.arms(base)`.

`fix_round_no_arm(repo, work_branch, no_arm, read)` adds the fix round's open PR: an un-armed
`major` PR and an unreadable open-PR list answer `"1"`. `read(call)` answers the parsed JSON of one
REST call and raises when it fails.

`base_and_no_arm(ref, declared, recipe, no_arm_flag)` answers the ride's base and its `NO_ARM`: the
base is `--ref` when it is passed, else the declared `Base:`, else `master`; `--no-arm` answers `"1"`
whatever the base and the recipe.

`arm_lines(ref, declared, recipe, no_arm_flag, issue)` answers the lines the launcher prints about the
base and the arming of a ride without a work branch: at most one `→ Base:` line, then at most one line
about a research recipe or a `--ref` base that leaves the PR un-armed. The four functions read no
environment variable, print nothing and end no process. Not built: the two `→ --no-arm derived:` lines
of a fix round's open PR, and which stream the lines are printed on.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from launch.base_read import arms
from launch.duplicate import read_open_prs


def derive_no_arm(base: str, recipe: str) -> str:
    if recipe == "research":
        return "" if base.startswith("goal/") else "1"
    return "" if arms(base) else "1"


def base_and_no_arm(ref: str | None, declared: str, recipe: str, no_arm_flag: bool) -> tuple[str, str]:
    if ref is not None:
        base = ref
    elif declared != "":
        base = declared
    else:
        base = "master"
    no_arm = "1" if no_arm_flag else derive_no_arm(base, recipe)
    return base, no_arm


def arm_lines(ref: str | None, declared: str, recipe: str, no_arm_flag: bool, issue: int) -> tuple[str, ...]:
    base, no_arm = base_and_no_arm(ref, declared, recipe, no_arm_flag)
    lines: list[str] = []
    if declared != "" and ref is not None:
        lines.append(f"→ Base: {declared} declared on #{issue} but --ref {ref} was passed — the explicit flag wins")
    elif declared != "":
        if no_arm == "":
            arming = "ARMED (protected integration branch)"
        elif not arms(base):
            arming = "NOT armed (base is not a protected goal/** or master branch)"
        elif no_arm_flag:
            arming = "NOT armed (--no-arm was passed)"
        else:
            arming = "NOT armed (research recipe)"
        lines.append(f"→ Base: {base} (declared on #{issue}) — forking from it, PR opens against it, auto-merge {arming}")
    if no_arm_flag:
        return tuple(lines)
    if recipe == "research":
        if base.startswith("goal/"):
            lines.append(
                f"→ research recipe into {base}: auto-merge ARMED — the human read is the goal's assembly (goal→master), not this hop"
            )
        else:
            lines.append(f"→ --no-arm derived from research recipe into {base} (human-gated PR — the weave, FU-105)")
    elif ref is not None and not arms(base):
        lines.append(f"→ --no-arm derived: --ref {ref} is not a protected goal/** or master branch")
    return tuple(lines)


def fix_round_no_arm(repo: str, work_branch: str, no_arm: str, read: Callable[[str], Any]) -> str:
    if work_branch == "" or no_arm != "":
        return no_arm
    prs, failed = read_open_prs(repo, read)
    if failed is not None:
        return "1"
    for pr in prs:
        if isinstance(pr, dict) and isinstance(pr.get("head"), dict) and pr["head"].get("ref") == work_branch:
            break
    else:
        return ""
    labels = pr.get("labels")
    if not isinstance(labels, list):
        return "1"
    major = any(isinstance(lb, dict) and lb.get("name") == "major" for lb in labels)
    return "1" if major and pr.get("auto_merge") is None else ""
