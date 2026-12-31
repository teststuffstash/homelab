"""What an exit of the launcher does to the session it holds — LAUNCH-ADMIT-LAUNCHER,
"What an exit does to the session" (specs/admission.md).

`ExitRelease(transport, kubectl).on_exit(admission, caller_token, base, bind, pod_created, create_failed)` is the
one decision every exit of the launcher takes, from a dispatch on: before this launch has sent its
pod create the session is released and no pod is read; after it, the pod the bind names is read and
the session is released only when that pod is terminal (`Succeeded`, `Failed`) or gone. Any other
phase, or a pod read that fails, leaves the session to its ride, with one stderr line. After a create that failed
the read asks for the pod's session label too: a live pod that names another session is not this launch's ride, and
the session is released, with one stderr line.

The release is `GatewayAdmit.release` (one `DELETE /sessions/{id}` to the admission's base with a
fresh caller token). The `kubectl` call and the gateway transport are injected; the reads are `pod_phase.py`'s. Nothing here ends a
process or installs a signal handler — the caller decides when an exit is happening.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from launch.gateway_admit import Admission, GatewayAdmit, Reply, Request
from launch.pod_gate import KubectlRun
from launch.pod_phase import PodReadError, read_pod_phase, read_pod_phase_and_session

_TERMINAL_PHASES = ("Succeeded", "Failed")


@dataclass(frozen=True)
class ExitDecision:
    released: bool  # a DELETE was sent
    pod_read: bool  # the pod was asked for
    stderr: str | None  # the `→ session …` line: the session is left, or released beside another session's pod
    phase: str | None = None  # what the pod read answered: a phase, `None` = no such pod
    unreadable: bool = False  # the pod read failed


class ExitRelease:
    def __init__(self, transport: Callable[[Request], Reply], kubectl: KubectlRun) -> None:
        self.transport = transport
        self.kubectl = kubectl

    def on_exit(
        self,
        admission: Admission,
        caller_token: Callable[[], str],
        base: str,
        bind: str,
        pod_created: bool,
        create_failed: bool = False,
    ) -> ExitDecision:
        """`bind` is `<namespace>/<serviceaccount>/<pod>`; `pod_created` = this launch has sent its pod create;
        `create_failed` = that create is known to have failed."""
        gateway = GatewayAdmit(self.transport, caller_token, base)
        if not pod_created:
            gateway.release(admission)
            return ExitDecision(True, False, None)
        namespace, _serviceaccount, pod = bind.split("/")
        left = f"→ session {admission.session_id} left to its ride — pod {namespace}/{pod}"
        owner = None  # the session the pod's label names, asked for after a failed create only
        try:
            if create_failed:
                phase, owner = read_pod_phase_and_session(self.kubectl, namespace, pod)
            else:
                phase = read_pod_phase(self.kubectl, namespace, pod)
        except PodReadError:
            return ExitDecision(False, True, f"{left} unreadable", unreadable=True)
        if phase is None or phase in _TERMINAL_PHASES:
            gateway.release(admission)
            return ExitDecision(True, True, None, phase)
        if owner is not None and owner != admission.session_id:
            gateway.release(admission)
            line = (f"→ session {admission.session_id} released — pod {namespace}/{pod} ({phase}) "
                    f"is session {owner}'s ride")
            return ExitDecision(True, True, line, phase)
        return ExitDecision(False, True, f"{left} ({phase})", phase)
