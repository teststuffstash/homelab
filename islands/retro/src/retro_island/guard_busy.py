"""RETRO-GUARD-BUSY (specs/guard.md): the stack's ride namespace, one probe of it, and whether the guard step is refused.

Pure: it starts no program, reads no network and writes no file. The probe is the caller's (the guard command's `kubectl` run);
its time limit is the caller's too.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

# The old member's map is agents/retro-project.sh (the comparison).
RIDE_NAMESPACE = {"platform": "openrouter-operator", "oracle": "oracle-fleet", "sleep": "sleep-tracking"}


class Answer(NamedTuple):
    """What the probe gave: the `app=agent-session` pods of one namespace, one a line of `stdout`."""

    exit: int
    stdout: str
    stderr: str


Probe = Callable[[str], Answer]


class Decision(NamedTuple):
    namespace: str | None  # the ride namespace; None = the map does not hold the stack
    rc: int | None  # the guard STEP's exit code; None = not refused, the guard goes on to its verdict


def decide(stack: str, probe: Probe) -> Decision:
    """Refused (1) for an unknown stack, without a probe, and for a namespace that is busy: a failed probe or any listed pod."""
    namespace = RIDE_NAMESPACE.get(stack)
    if namespace is None:
        return Decision(None, 1)
    answer = probe(namespace)
    busy = answer.exit != 0 or any(answer.stdout.split("\n"))
    return Decision(namespace, 1 if busy else None)
