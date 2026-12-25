"""The pre-flight — the guards of a dispatch in a row — LAUNCH-PREFLIGHT-ORDER (specs/preflight.md).

`preflight(launch, now, env, read, goal_reads, goal_writes, parser)` answers whether a dispatch
(`launch`, the parsed argv) may go on to the admission. It runs the steps in the page's order and stops
at the first that refuses or defers: the issue read, the base (`base_read.read_base`), the ride's own
pod (a second launch of a live key goes straight to the admission), the duplicate guard
(`duplicate.check_duplicate`), the WIP cap (`wip_cap.read_wip_cap`), the arming (`arm.ride_arming`) and
the goal step (`goal_step.goal_step`). Which steps a dispatch meets is a function of its task and of
`env.preflight_on`. The rule and the line of every guard are the component's; this module holds none.

`read(call)` answers the parsed JSON of one issue, open-PR-list or pod-list read and raises when it
fails; each call is made at most once per pre-flight, and its answer (or failure) is what every later
step is given. The goal step's reads and writes are `goal_reads` and `goal_writes`; `parser` is the path
`read_base` and the goal step start the body parser at. The module reads no environment variable,
sends nothing, prints nothing and ends no process; the lines are answered in the order of the steps.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from launch.argv import Launch, task
from launch.arm import ride_arming
from launch.base_read import BaseRead, read_base
from launch.base_read import Refusal as BaseRefusal
from launch.directive import Deferral, _deferral, issue_call
from launch.duplicate import Clear, Refusal, check_duplicate, read_open_prs, strongly_links
from launch.goal_step import Reads, Writes, goal_step
from launch.wip_cap import pods_call, read_wip_cap

_TASK = re.compile(r"(?:issue|research)-([0-9]+)(?:-[a-z0-9-]+)?")


@dataclass(frozen=True)
class Env:
    namespace: str  # the pod list's namespace and `project` label
    wip_limit: str | None  # the value of AGENT_WIP_LIMIT; None = unset
    preflight_on: bool  # False = AGENT_PREFLIGHT=0


@dataclass(frozen=True)
class PreflightAnswer:
    outcome: str  # continues | own ride | refused | deferred
    rc: int  # the exit code of a refusal or a deferral; 0 otherwise
    lines: tuple[str, ...]
    base: str | None  # the ride's base; None where the pre-flight did not continue
    no_arm: str | None
    pr: int | None = None  # the open PR the duplicate guard let the dispatch go on with

    @property
    def exit(self) -> str:
        return str(self.rc) if self.outcome in ("refused", "deferred") else self.outcome


def _once(read: Callable[[str], Any]) -> Callable[[str], Any]:
    seen: dict[str, tuple[bool, Any]] = {}

    def get(call: str) -> Any:
        if call not in seen:
            try:
                seen[call] = (True, read(call))
            except Exception as e:
                seen[call] = (False, e)
        ok, value = seen[call]
        if ok:
            return value
        raise value

    return get


def _own_pod_is_live(pods: Any, own: str) -> bool:
    if not isinstance(pods, dict) or not isinstance(pods.get("items"), list):
        return False
    for pod in pods["items"]:
        if not isinstance(pod, dict) or not isinstance(pod.get("metadata"), dict):
            continue
        if pod["metadata"].get("name") != own:
            continue
        status = pod.get("status")
        phase = status.get("phase") if isinstance(status, dict) else None
        if phase not in ("Succeeded", "Failed"):
            return True
    return False


def preflight(
    launch: Launch,
    now: datetime,
    env: Env,
    read: Callable[[str], Any],
    goal_reads: Reads,
    goal_writes: Writes,
    parser: str,
) -> PreflightAnswer:
    repo, p = launch.repo, launch.params
    name = task(p, now)
    m = _TASK.fullmatch(name)
    issue = int(m.group(1)) if m else None
    research = name.startswith("research-")
    read = _once(read)
    lines: list[str] = []
    resumed: int | None = None

    def stop(outcome: str, rc: int, extra: str | None) -> PreflightAnswer:
        return PreflightAnswer(outcome, rc, tuple([*lines, *([extra] if extra else [])]), None, None)

    declared = ""
    if issue is not None and env.preflight_on:
        call = issue_call(repo, issue)
        try:
            answer = read(call)
        except Exception:
            answer = None
        if not isinstance(answer, dict):
            # the words of an issue read that fails are the directive's own
            d = _deferral(call)
            return stop("deferred", d.rc, d.line)
        got = read_base(f"{repo}#{issue}", answer.get("body") or "", parser)
        if isinstance(got, BaseRefusal):
            return stop("refused", got.rc, got.stderr)
        assert isinstance(got, BaseRead)
        lines += got.stderr
        declared = got.declared

        if not research:
            pods_answer: Any = None
            try:
                pods_answer = read(pods_call(env.namespace))
            except Exception:
                pass
            own = f"agent-{repo.split('/')[-1]}-{name}-r{p.round}"
            if _own_pod_is_live(pods_answer, own):
                return PreflightAnswer("own ride", 0, (), None, None)
            dup = check_duplicate(repo, issue, p.work_branch or "", read)
            if isinstance(dup, Refusal):
                return stop("refused", dup.rc, dup.stderr)
            if isinstance(dup, Deferral):
                return stop("deferred", dup.rc, dup.line)
            assert isinstance(dup, Clear)
            if dup.line:
                lines.append(dup.line)
                # the list the guard has just read: `_once` answers it again
                resumed = next(pr["number"] for pr in read_open_prs(repo, read)[0]
                               if strongly_links(pr.get("body"), issue))
            cap = read_wip_cap(env.namespace, env.wip_limit, read, now)
            if isinstance(cap, Refusal):
                return stop("refused", cap.rc, cap.stderr)
            if isinstance(cap, Deferral):
                return stop("deferred", cap.rc, cap.line)

    recipe = "research" if p.recipe and Path(p.recipe).name.startswith("research") else "fix"
    base, no_arm, arm_lines = ride_arming(
        repo, p.ref, declared, recipe, p.no_arm, issue or 0, p.work_branch or "", read
    )
    lines += arm_lines

    if issue is not None:
        step = goal_step(repo, issue, goal_reads, goal_writes, parser)
        lines += step.lines
        if step.deferred:
            return stop("deferred", step.rc, None)
        if step.rc == 1:
            return stop("refused", 1, None)
    return PreflightAnswer("continues", 0, tuple(lines), base, no_arm, resumed)
