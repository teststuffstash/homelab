"""RETRO-ACTIVITY-PRUNE (specs/activity.md): what a published window lets the shared activity state forget.

`prune_floor(checkpoints)` answers the floor of a prune, the earliest `until` and the earliest `covered_at` of the
checkpoints of all series, each on its own, or None without a checkpoint. `prune(state, floor)` answers the pruned
state (the given state is not changed): without a floor, the state as it is. Both are pure: they read and write nothing.
"""

from __future__ import annotations

import copy
from datetime import datetime, timezone

REFERENCES = ("cross-referenced", "referenced")
LIFECYCLE = ("opened", "closed", "reopened", "merged")


def _utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def prune_floor(checkpoints: list[dict]) -> dict | None:
    """`{"until", "covered_at"}`: each the earliest over the checkpoints; None when there is none."""
    if not checkpoints:
        return None
    return {
        "until": min((c["until"] for c in checkpoints), key=_utc),
        "covered_at": min((c["covered_at"] for c in checkpoints), key=_utc),
    }


def _key(event: dict) -> str:
    return f"{event['repo']}#{event['item']}"


def _source_key(event: dict) -> str | None:
    issue = ((event.get("payload") or {}).get("source") or {}).get("issue") or {}
    if issue.get("number") is None:
        return None
    return f"{(issue.get('repository') or {}).get('full_name', event['repo'])}#{issue['number']}"


def prune(state: dict, floor: dict | None) -> dict:
    """The state with what every series has published forgotten: see the section for what is kept."""
    out = copy.deepcopy(state)
    if floor is None:
        return out
    end, seen = _utc(floor["until"]), _utc(floor["covered_at"])
    items = out.get("items", {})

    def retired(key: str) -> bool:
        item = items.get(key)
        if item is None:
            return True
        return (item.get("state") == "closed" and bool(item.get("closed_at"))
                and _utc(item["closed_at"]) < end and not item.get("pending_check_shas"))

    kept: list[dict] = []
    lifecycle: list[dict] = []
    held: set[str] = set()
    for event in out.get("events", []):
        accounted = _utc(event["occurred_at"]) < end and _utc(event["observed_at"]) <= seen
        if not accounted:
            kept.append(event)
            held.add(_key(event))
        elif event["kind"] in REFERENCES:
            source = _source_key(event)
            if not (retired(_key(event)) and (source is None or retired(source))):
                kept.append(event)
                held.add(_key(event))
        elif event["kind"] in LIFECYCLE:
            lifecycle.append(event)
    for event in lifecycle:
        if not retired(_key(event)) or _key(event) in held:
            kept.append(event)
    out["events"] = sorted(kept, key=lambda e: (e["occurred_at"], e["id"]))
    for key in [k for k in items if k not in held and retired(k)]:
        del items[key]
    return out
