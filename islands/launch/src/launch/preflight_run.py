"""The pre-flight run — LAUNCH-PREFLIGHT-RUN (specs/preflight-run.md).

`python3 -m launch.preflight_run --out <file> --parser <path> -- <launcher argv…>` runs one dispatch's
pre-flight from the launcher's own argv, making the reads the guards ask for: GitHub through `gh_read.py`,
the pod list with `kubectl`, the spend ledger through `ledger_read.py`. The one thing it writes is the goal's
refusal comment. Which guards run and what each decides is `preflight.py`'s and its components'; this module
only makes the calls and writes the answer.

The answer is the `--out` file: records `NAME NUL VALUE NUL` — any number of `LINE` (a stderr line), then
`BASE` and `NO_ARM` for a dispatch that goes on or `EXIT` for one refused or deferred, then `OUTCOME` last —
put in place whole. The exit code says nothing: a process that ends on a fault leaves no file that reads as
an answer. No token is read, held or written: `gh` carries the pod's own.

Standard library only; it parses at Python 3.11's grammar (the launcher pods' `python3`).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any

from launch.argv import Launch, parse_launch
from launch.argv import Refusal as ArgvRefusal
from launch.card_run import put_in_place
from launch.gh_read import ReadFailed, gh_get, gh_get_linked, json_reader
from launch.goal_step import Reads, Writes
from launch.goal_walk import parent_read
from launch.ledger_read import read_ledger
from launch.preflight import Env, PreflightAnswer, preflight
from launch.wip_cap import pods_call

OWNER = "teststuffstash"
TIMEOUT = 10  # of each `kubectl` call and each write; a `gh` read's is `gh_read.TIMEOUT`
COMMENT_PAGE = 100
OPTIONS = ("--out", "--parser")

Get = Callable[[str], tuple[int, str]]
GetLinked = Callable[[str], tuple[int, str, str | None]]

_ISSUE_CALL = re.compile(r"GET /repos/[^?]+/issues/[0-9]+")


def _pods(namespace: str) -> Any:
    argv = ["kubectl", "-n", namespace, "get", "pods", "-l", f"app=agent-session,project={namespace}",
            "-o", "json"]
    try:
        done = subprocess.run(argv, capture_output=True, text=True, check=False, timeout=TIMEOUT,
                              stdin=subprocess.DEVNULL)
        if done.returncode != 0:
            raise ReadFailed(f"kubectl exited {done.returncode}")
        return json.loads(done.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ReadFailed("kubectl gave no pod list") from exc


def _reader(namespace: str, gh: Get):
    """The `read(call)` of the pre-flight: the pod list, the issue and the open-PR list."""
    get = json_reader(gh)

    def read(call: str) -> Any:
        if call == pods_call(namespace):
            return _pods(namespace)
        answer = get(call)
        if _ISSUE_CALL.fullmatch(call) and not (
                isinstance(answer, dict) and "body" in answer
                and (answer["body"] is None or isinstance(answer["body"], str))):
            raise ReadFailed(f"{call} answered no issue")
        return answer

    return read


def _sub_issues(gh_linked: GetLinked):
    def read(call: str) -> tuple[Any, str | None]:
        status, body, link = gh_linked(call)
        if status != 200:
            raise ReadFailed(f"{call} answered {status}")
        return json.loads(body), link

    return read


def _comments_path(goal: str) -> str:
    repo, _, number = goal.partition("#")
    return f"/repos/{repo}/issues/{number}/comments"


def _list_comments(goal: str, gh: Get) -> list[tuple[int, str]]:
    """Every page of the goal's comment list as `(id, text)`; raises for a list that cannot be read."""
    get = json_reader(gh)
    first = f"GET {_comments_path(goal)}?per_page={COMMENT_PAGE}"
    out: list[tuple[int, str]] = []
    page = 1
    while True:
        answer = get(first if page == 1 else f"{first}&page={page}")
        if not isinstance(answer, list):
            raise ReadFailed("a comment page that is no list")
        for item in answer:
            number = item.get("id") if isinstance(item, dict) else None
            if not isinstance(number, int) or isinstance(number, bool):
                raise ReadFailed("a comment with no id")
            text = item.get("body")
            out.append((number, text if isinstance(text, str) else ""))
        if len(answer) < COMMENT_PAGE:
            return out
        page += 1


