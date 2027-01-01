"""The create gate of the worker pod — LAUNCH-POD-IDENTITY (specs/pod.md, "The create gate").

`PodGate(kubectl).create(namespace, pod, task, manifest)` reads the pod of an `issue-<N>` / `pr-<N>`
ride once, reaps a finished holder, refuses a live one, then sends `kubectl create -f -` (never
`apply`). It answers a `GateResult`: the exit code (0 = the launch goes on), the lines for stderr in
order and what a launch that ends here does with the context bundle (`stays` / `removed`; `None` when
the launch goes on). `kubectl` is injected — `(args, stdin) -> Kubectl` — and nothing here ends the
process, so the exit code is an answer.

This is the worker pod's gate. The scan island's create of the coordinator's item session is another
pod's and another gate (`SCAN-DISPATCH-ATOMIC`); neither calls the other.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from launch.launcher_admission import _TASKED

_FINISHED = ("Succeeded", "Failed")


@dataclass(frozen=True)
class Kubectl:
    rc: int
    stdout: str = ""
    stderr: str = ""


KubectlRun = Callable[[Sequence[str], str | None], Kubectl]  # (argv, standard input) → the answer


@dataclass(frozen=True)
class GateResult:
    rc: int
    lines: tuple[str, ...]
    bundle: str | None  # "stays" | "removed" | None (the launch goes on)


def _cause(stderr: str) -> str:
    """The first line of `kubectl`'s stderr that is neither blank nor one of its warnings."""
    for line in stderr.splitlines():
        if line.strip() and not line.startswith("Warning:"):
            return line
    return "kubectl printed no error line"


class PodGate:
    def __init__(self, kubectl: KubectlRun) -> None:
        self.kubectl = kubectl

    def _phase(self, namespace: str, pod: str) -> str | None:
        """The pod's phase; `""` = no pod has the name; `None` = the read failed."""
        answer = self.kubectl(
            ["kubectl", "-n", namespace, "get", "pod", pod, "--ignore-not-found", "-o", "jsonpath={.status.phase}"],
            None,
        )
        return answer.stdout.strip() if answer.rc == 0 else None

    def create(self, namespace: str, pod: str, task: str, manifest: str) -> GateResult:
        lines: list[str] = []
        if _TASKED.match(task):  # a clock-named pod is not read first
            phase = self._phase(namespace, pod)
            if phase in _FINISHED:
                reaped = self.kubectl(["kubectl", "-n", namespace, "delete", "pod", pod, "--ignore-not-found"], None)
                if reaped.rc == 0:
                    lines.append(f"→ reaped pod {namespace}/{pod} ({phase})")
            elif phase:  # any other text is a live holder
                lines.append(
                    f"PREFLIGHT REFUSED: pod {namespace}/{pod} is {phase} — this (task, round) is already riding"
                )
                return GateResult(3, tuple(lines), "stays")
        created = self.kubectl(["kubectl", "-n", namespace, "create", "-f", "-"], manifest)
        if created.rc == 0:
            return GateResult(0, tuple(lines), None)
        lines.append(f"PREFLIGHT REFUSED (atomic): pod {namespace}/{pod} was not created — {_cause(created.stderr)}")
        again = self._phase(namespace, pod)
        # a read that fails counts as a pod that exists: one ConfigMap too many is the cheaper mistake
        return GateResult(3, tuple(lines), "removed" if again == "" else "stays")
