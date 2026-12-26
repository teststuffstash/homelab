"""The launcher's argv grammar — LAUNCH-DISPATCH-ARGV (specs/dispatch.md).

`parse_launch(args)` takes the launcher's whole argument list and answers the repo with the dispatch
params, or a `Refusal` (`missing repo`). `parse_argv(flags)` takes the flags after the repo (a list of
strings) and answers the parsed dispatch params or a `Refusal` (exit code 2 and the one stderr line:
`unknown arg: <flag>`, `missing value for <flag>`, `bad value for <flag>: <value>` or
`--recipe and --run are mutually exclusive`). `task(params, now)` answers the task of a dispatch, given
the time the launcher took for it. Whether a flag takes a value is its
type in `dispatch.schema.json` `argv` (`boolean` = no value); a value is checked against that type.
The parse stops at the first argument it refuses. It makes no read, ends no process and prints nothing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime

# flag → (param name, takes a value)
FLAGS: dict[str, tuple[str, bool]] = {
    "--task": ("task", True),
    "--round": ("round", True),
    "--recipe": ("recipe", True),
    "--run": ("run", True),
    "--work-branch": ("work_branch", True),
    "--ref": ("ref", True),
    "--max-turns": ("max_turns", True),
    "--context-repo": ("context_repo", True),
    "--harness": ("harness", True),
    "--model": ("model", True),
    "--docker": ("docker", False),
    "--size": ("size", True),
    "--no-arm": ("no_arm", False),
    "--openrouter-secret": ("openrouter_secret", True),
    "--no-attach": ("no_attach", False),
}


# the last form is a key its caller makes; what follows its prefix is not checked, but it is one line
_TASK = re.compile(r"(issue-[0-9]+|pr-[0-9]+|research-[0-9]+-[a-z0-9-]+|(canary|retro|capture-codex)-.+)")
_WHOLE = re.compile(r"[0-9]+")
_ENUMS = {
    "harness": ("goose", "opencode", "claude", "codex"),
    "size": ("standard", "large"),
}


def _normalise(name: str, value: str) -> str | None:
    """The value the param carries, or None when the value is outside the flag's type."""
    if name == "task":
        return value if _TASK.fullmatch(value) or value.startswith("adhoc") else None
    if name in ("round", "max_turns"):
        if not _WHOLE.fullmatch(value) or int(value) < 1:
            return None
        return str(int(value))
    if name in _ENUMS:
        return value if value in _ENUMS[name] else None
    if name == "context_repo":
        return value if value.startswith("https://") else None
    if name == "ref":
        return value if value != "" else None
    return value


@dataclass(frozen=True)
class Refusal:
    rc: int
    stderr: str


@dataclass
class Params:
    round: str = "1"
    task: str | None = None
    recipe: str | None = None
    run: str | None = None
    work_branch: str | None = None
    ref: str | None = None
    context_repo: list[str] = field(default_factory=list)
    harness: str | None = None
    model: str | None = None
    docker: bool = False
    size: str | None = None
    no_arm: bool = False
    openrouter_secret: str | None = None
    no_attach: bool = False
    goose_max_turns: str | None = None  # None = not exported
    claude_max_turns: str | None = None


@dataclass
class Launch:
    repo: str
    params: Params


def parse_launch(args: list[str]) -> Launch | Refusal:
    """The repo is the first argument; the flags follow it. No flag is read without a repo."""
    if not args or args[0] == "" or args[0].startswith("-"):
        return Refusal(2, "missing repo")
    parsed = parse_argv(args[1:])
    return parsed if isinstance(parsed, Refusal) else Launch(args[0], parsed)


def task(params: Params, now: datetime) -> str:
    """The task of the dispatch: the passed one, else `adhoc-<UTC stamp of now>`."""
    if params.task is not None:
        return params.task
    if now.tzinfo is not None:
        now = now.astimezone(UTC)
    return "adhoc-" + now.strftime("%Y%m%dT%H%M%SZ")


def parse_argv(flags: list[str]) -> Params | Refusal:
    p = Params()
    i = 0
    while i < len(flags):
        flag = flags[i]
        if flag not in FLAGS:
            return Refusal(2, f"unknown arg: {flag}")
        if (flag == "--recipe" and p.run is not None) or (flag == "--run" and p.recipe is not None):
            return Refusal(2, "--recipe and --run are mutually exclusive")
        name, takes_value = FLAGS[flag]
        if not takes_value:
            setattr(p, name, True)
            i += 1
            continue
        if i + 1 >= len(flags) or flags[i + 1] in FLAGS:
            return Refusal(2, f"missing value for {flag}")
        value = _normalise(name, flags[i + 1])
        if value is None:
            return Refusal(2, f"bad value for {flag}: {flags[i + 1]}")
        i += 2
        if name == "max_turns":
            p.goose_max_turns = p.claude_max_turns = value
        elif name == "context_repo":
            p.context_repo.append(value)
        else:
            setattr(p, name, value)
    return p
