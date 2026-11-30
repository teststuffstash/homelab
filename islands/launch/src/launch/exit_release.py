"""What an exit of the launcher does to the session it holds — LAUNCH-ADMIT-LAUNCHER,
"What an exit does to the session" (specs/admission.md).

`ExitRelease(transport, read_pod).on_exit(admission, caller_token, base, bind, pod_created)` is the
one decision every exit of the launcher takes, from a dispatch on: before this launch has sent its
pod create the session is released and no pod is read; after it, the pod the bind names is read and
the session is released only when that pod is terminal (`Succeeded`, `Failed`) or gone. Any other
phase, or a pod read that fails, leaves the session to its ride, with one stderr line.

The release is `GatewayAdmit.release` (one `DELETE /sessions/{id}` to the admission's base with a
fresh caller token). The pod read and the gateway transport are injected. Nothing here ends a
process or installs a signal handler — the caller decides when an exit is happening.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from launch.gateway_admit import Admission, GatewayAdmit, Reply, Request
from launch.same_key import PodRead, PodReadError

_TERMINAL_PHASES = ("Succeeded", "Failed")


@dataclass(frozen=True)
class ExitDecision:
    released: bool  # a DELETE was sent
    pod_read: bool  # the pod was asked for
    stderr: str | None  # the `→ session … left to its ride — …` line, when the session is left


class ExitRelease:
    def __init__(self, transport: Callable[[Request], Reply], read_pod: PodRead) -> None:
        self.transport = transport
        self.read_pod = read_pod

    def on_exit(
        self,
        admission: Admission,
        caller_token: Callable[[], str],
        base: str,
        bind: str,
        pod_created: bool,
    ) -> ExitDecision:
        """`bind` is `<namespace>/<serviceaccount>/<pod>`; `pod_created` = this launch has sent its pod create."""
        gateway = GatewayAdmit(self.transport, caller_token, base)
        if not pod_created:
            gateway.release(admission)
            return ExitDecision(True, False, None)
        namespace, _serviceaccount, pod = bind.split("/")
        left = f"→ session {admission.session_id} left to its ride — pod {namespace}/{pod}"
        try:
            phase = self.read_pod(namespace, pod)
        except PodReadError:
            return ExitDecision(False, True, f"{left} unreadable")
        if phase is None or phase in _TERMINAL_PHASES:
            gateway.release(admission)
            return ExitDecision(True, True, None)
        return ExitDecision(False, True, f"{left} ({phase})")
