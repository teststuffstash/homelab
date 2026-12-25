"""The launch run — LAUNCH-DISPATCH-WHOLE (specs/launch-run.md).

`python3 -m launch.launch_run --checkout <dir> -- <launcher argv…>` is the whole launcher of a recipe ride. It
starts the dispatch run, then the follow run with what that one left, runs the round again when the follow run
says so, and ends with the launcher's exit code. Each run is a process of its own; this module makes no call of
`gh` or `kubectl` and sends no request. It supplies what a launcher supplies by itself (the ground rules, the
image pins, the attempt, the context repos of `circles`).

The follow run's stdout and stderr are this process's own. The dispatch run's lines go to stderr when it has
ended. The two answer files are made in a directory of this run's own, which only this user reads, and removed
with it. A stop (SIGTERM, SIGINT) goes on to the run that is going, and nothing more is started.

Standard library only; it parses at Python 3.11's grammar (the launcher pods' `python3`).
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence

from launch.argv import Launch, parse_launch

PINS = ("AGENT_BASE_IMAGE", "AGENT_DIND_IMAGE")
FOLLOW_RECORDS = ("BIND", "SESSION", "GATEWAY", "RAIL", "HARNESS", "CREATED", "GATES")
CONTEXT_REPOS = {"circles": ("https://github.com/teststuffstash/circles-iac.git",
                             "https://github.com/teststuffstash/homelab.git")}
NO_DISPATCH = "launch: the dispatch run ended without an answer — no ride is followed"
NO_FOLLOW = "launch: the follow run ended without an answer — the ride goes on without its launcher"

Records = list[tuple[str, str]]


def pins(path: str) -> dict[str, str]:
    """The image pins the file gives, read as text; of two lines for one name the last counts."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except OSError:
        return {}
    found: dict[str, str] = {}
    for line in text.splitlines():
        name, separator, value = line.partition("=")
        if separator and name in PINS:
            found[name] = value
    return {name: value for name, value in found.items() if value}


def supplied_env(checkout: str, env: Mapping[str, str]) -> dict[str, str]:
    out = dict(env)
    if not out.get("GROUND_RULES_FILE"):
        out["GROUND_RULES_FILE"] = os.path.join(checkout, "agents", "ground-rules.md")
    out.update(pins(os.path.join(checkout, "argocd", "components", "agent-images", "images.env")))
    return out


def supplied_argv(argv: Sequence[str]) -> list[str]:
    """The launcher's argv with the context repos a launcher adds. A refused argv is the dispatch run's to say."""
    launch = parse_launch(list(argv))
    if not isinstance(launch, Launch) or launch.params.context_repo:
        return list(argv)
    return [*argv, *(word for url in CONTEXT_REPOS.get(launch.repo, ()) for word in ("--context-repo", url))]


def read_answer(path: str) -> Records | None:
    """A run's records, or None: there is no file, or its last record is not there."""
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError:
        return None
    parts = raw.decode("utf-8", errors="replace").split("\0")
    if parts.pop() != "" or len(parts) % 2 or parts[-2:-1] != ["OUTCOME"]:
        return None
    return list(zip(parts[0::2], parts[1::2], strict=True))


def _write(text: str) -> None:
    try:
        sys.stderr.write(text)
        sys.stderr.flush()
    except OSError:
        pass  # a reader that is gone changes nothing about the ride


def _say(line: str) -> None:
    _write(line + "\n")


class Runs:
    """The run that is going, and the stop that was asked for."""

    def __init__(self) -> None:
        self.stopped = 0  # the first signal of a stop
        self.going: subprocess.Popen[bytes] | None = None

    def signal(self, signum: int, _frame: object = None) -> None:
        if self.stopped:
            return
        self.stopped = signum
        if self.going is not None:
            self.going.send_signal(signum)

    def run(self, module: str, options: Sequence[str], argv: Sequence[str], env: Mapping[str, str],
            keep_output: bool) -> str:
        """One run to its end; with `keep_output`, what it wrote (both streams) is answered, not shown."""
        command = [sys.executable, "-m", module, *options, "--", *argv]
        pipe = subprocess.PIPE if keep_output else None
        try:
            process = subprocess.Popen(command, env=dict(env), stdin=subprocess.DEVNULL, stdout=pipe,
                                       stderr=subprocess.STDOUT if keep_output else None)
        except OSError as exc:
            _say(f"launch: {module} could not be started — {type(exc).__name__}")
            return ""
        self.going = process
        try:
            if self.stopped:  # the stop came while the process was being started
                process.send_signal(self.stopped)
            output, _ = process.communicate()
        finally:
            self.going = None
        return (output or b"").decode("utf-8", errors="replace")


def _dispatch(runs: Runs, checkout: str, argv: list[str], env: Mapping[str, str], out: str) -> Records | None:
    written = runs.run("launch.dispatch_run", ["--out", out, "--checkout", checkout], argv, env, keep_output=True)
    answer = read_answer(out)
    for name, value in answer or []:
        if name == "LINE":
            _say(value)
    _write(written)
    return answer


def launch(runs: Runs, checkout: str, argv: list[str], env: Mapping[str, str], tmp: str) -> int:
    """Attempt after attempt, until one ends the ride's launcher; answers the exit code of a run that was not
    told to stop."""
    env, argv = supplied_env(checkout, env), supplied_argv(argv)
    attempt = 0
    while not runs.stopped:
        attempt += 1  # names the files only; how often a round is tried is the follow run's to say
        answer = _dispatch(runs, checkout, argv, env, os.path.join(tmp, f"dispatch-{attempt}"))
        given = dict(answer or [])
        outcome = given.get("OUTCOME")
        if outcome in ("refused", "deferred") and given.get("EXIT", "").isdigit():
            return int(given["EXIT"])
        if outcome != "created":
            if not runs.stopped:
                _say(NO_DISPATCH)
            return 1
        if runs.stopped:
            _say(f"→ session {given.get('SESSION', '')} left to its ride — the launcher was told to stop before "
                 "it followed the pod")
            break
        out = os.path.join(tmp, f"follow-{attempt}")
        options = ["--out", out]
        for name in FOLLOW_RECORDS:
            options += ["--" + name.lower(), given.get(name, "")]
        options += ["--stacks", os.path.join(checkout, "agents", "stacks.json")]
        runs.run("launch.follow_run", options, argv, env, keep_output=False)
        followed = dict(read_answer(out) or [])
        if followed.get("OUTCOME") not in ("ended", "left"):
            if not runs.stopped:
                _say(NO_FOLLOW)
            return 0
        if "AGAIN" not in followed:
            return 0
        env = {**env, "AGENT_GATEWAY_ATTEMPT": followed["AGAIN"]}
    return 0


def main(args: list[str]) -> int:
    if len(args) < 3 or args[0] != "--checkout" or args[2] != "--":
        _say("usage: launch_run --checkout D -- ARGV")
        return 2
    runs = Runs()
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, runs.signal)
    with tempfile.TemporaryDirectory(prefix="launch-run-") as tmp:
        code = launch(runs, args[1], args[3:], os.environ, tmp)
    return 128 + runs.stopped if runs.stopped else code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
