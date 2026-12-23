"""The card run — LAUNCH-CARD-RUN (specs/card-run.md).

`python3 -m launch.card_run --out <file> --harness <h> --model <m> --parser <path> --footprint <path>
[--claims <file>] -- <launcher argv…>` writes the environment card of one dispatch from the launcher's own
argv, making its own reads: GitHub through `gh_read.py`, the registry through `card_reads.py`, the body parser
and the scan's footprint predicate in place at the paths it is given. Everything a card says is the island's
components': `argv.py` parses, `base_read.py` reads the issue's keys, `ride_card.py` derives the ride and the
card. This module only makes the reads and writes the answer.

The answer is the `--out` file: records `NAME NUL VALUE NUL` — any number of `LINE` (a stderr line), then `CARD`
when there is a card, then `OUTCOME` (`card` or `no-card`) last — put in place whole. The exit code says
nothing: a process that ends on a fault leaves no file that reads as an answer. No token is read, held or
written: `gh` carries the pod's own, and the run sends no write anywhere.

Standard library only; it parses at Python 3.11's grammar (the launcher pods' `python3`).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Sequence

from launch.argv import Launch, parse_launch
from launch.argv import Refusal as ArgvRefusal
from launch.arm import base_and_no_arm
from launch.base_read import LEGACY_VARIANT, Refusal, read_base, read_key
from launch.card_facts import PROXY_DEFAULTS
from launch.card_reads import REGISTRY, pin_reader, registry_manifest
from launch.claim_read import Claim, read_claims, ride_claim
from launch.directive import Deferral, _deferral, issue_call
from launch.gh_read import ReadFailed, gh_get, json_reader
from launch.goal_walk import Refusal as WalkRefusal
from launch.goal_walk import parent_read
from launch.image_volumes import image_volume_outcomes
from launch.ride_card import Dispatch, RideCard, issue_of, ride_card

OWNER = "teststuffstash"
PROCESS_TIMEOUT = 10
REGISTRY_ENV = "LAUNCH_ISLAND_REGISTRY_URL"
LAUNCHER_VARS = ("ROUNDS_MAX", "AGENT_BASE_IMAGE", "GROUND_RULES_FILE", *PROXY_DEFAULTS)
OPTIONS = ("--out", "--harness", "--model", "--parser", "--footprint", "--claims")


class NoCard(Exception):
    def __init__(self, line: str) -> None:
        super().__init__(line)
        self.line = line


def run_process(argv: Sequence[str], stdin: str) -> tuple[int, str, str]:
    done = subprocess.run(list(argv), input=stdin, capture_output=True, text=True, check=False,
                          timeout=PROCESS_TIMEOUT)
    return done.returncode, done.stdout, done.stderr


def _reaches(footprint: str):
    def reaches(touches: str, paths: str) -> bool:
        done = subprocess.run(
            ["bash", "-c", 'source "$1"; fp_conflict "$2" "$3"', "_", footprint, touches, paths],
            capture_output=True, text=True, check=False, timeout=PROCESS_TIMEOUT, stdin=subprocess.DEVNULL)
        return done.returncode == 0
    return reaches


def _parse(parser: str):
    def parse(key: str, ref: str, body: str) -> tuple[int, str, str]:
        argv = [sys.executable, parser, "get", key, "--ref", ref]
        if key in LEGACY_VARIANT:
            argv += ["--legacy", LEGACY_VARIANT[key]]
        return run_process(argv, body)
    return parse


def _read_file(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


def _issue_body(repo: str, n: int) -> str:
    """The issue's text; an issue that cannot be read gives no card."""
    call = issue_call(repo, n)
    try:
        status, text = gh_get(call)
        answer = json.loads(text) if status == 200 else None
    except (ReadFailed, ValueError):
        answer = None
    if not isinstance(answer, dict) or "body" not in answer or not (
            answer["body"] is None or isinstance(answer["body"], str)):
        raise NoCard(_deferral(call).line)
    return answer["body"] or ""


