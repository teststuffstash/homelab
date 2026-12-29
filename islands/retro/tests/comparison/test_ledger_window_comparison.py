"""RETRO-LEDGER-WINDOW comparison (unlabelled): the old member's `ledger_window(rows, since, until)`
(agents/retro_pipeline.py, imported read-only) beside the component, on every row of the table, comparing the
whole section. A difference needs a rulings.json entry."""

import importlib.util
import json

import pytest
from conftest import REPO
from rulings import check
from test_ledger_window import LEDGER_ROWS, ROWS, WINDOW

from retro_island.ledger_window import ledger_window

REQ = "RETRO-LEDGER-WINDOW"


def _old():
    spec = importlib.util.spec_from_file_location("old_retro_pipeline", REPO / "agents" / "retro_pipeline.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("params", [pytest.param(p, id=p.id) for p in ROWS])
def test_old_vs_new(request, params):
    ledger = params.values[1]
    rows = [] if ledger == "—" else [LEDGER_ROWS[n] for n in ledger.split(", ")]
    old = _old().ledger_window(rows, WINDOW["since"], WINDOW["until"])
    new = ledger_window(rows, WINDOW)
    check(REQ, request.node.callspec.id, json.dumps(old, sort_keys=True), json.dumps(new, sort_keys=True))
