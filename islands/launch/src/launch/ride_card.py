"""The ride a dispatch's card is written for — LAUNCH-CARD-FACTS (specs/context.md, "The ride a dispatch's card is written for").

`ride_card(dispatch, admission, …)` takes what the dispatch states — its flags, the answer of ONE claim read
(`fixer`, `None` when the read fails), the issue's `Touches:` with the scan's `fp_conflict` answer for it
(`reaches`), the registry's answer for a reference (`served`) and the issue's declared `Base:` — and answers
the ride the card is written for and that ride's card. The Docker state is `docker_daemon.py`'s, the
image-volume outcomes `image_volumes.py`'s, the base and the arming `arm.py`'s, each line's text
`card_facts.py`'s and the card `card.py`'s; this module holds no second copy of a rule of theirs.
The work branch's open PR is taken into the arming through `arm.py`'s `ride_arming`, given the answer of the
open-PR list read as `read`, called only when it can change the arming. The ride's egress state and profile are taken from the same claim read:
only the JSON value `true` of `fixer.egress.enforce` enforces, a failed read enforces nothing. The claim's `spec.mcp.endpoint` comes from that read too: only a string that is not empty declares an MCP
endpoint, and a failed read declares none. The ride's spec-process state is `specs_process.py`'s, given the
same read's `specs` and `extraSpecs` and the issue's `Touches:`: a failed read, and a dispatch with no issue body
to read (no `--task`, a task that is not `issue-<N>`, pre-flight off) or with no `Touches:` or an empty one, give
`""`. A `mounted` image-volume entry that
clashes with the process's mount (`pod_setup.py`'s `process_clash`, the pod's own answer) makes a state that is
not `""` `unmounted`. The pin file's and a further root's README answers (`read_pin`) and the registry's manifest answer
(`manifest`) are given to the component; it reads none itself. The ride's context repos and round are the dispatch's `--context-repo` and `--round`,
its rounds limit the launcher's `ROUNDS_MAX` and its proxy variables the launcher's variables named in
`card_facts.py`'s `PROXY_DEFAULTS` that are set, all given on the `Dispatch`. The ride's other inputs are the
dispatch's too: its harness and model are the admission's answer (`GW_HARNESS` and `GW_MODEL`, the model as the
gateway names it), its agent base image reference the launcher's `AGENT_BASE_IMAGE`, its ground-rules block
`ground_rules.py`'s for the file the launcher's `GROUND_RULES_FILE` names (read once through `read_file`; a launcher
with no such variable, or an empty one, reads no file and takes the same degrade, with `(GROUND_RULES_FILE not set)`
as the path of its stderr line), and its Goal the issue `goal_walk.py`'s walk stops at, taken from the answer of
the parent read that gave it (each parent read is made at most once, through `read_parent`; the walk reads
`Budget:` through the parser at `parser`, started by `run`, and the card run prints no line of those reads). The walk is made for a task `issue-<N>` or `research-<N>-<slug>`, pre-flight on or off.
A walk that defers or refuses is the answer — its `Deferral` or `Refusal` — and no ride and no card are written.
The ride's repo is the dispatch's `repo` (`<owner>/<name>`), given to the walk and to the arming.
It makes no read of its own, reads no environment variable, prints nothing and ends no process.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from launch.arm import ride_arming
from launch.base_read import Run, run_process
from launch.card import CardParts, card
from launch.card_facts import (
    PROXY_DEFAULTS,
    base_line,
    context_repos_line,
    docker_line,
    docker_not_reached_line,
    egress_line,
    feedback_lines,
    image_volume_lines,
    issue_context_line,
    package_proxies_line,
    round_line,
    web_research_line,
    write_scope_line,
)
from launch.directive import Deferral
from launch.docker_daemon import docker_daemon
from launch.goal_card import goal_card
from launch.goal_walk import BudgetReads, Refusal, Walk, walk
from launch.ground_rules import ground_rules
from launch.image_volumes import image_volume_outcomes
from launch.pod_setup import process_clash
from launch.specs_process import specs_process


@dataclass(frozen=True)
class Dispatch:
    docker_flag: bool = False
    fixer: Mapping[str, Any] | None = field(default_factory=dict)  # one claim read; None = it failed
    mcp_endpoint: Any = None  # the same read's spec.mcp.endpoint; None = absent (ignored when the read failed)
    task: str = ""  # "" = no --task
    preflight: bool = True
    touches: str | None = None
    ref: str | None = None
    declared: str = ""
    recipe: str = "fix"
    no_arm_flag: bool = False
    work_branch: str = ""  # "" = no --work-branch
    specs: Mapping[str, str] | None = None  # the same read's repos[].specs; None = absent (ignored when the read failed)
    extra_specs: Sequence[Mapping[str, str]] = ()  # the same read's repos[].extraSpecs, in its order
    context_repos: Sequence[str] = ()  # the `--context-repo` URLs, in the flags' order
    round: str | int = 1  # the `--round` value (the argv grammar's default is 1): a whole number of 1 or more
    launcher_vars: Mapping[str, str] = field(default_factory=dict)  # the launcher's variables that are set: `ROUNDS_MAX` beside the proxy variables
    repo: str = "teststuffstash/homelab"  # the ride's repo, `<owner>/<name>`: the walk's and the arming's


@dataclass(frozen=True)
class RideCard:
    ride: dict[str, str]  # the derived inputs, in the names and values of the page
    card: str
    stderr: str | None = None  # the ground-rules line, at most one



def _round(value: str | int) -> int:
    """`--round` as a whole number of 1 or more; any other value is the argv grammar's to refuse, never given here."""
    text = str(value)
    if not text.isascii() or not text.isdigit() or int(text) < 1:
        raise ValueError(f"--round is a whole number of 1 or more, not {value!r}")
    return int(text)


