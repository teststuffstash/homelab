"""Auto-merge arming by base and recipe — LAUNCH-PREFLIGHT-ARM (specs/dispatch.md).

`derive_no_arm(base, recipe)` answers the derived `NO_ARM`: `""` (the PR arms) or `"1"` (it does
not). A research recipe arms into a `goal/**` base only; any other recipe arms when
`base_read.arms(base)`. Reads no environment variable, prints nothing, ends no process.
Not built in this leg: `--ref`, `--no-arm` and the work-branch PR read.
"""

from __future__ import annotations

from launch.base_read import arms


def derive_no_arm(base: str, recipe: str) -> str:
    if recipe == "research":
        return "" if base.startswith("goal/") else "1"
    return "" if arms(base) else "1"
