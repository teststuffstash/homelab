"""Command-line shim from the `base-arm-*` and `major-arm-guard-*` replay families' clauses to `arm.py`.

  base <out> <base_ref> <issue>              the lines of a fix ride on a declared `Base:` (no `--ref`, no `--no-arm`)
  research <out> <recipe> <base_ref> <issue> the lines of a ride whose base is handed on as a passed `--ref` (no
                                             declared `Base:`, no `--no-arm`); a recipe that is not empty is research
  major <out> <repo> <work_branch> <no_arm>  the fix round's line: the old launcher's `gh pr list --head` call, made
                                             when `fix_round_arming` asks for the read, its answer handed on as the
                                             one page of the open-PR list

Each prints the lines on stdout and writes `NO_ARM` as a shell assignment to <out>. It translates: it holds the
text of no line and makes no choice a row of the page makes.
"""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

from launch.arm import arm_lines, base_and_no_arm, fix_round_arming


def _done(out: str, lines: tuple[str, ...], no_arm: str) -> int:
    for line in lines:
        print(line)
    Path(out).write_text(f"NO_ARM={shlex.quote(no_arm)}\n", encoding="utf-8")
    return 0


def _old_launchers_list(repo: str, branch: str):
    """`read(call)` for `fix_round_arming`: the one call the fixtures record, answered as the one page of the list."""
    asked: list[str] = []

    def read(call: str) -> Any:
        if asked:
            return []
        asked.append(call)
        done = subprocess.run(
            ["gh", "pr", "list", "--repo", repo, "--head", branch, "--state", "open", "--json", "number,labels,autoMergeRequest"],
            capture_output=True, text=True, check=False,
        )
        if done.returncode != 0:
            raise RuntimeError(done.stderr)
        answer = json.loads(done.stdout)
        if not isinstance(answer, list):
            return answer
        return [{"head": {"ref": branch}, "number": e["number"], "labels": e["labels"], "auto_merge": e["autoMergeRequest"]}
                for e in answer]

    return read


def main(argv: list[str]) -> int:
    verb, out, args = argv[0], argv[1], argv[2:]
    if verb == "base":
        base_ref, issue = args
        return _done(out, arm_lines(None, base_ref, "fix", False, int(issue)), base_and_no_arm(None, base_ref, "fix", False)[1])
    if verb == "research":
        recipe, base_ref, issue = args
        kind = "research" if recipe != "" else "fix"
        return _done(out, arm_lines(base_ref, "", kind, False, int(issue)), base_and_no_arm(base_ref, "", kind, False)[1])
    assert verb == "major", verb
    repo, branch, no_arm = args
    no_arm, lines = fix_round_arming(repo, branch, no_arm, _old_launchers_list(repo, branch))
    return _done(out, lines, no_arm)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