def _no_read(call: str) -> Any:
    raise AssertionError(f"a dispatch with no open-PR read was asked for {call!r}")


def _outcomes_text(outcomes: list[tuple[str, str, str, str]] | None) -> str:
    if outcomes is None:
        return "(unreadable)"
    if not outcomes:
        return "(none)"
    return ", ".join(f"{name} at {path} from {ref} → {outcome}" for name, path, ref, outcome in outcomes)


def _egress(fixer: Mapping[str, Any] | None) -> tuple[bool, str]:
    """The ride's egress state and profile from the one claim read; a failed read enforces nothing."""
    egress = None if fixer is None else fixer.get("egress")
    if not isinstance(egress, Mapping):
        return False, ""
    profile = egress.get("profile")
    return egress.get("enforce") is True, profile if isinstance(profile, str) else ""


def _mcp_declared(dispatch: Dispatch) -> bool:
    """Whether the ride's claim declares an MCP endpoint: a non-empty string, from a claim read that answered."""
    endpoint = dispatch.mcp_endpoint
    return dispatch.fixer is not None and isinstance(endpoint, str) and endpoint != ""


_ISSUE_TASK = re.compile(r"issue-[0-9]+")
_TASK_ISSUE = re.compile(r"(?:issue-([0-9]+)|research-([0-9]+)-[a-z0-9-]+)", re.ASCII)
NOT_SET = "(GROUND_RULES_FILE not set)"


def issue_of(task: str) -> int | None:
    m = _TASK_ISSUE.fullmatch(task)
    return None if m is None else int(m.group(1) or m.group(2))


def _not_set(path: str) -> bytes:
    raise OSError(path)


def _no_file(path: str) -> str:
    raise AssertionError(f"a dispatch with no file read was asked for {path!r}")


def _no_manifest(image: str) -> str | None:
    raise AssertionError(f"a dispatch with no registry read was asked for {image!r}")


def _specs_state(
    dispatch: Dispatch,
    reaches: Callable[[str, str], bool],
    read_pin: Callable[[str], str],
    manifest: Callable[[str], str | None],
) -> str:
    """The ride's spec-process state; `""` when the claim read failed or there is no footprint to read."""
    if dispatch.fixer is None or not dispatch.preflight or _ISSUE_TASK.fullmatch(dispatch.task) is None:
        return ""
    if dispatch.touches is None or dispatch.touches == "":
        return ""
    return specs_process(
        dispatch.specs, dispatch.touches, reaches, read_pin, manifest, dispatch.extra_specs).state