def _dispatch(launch: Launch, claim: Claim | None, env, parser: str) -> Dispatch:
    params = launch.params
    repo = OWNER + "/" + launch.repo
    task = params.task or ""
    preflight = env.get("AGENT_PREFLIGHT") != "0"
    recipe = "research" if os.path.basename(params.recipe or "").startswith("research") else "fix"
    declared, touches = "", None
    n = issue_of(task)
    if n is not None and preflight:
        body = _issue_body(repo, n)
        ref = repo + "#" + str(n)
        base = read_base(ref, body, parser, run_process)
        if isinstance(base, Refusal):
            raise NoCard(base.stderr)
        keys = read_key("Touches", ref, body, parser, run_process)
        if isinstance(keys, Refusal):
            raise NoCard(keys.stderr)
        declared, touches = base.declared, keys.value
    return Dispatch(
        docker_flag=params.docker,
        fixer=None if claim is None else claim.fixer,
        mcp_endpoint=None if claim is None else claim.mcp_endpoint,
        task=task,
        preflight=preflight,
        touches=touches,
        ref=params.ref,
        declared=declared,
        recipe=recipe,
        no_arm_flag=params.no_arm,
        work_branch=params.work_branch or "",
        specs=None if claim is None else claim.specs,
        extra_specs=() if claim is None else claim.extra_specs,
        context_repos=tuple(params.context_repo),
        round=params.round,
        launcher_vars={k: env[k] for k in LAUNCHER_VARS if k in env},
        repo=repo,
    )


def make_card(opts: dict[str, str], argv: list[str], env) -> tuple[RideCard | None, list[str]]:
    """The card and the stderr lines of one dispatch; `(None, [the line])` for a dispatch that gets none."""
    try:
        launch = parse_launch(argv)
        if isinstance(launch, ArgvRefusal):
            return None, [launch.stderr]
        for path, what in ((opts["--parser"], "body parser"), (opts["--footprint"], "footprint predicate")):
            if not os.path.isfile(path):
                raise NoCard("launch-card: no card — no " + what + " at " + path)
        items = read_claims(opts.get("--claims"))
        claim = None if items is None else ride_claim(items, launch.repo)
        if claim is not None:
            for name, _, _, outcome in image_volume_outcomes(claim.fixer, lambda _ref: False) or []:
                if outcome == "not served":
                    raise NoCard("launch-card: no card — the claim's image volume " + name
                                 + " is not asked of its registry")
        dispatch = _dispatch(launch, claim, env, opts["--parser"])
        get = json_reader()
        base = base_and_no_arm(dispatch.ref, dispatch.declared, dispatch.recipe, dispatch.no_arm_flag)[0]
        result = ride_card(
            dispatch, {"GW_HARNESS": opts["--harness"], "GW_MODEL": opts["--model"]},
            _reaches(opts["--footprint"]), _not_asked,
            parent_read(gh_get), _read_file, _parse(opts["--parser"]), get,
            pin_reader(get, dispatch.repo, base),
            registry_manifest(env.get(REGISTRY_ENV) or REGISTRY))
    except NoCard as stop:
        return None, [stop.line]
    if isinstance(result, Deferral):
        return None, [result.line]
    if isinstance(result, WalkRefusal):
        return None, [result.stderr]
    return result, [] if result.stderr is None else [result.stderr]


def _not_asked(reference: str) -> bool:
    raise AssertionError("an image volume was asked of its registry: " + reference)


def records(lines: list[str], card: str | None) -> bytes:
    out = [("LINE", line) for line in lines]
    if card is not None:
        out.append(("CARD", card))
    out.append(("OUTCOME", "no-card" if card is None else "card"))
    return b"".join(name.encode() + b"\0" + value.encode("utf-8") + b"\0" for name, value in out)


def put_in_place(path: str, data: bytes) -> None:
    tmp = path + "." + str(os.getpid()) + ".tmp"
    with open(tmp, "wb") as handle:
        handle.write(data)
    os.replace(tmp, path)


def split_args(args: list[str]) -> tuple[dict[str, str], list[str]] | None:
    if "--" not in args:
        return None
    cut = args.index("--")
    head, argv = args[:cut], args[cut + 1:]
    opts: dict[str, str] = {}
    for i in range(0, len(head), 2):
        if head[i] not in OPTIONS or i + 1 >= len(head) or head[i] in opts:
            return None
        opts[head[i]] = head[i + 1]
    if any(k not in opts for k in OPTIONS if k != "--claims"):
        return None
    return opts, argv


def main(args: list[str], env=None) -> int:
    given = split_args(args)
    if given is None:
        sys.stderr.write("usage: card_run --out F --harness H --model M --parser P --footprint P [--claims F] -- ARGV\n")
        return 2
    opts, argv = given
    card, lines = make_card(opts, argv, os.environ if env is None else env)
    put_in_place(opts["--out"], records(lines, None if card is None else card.card))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
