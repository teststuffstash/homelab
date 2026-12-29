"""The ride-end doorbell — LAUNCH-OUTCOME-DOORBELL ("Who is rung, and with what", specs/outcome.md).

`ring(...)` tells the launcher's stack's scan that a tasked ride ended: one `POST <base>/coordinate`
with a JSON body, 5 s. The transport is injected; `webhook` is the value of `AGENT_LOOP_WEBHOOK`
(`None` or empty: unset). A failed ring prints nothing and changes nothing. Nothing here ends a
process, and no failure of the transport leaves as an exception.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass

DEFAULT_BASE = "http://agent-loop-eventsource-svc.agent-coordinator.svc.cluster.local:12000"
TIMEOUT_SECONDS = 5
HEADERS = {"Content-Type": "application/json"}


@dataclass(frozen=True)
class Ring:
    url: str
    body: str  # the JSON text sent
    headers: dict[str, str]
    timeout: int


@dataclass(frozen=True)
class StackRow:
    name: str
    graduated: bool


Post = Callable[[Ring], object]


def tasked(task: str) -> bool:
    return task.startswith(("issue-", "pr-"))


def ring(
    post: Post,
    task: str,
    repo: str,
    stack: StackRow | None,
    webhook: str | None,
    runs_again: bool = False,
) -> Ring | None:
    """The ring sent, or None when none is due (an untasked ride; a launch that runs itself again)."""
    if not tasked(task) or runs_again:
        return None
    payload: dict[str, str] = {"repo": repo}
    if stack is not None and stack.graduated:
        payload["stack"] = stack.name
        payload["loop_ns"] = f"{stack.name}-agents"
    payload["unit"] = "-"
    sent = Ring(
        url=f"{webhook or DEFAULT_BASE}/coordinate",
        body=json.dumps(payload, separators=(",", ":")),
        headers=dict(HEADERS),
        timeout=TIMEOUT_SECONDS,
    )
    try:
        post(sent)
    except Exception:  # noqa: BLE001 — a failed ring prints nothing and changes nothing
        pass
    return sent
