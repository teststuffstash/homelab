"""Auto-merge arming — LAUNCH-PREFLIGHT-ARM (specs/dispatch.md).

`derive_no_arm(base, recipe)` answers the derived `NO_ARM`: `""` (the PR arms) or `"1"` (it does
not). A research recipe arms into a `goal/**` base only; any other recipe arms when
`base_read.arms(base)`.

`fix_round_no_arm(repo, work_branch, no_arm, read)` adds the fix round's open PR: an un-armed
`major` PR and an unreadable open-PR list answer `"1"`. `read(call)` answers the parsed JSON of one
REST call and raises when it fails.

`base_and_no_arm(ref, declared, recipe, no_arm_flag)` answers the ride's base and its `NO_ARM`: the
base is `--ref` when it is passed, else the declared `Base:`, else `master`; `--no-arm` answers `"1"`
whatever the base and the recipe. The three functions read no environment variable, print nothing and
end no process. This leg does not build the `→ Base:` / `→ --no-arm derived:` lines.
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
