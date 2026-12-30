"""The pod read of an exit — LAUNCH-ADMIT-LAUNCHER, "The pod read" (specs/admission.md).

`read_pod_phase(kubectl, namespace, pod)` sends `kubectl -n <namespace> get pod <pod> --ignore-not-found
-o jsonpath={.status.phase}` once. An answer with exit 0 is the phase it prints, white space around it
left out, and `None` (no such pod) when it prints none; any other exit raises `PodReadError`, and what
it printed is not read.
`read_pod_phase_and_session(…)` is the read of an exit after a create that failed: the same one `get`, which also
asks for the pod's gateway-session label. `kubectl` is injected (`KubectlRun` of `pod_gate.py`); nothing here runs a
process or ends one.
"""

from __future__ import annotations

from launch.pod_gate import KubectlRun


class PodReadError(Exception):
    """The pod read failed (not "no such pod": that is `None`)."""


_PHASE = "jsonpath={.status.phase}"
_PHASE_AND_SESSION = _PHASE + r'{"\n"}{.metadata.labels.homelab\.teststuff\.net/gateway-session}'


def _read(kubectl: KubectlRun, namespace: str, pod: str, output: str) -> str:
    answer = kubectl(["kubectl", "-n", namespace, "get", "pod", pod, "--ignore-not-found", "-o", output], None)
    if answer.rc != 0:
        raise PodReadError(f"kubectl get pod {namespace}/{pod} exited {answer.rc}")
    return answer.stdout


def read_pod_phase(kubectl: KubectlRun, namespace: str, pod: str) -> str | None:
    return _read(kubectl, namespace, pod, _PHASE).strip() or None


def read_pod_phase_and_session(kubectl: KubectlRun, namespace: str, pod: str) -> tuple[str | None, str | None]:
    """The phase (`None` = no such pod) and the session the pod's label names (`None` = no such label)."""
    phase, _, session = _read(kubectl, namespace, pod, _PHASE_AND_SESSION).partition("\n")
    return phase.strip() or None, session.strip() or None
