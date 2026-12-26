"""RETRO-RECONCILE-RUN (specs/reconcile.md): the daily reconcile run over one series' store.

Joins the island's parts: the findings block, the identity, the reconcile and the store. Standard library and
`retro_island` only. The one write, `<series>/findings.json`, is the run's last act, so a refused run and a run
that raises leave the store as it was. GitHub gets GETs only: `get(path, query) -> (status, body)`.
"""

from __future__ import annotations

import hashlib

from retro_island.findings_block import FindingsBlockError, extract
from retro_island.findings_identity import add_reports
from retro_island.findings_reconcile import api_path, read_answer, reconcile

NONE = "no report carries a valid retro-findings-json block: "


class RunRefused(ValueError):
    """The run is refused; nothing is written."""


def _object(value, what: str) -> dict:
    if not isinstance(value, dict):
        raise RunRefused(f"{what} is not an object")
    return value


def reconcile_run(series: str, store, get, now: str, err) -> str:
    """Run it; returns the line to print on stdout. `err` takes the WARN lines."""
    keys = store.publications(series)
    if not keys:
        return "no published findings to reconcile"
    held = store.get(f"{series}/findings.json", None)
    if held is not None:
        _object(held, f"{series}/findings.json")
    decisions = _object(store.get(f"{series}/decisions.json", {}), f"{series}/decisions.json")

    cells, defects = [], []
    for key in keys:
        publication = _object(store.get(key, None), key)
        for model, text in _object(publication.get("reports"), f"{key} reports").items():
            if not isinstance(text, str):
                raise RunRefused(f"{key} holds a report that is not text")
            report = hashlib.sha256(text.encode("utf-8")).hexdigest()
            try:
                cells.append((model, report, extract(text)))
            except FindingsBlockError as e:
                defects.append({"model": model, "report": report, "error": str(e)})
                print(f"WARN: report {model} excluded from findings — {e}", file=err)
    if not cells:
        raise RunRefused(NONE + "; ".join(f"{d['model']}: {d['error']}" for d in defects))

    state = add_reports(held, cells, now)
    reads: dict[str, dict] = {}

    def fetch(url: str) -> dict:
        if url not in reads:
            reads[url] = read_answer(*get(api_path(url), {}))
        return reads[url]

    for finding in state["findings"]:
        finding["decision"] = decisions.get(finding["id"], {})
        finding["reconciliation"] = reconcile(finding["related_work"], finding["decision"], fetch, now)
    state["report_defects"] = defects
    state["checked_at"] = now
    store.put(f"{series}/findings.json", state)
    return f"reconciled {series}: {len(state['findings'])} findings, {len(defects)} report defects"
