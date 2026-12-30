"""GW-CATALOG-CODEX — `GET /catalog/codex`: the enrolled codex account's model list, parsed from the
`codex-models` wire record (specs/endpoints/catalog-codex.md).

The leg makes no upstream read and holds no credential: its only input is the wire record the
GW-WIRE-PROBE recorder keeps in the store. The parsed snapshot (the rows + the `fetched_at` of the record
they came from) lives in the store's `catalog_snapshots` row, so it survives a restart; a record the parser
refuses leaves the snapshot as it was.
"""

from __future__ import annotations

import json
import logging
import math

from starlette.requests import Request
from starlette.responses import JSONResponse

from .config import CodexCanary
from .store import Store, iso

log = logging.getLogger("gateway.codex_catalog")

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


CANARY_RAIL = "codex"  # the rail a codex canary rides, and the `provider` its body names


class CodexCatalog:
    def __init__(self, store: Store, clock, canary: CodexCanary | None = None, refresh_interval_s=None):
        self.store, self.clock = store, clock
        self.decl = canary  # the loaded codex-canary declaration (GW-CATALOG-CODEX-CANARY); None = none loaded
        self.interval_s = refresh_interval_s  # the codex-models probe's interval_s; None = no probe declared

    def _read(self) -> tuple[tuple | None, str]:
        """GW-CATALOG-CODEX's own read of the record against the snapshot: (snapshot, last_outcome). A newer record
        that parses replaces the snapshot. The view, a canary admission and the tier derivation all make it."""
        record = self.store.wire_get(SOURCE)
        snap = self.store.snapshot_load(SOURCE)
        if record is None or record["fetched_at"] is None:
            return snap, "not-recorded"
        if snap is not None and snap[0] == record["fetched_at"]:
            return snap, "ok"
        rows = parse_models(record["body"])
        if rows is None:
            return snap, "parse-failed"
        snap = (record["fetched_at"], {"models": rows})
        self.store.snapshot_save(SOURCE, snap[0], snap[1])
        return snap, "ok"

    def snapshot(self) -> tuple | None:
        return self._read()[0]

    def candidates(self) -> list[str] | None:
        """GW-MODEL-TIERS §The codex candidates: the view's ids with visibility `list` and state `eligible`, in the view's
        order, after the same read of the record the view makes. None = no snapshot (the rail is held)."""
        snap = self.snapshot()
        if snap is None:
            return None
        now = self.clock()
        return [m["id"] for m in snap[1].get("models", []) if m["visibility"] == "list" and self.state(m["id"], now)[0] == "eligible"]

    # -- GW-CATALOG-CODEX-CANARY ------------------------------------------------------------------
    def state(self, cid: str, now: float) -> tuple[str, str | None, float | None]:
        """(state, class, retry_at) of a catalog id: the canary's verdict as stored (an exclusion past its cooldown, and a
        backoff past its horizon, read `candidate` with nothing pending), else `eligible` when the outcome store holds a
        clean judged ride on rail codex for it, else `candidate`."""
        row = self.store.codex_cell_get(cid)
        if row is not None:
            if row["state"] == "eligible":
                return "eligible", None, None
            if row["state"] == "excluded":
                if row["cooldown_until"] is not None and now < row["cooldown_until"]:
                    return "excluded", row["class"], row["cooldown_until"]
                return "candidate", None, None
            if row["retry_at"] is not None and now < row["retry_at"]:
                return "candidate", None, row["retry_at"]
            return "candidate", None, None
        clean, _judged = self.store.cell_outcomes(CANARY_RAIL, f"codex/{cid}", canaries=False).get("", (0, 0))
        return ("eligible" if clean >= 1 else "candidate"), None, None

    def judge(self, model: str, provider: str, clean: bool, klass: str | None, now: float, session_id: str | None = None) -> None:
        """A canary session's outcome → the id's state. A strike → excluded with its class until now + cooldown_s. A `clean`
        counts only when the ride's LAST request, as the gateway recorded it, completed → eligible; a last request that was
        answered 429 is no verdict (the backoff the 429 set stands); any other ending, or none on file, leaves the id a
        candidate with nothing pending (GW-CATALOG-CODEX-CANARY §The verdict)."""
        cid = model.removeprefix("codex/")
        if clean:
            last = self.store.session_last_request(session_id) if session_id is not None else None
            if last is None or last["status"] == 429 or last["ended"] != "completed":
                log.warning("codex canary: clean reported on %s but the ride's last request is %s — no verdict",
                            cid, "not recorded" if last is None else f"status {last['status']} ended {last['ended']}")
                return
            self.store.codex_cell_set(cid, "eligible", None, now, None)
            log.info("codex canary: clean — %s eligible", cid)
        else:
            until = now + (self.decl.cooldown_s if self.decl else 0.0)
            self.store.codex_cell_set(cid, "excluded", klass, now, until)
            log.warning("codex canary: struck %s — %s excluded until %s", klass, cid, iso(until))

    def throttle(self, model: str, now: float) -> float | None:
        """A 429 on a canary's turn: no verdict — the id stays candidate, its horizon is backoff_s on the first 429'd
        canary and doubles per consecutive one up to backoff_max_s (a verdict clears it)."""
        if self.decl is None:
            return None
        cid = model.removeprefix("codex/")
        row = self.store.codex_cell_get(cid)
        prev = row.get("backoff_s") if row else None
        step = self.decl.backoff_s if not prev else min(prev * 2, self.decl.backoff_max_s)
        self.store.codex_cell_throttle(cid, now + step, step, now)
        log.warning("codex canary: 429 on %s — no verdict; candidate again at %s (backoff %.0f s)", cid, iso(now + step), step)
        return now + step

    def admitted(self, snap: tuple | None) -> int:
        """The window's count: canary sessions on rail codex since the snapshot's record (a 429'd one that no
        clean outcome follows is not counted)."""
        return self.store.canary_sessions_since(snap[0], CANARY_RAIL) if snap is not None else 0

    def next_refresh_s(self, snap: tuple | None, now: float, default_s: float) -> int:
        """Seconds from `now` to the next refresh: the snapshot's fetched_at + the probe's interval_s; the default when that
        has passed (the probe is late) or no probe is declared."""
        if snap is not None and self.interval_s:
            nxt = snap[0] + self.interval_s
            if nxt > now:
                return max(1, math.ceil(nxt - now))
        return max(1, math.ceil(default_s))

    def view(self) -> dict:
        snap, outcome = self._read()
        now = self.clock()
        fetched = snap[0] if snap else None
        models = []
        tried = self.store.codex_last_tried()
        for m in (snap[1].get("models", []) if snap else []):
            state, klass, retry_at = self.state(m["id"], now)
            models.append({**m, "state": state, "class": klass, "retry_at": iso(retry_at), "last_tried_at": iso(tried.get(m["id"]))})
        d = self.decl
        return {"models": models,
                "source": {"source": SOURCE, "fetched_at": iso(fetched),
                           "age_s": None if fetched is None else max(0, int(now - fetched)),
                           "models": len(models), "last_outcome": outcome},
                "canary": {"declared": d is not None, "max_per_refresh": d.max_per_refresh if d else None,
                           "admitted_this_refresh": self.admitted(snap) if d else 0}}


async def catalog_codex(request: Request) -> JSONResponse:
    """GW-CATALOG-CODEX's read-only view: the parsed snapshot, never a credential, never an upstream read."""
    return JSONResponse(request.app.state.codex_catalog.view())
