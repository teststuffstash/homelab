"""RETRO-BUNDLE-FROZEN (specs/pipeline.md): the run's frozen bundle, prepared once per window.

`prepare(series, now, store, *, sample, ledger, reports, revision, no_ledger=False, min_tasks=0)` takes the window from
`window.py`, returns the bundle the store already holds for it, or freezes a new one under
`<series>/runs/<until digits>/bundle.json`. `min_tasks` is the floor on the window's ledger tasks, applied before the
write to a new ledger-guarded bundle only: a window below it raises `QuietWindow`, one with no task at all `EmptyLedger`.
A new bundle, `no_ledger` or not, is cut to `BUDGET` bytes; one still over it raises `OverBudget` and is not written.
It reads the store and the callables it is given and nothing else: no bucket, no `git`, no file of the repo.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from datetime import datetime, timezone

from retro_island.ledger_window import ledger_window
from retro_island.window import window as window_of

BUDGET = 60000
KEPT_FINDINGS = 30
FINDING_FIELDS = ("id", "mechanism", "surface", "summary", "related_work")


class CoverageError(ValueError):
    """The activity state is missing, has no `collected_until`, or was collected short of the window's end."""


class QuietWindow(ValueError):
    """The window holds ledger tasks, but fewer than the floor: a verdict on the week, not a failure."""


class EmptyLedger(ValueError):
    """The window holds no ledger task under a floor: a ledger source that is dead, never a quiet week."""


class OverBudget(ValueError):
    """The bundle is over the byte budget with its three lists empty: nothing is left to cut."""


def _floor(tasks: int, min_tasks: int, win: dict) -> None:
    where = f"in [{win['since']}, {win['until']})"
    if tasks == 0 and min_tasks > 0:
        raise EmptyLedger(f"GUARD REFUSED: 0 ledger tasks {where} — a fully empty window is a broken ledger source, not a quiet week")
    if tasks < min_tasks:
        raise QuietWindow(f"GUARD REFUSED: {tasks} ledger task(s) {where} (< {min_tasks}) — a quiet week; the window rolls forward")


def _utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def _covered(state, until: str) -> bool:
    held = state.get("collected_until") if isinstance(state, dict) else None
    if not isinstance(held, str):
        return False
    try:
        return _utc(held) >= _utc(until)
    except ValueError:
        return False


def _number(run_id) -> int:
    m = re.fullmatch(r"r(\d+)", run_id) if isinstance(run_id, str) else None
    return int(m.group(1)) if m else 0


def _size(bundle: dict) -> int:
    return len(json.dumps(bundle).encode())


def prepare(series, now, store, *, sample, ledger, reports, revision, no_ledger=False, min_tasks=0) -> dict:
    win = window_of(series, now, store)
    storage_key = f"{series}/runs/{win['until'].replace('-', '').replace(':', '')}"
    missing = object()  # a held JSON `null` is a held value, not an absent key
    held = store.get(f"{storage_key}/bundle.json", missing)
    if held is not missing:
        return held

    checkpoint = store.get(f"{series}/checkpoint.json", {})
    if not no_ledger:
        state = store.get("activity.json")
        if not _covered(state, win["until"]):
            raise CoverageError("activity coverage has not reached the cutoff; collect before preparing")
        bundle = copy.deepcopy(sample(state, win, checkpoint.get("covered_at")))
        section = ledger_window(ledger(), win)
        _floor(section["population"]["task_count"], min_tasks, win)
    else:
        bundle = {"guard": "external", "tasks": [], "late_arrivals": []}
        section = {"population": {"task_count": 0}, "rows": []}

    runs = [int(m.group(1)) for name in reports if (m := re.search(re.escape(f"-{series}-r") + r"(\d+)-", name))]
    findings = (store.get(f"{series}/findings.json", {}) or {}).get("findings", [])
    bundle.update({
        "schema_version": 1,
        "window": win,
        "ledger": section,
        "previous_findings": [{k: f[k] for k in FINDING_FIELDS if k in f} for f in findings[-KEPT_FINDINGS:]],
        "previous_findings_total": len(findings),
        "run_id": "r" + str(max(runs + [_number(checkpoint.get("run_id"))]) + 1),
        "source_revision": revision,
        "prepared_at": now,
        "series": series,
        "storage_key": storage_key,
    })
    bundle.pop("bundle_id", None)
    while _size(bundle) > BUDGET and bundle["previous_findings"]:
        bundle["previous_findings"].pop(0)
    while _size(bundle) > BUDGET and (bundle["tasks"] or bundle["ledger"]["rows"]):
        longer = bundle["tasks"] if len(bundle["tasks"]) >= len(bundle["ledger"]["rows"]) else bundle["ledger"]["rows"]
        longer.pop()
    if _size(bundle) > BUDGET:
        raise OverBudget(f"the bundle is {_size(bundle)} bytes with nothing left to cut, over the budget of {BUDGET}")
    bundle["selected_task_count"] = len(bundle["tasks"])
    bundle["bundle_id"] = hashlib.sha256(json.dumps(bundle, sort_keys=True).encode()).hexdigest()
    store.put(f"{storage_key}/bundle.json", bundle)
    return bundle
