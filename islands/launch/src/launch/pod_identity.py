"""The worker pod's name and fields — LAUNCH-POD-IDENTITY (specs/pod.md, "The pod's name and fields").

`pod_identity(admitted, session_id, size, deadline)` answers what the page's first table says: the
pod's namespace, name and ServiceAccount (the three parts of the admission's bind — read from it, never
computed a second time; the bind is made by `launcher_admission.LauncherAdmission.admit`), the labels,
`restartPolicy` and `activeDeadlineSeconds`. Nothing here reads the environment: the deadline is the
value of `AGENT_POD_DEADLINE_S` (`None` = not set) the caller hands in.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from launch.launcher_admission import Admitted

DEFAULT_DEADLINE_S = 14400
_DEADLINE = re.compile(r"[0-9]+")


@dataclass(frozen=True)
class PodIdentity:
    namespace: str
    name: str
    service_account: str
    labels: dict[str, str]
    restart_policy: str
    active_deadline_seconds: int

    def metadata(self) -> dict[str, Any]:
        return {"name": self.name, "namespace": self.namespace, "labels": dict(self.labels)}

    def spec(self) -> dict[str, Any]:
        return {
            "serviceAccountName": self.service_account,
            "restartPolicy": self.restart_policy,
            "activeDeadlineSeconds": self.active_deadline_seconds,
        }


def deadline_seconds(value: str | None) -> int:
    """`AGENT_POD_DEADLINE_S`: a whole number of 1 or more in the digits 0-9 only, else 14400."""
    if value is not None and _DEADLINE.fullmatch(value) and int(value) >= 1:
        return int(value)
    return DEFAULT_DEADLINE_S


def pod_identity(admitted: Admitted, session_id: str, size: str, deadline: str | None = None) -> PodIdentity:
    namespace, serviceaccount, pod = admitted.bind.split("/")
    return PodIdentity(
        namespace=namespace,
        name=pod,
        service_account=serviceaccount,
        labels={
            "app": "agent-session",
            "project": namespace,
            "ride-size": size,
            "homelab.teststuff.net/gateway-session": session_id,
        },
        restart_policy="Never",
        active_deadline_seconds=deadline_seconds(deadline),
    )
