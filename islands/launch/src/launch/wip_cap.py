"""The WIP cap — the cap of LAUNCH-PREFLIGHT-DUPLICATE (specs/dispatch.md, "Which pods hold a slot").

`holds_slot(pod, now)` answers whether one agent pod is live (holds a slot); `live_pod_count(pods, now)`
answers how many items of a pod list's `items` hold a slot; `check_wip_cap(namespace, live, limit)` answers
`Refusal` (exit 3, the cap's line) when `live >= limit` and `Clear(None)` otherwise.
`pods_call(namespace)` answers the text of the one pod read; `wip_limit(value)` answers the limit a value of
`AGENT_WIP_LIMIT` gives; `read_wip_cap(namespace, limit_value, read, now)` makes the pod read through the
injected `read(call)` (which answers the parsed JSON, raising on failure) and answers `Clear(None)`, the
cap's `Refusal`, or a `Deferral` (exit 0, one line) for a pod list that cannot be read.
They read no environment variable, run no `kubectl`, print nothing and end no process.

Not built here: making the pod read against a cluster, and calling the cap from a pre-flight.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime
from typing import Any

from launch.directive import Deferral
from launch.duplicate import Clear, Refusal

GRACE_S = 30
DEFAULT_LIMIT = 1
UNREADABLE_LINE = (
    "→ dispatch deferred — agent-pod list unreadable ({call}), cannot run the WIP cap (FU-042)"
    " — the next pass retries"
)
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


def pods_call(namespace: str) -> str:
    return f"kubectl -n {namespace} get pods -l app=agent-session,project={namespace} -o json"


def wip_limit(value: Any) -> int:
    if isinstance(value, str) and re.fullmatch(r"[0-9]+", value) and int(value) >= 1:
        return int(value)
    return DEFAULT_LIMIT


def read_wip_cap(
    namespace: str, limit_value: Any, read: Callable[[str], Any], now: datetime
) -> Clear | Refusal | Deferral:
    call = pods_call(namespace)
    try:
        answer = read(call)
    except Exception:
        return Deferral(0, UNREADABLE_LINE.format(call=call))
    if (
        not isinstance(answer, dict)
        or not isinstance(answer.get("items"), list)
        or not all(isinstance(item, dict) for item in answer["items"])
    ):
        return Deferral(0, UNREADABLE_LINE.format(call=call))
    return check_wip_cap(namespace, live_pod_count(answer, now), wip_limit(limit_value))
