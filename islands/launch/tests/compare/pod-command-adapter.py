"""Command-line shim from the three `harness-*` / `opencode-session-config` replay clauses to `pod_command.py`.

`pod-command-adapter.py <out> <mode> <harness> <opencode model> <window> <mcp> <caller text> <recipe b64> <issue>
<turns>` builds the pod's command the way the component answers it, from the fixture's variables (an empty
argument = the fixture set none), and writes shell assignments to <out>, sourced by pod-command-adapter.sh:

- `run-cmd`: `RUN_CMD` = the group of the command without the `pr-open` install (the config file of opencode
  is not in it: the old launcher keeps that write apart, in `OC_SETUP`);
- `oc-setup`: `OC_SETUP` = the write of opencode's config file;
- `harness`: `HARNESS` = the harness the built command runs, read out of the command.

Where a fixture sets no model, recipe or issue number, a fixed stand-in is handed on; what those fixtures
print does not depend on it. It translates only: it decides nothing about the command.
"""

from __future__ import annotations

import base64
import re
import shlex
import sys
from pathlib import Path

from launch.pod_command import Dispatch, PodCommand, pod_command

STAND_IN_MODEL, STAND_IN_RECIPE, STAND_IN_ISSUE, BASE = "stand-in-model", "RECIPE", "19", "master"
GROUP_END = " ; } 2>&1 | tee /tmp/run.log; "
INSTALL = re.compile(r"mkdir -p /work/bin; printf '%s' '[A-Za-z0-9+/=]*' \| base64 -d > /work/bin/pr-open; "
                     r"chmod \+x /work/bin/pr-open; export PATH=/work/bin:\$PATH PR_OPEN_BASE='(?:[^']|'\\'')*'; ")
OC_WRITE = re.compile(r"printf '%s' '[A-Za-z0-9+/=]*' \| base64 -d > /tmp/opencode-session\.json; ")
RUNS = (("claude", "claude -p "), ("goose", "goose run "), ("opencode", "opencode run "), ("codex", "agent-codex "))


def group_of(command: str) -> str:
    """What stands in the braces, less the `pr-open` install."""
    inside = command[command.index("set +e; { ") + len("set +e; { "):command.index(GROUP_END)]
    return INSTALL.sub("", inside, count=1)


def harness_in(command: str) -> str:
    found = [name for name, word in RUNS if word in group_of(command)]
    assert len(found) == 1, found
    return found[0]


def build(harness: str, model: str, window: str, mcp: str, caller: str, recipe_b64: str, issue: str, turns: str) -> PodCommand:
    wire = model.split("/", 1)[1] if model else STAND_IN_MODEL  # the fixture's `openrouter/` or `gateway/` dropped
    recipe = base64.b64decode(recipe_b64).decode("utf-8") if recipe_b64 else STAND_IN_RECIPE
    built = pod_command(Dispatch(harness, wire, int(window) if window else None), recipe, issue or STAND_IN_ISSUE,
                        BASE, mcp or None, caller, turns or None)
    assert isinstance(built, PodCommand)
    return built


def main(argv: list[str]) -> int:
    out, mode, harness, model, window, mcp, caller, recipe_b64, issue, turns = argv
    built = build(harness, model, window, mcp, caller, recipe_b64, issue, turns)
    if mode == "harness":
        lines = [f"HARNESS={shlex.quote(harness_in(built.command))}"]
    elif mode == "oc-setup":
        lines = [f"OC_SETUP={shlex.quote(built.config_write if harness == 'opencode' else '')}"]
    else:
        group = group_of(built.command)
        if harness == "opencode":
            group = OC_WRITE.sub("", group, count=1)
        lines = [f"RUN_CMD={shlex.quote(group)}"]
    Path(out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
