"""The launcher's two phase timings — LAUNCH-OUTCOME-PHASES ("What each close publishes", specs/outcome.md).

`RunPhase.close(phase)` records the whole seconds since the last close (or the start) and, for a tasked
ride with a Pushgateway, pushes the whole family closed so far. The clock, the transport (`post_push` is a
process's) and the printing of a line are injected; the environment values are handed in (`pushgateway`: `None` = unset, empty =
off). Nothing here ends a process, and no failure of the transport leaves as an exception.
"""

from __future__ import annotations

import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass

DEFAULT_PUSHGATEWAY = "http://prometheus-pushgateway.monitoring.svc.cluster.local:9091"
PHASES = ("dispatch-gates", "pod-spinup")  # the list ends at the pod's Ready
TIMEOUT_SECONDS = 5
FAMILY = "agent_run_phase_seconds"
HELP = (
    "Seconds this ride spent in one LAUNCHER-owned phase; "
    "the in-pod breakdown belongs to agent-finalize (FU-160)."
)


@dataclass(frozen=True)
class Push:
    url: str
    body: str  # valid exposition text, a line break at the end
    timeout: int


Send = Callable[[Push], object]


def post_push(push: Push) -> None:
    """The `Send` of a launcher process: one `POST`; raises when it fails."""
    request = urllib.request.Request(push.url, data=push.body.encode("utf-8"),
                                     headers={"Content-Type": "text/plain; version=0.0.4"}, method="POST")
    with urllib.request.urlopen(request, timeout=push.timeout) as response:
        response.read(1024)


def exposition(closed: Sequence[tuple[str, int]]) -> str:
    lines = [f"# TYPE {FAMILY} gauge", f"# HELP {FAMILY} {HELP}"]
    lines += [f'{FAMILY}{{phase="{phase}"}} {seconds}' for phase, seconds in closed]
    return "\n".join(lines) + "\n"


class RunPhase:
    def __init__(
        self,
        *,
        now: Callable[[], float],
        send: Send,
        say: Callable[[str], object],
        repo: str,
        task: str,
        round: int | str,  # noqa: A002 — the page's word
        pushgateway: str | None,
        start: float | None = None,
        closed: Sequence[tuple[str, int]] = (),
        warned: bool = False,
    ) -> None:
        self.now, self.send, self.say = now, send, say
        self.repo, self.task, self.round = repo, task, round
        self.pushgateway = DEFAULT_PUSHGATEWAY if pushgateway is None else pushgateway
        self.mark = int(now()) if start is None else int(start)
        self.closed: list[tuple[str, int]] = list(closed)
        self.warned = warned

    def _say(self, line: str) -> None:
        try:
            self.say(line)
        except Exception:  # noqa: BLE001 — printing is no part of the ride
            pass

    def close(self, phase: str) -> Push | None:
        """Close the open phase. The push attempted, or None when none was."""
        if phase not in PHASES:
            self._say(f"run_phase: unknown phase '{phase}' — nothing pushed")
            return None
        at = int(self.now())
        self.closed.append((phase, at - self.mark))
        self.mark = at
        if not self.pushgateway or not self.task.startswith(("issue-", "pr-")):
            return None
        group = self.task.removeprefix("issue-")
        push = Push(
            url=f"{self.pushgateway}/metrics/job/agent_run_phase/project/{self.repo}"
            f"/issue/{group}/round/{self.round}/role/worker",
            body=exposition(self.closed),
            timeout=TIMEOUT_SECONDS,
        )
        try:
            self.send(push)
        except Exception:  # noqa: BLE001 — a failed push changes nothing about the ride
            if not self.warned:
                self._say(
                    f"run_phase: pushgateway unreachable ({self.pushgateway}) — ride unaffected; "
                    f"this ride contributes no {FAMILY} "
                    "(a jail run lands here: the ClusterIP does not cross the BGP boundary)"
                )
            self.warned = True
        return push
