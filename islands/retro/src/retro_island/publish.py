"""RETRO-PUBLISH-CHECKPOINT (specs/pipeline.md): the run's publication, and the series' checkpoint moved to the bundle's `until`.

`publish(series, now, store, *, bundle, reports, pr)` refuses the run (a `PublishRefused`, a `ValueError`) and writes nothing when
the bundle is of another series, does not re-hash, is not contiguous with the held checkpoint, would move it backwards, or when no
report parses. Otherwise it writes `<storage_key>/publication.json`, then `<series>/checkpoint.json`, and returns the publication.
The checkpoint's `covered_at` is the bundle's `covered_at`, else (absent or null) its `prepared_at`.
It reads the store and its arguments and nothing else: no bucket, no file, no GitHub.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from retro_island.findings_block import extract
from retro_island.findings_identity import add_reports
from retro_island.window import TIMESTAMP


class PublishRefused(ValueError):
    """The run is refused; the store holds what it held before."""


def _utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def publish(series, now, store, *, bundle, reports, pr) -> dict:
    if not isinstance(bundle, dict):
        raise PublishRefused("the bundle is not an object")
    if bundle.get("series") != series:
        raise PublishRefused("bundle series mismatch")
    rest = {k: v for k, v in bundle.items() if k != "bundle_id"}
    if hashlib.sha256(json.dumps(rest, sort_keys=True).encode("utf-8")).hexdigest() != bundle.get("bundle_id"):
        raise PublishRefused("frozen evidence bundle hash mismatch")
    since, until = bundle["window"]["since"], bundle["window"]["until"]

    key = f"{series}/checkpoint.json"
    missing = object()
    held = store.get(key, missing)
    if held is not missing:
        held_until = held.get("until") if isinstance(held, dict) else None
        if not isinstance(held_until, str) or not TIMESTAMP.match(held_until):
            raise PublishRefused(f"{key} holds no `until` timestamp")
        if held_until not in (since, until):
            raise PublishRefused("bundle is not contiguous with published coverage")
        if _utc(until) < _utc(held_until):
            raise PublishRefused("refusing to move coverage backwards")

    cells, defects, markdown = [], [], {}
    for model, text in reports:
        markdown[model] = text
        digest = _sha(text)
        try:
            cells.append((model, digest, extract(text)))
        except ValueError as exc:
            defects.append({"model": model, "report": digest, "error": str(exc)})
    if not cells:
        raise PublishRefused("no report carries a valid retro-findings-json block: " + "; ".join(f"{d['model']}: {d['error']}" for d in defects))

    state = add_reports(None, cells, now)
    state["report_defects"] = defects
    publication = {
        "bundle_id": bundle["bundle_id"],
        "window": bundle["window"],
        "report_pr": pr,
        "published_at": now,
        "reports": markdown,
        "findings": state,
    }
    covered_at = bundle.get("covered_at")
    if covered_at is None:  # no activity state was read (--no-ledger)
        covered_at = bundle["prepared_at"]
    store.put(f"{bundle['storage_key']}/publication.json", publication)
    store.put(key, {"until": until, "covered_at": covered_at, "bundle_id": bundle["bundle_id"], "run_id": bundle["run_id"], "report_pr": pr})
    return publication
