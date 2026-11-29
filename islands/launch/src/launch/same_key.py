"""The same-key gate — a live holder of the launch's (task, round), found before the request
(LAUNCH-ADMIT-LAUNCHER, "A live same-key holder"; specs/admission.md).

`SameKeyGate(read_pod, transport, now).find(...)` answers the one stderr line `→ already riding — …`
when the pod the launch is about to bind, or a gateway session of this attempt and bind, already
holds the key — and `None` otherwise. Its three reads are injected: the pod read answers a phase,
`None` (no such pod) or raises `PodReadError`; the transport is the gateway's (`Request` / `Reply`
of `gateway_admit.py`); `now` answers the read's instant (`YYYY-MM-DDTHH:MM:SSZ`). Nothing here
runs `kubectl`, opens a socket or ends the process.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from launch.gateway_admit import Reply, Request, TransportError

# a session with no pod this young is a launch that has not reached its pod create yet
SESSION_GRACE_S = 300
_TERMINAL_PHASES = ("Succeeded", "Failed")


class PodReadError(Exception):
    """The pod read failed (not "no such pod": that is `None`)."""


PodRead = Callable[[str, str], str | None]  # (namespace, name) → phase | None


def utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _instant(text: Any) -> datetime | None:
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return None


class SameKeyGate:
    def __init__(
        self,
        read_pod: PodRead,
        transport: Callable[[Request], Reply],
        now: Callable[[], str] = utc_now,
    ) -> None:
        self.read_pod = read_pod
        self.transport = transport
        self.now = now

    def find(
        self,
        *,
        namespace: str,
        pod: str,
        task: str,
        attempt: int,
        bind: Mapping[str, str],
        caller_token: str,
        base: str,
    ) -> str | None:
        """The `→ already riding — …` line for a live holder of `pod`'s key, else `None`."""
        pod_known_absent = False
        try:
            phase = self.read_pod(namespace, pod)
        except PodReadError:
            phase = None
        else:
            pod_known_absent = phase is None
        if phase is not None:
            if phase in _TERMINAL_PHASES:
                return None
            return f"→ already riding — pod {namespace}/{pod} ({phase})"
        read_at = _instant(self.now())
        for row in self._sessions(task, caller_token, base):
            if not self._holds(row, attempt, bind):
                continue
            if pod_known_absent:
                created = _instant(row.get("created_at"))
                if created is None or read_at is None or not (read_at - created).total_seconds() < SESSION_GRACE_S:
                    continue
            return f"→ already riding — session {row['id']}"
        return None

    def _sessions(self, task: str, caller_token: str, base: str) -> list[Mapping[str, Any]]:
        request = Request("GET", f"/sessions?task={quote(task, safe='')}",
                          {"Authorization": f"Bearer {caller_token}"}, None, base)
        try:
            reply = self.transport(request)
        except TransportError:
            return []
        body = reply.body
        if reply.status != 200 or not isinstance(body, dict) or not isinstance(body.get("sessions"), list):
            return []
        return [r for r in body["sessions"] if isinstance(r, dict)]

    @staticmethod
    def _holds(row: Mapping[str, Any], attempt: int, bind: Mapping[str, str]) -> bool:
        return (
            row.get("state") == "active"
            and row.get("attempt") == attempt
            and row.get("bind") == dict(bind)
            and isinstance(row.get("id"), str)
        )
