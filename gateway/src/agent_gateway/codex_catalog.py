"""GW-CATALOG-CODEX — `GET /catalog/codex`: the enrolled codex account's model list, parsed from the
`codex-models` wire record (specs/endpoints/catalog-codex.md).

The leg makes no upstream read and holds no credential: its only input is the wire record the
GW-WIRE-PROBE recorder keeps in the store. The parsed snapshot (the rows + the `fetched_at` of the record
they came from) lives in the store's `catalog_snapshots` row, so it survives a restart; a record the parser
refuses leaves the snapshot as it was.
"""

from __future__ import annotations

import json

from starlette.requests import Request
from starlette.responses import JSONResponse

from .store import Store, iso


SOURCE = "codex-models"  # the wire source read AND the store's catalog_snapshots row
KEYS = ("slug", "visibility", "minimal_client_version")


def parse_models(body: bytes | str) -> list[dict] | None:
    """The record's `models` as view rows, or None = a shape the parser refuses (the whole record)."""
    try:
        doc = json.loads(body)
    except (ValueError, TypeError):
        return None
    models = doc.get("models") if isinstance(doc, dict) else None
    if not isinstance(models, list) or not models:
        return None
    rows = []
    for m in models:
        if not isinstance(m, dict) or not all(isinstance(m.get(k), str) and m[k] for k in KEYS):
            return None
        rows.append({"id": m["slug"], "visibility": m["visibility"], "minimal_client_version": m["minimal_client_version"]})
    return rows


class CodexCatalog:
    def __init__(self, store: Store, clock):
        self.store, self.clock = store, clock

    def view(self) -> dict:
        record = self.store.wire_get(SOURCE)
        snap = self.store.snapshot_load(SOURCE)
        if record is None or record["fetched_at"] is None:
            outcome = "not-recorded"
        elif snap is not None and snap[0] == record["fetched_at"]:
            outcome = "ok"
        else:
            rows = parse_models(record["body"])
            if rows is None:
                outcome = "parse-failed"
            else:
                snap = (record["fetched_at"], {"models": rows})
                self.store.snapshot_save(SOURCE, snap[0], snap[1])
                outcome = "ok"
        fetched = snap[0] if snap else None
        models = snap[1].get("models", []) if snap else []
        return {"models": models,
                "source": {"source": SOURCE, "fetched_at": iso(fetched),
                           "age_s": None if fetched is None else max(0, int(self.clock() - fetched)),
                           "models": len(models), "last_outcome": outcome}}


async def catalog_codex(request: Request) -> JSONResponse:
    """GW-CATALOG-CODEX's read-only view: the parsed snapshot, never a credential, never an upstream read."""
    return JSONResponse(request.app.state.codex_catalog.view())
