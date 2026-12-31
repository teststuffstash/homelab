"""The follow run — LAUNCH-OUTCOME-FOLLOW (specs/follow-run.md).

`python3 -m launch.follow_run --out <file> --bind <ns>/<sa>/<pod> --session <id> --gateway <base> --rail <rail>
--harness <harness> --created <epoch s> --gates <s> --stacks <path> -- <launcher argv…>` stays with one ride's
pod until it ends: it waits for the pod, streams its log, decides when the ride has ended, and hands the end to
the components that class it (`outcome_class.py`), report it and release the session (`outcome_report.py`) and
ring for it (`doorbell.py`). This module only makes the calls and writes the answer.

The answer is the `--out` file: records `NAME NUL VALUE NUL` — `CLASS`, `AGAIN`, then `OUTCOME` last — put in
place whole. The exit code says nothing. A run that is told to stop (SIGTERM, SIGINT) leaves no file. The caller
token is read from its file per request by `switch.caller_token`, or with `AGENT_GATEWAY_CALLER_SA` minted per
request; it is on no argv and in no line written here.

Standard library only; it parses at Python 3.11's grammar (the launcher pods' `python3`).
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime

from launch.argv import Refusal, parse_launch, task
from launch.card_run import put_in_place
from launch.doorbell import Ring, StackRow, ring
from launch.exit_release import ExitRelease
from launch.gateway_admit import Admission, CallerToken, CallerTokenError
from launch.outcome_class import Pod, classify, last_stats
from launch.outcome_report import OutcomeReport, Ride
from launch.pod_gate import Kubectl
from launch.run_phase import Push, RunPhase
from launch.switch import caller_token, http_transport, say

OPTIONS = ("--out", "--bind", "--session", "--gateway", "--rail", "--harness", "--created", "--gates", "--stacks")
READY_TIMEOUT = "600s"
CALL_TIMEOUT = 10  # of each `kubectl` call but the wait and the stream
PAUSE = 5  # between two streams, and between two reads of a closing pod
CLOSING = 60  # a pod whose log holds a stats line is waited for this long after that stream
LOG_DEADLINE = 1800
_ENDED = ("Succeeded", "Failed", "gone")

Clock = Callable[[], float]
Wait = Callable[[float], object]


class Stopped(BaseException):
    """The run was told to stop. No `except Exception` of a component takes it."""


def _kubectl(argv: Sequence[str], stdin: str | None = None) -> Kubectl:
    try:
        done = subprocess.run(list(argv), input=stdin or "", capture_output=True, encoding="utf-8",
                              errors="replace", check=False, timeout=CALL_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return Kubectl(1)
    return Kubectl(done.returncode, done.stdout, done.stderr)


def _caller_token_of(env: Mapping[str, str]) -> CallerToken:
    """Where each request's caller token comes from: minted for `AGENT_GATEWAY_CALLER_SA` when that is set, as
    the dispatch run mints it, else read from the token file."""
    serviceaccount = env.get("AGENT_GATEWAY_CALLER_SA")
    if not serviceaccount:
        return caller_token
    namespace, _, name = serviceaccount.partition("/")

    def mint() -> str:
        done = _kubectl(["kubectl", "-n", namespace, "create", "token", name, "--audience", "agent-gateway",
                         "--duration", "10m"])
        if done.rc != 0 or not done.stdout.strip():
            raise CallerTokenError(f"kubectl create token exited {done.rc}")
        return done.stdout.strip()

    return mint


def _say(line: str) -> None:
    try:
        say(line)
    except Exception:  # noqa: BLE001 — printing is no part of the ride
        pass


def _emit(data: bytes) -> None:
    try:
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()
    except OSError:
        pass  # a reader that is gone changes nothing about the ride


def _wait_ready(namespace: str, pod: str) -> None:
    """Bounded by its own `--timeout`; whatever it answers, the run goes on."""
    try:
        subprocess.run(["kubectl", "-n", namespace, "wait", "--for=condition=Ready", f"pod/{pod}",
                        f"--timeout={READY_TIMEOUT}"], stdin=subprocess.DEVNULL, capture_output=True, check=False)
    except OSError:
        pass


def _stream(namespace: str, pod: str, kept: bytes) -> bytes:
    """One `logs -f`, which sends the log from its beginning: what goes beyond `kept` is written as it arrives,
    and the longer of the two logs is answered. How the stream ended says nothing."""
    try:
        process = subprocess.Popen(["kubectl", "-n", namespace, "logs", "-f", pod], stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, bufsize=0)
    except OSError:
        return kept
    got = bytearray()
    written = len(kept)
    try:
        while chunk := process.stdout.read(65536):
            got += chunk
            if len(got) > written:
                _emit(bytes(got[written:]))
                written = len(got)
        process.wait()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        process.stdout.close()
    return bytes(got) if len(got) > len(kept) else kept


def _field(node: object, key: str) -> object:
    return node.get(key) if isinstance(node, dict) else None


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _exit(value: object) -> str:
    return str(value) if isinstance(value, int) and not isinstance(value, bool) else ""


def _read_pod(namespace: str, pod: str) -> Pod:
    answer = _kubectl(["kubectl", "-n", namespace, "get", "pod", pod, "--ignore-not-found", "-o", "json"])
    if answer.rc != 0:
        return Pod("unreadable")
    if not answer.stdout.strip():
        return Pod("gone")
    try:
        found = json.loads(answer.stdout)
    except ValueError:
        return Pod("unreadable")
    if not isinstance(found, dict):
        return Pod("unreadable")
    status = _field(found, "status")
    containers = _field(status, "containerStatuses")
    agent = next((c for c in containers if _field(c, "name") == "agent"), None) if isinstance(containers, list) else None
    inits = _field(status, "initContainerStatuses")
    dind = next((c for c in inits if _field(c, "name") == "dind"), None) if isinstance(inits, list) else None
    return Pod(_text(_field(status, "phase")), _text(_field(status, "reason")),
               _text(_field(_field(_field(agent, "state"), "terminated"), "reason")),
               _exit(_field(_field(_field(agent, "state"), "terminated"), "exitCode")),
               _exit(_field(_field(_field(dind, "state"), "terminated"), "exitCode")),
               _text(_field(_field(found, "spec"), "runtimeClassName")))


def _decode(log: bytes) -> str:
    return log.decode("utf-8", errors="replace")


def _follow(namespace: str, pod: str, deadline: int, now: Clock, wait: Wait) -> tuple[str, Pod] | None:
    """The log and the pod of a ride that has ended, or None: the run gives up, and has said so."""
    kept = b""
    grown_at = now()
    while True:
        longer = _stream(namespace, pod, kept)
        streamed_at = now()
        if len(longer) > len(kept):
            kept, grown_at = longer, streamed_at
        read = _read_pod(namespace, pod)
        if read.phase in _ENDED:
            break
        if last_stats(_decode(kept)) is not None:  # the worker is done, only its pod is still closing
            while read.phase not in _ENDED and now() - streamed_at < CLOSING:
                wait(PAUSE)
                read = _read_pod(namespace, pod)
            break
        if now() - grown_at >= deadline:
            _say(f"→ gave up following {pod} after {deadline} s without a new log line ({read.phase}) — "
                "the ride goes on without its launcher")
            return None
        wait(PAUSE)
    if read.phase in ("Succeeded", "Failed") and last_stats(_decode(kept)) is None:
        once = _kubectl(["kubectl", "-n", namespace, "logs", pod])
        if once.rc == 0:
            full = once.stdout.encode("utf-8")
            if last_stats(_decode(full)) is not None or len(full) > len(kept):
                _emit(full[len(kept):])
                kept = full
    return _decode(kept), read


def _post(url: str, body: str, headers: Mapping[str, str], timeout: int) -> None:
    request = urllib.request.Request(url, data=body.encode("utf-8"), headers=dict(headers), method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        response.read(1024)


def _push(push: Push) -> None:
    _post(push.url, push.body, {"Content-Type": "text/plain; version=0.0.4"}, push.timeout)


def _ring(sent: Ring) -> None:
    _post(sent.url, sent.body, sent.headers, sent.timeout)


def _stack_of(path: str, repo: str) -> StackRow | None:
    try:
        with open(path, encoding="utf-8") as handle:
            rows = json.load(handle)["stacks"]
        row = next(r for r in rows if repo in r.get("repos", ()))
        return StackRow(str(row["name"]))
    except (OSError, ValueError, LookupError, TypeError, AttributeError, StopIteration):
        return None


def _whole(value: str | None, default: int, minimum: int = 0) -> int:
    if value is None or not re.fullmatch(r"[0-9]+", value) or int(value) < minimum:
        return default
    return int(value)


def records(pairs: Sequence[tuple[str, str]]) -> bytes:
    return b"".join(name.encode() + b"\0" + value.encode("utf-8") + b"\0" for name, value in pairs)


def split_args(args: list[str]) -> tuple[dict[str, str], list[str]] | None:
    if "--" not in args:
        return None
    cut = args.index("--")
    head, argv = args[:cut], args[cut + 1:]
    opts = dict(zip(head[0::2], head[1::2], strict=False))
    if len(head) != 2 * len(OPTIONS) or set(opts) != set(OPTIONS):
        return None
    if opts["--bind"].count("/") != 2 or not all(re.fullmatch(r"[0-9]+", opts[k]) for k in ("--created", "--gates")):
        return None
    return opts, argv


def run_follow(opts: Mapping[str, str], argv: list[str], env: Mapping[str, str], now: Clock, wait: Wait) -> None:
    launch = parse_launch(argv)
    if isinstance(launch, Refusal):
        _say(launch.stderr)
        return
    params, repo = launch.params, launch.repo
    ride = Ride(
        task=task(params, datetime.now(UTC)),
        canary=bool(env.get("AGENT_GATEWAY_CANARY")),
        attempt=_whole(env.get("AGENT_GATEWAY_ATTEMPT"), 1),
        cap=_whole(env.get("AGENT_GATEWAY_AUTO_ATTEMPTS"), 2),
        work_branch=params.work_branch is not None,
    )
    bind, base = opts["--bind"], opts["--gateway"]
    namespace, _serviceaccount, pod = bind.split("/")
    admission = Admission(0, {"GW_SESSION_ID": opts["--session"], "GW_RAIL": opts["--rail"]})
    transport = http_transport(base)
    token = _caller_token_of(env)

    def flush() -> None:  # the lines of a release that failed
        while admission.stderr:
            _say(admission.stderr.pop(0))

    def leave() -> None:
        decision = ExitRelease(transport, _kubectl).on_exit(admission, token, base, bind, True)
        if decision.stderr:
            _say(decision.stderr)
        flush()

    try:
        _wait_ready(namespace, pod)
        RunPhase(
            now=now, send=_push, say=_say, repo=repo, task=ride.task, round=params.round,
            pushgateway=env.get("AGENT_PUSHGATEWAY_URL"), start=int(opts["--created"]),
            closed=[("dispatch-gates", int(opts["--gates"]))],
        ).close("pod-spinup")
        deadline = _whole(env.get("AGENT_LOG_DEADLINE_S"), LOG_DEADLINE, minimum=1)
        ended = _follow(namespace, pod, deadline, now, wait)
        if ended is None:
            leave()
            put_in_place(opts["--out"], records([("OUTCOME", "left")]))
            return
        log, read = ended
        outcome = classify(log, opts["--harness"], read)
        report = OutcomeReport(transport, token, _kubectl).report(outcome, ride, admission, base, bind)
        for line in report.lines:
            _say(line)
        flush()
        ring(_ring, ride.task, repo, _stack_of(opts["--stacks"], repo), env.get("AGENT_LOOP_WEBHOOK"),
             runs_again=report.again is not None)
        answer = [("CLASS", outcome.cls)]
        if report.again is not None:
            answer.append(("AGAIN", str(report.again)))
        put_in_place(opts["--out"], records([*answer, ("OUTCOME", "ended")]))
    except Stopped:
        leave()  # nothing is classed, reported or rung, and there is no answer file


def main(args: list[str], now: Clock = time.time, wait: Wait = time.sleep) -> int:
    given = split_args(args)
    if given is None:
        sys.stderr.write("usage: follow_run " + " ".join(f"{o} V" for o in OPTIONS) + " -- ARGV\n")
        return 2
    opts, argv = given
    run_follow(opts, argv, os.environ, now, wait)
    return 0


def _stop(_signum: int, _frame: object) -> None:
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, signal.SIG_IGN)  # the exit rule runs once, and to its end
    raise Stopped


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    sys.exit(main(sys.argv[1:]))