def _write(method: str, path: str, body: str) -> None:
    """One write, the comment's text on stdin and never on the argv; what it answers changes nothing."""
    subprocess.run(["gh", "api", "--include", "--method", method, path, "--input", "-"],
                   input=json.dumps({"body": body}), capture_output=True, text=True, check=False,
                   timeout=TIMEOUT)


def _no_comments(goal: str) -> list[tuple[int, str]]:
    """The comment list of a run that keeps no comment: not read, and so nothing is written (`keep_refusal`)."""
    raise ReadFailed(f"the comments of {goal} are not read")


def _create(goal: str, body: str) -> None:
    _write("POST", _comments_path(goal), body)


def _patch(goal: str, comment_id: int, body: str) -> None:
    repo = goal.partition("#")[0]
    _write("PATCH", f"/repos/{repo}/issues/comments/{comment_id}", body)


def run_preflight(argv: list[str], parser: str, env: Mapping[str, str], gh: Get = gh_get,
                  gh_linked: GetLinked = gh_get_linked, keeps_comment: bool = True) -> PreflightAnswer:
    """One dispatch's pre-flight; `gh` and `gh_linked` send its GitHub reads (a caller that reads on after it
    passes its own, so that no call is made twice). With `keeps_comment` off the goal's refusal comment is neither
    read for nor written; the refusal stands."""
    now = datetime.now(UTC)
    launch = parse_launch(argv)
    if isinstance(launch, ArgvRefusal):
        return PreflightAnswer("refused", launch.rc, (launch.stderr,), None, None)
    namespace = launch.repo
    return preflight(
        Launch(f"{OWNER}/{launch.repo}", launch.params),
        now,
        Env(namespace, env.get("AGENT_WIP_LIMIT"), env.get("AGENT_PREFLIGHT") != "0"),
        _reader(namespace, gh),
        Reads(parent_read(gh), _sub_issues(gh_linked), read_ledger,
              (lambda goal: _list_comments(goal, gh)) if keeps_comment else _no_comments),
        Writes(_create, _patch),
        parser,
    )


def records(answer: PreflightAnswer) -> bytes:
    out = [("LINE", line) for line in answer.lines]
    if answer.outcome == "continues":
        out += [("BASE", answer.base or ""), ("NO_ARM", answer.no_arm or "")]
    elif answer.outcome in ("refused", "deferred"):
        out.append(("EXIT", str(answer.rc)))
    out.append(("OUTCOME", answer.outcome))
    # a NUL inside a value would shift every record after it
    return b"".join(name.encode() + b"\0" + value.replace("\0", "").encode("utf-8") + b"\0"
                    for name, value in out)


def split_args(args: list[str], options: tuple[str, ...] = OPTIONS) -> tuple[dict[str, str], list[str]] | None:
    """(the options before `--`, the argv after it), when each of `options` is given once and no other."""
    if "--" not in args:
        return None
    cut = args.index("--")
    head, argv = args[:cut], args[cut + 1:]
    opts = dict(zip(head[0::2], head[1::2], strict=False))
    if len(head) != 2 * len(options) or set(opts) != set(options):
        return None
    return opts, argv


def main(args: list[str]) -> int:
    given = split_args(args)
    if given is None:
        sys.stderr.write("usage: preflight_run --out F --parser P -- ARGV\n")
        return 2
    opts, argv = given
    put_in_place(opts["--out"], records(run_preflight(argv, opts["--parser"], os.environ)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
