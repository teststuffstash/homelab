"""RETRO-FINDINGS-IDENTITY comparison (unlabelled): the old member's `combine` / `identity` and the new
component on the same inputs as the cases. A difference needs a rulings.json entry."""

import importlib.util
import json

import pytest
from conftest import REPO
from rulings import check
from test_findings_identity import NOW, cells_of, state_of

from retro_island.findings_identity import add_reports, finding_id

REQ = "RETRO-FINDINGS-IDENTITY"
ROWS = {
    "a first report": ("none", "opus"),
    "⚖ two cells, one mechanism": ("opus", "goose"),
    "a re-run is idempotent": ("opus, goose", "opus, goose"),
}


def _old():
    spec = importlib.util.spec_from_file_location("old_retro_findings", REPO / "agents" / "retro_findings.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("case", list(ROWS))
def test_state(case):
    previous, cells = ROWS[case]
    old = _old().combine(state_of(previous), cells_of(cells), NOW)
    new = add_reports(state_of(previous), cells_of(cells), NOW)
    check(REQ, case, json.dumps(old, sort_keys=True), json.dumps(new, sort_keys=True))


@pytest.mark.parametrize("name", ["opus", "goose"])
def test_first_candidate_id(name):
    (_, _, candidates) = cells_of(name)[0]
    c = candidates[0]
    check(REQ, f"id of {name}'s first candidate", _old().identity(c["mechanism"], c["surface"]), finding_id(c["mechanism"], c["surface"]))
