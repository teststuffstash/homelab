"""The dispatch run — LAUNCH-DISPATCH-RUN (specs/dispatch-run.md).

`python3 -m launch.dispatch_run --out <file> --checkout <dir> -- <launcher argv…>` takes one dispatch from the
launcher's own argv to a created pod. What each guard, read and part of the pod does is its component's; this module
puts them in the page's order, hands each what the ones before it left, and gives back the session and the ConfigMap
when the run ends without a pod. GitHub is read through one `GhOnce`, so no path is asked for twice.

The answer is the `--out` file: records `NAME NUL VALUE NUL`, `OUTCOME` last, put in place whole; the exit code says
nothing. A run that is told to stop (SIGTERM, SIGINT) or ends on a fault gives back what it took, writes its lines to
stderr and leaves no file. A token is on no argv and in no line or record written here.

The plan run (`plan_run.py`) is this run with its writes and its admission replaced: the order of the steps is here
only, and what a step writes is a method of `DispatchRun` (`make_bundle`, `send`) or a flag of it (`keeps_comment`).

Standard library only; it parses at Python 3.11's grammar (the launcher pods' `python3`).
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NoReturn

from launch.argv import Launch, parse_launch, task
from launch.argv import Refusal as ArgvRefusal
from launch.bundle import Bundle, read_bundle
from launch.bundle_run import BundleRun, Created
from launch.card_reads import REGISTRY, registry_manifest
from launch.card_run import REGISTRY_ENV, card_of, put_in_place, registry_question
from launch.claim_read import Claim, claim_items, ride_claim
from launch.directive import Deferral, _deferral, issue_call
from launch.docker_daemon import docker_daemon
from launch.exit_release import ExitRelease
from launch.gateway_admit import CallerTokenError
from launch.gh_read import GhOnce, ReadFailed, json_reader
from launch.image_volumes import image_volume_log, image_volume_outcomes
from launch.launcher_admission import (
    DEFAULT_GATEWAY_URL,
    DEFAULT_TOKEN_FILE,
    Asked,
    LauncherAdmission,
)
from launch.launcher_admission import Refusal as AdmissionRefusal
from launch.pod_command import REFUSAL as NO_PR_OPEN
from launch.pod_command import Dispatch, pod_command
from launch.pod_command import Refusal as CommandRefusal
from launch.pod_env import pod_env
from launch.pod_gate import _FINISHED as FINISHED_PHASES
from launch.pod_gate import Kubectl, PodGate
from launch.pod_identity import pod_identity
from launch.pod_manifest import pod_manifest
from launch.pod_phase import PodReadError, read_pod_phase
from launch.pod_place import pod_place
from launch.pod_setup import SetupInputs, pod_setup
from launch.preflight import PreflightAnswer
from launch.preflight_run import OWNER, run_preflight, split_args
from launch.recipe import Recipe, pick_recipe, splice_recipe
from launch.recipe import Refusal as RecipeRefusal
from launch.run_phase import RunPhase, post_push
from launch.switch import http_transport

OPTIONS = ("--out", "--checkout")
CHECKOUT_FILES = ("issue_body.py", "footprint.sh", "recipe-lint.sh", "stacks.json")  # the order of the refusal
TIMEOUT = 10  # of each `kubectl` call and of the parse check
CREATE_TIMEOUT = 60  # of the pod's create

_TASK = re.compile(r"(?:issue-([0-9]+)|research-([0-9]+)-[a-z0-9-]+)")
_NOT_FOR_A_COMMAND = re.compile(r"(?:issue|pr)-[0-9]+|research-[0-9]+-[a-z0-9-]+")  # a command rides none of these
_RETRO_SECRETS = ("RETRO_GH_SECRET", "RETRO_PG_SECRET")  # the order of the refusal


def _rel(name: str) -> str:
    """A platform file the run uses in place, as the checkout holds it (the page's five)."""
    return "/".join(("agents", name))


class Stopped(BaseException):
    """The run was told to stop. No `except Exception` of a component takes it."""


class Stop:
    """SIGTERM and SIGINT. The first one raises `Stopped`, unless what was just taken is still being noted down
    (`held`), or the run is already giving back (`quiet`); `told` remembers it either way."""

    def __init__(self) -> None:
        self.told = False
        self._held = False

    def signal(self, _signum: int = 0, _frame: object = None) -> None:
        first, self.told = not self.told, True
        if first and not self._held:
            raise Stopped

    def quiet(self) -> None:
        self._held = True

    @contextmanager
    def held(self) -> Iterator[None]:
        self._held = True
        try:
            yield
        finally:
            self._held = False
        if self.told:
            raise Stopped


class End(Exception):
    """The run ends without a pod: `refused` or `deferred`."""

    def __init__(self, outcome: str, rc: int = 0, *lines: str) -> None:
        super().__init__(outcome)
        self.outcome, self.rc, self.lines = outcome, rc, lines


def _refused(rc: int, line: str) -> NoReturn:
    raise End("refused", rc, line)


def _kubectl(argv: Sequence[str], stdin: str | None = None, timeout: float = TIMEOUT) -> Kubectl:
    try:
        done = subprocess.run(list(argv), input=stdin or "", capture_output=True, encoding="utf-8",
                              errors="replace", check=False, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return Kubectl(1, "", f"kubectl: {type(exc).__name__}")
    return Kubectl(done.returncode, done.stdout, done.stderr)


def _read_token_file(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except (OSError, ValueError):
        return None


def _mint(sa: str) -> str:
    namespace, _, name = sa.partition("/")
    done = _kubectl(["kubectl", "-n", namespace, "create", "token", name, "--audience", "agent-gateway",
                     "--duration", "10m"])
    if done.rc != 0 or not done.stdout.strip():
        raise CallerTokenError(f"kubectl create token exited {done.rc}")
    return done.stdout.strip()


def _checkout(checkout: str, name: str) -> str:
    return os.path.join(checkout, _rel(name))


def _stack_row(path: str, repo: str) -> Mapping[str, Any] | None:
    try:
        with open(path, encoding="utf-8") as handle:
            rows = json.load(handle)["stacks"]
        return next(r for r in rows if repo in r.get("repos", ()) and isinstance(r.get("name"), str))
    except (OSError, ValueError, LookupError, TypeError, AttributeError, StopIteration):
        return None


@dataclass(frozen=True)
class Given:
    """What step 1 leaves: the parsed argv and what it names."""

    launch: Launch
    task: str  # the passed one; of a command ride with none, the run's own `adhoc-<stamp>`
    issue: int | None  # None = a command ride
    research: bool
    stack: Mapping[str, Any]


@dataclass(frozen=True)
class Ridden:
    """What step 7 leaves for the pod's parts."""

    recipe: str | None  # the recipe's text as the pod writes it; None = a command ride
    docker: bool
    process_image: str | None


class DispatchRun:
    done = "created"  # the `OUTCOME` of a run that no step ended
    keeps_comment = True  # whether the goal's refusal comment is kept

    def __init__(self, checkout: str, argv: list[str], env: Mapping[str, str], stop: Stop) -> None:
        self.checkout, self.argv, self.env, self.stop = checkout, argv, env, stop
        self.start = time.time()
        self.gh = GhOnce()
        self.base_url = env.get("AGENT_GATEWAY_URL") or DEFAULT_GATEWAY_URL
        self.transport = http_transport(self.base_url)
        self.bundles = BundleRun(_kubectl, time.time)
        self.lines: list[str] = []
        self.image_served = registry_question(env)  # one for the claim's step and the card: each reference once
        self.images: list[tuple[str, str, str, str]] = []  # the claim's image volumes, by step 4
        # what the run has taken, and what `give_back` needs to know about it
        self.asked: Asked | None = None
        self.bundle: Created | None = None
        self.pod_sent: float | None = None  # when the pod's create was sent
        self.pod_made = False  # the create answered 0
        self.create_failed = False  # the create answered, and not with 0 (a create cut off by a stop did neither)
        self.gate_bundle: str | None = None  # what the create gate said becomes of the ConfigMap

    # ── step 1 ────────────────────────────────────────────────────────────────────────────────────

    def given(self) -> Given:
        launch = parse_launch(self.argv)
        if isinstance(launch, ArgvRefusal):
            _refused(launch.rc, launch.stderr)
        p = launch.params
        if p.recipe is None and not (p.run or "").strip():  # an empty or blank `--run` is none
            _refused(2, "PREFLIGHT REFUSED: an interactive ride needs --run or --recipe under AGENT_GATEWAY=sessions")
        if p.model is not None:
            _refused(2, f"PREFLIGHT REFUSED: --model {p.model} under AGENT_GATEWAY=sessions — "
                        "the gateway owns the model; drop --model")
        issue, research = None, False
        if p.run is None:
            found = _TASK.fullmatch(p.task or "")
            if found is None:
                _refused(2, f"FATAL: --recipe needs --task issue-<N> or research-<N>-<slug> (got '{p.task or ''}')")
            if not os.path.isfile(p.recipe):
                _refused(2, f"FATAL: --recipe {p.recipe} not found (pass the dispatcher-side clone's path)")
            issue, research = int(found[1] or found[2]), found[1] is None
        else:
            if _NOT_FOR_A_COMMAND.fullmatch(p.task or ""):
                _refused(2, f"PREFLIGHT REFUSED: --run rides no issue or pull request — pass --recipe for {p.task}")
            for name in _RETRO_SECRETS:
                if self.env.get(name):
                    _refused(2, f"PREFLIGHT REFUSED: {name} is not built in the dispatch run — "
                                "the pod would ride without that Secret")
        for name in CHECKOUT_FILES:
            if not os.path.isfile(_checkout(self.checkout, name)):
                _refused(2, f"PREFLIGHT REFUSED: the checkout has no {_rel(name)}")
        stack = _stack_row(_checkout(self.checkout, "stacks.json"), launch.repo)
        if stack is None:
            _refused(2, f"PREFLIGHT REFUSED: no stack of {_rel('stacks.json')} lists {launch.repo}")
        pr_open = Path(_checkout(self.checkout, "pr-open.sh"))
        installs = p.run is None or bool(self.env.get("AGENT_PR_OPEN"))
        if installs and (not pr_open.is_file() or pr_open.stat().st_size == 0):
            _refused(3, NO_PR_OPEN)
        # the time is taken once: the admission's request and the pod's `AGENT_TASK` name one task
        return Given(launch, task(p, datetime.now(UTC)), issue, research, stack)

    # ── steps 2 to 5 ──────────────────────────────────────────────────────────────────────────────

    def preflight(self) -> PreflightAnswer:
        answer = run_preflight(self.argv, _checkout(self.checkout, "issue_body.py"), self.env,
                               self.gh.get, self.gh.get_linked, keeps_comment=self.keeps_comment)
        if answer.outcome not in ("continues", "own ride"):
            raise End(answer.outcome, answer.rc, *answer.lines)
        self.lines += answer.lines
        return answer

    def _lint(self, path: str):
        """The parse check of `recipe-lint.sh` on a text; its line names `path`, not the file it was given."""
        def lint(text: str) -> tuple[int, str]:
            with tempfile.TemporaryDirectory() as tmp:
                copy = os.path.join(tmp, "recipe.yaml")
                Path(copy).write_text(text, encoding="utf-8")
                done = subprocess.run(["bash", _checkout(self.checkout, "recipe-lint.sh"), copy],
                                      capture_output=True, text=True, errors="replace", check=False,
                                      timeout=TIMEOUT, stdin=subprocess.DEVNULL)
            first = next(iter(done.stderr.splitlines()), "")
            return done.returncode, first.replace(copy, path)

        return lint

    def recipe(self, g: Given) -> Recipe:
        assert g.issue is not None, "a command ride has no recipe"
        call = issue_call(f"{OWNER}/{g.launch.repo}", g.issue)
        try:
            issue = json_reader(self.gh.get)(call)
        except ReadFailed:
            issue = None
        if not (isinstance(issue, dict) and "body" in issue):
            raise End("deferred", 0, _deferral(call).line)
        labels = [lb["name"] for lb in issue.get("labels") or []
                  if isinstance(lb, dict) and isinstance(lb.get("name"), str)]
        read: dict[str, str] = {}

        def read_text(path: str) -> str:
            read["path"] = path
            return Path(path).read_text(encoding="utf-8")

        picked = pick_recipe(g.launch.params.recipe or "", labels, os.path.isfile, read_text,
                             lambda text: self._lint(read["path"])(text), "bash " + _rel("recipe-lint.sh"))
        if isinstance(picked, RecipeRefusal):
            _refused(picked.rc, picked.stderr)
        self.lines += picked.lines
        return picked

    def claim(self, repo: str) -> Claim | None:
        """The ride's part of the one claim read; `None` = the read failed."""
        done = _kubectl(["kubectl", "get", "agentstacks.platform.teststuff.net", "-o", "json"])
        items = claim_items(done.stdout) if done.rc == 0 else None
        if items is None:
            self.lines.append("WARN: AgentStack claims unreadable — riding as a repo whose claim declares nothing")
            return None
        claim = ride_claim(items, repo)
        entries = image_volume_outcomes(None if claim is None else claim.fixer, self.image_served)
        self.lines += image_volume_log(entries)
        self.images = entries or []
        return claim

    def read_bundle(self, g: Given, pr: int | None) -> Bundle | None:
        if g.issue is None or g.research or self.env.get("AGENT_PREFLIGHT") == "0":
            return None

        def text(call: str) -> str:
            status, body = self.gh.get_any(call)  # a job's log: any bytes, colour codes too
            if status != 200:
                raise ReadFailed(f"{call} answered {status}")
            return body

        got = read_bundle(f"{OWNER}/{g.launch.repo}", g.issue, g.launch.params.work_branch or "", pr,
                          json_reader(self.gh.get), text)
        if isinstance(got, Deferral):
            raise End("deferred", got.rc, got.line)
        return got

    # ── step 6 ────────────────────────────────────────────────────────────────────────────────────

    def _release_lines(self, asked: Asked) -> None:
        self.lines += asked.admission.stderr
        asked.admission.stderr.clear()

    def admit(self, g: Given) -> Asked:
        knobs = {k: v for k, v in self.env.items() if k != "AGENT_GATEWAY_FALLBACK_EXIT"}
        p = g.launch.params
        with self.stop.held():  # a session that is given is noted before a stop is obeyed
            asked = LauncherAdmission(self.transport, _read_token_file, _mint).ask(
                knobs, g.stack, g.launch.repo, g.task, round=p.round, run=p.run, recipe=p.recipe,
                harness=p.harness)
            if isinstance(asked, AdmissionRefusal):
                _refused(asked.rc, asked.stderr)
            self._release_lines(asked)
            if asked.refusal:
                self.lines.append(asked.refusal)
            if asked.exit != 0:
                raise End("deferred" if asked.admission.rc == 1 else "refused", asked.exit)
            self.asked = asked
        return asked

    def held_ride(self, asked: Asked) -> NoReturn:
        """An own ride the gateway admitted all the same: a live pod refuses it, as the create gate would."""
        namespace, _serviceaccount, pod = asked.admitted.bind.split("/")
        try:
            phase = read_pod_phase(_kubectl, namespace, pod)
        except PodReadError:
            phase = None
        if phase is not None and phase not in FINISHED_PHASES:
            _refused(3, f"PREFLIGHT REFUSED: pod {namespace}/{pod} is {phase} — this (task, round) is already riding")
        _refused(1, f"PREFLIGHT REFUSED: pod {namespace}/{pod} was live and could not be found so again — "
                    "the next pass may start the round")

    def _caller_token(self) -> str:
        sa = self.env.get("AGENT_GATEWAY_CALLER_SA")
        if sa:
            return _mint(sa)
        token = _read_token_file(self.env.get("AGENT_GATEWAY_CALLER_TOKEN_FILE") or DEFAULT_TOKEN_FILE)
        if not token or not token.strip():
            raise CallerTokenError("no caller token")
        return token.strip()

    # ── the writes of steps 8 and 9 ───────────────────────────────────────────────────────────────

    def make_bundle(self, namespace: str, pod: str, bundle: Bundle) -> Created:
        return self.bundles.create(namespace, pod, bundle)

    def send(self, g: Given, asked: Asked, manifest: str) -> list[tuple[str, str]]:
        """Step 9: the phase, the create gate and the bundle's owner; answers what the follow run is given."""
        gw = asked.admission.outputs
        namespace, _serviceaccount, pod = asked.admitted.bind.split("/")
        phases = RunPhase(now=time.time, send=post_push, say=self.lines.append, repo=g.launch.repo, task=g.task,
                          round=g.launch.params.round, pushgateway=self.env.get("AGENT_PUSHGATEWAY_URL"),
                          start=self.start)
        phases.close("dispatch-gates")
        gate = PodGate(self._create_call).create(namespace, pod, g.task, manifest)
        self.lines += gate.lines
        if gate.rc != 0:
            self.gate_bundle = gate.bundle
            raise End("refused", gate.rc)
        if self.bundle is not None:
            self.lines += self.bundles.settle(namespace, pod, self.bundle, "created")
        return [
            ("BIND", asked.admitted.bind), ("SESSION", gw["GW_SESSION_ID"]), ("GATEWAY", self.base_url),
            ("HARNESS", gw["GW_HARNESS"]), ("RAIL", gw["GW_RAIL"]), ("CREATED", str(int(self.pod_sent or 0))),
            ("GATES", str(phases.closed[0][1])),
        ]

    # ── steps 7 to 9 ──────────────────────────────────────────────────────────────────────────────

    def _create_call(self, argv: Sequence[str], stdin: str | None) -> Kubectl:
        """The create gate's `kubectl`: the pod's create is noted as sent before it is, and has longer."""
        if list(argv[3:]) == ["create", "-f", "-"]:
            self.pod_sent = time.time()
            done = _kubectl(argv, stdin, CREATE_TIMEOUT)
            self.pod_made = done.rc == 0
            self.create_failed = not self.pod_made
            return done
        return _kubectl(argv, stdin)

    def card(self, g: Given, claim: Claim | None, picked: Recipe, gw: Mapping[str, str]) -> Ridden:
        """Step 7 and the splice of step 8, of a recipe ride."""
        carded = card_of(g.launch, claim, gw["GW_HARNESS"], gw["GW_MODEL"],
                         _checkout(self.checkout, "issue_body.py"), _checkout(self.checkout, "footprint.sh"),
                         self.env, self.gh.get, self.image_served)
        if carded.card is None:
            _refused(1, carded.lines[0])
        self.lines += carded.lines
        recipe = splice_recipe(picked, carded.card.card, self._lint(picked.path))
        self.lines += recipe.lines
        return Ridden(recipe.text, carded.card.ride["docker"] == "yes", carded.process_image)

    def uncarded(self, g: Given, claim: Claim | None) -> Ridden:
        """A command ride: no card, no recipe, no spec process; the Docker rule is asked with its own task."""
        docker = docker_daemon(g.launch.params.docker, None if claim is None else claim.fixer, g.task,
                               self.env.get("AGENT_PREFLIGHT") != "0", None, lambda _touches, _paths: False)
        return Ridden(None, docker.daemon, None)

    def pod(self, g: Given, preflight: PreflightAnswer, picked: Recipe | None, claim: Claim | None,
            bundle: Bundle | None, asked: Asked) -> list[tuple[str, str]]:
        gw = asked.admission.outputs
        p, repo = g.launch.params, g.launch.repo
        namespace, _serviceaccount, pod = asked.admitted.bind.split("/")
        fixer = None if claim is None else claim.fixer
        base = preflight.base or ""
        ride = self.uncarded(g, claim) if picked is None else self.card(g, claim, picked, gw)

        place = pod_place(p.size, fixer, gw["GW_HARNESS"], ride.docker, self.env)
        self.lines += place.lines
        if bundle is not None:
            with self.stop.held():  # a ConfigMap that is made is noted before a stop is obeyed
                self.bundle = self.make_bundle(namespace, pod, bundle)
            self.lines += self.bundle.lines

        egress = (fixer or {}).get("egress")
        profile = egress.get("profile") if isinstance(egress, Mapping) else None
        setup = pod_setup(
            SetupInputs(
                repo=repo, stack=g.stack["name"], namespace=namespace, pod=pod, base=base, rail=gw["GW_RAIL"],
                harness=gw["GW_HARNESS"], model=gw["GW_MODEL"], flags=self.argv[1:], knobs=self.env,
                no_arm=preflight.no_arm == "1", egress_profile=profile if isinstance(profile, str) else None,
                images=self.images, process_image=ride.process_image,
                bundle="none" if self.bundle is None else self.bundle.mode, task=g.task),
            lambda ns: _kubectl(["kubectl", "-n", ns, "get", "pvc", "agent-uv-cache"]).rc == 0,
            registry_manifest(self.env.get(REGISTRY_ENV) or REGISTRY),
            lambda: datetime.now(UTC),
        )
        self.lines += setup.lines

        mcp = None if claim is None else claim.mcp_endpoint
        window = gw.get("GW_CONTEXT_TOKENS", "")
        command = pod_command(
            Dispatch(gw["GW_HARNESS"], gw["GW_WIRE_MODEL"], int(window) if window.isdigit() else None),
            ride.recipe, None if g.issue is None else str(g.issue), base, mcp if isinstance(mcp, str) else None, "",
            p.claude_max_turns or self.env.get("CLAUDE_MAX_TURNS"),
            Path(_checkout(self.checkout, "pr-open.sh")), run=p.run, agent_pr_open=self.env.get("AGENT_PR_OPEN"))
        if isinstance(command, CommandRefusal):
            _refused(command.rc, command.stderr)
        manifest = pod_manifest(
            lambda size: pod_identity(asked.admitted, gw["GW_SESSION_ID"], size, self.env.get("AGENT_POD_DEADLINE_S")),
            pod_env(asked.admitted, gw["GW_PULL_URL"], gw["GW_ENV_KEYS"].split(","), self.env),
            command, place, setup, self.bundle, self.env)
        self.lines += manifest.lines
        if manifest.rc != 0:
            raise End("refused", manifest.rc)

        return self.send(g, asked, manifest.text)

    def run(self) -> list[tuple[str, str]]:
        """The steps in the page's order; answers the records of the last step, and raises `End` otherwise."""
        g = self.given()
        preflight = self.preflight()
        if preflight.outcome == "own ride":  # the gateway says whether the ride is held
            self.held_ride(self.admit(g))
        picked = None if g.launch.params.run is not None else self.recipe(g)
        claim = self.claim(g.launch.repo)
        bundle = self.read_bundle(g, preflight.pr)
        asked = self.admit(g)
        return self.pod(g, preflight, picked, claim, bundle, asked)

    # ── what is given back ────────────────────────────────────────────────────────────────────────

    def give_back(self) -> None:
        """The ConfigMap this run made and the session it holds, of a run that did not end as `created`."""
        if self.asked is None:
            return
        namespace, _serviceaccount, pod = self.asked.admitted.bind.split("/")
        try:
            if self.bundle is not None:
                state = "created" if self.pod_made else self.gate_bundle  # settling `created` twice is harmless
                if state is None:
                    state = "never tried" if self.pod_sent is None else self._after_create(namespace, pod)
                self.lines += self.bundles.settle(namespace, pod, self.bundle, state)
        finally:
            decision = ExitRelease(self.transport, _kubectl).on_exit(
                self.asked.admission, self._caller_token, self.base_url, self.asked.admitted.bind,
                self.pod_sent is not None, self.create_failed)
            if decision.stderr:
                self.lines.append(decision.stderr)
            self._release_lines(self.asked)

    def _after_create(self, namespace: str, pod: str) -> str:
        """What becomes of the ConfigMap when the run ends after its create, with no word of the gate's."""
        try:
            return "removed" if read_pod_phase(_kubectl, namespace, pod) is None else "stays"
        except PodReadError:
            return "stays"


def records(pairs: Sequence[tuple[str, str]]) -> bytes:
    # a NUL inside a value would shift every record after it
    return b"".join(name.encode() + b"\0" + value.replace("\0", "").encode("utf-8", errors="replace") + b"\0"
                    for name, value in pairs)


def answer_of(run: DispatchRun, stop: Stop) -> bytes | None:
    """The answer file's bytes, or `None` for a run that was told to stop. A fault is raised, after the give-back."""
    answer: list[tuple[str, str]] | None = None
    done = False
    try:
        try:
            made = run.run()
            answer, done = [*made, ("OUTCOME", run.done)], True
        except End as end:
            run.lines += end.lines
            answer = [("EXIT", str(end.rc)), ("OUTCOME", end.outcome)]
        except Stopped:
            pass
    finally:
        stop.quiet()
        try:
            if not done or stop.told:
                run.give_back()
        finally:
            if answer is None or stop.told:  # a stop or a fault: the lines go to stderr, and there is no file
                sys.stderr.write("".join(line + "\n" for line in run.lines))
    if answer is None or stop.told:
        return None
    return records([*(("LINE", line) for line in run.lines), *answer])


def command(out: str, make: Callable[[Stop], DispatchRun]) -> int:
    """One run as a process: its stop signals, and its answer put in place in `out`."""
    stop = Stop()
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, stop.signal)
    try:
        answer = answer_of(make(stop), stop)
    except Stopped:
        return 0
    if answer is not None:
        put_in_place(out, answer)
    return 0


def main(args: list[str]) -> int:
    given = split_args(args, OPTIONS)
    if given is None:
        sys.stderr.write("usage: dispatch_run --out F --checkout D -- ARGV\n")
        return 2
    opts, argv = given
    return command(opts["--out"], lambda stop: DispatchRun(opts["--checkout"], argv, os.environ, stop))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
