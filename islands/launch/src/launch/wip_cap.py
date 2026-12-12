"""The WIP cap — the cap of LAUNCH-PREFLIGHT-DUPLICATE (specs/dispatch.md, "Which pods hold a slot").

`holds_slot(pod, now)` answers whether one agent pod is live (holds a slot); `live_pod_count(pods, now)`
answers how many items of a pod list's `items` hold a slot; `check_wip_cap(namespace, live, limit)` answers
`Refusal` (exit 3, the cap's line) when `live >= limit` and `Clear(None)` otherwise.
They read no environment variable, print nothing and end no process.

Not built here: the read of the pod list (which pods it selects, a read that fails) and the limit when
`AGENT_WIP_LIMIT` is not set.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from launch.duplicate import Clear, Refusal

GRACE_S = 30
CAP_LINE = (
    "PREFLIGHT REFUSED: {live} agent pod(s) Running in ns {namespace} ≥ WIP limit {limit}"
    " (FU-042; AGENT_WIP_LIMIT raises it for multi-track dispatch)."
)


def _agent_terminated(status: dict) -> bool:
    statuses = status.get("containerStatuses")
    if not isinstance(statuses, list):
        return False
    return any(
        isinstance(c, dict)
        and c.get("name") == "agent"
        and isinstance(c.get("state"), dict)
        and c["state"].get("terminated") is not None
        for c in statuses
    )


def _unschedulable(status: dict) -> bool:
    conditions = status.get("conditions")
    if not isinstance(conditions, list):
        return False
    return any(
        isinstance(c, dict)
        and c.get("type") == "PodScheduled"
        and c.get("status") == "False"
        and c.get("reason") == "Unschedulable"
        for c in conditions
    )


def holds_slot(pod: Any, now: datetime) -> bool:
    if not isinstance(pod, dict):
        return False
    status = pod.get("status") if isinstance(pod.get("status"), dict) else {}
    phase = status.get("phase")
    if phase in ("Succeeded", "Failed"):
        return False
    if _agent_terminated(status):
        return False
    if phase == "Pending" and _unschedulable(status):
        meta = pod.get("metadata")
        stamp = meta.get("creationTimestamp") if isinstance(meta, dict) else None
        if isinstance(stamp, str):
            try:
                created = datetime.fromisoformat(stamp)
            except ValueError:
                return True
            if created.tzinfo is not None and created.utcoffset() is not None:
                return not (now - created).total_seconds() >= GRACE_S
    return True


def live_pod_count(pods: Any, now: datetime) -> int:
    if not isinstance(pods, dict) or not isinstance(pods.get("items"), list):
        return 0
    return sum(1 for p in pods["items"] if holds_slot(p, now))


def check_wip_cap(namespace: str, live: int, limit: int) -> Clear | Refusal:
    if live >= limit:
        return Refusal(3, CAP_LINE.format(live=live, namespace=namespace, limit=limit))
    return Clear(None)
