"""Auto-merge arming — LAUNCH-PREFLIGHT-ARM (specs/dispatch.md).

`derive_no_arm(base, recipe)` answers the derived `NO_ARM`: `""` (the PR arms) or `"1"` (it does
not). A research recipe arms into a `goal/**` base only; any other recipe arms when
`base_read.arms(base)`.

`fix_round_arming(repo, work_branch, no_arm, read)` reads every page of the open-PR list, then classifies every PR
of the work branch in the list's order (the first un-armed `major` or unreadable one decides), and answers the fix round's `NO_ARM` and at most one
`→ --no-arm derived:` line: one for an un-armed `major` PR, one for a list, an item or a PR it could not read
(both answer `"1"`). A PR of the list that names no head branch, and an un-armed `major` PR with no number to
print, are PRs it could not read. `fix_round_no_arm` answers its first part. `read(call)` answers the parsed JSON
of one REST call and raises when it fails.

`base_and_no_arm(ref, declared, recipe, no_arm_flag)` answers the ride's base and its `NO_ARM`: the
base is `--ref` when it is passed, else the declared `Base:`, else `master`; `--no-arm` answers `"1"`
whatever the base and the recipe.

`arm_lines(ref, declared, recipe, no_arm_flag, issue)` answers the lines the launcher prints about the
base and the arming of a ride without a work branch: at most one `→ Base:` line, then at most one line
about a research recipe or a `--ref` base that leaves the PR un-armed.

`ride_arming(repo, ref, declared, recipe, no_arm_flag, issue, work_branch, read)` answers the ride's
base, its `NO_ARM` and every line the launcher prints about them, on a fix round too: the lines of
`arm_lines`, then the line of `fix_round_arming` when the read of the work branch's open PR is what
leaves the PR un-armed. The `→ Base:` line says the arming the base, the recipe and `--no-arm` derive,
before that read. The six functions read no environment variable, print nothing and end no process.
Not built: which stream the lines are printed on.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from launch.base_read import arms
from launch.duplicate import _is_pr_number, read_open_pr_pages

MAJOR_LINE = "→ --no-arm derived: {branch} is the branch of an UN-ARMED major PR #{pr} — a fix round never arms the human-merge lane (homelab#2033)"
UNREADABLE_LINE = "→ --no-arm derived: could not read the open PR for {branch} (rule #6 — a fix round must not arm what it cannot classify; the coordinator arms a worker PR itself if it should be armed)"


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


def fix_round_arming(
    repo: str, work_branch: str, no_arm: str, read: Callable[[str], Any]
) -> tuple[str, tuple[str, ...]]:
    if work_branch == "" or no_arm != "":
        return no_arm, ()
    prs, failed = read_open_pr_pages(repo, read, objects_only=True)
    unreadable = ("1", (UNREADABLE_LINE.format(branch=work_branch),))
    if failed is not None:
        return unreadable
    # every head first: a PR that names none may be the work branch's, wherever it stands
    if not all(isinstance(pr.get("head"), dict) and isinstance(pr["head"].get("ref"), str) for pr, _call in prs):
        return unreadable
    for pr, _call in prs:
        if pr["head"]["ref"] != work_branch:
            continue
        labels = pr.get("labels")
        if not isinstance(labels, list):
            return unreadable
        major = any(isinstance(lb, dict) and lb.get("name") == "major" for lb in labels)
        if major and pr.get("auto_merge") is None:
            number = pr.get("number")
            if not _is_pr_number(number):
                return unreadable
            return "1", (MAJOR_LINE.format(branch=work_branch, pr=number),)
    return "", ()


def fix_round_no_arm(repo: str, work_branch: str, no_arm: str, read: Callable[[str], Any]) -> str:
    return fix_round_arming(repo, work_branch, no_arm, read)[0]


def ride_arming(
    repo: str,
    ref: str | None,
    declared: str,
    recipe: str,
    no_arm_flag: bool,
    issue: int,
    work_branch: str,
    read: Callable[[str], Any],
) -> tuple[str, str, tuple[str, ...]]:
    base, no_arm = base_and_no_arm(ref, declared, recipe, no_arm_flag)
    lines = arm_lines(ref, declared, recipe, no_arm_flag, issue)
    no_arm, fix_round_lines = fix_round_arming(repo, work_branch, no_arm, read)
    return base, no_arm, lines + fix_round_lines
