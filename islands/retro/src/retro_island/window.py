"""RETRO-WINDOW-CUTOFF (specs/pipeline.md): the window of a retro run, from the series' checkpoint.

`window(series, now, store)` reads exactly one key, `<series>/checkpoint.json`, through `store.get(key, default)`
and writes nothing. A `StoreError` of the store is not caught: an unreadable checkpoint is never a first run.
A published week raises `WindowRefused`; a checkpoint it cannot use raises `CheckpointError` — both `ValueError`s.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


class WindowRefused(ValueError):
    """The week is already published."""


class CheckpointError(ValueError):
    """The held checkpoint is not an object, or holds no `until` timestamp."""


def _utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def _iso(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def week_end(now: str) -> datetime:
    """The Monday 00:00 UTC at or before `now`."""
    day = _utc(now).replace(hour=0, minute=0, second=0, microsecond=0)
    return day - timedelta(days=day.weekday())


def window(series: str, now: str, store) -> dict:
    end = week_end(now)
    key = f"{series}/checkpoint.json"
    missing = object()
    held = store.get(key, missing)
    if held is missing:
        start = end - timedelta(days=7)
    else:
        until = held.get("until") if isinstance(held, dict) else None
        if not isinstance(until, str) or not TIMESTAMP.match(until):
            raise CheckpointError(f"{key} holds no `until` timestamp")
        start = _utc(until)
    if start >= end:
        raise WindowRefused("this weekly window is already published")
    return {"since": _iso(start), "until": _iso(end)}
