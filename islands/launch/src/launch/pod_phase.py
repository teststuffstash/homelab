"""The pod read of an exit — LAUNCH-ADMIT-LAUNCHER, "The pod read" (specs/admission.md).

`read_pod_phase(kubectl, namespace, pod)` sends `kubectl -n <namespace> get pod <pod> --ignore-not-found
-o jsonpath={.status.phase}` once. An answer with exit 0 is the phase it prints, white space around it
left out, and `None` (no such pod) when it prints none; any other exit raises `PodReadError`, and what
it printed is not read. `kubectl` is injected (`KubectlRun` of `pod_gate.py`); nothing here runs a
process or ends one.
"""

from __future__ import annotations

from launch.pod_gate import KubectlRun


class PodReadError(Exception):
    """The pod read failed (not "no such pod": that is `None`)."""


def read_pod_phase(kubectl: KubectlRun, namespace: str, pod: str) -> str | None:
    answer = kubectl(
        ["kubectl", "-n", namespace, "get", "pod", pod, "--ignore-not-found", "-o", "jsonpath={.status.phase}"],
        None,
    )
    if answer.rc != 0:
        raise PodReadError(f"kubectl get pod {namespace}/{pod} exited {answer.rc}")
    return answer.stdout.strip() or None
