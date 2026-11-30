"""The launcher's argv grammar — LAUNCH-DISPATCH-ARGV (specs/dispatch.md).

`parse_argv(flags)` takes the flags after the repo (a list of strings) and answers the parsed
dispatch params or a `Refusal` (exit code 2 and the one stderr line `unknown arg: <flag>`).
Whether a flag takes a value is its type in `dispatch.schema.json` `argv` (`boolean` = no value).
It ends no process and prints nothing.

Not built in this leg: a value-taking flag with no value after it, and a value outside its schema
type (`--max-turns abc`, `--max-turns 0`, `--harness x`) — no row decides them.
"""

from __future__ import annotations

from dataclasses import dataclass, field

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


def parse_argv(flags: list[str]) -> Params | Refusal:
    p = Params()
    i = 0
    while i < len(flags):
        flag = flags[i]
        if flag not in FLAGS:
            return Refusal(2, f"unknown arg: {flag}")
        name, takes_value = FLAGS[flag]
        if not takes_value:
            setattr(p, name, True)
            i += 1
            continue
        value = flags[i + 1] if i + 1 < len(flags) else ""
        i += 2
        if name == "max_turns":
            p.goose_max_turns = p.claude_max_turns = value
        elif name == "context_repo":
            p.context_repo.append(value)
        else:
            setattr(p, name, value)
    return p
