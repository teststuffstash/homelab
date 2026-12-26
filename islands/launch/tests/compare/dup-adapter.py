"""Command-line shim from the `fu042-guard-a` and `fu042-wip-cap` replay clauses to `duplicate.py` / `wip_cap.py`.

  guard <repo> <issue> <work_branch>   `check_duplicate` once; the read of its first page is the old launcher's
                                       `gh pr list --repo <repo> --state open --json number,body,headRefName` call,
                                       without its `--jq`, each entry handed on with `head.ref` = `headRefName`
  cap <namespace> [<limit>]            `read_wip_cap` with `AGENT_WIP_LIMIT` as it is (not set = no argument = None); the read is
                                       the command it asks for, run as given, now = the time of the run

Each prints a `Refusal` or a `Deferral` on stderr and exits with its code, a `Clear`'s line on stdout and exits 0.
It translates: it holds the text of no line and makes no choice a row of the page makes.
"""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
from datetime import UTC, datetime
from typing import Any

from launch.duplicate import Clear, Refusal, check_duplicate
from launch.wip_cap import read_wip_cap


def _end(answer: Any) -> int:
    if isinstance(answer, Clear):
        if answer.line is not None:
            print(answer.line)
        return 0
    text, code = (answer.stderr, answer.rc) if isinstance(answer, Refusal) else (answer.line, answer.rc)
    print(text, file=sys.stderr)
    return code


def _run(argv: list[str]) -> Any:
    done = subprocess.run(argv, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise RuntimeError(done.stderr)
    return json.loads(done.stdout)


def _old_launchers_list(repo: str):
    asked: list[str] = []

    def read(call: str) -> Any:
        if asked:
            return []
        asked.append(call)
        answer = _run(["gh", "pr", "list", "--repo", repo, "--state", "open", "--json", "number,body,headRefName"])
        if not isinstance(answer, list):
            return answer
        return [{"number": e["number"], "body": e["body"], "head": {"ref": e["headRefName"]}} for e in answer]

    return read


def main(argv: list[str]) -> int:
    verb, args = argv[0], argv[1:]
    if verb == "guard":
        repo, issue, branch = args
        return _end(check_duplicate(repo, int(issue), branch, _old_launchers_list(repo)))
    assert verb == "cap", verb
    namespace, limit = args[0], (args[1] if len(args) > 1 else None)  # a limit argument only when the variable is set
    answer = read_wip_cap(namespace, limit, lambda call: _run(shlex.split(call)),
                          datetime.now(UTC))
    return _end(answer)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