def ride_card(
    dispatch: Dispatch,
    admission: Mapping[str, str],  # the admission's answer: `GW_HARNESS` and `GW_MODEL`
    reaches: Callable[[str, str], bool],
    served: Callable[[str], bool],
    read_parent: Callable[[str], Any] = _no_file,  # a parent read, as `goal_walk.walk`'s `read`
    read_file: Callable[[str], bytes] = _no_file,  # the ground-rules file's bytes; raises OSError
    parser: str | None = None,  # the path of the body parser the walk reads an ancestor's `Budget:` with
    read: Callable[[str], Any] | None = None,  # the open-PR list's answer; called only for a work branch
    read_pin: Callable[[str], str] = _no_file,  # the pin file's or a further root's README text; raises OSError
    manifest: Callable[[str], str | None] = _no_manifest,  # the registry's digest for an image, or None
    run: Run = run_process,  # starts the body parser
) -> RideCard | Deferral | Refusal:
    goal: Mapping[str, Any] | None = None
    issue = issue_of(dispatch.task)
    if issue is not None:
        assert parser is not None, "a dispatch whose task names an issue walks, and the walk needs its parser"
        walked = walk(dispatch.repo, issue, read_parent, BudgetReads(parser, run))
        if not isinstance(walked, Walk):
            return walked
        if walked.issue is not None:
            goal = {**walked.issue, "body": walked.issue.get("body") or ""}  # a body left out is an empty text
    harness, model = admission["GW_HARNESS"], admission["GW_MODEL"]
    base_image = dispatch.launcher_vars.get("AGENT_BASE_IMAGE", "")
    rules_path = dispatch.launcher_vars.get("GROUND_RULES_FILE", "")
    rules = (ground_rules(rules_path, read_file) if rules_path
             else ground_rules(NOT_SET, _not_set))
    docker = docker_daemon(
        dispatch.docker_flag, dispatch.fixer, dispatch.task, dispatch.preflight, dispatch.touches, reaches)
    base, no_arm, _ = ride_arming(
        dispatch.repo, dispatch.ref, dispatch.declared, dispatch.recipe, dispatch.no_arm_flag, 0,
        dispatch.work_branch, read if read is not None else _no_read)
    armed = no_arm == ""
    enforced, profile = _egress(dispatch.fixer)
    mcp = _mcp_declared(dispatch)
    specs_state = _specs_state(dispatch, reaches, read_pin, manifest)
    # asked last, after every GitHub read (LAUNCH-CARD-RUN, "The reads")
    outcomes = image_volume_outcomes(None if dispatch.fixer is None else dict(dispatch.fixer), served)
    if specs_state and process_clash(outcomes or []) is not None:
        specs_state = "unmounted"  # the pod keeps the claim's volume and leaves the process out
    round_n = _round(dispatch.round)
    rounds_max = dispatch.launcher_vars.get("ROUNDS_MAX")
    proxy_env = {k: v for k, v in dispatch.launcher_vars.items() if k in PROXY_DEFAULTS}

    ride: dict[str, str] = {"docker": "not reached" if docker.line == "x-line-not-reached" else
                            ("yes" if docker.daemon else "no")}
    if docker.line == "x-line-not-reached":
        ride["docker_paths"] = ", ".join(docker.paths)
    ride.update({
        "task": dispatch.task or "(not set)",
        "egress": "enforced" if enforced else "monitored",
        "profile": profile or "(not declared)",
        "mcp_endpoint": "set" if mcp else "not set",
        "context_repos": ", ".join(dispatch.context_repos) or "none",
        "round": str(round_n),
        "rounds_max": "(not set)" if rounds_max is None else rounds_max,
        "proxy_vars": ", ".join(f"{k}={v}" for k, v in proxy_env.items()) or "(not set)",
        "harness": harness,
        "model": model,
        "base_image": base_image or "(not set)",
        "preflight": "on" if dispatch.preflight else "off",
        "recipe": dispatch.recipe,
        "base": base,
        "armed": "yes" if armed else "no",
        "image_volumes": _outcomes_text(outcomes),
    })
    if rules.stderr is not None:
        ride["ground_rules"] = "unavailable"
    if goal is not None:
        ride["goal"] = f"#{goal['number']}"
    if specs_state:
        ride["specs_process"] = specs_state

    docker_text = (docker_not_reached_line(docker.paths) if docker.line == "x-line-not-reached"
                   else docker_line(docker.daemon))
    feedback = feedback_lines(dispatch.mcp_endpoint if mcp else "", harness, model, base_image)
    parts = CardParts(
        ground_rules=rules.block,
        package_proxies=package_proxies_line(enforced, proxy_env),
        docker=docker_text,
        egress=egress_line(enforced, profile),
        web_research=web_research_line(harness),
        round=round_line(round_n, rounds_max),
        write_scope=write_scope_line(dispatch.recipe == "research"),
        context_repos=context_repos_line(dispatch.context_repos),
        base=base_line(base, armed),
        goal=None if goal is None else goal_card(goal),
        issue_context=issue_context_line(dispatch.task, dispatch.preflight),
        image_volumes=image_volume_lines(outcomes) if outcomes != [] else [],
        specs_process=specs_state,
        feedback=feedback,
    )
    return RideCard(ride, card(parts), rules.stderr)
