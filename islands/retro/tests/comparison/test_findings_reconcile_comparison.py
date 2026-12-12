"""RETRO-FINDINGS-RECONCILE comparison (unlabelled): the old member's `reconcile` (agents/retro_findings.py,
loaded read-only) and the new component on the same `build` answer as each row's case. A difference needs a
rulings.json entry."""

import importlib.util

import pytest
from conftest import REPO
from rulings import check
from test_findings_reconcile import NOW, ROWS, build

from retro_island.findings_reconcile import ReconcileRefused, reconcile

REQ = "RETRO-FINDINGS-RECONCILE"
FID = "rf-0000000000000000"


def _old():
    spec = importlib.util.spec_from_file_location("old_retro_findings", REPO / "agents" / "retro_findings.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("row", ROWS, ids=[r[0] for r in ROWS])
def test_reconcile(row):
    description, related, matched, canonical, requested, evidence, accepted_at = row[:7]
    related_work, decision, fetch = build(related, matched, canonical, requested, evidence, accepted_at)
    state = {"findings": [{"id": FID, "related_work": related_work}]}
    try:
        _old().reconcile(state, {} if decision is None else {FID: decision}, fetch, NOW)
    except ValueError as e:
        old = f"refused: {e}"
    else:
        r = state["findings"][0]["reconciliation"]
        old = f"{r['disposition']} {'yes' if r['queue_prepared'] else 'no'}"
    related_work, decision, fetch = build(related, matched, canonical, requested, evidence, accepted_at)
    try:
        a = reconcile(related_work, decision, fetch, NOW)
    except ReconcileRefused as e:
        new = f"refused: {e}"
    else:
        new = f"{a['disposition']} {'yes' if a['queue_prepared'] else 'no'}"
    check(REQ, description, old, new)
