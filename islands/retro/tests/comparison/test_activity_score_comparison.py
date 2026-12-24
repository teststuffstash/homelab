"""RETRO-ACTIVITY-SCORE comparison (unlabelled): `bundle` of agents/retro_activity.py (imported read-only, `keep` 40) beside
`score`, on every row of the section's two tables. The samples are compared whole as parsed JSON — a number equals a number
of the same value — with `bundle_id` and `source_revision` left out of the old one (the sample holds neither). A difference
needs a rulings.json entry."""

import importlib.util
import json

import pytest
from conftest import REPO
from rulings import check
from test_activity_score import COVERED_AT, KEEP_ROWS, SCORE_ROWS, WINDOW, build_state

from retro_island.activity_score import score

REQ = "RETRO-ACTIVITY-SCORE"
SKIP = ("bundle_id", "source_revision")


@pytest.fixture(scope="module")
def old_activity():
    spec = importlib.util.spec_from_file_location("old_retro_activity_score", REPO / "agents" / "retro_activity.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _norm(value):
    if isinstance(value, float) and value == int(value):
        return int(value)
    if isinstance(value, dict):
        return {k: _norm(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_norm(v) for v in value]
    return value


def _run(fn, state):
    try:
        return json.dumps(_norm(json.loads(json.dumps(fn(state)))), sort_keys=True)
    except ValueError:
        return "refused"


def _both(request, old_activity, state):
    def old(s):
        got = old_activity.bundle(s, WINDOW["since"], WINDOW["until"], keep=40, covered_at=COVERED_AT)
        return {k: v for k, v in got.items() if k not in SKIP}

    check(REQ, request.node.callspec.id, _run(old, state), _run(lambda s: score(s, WINDOW, COVERED_AT), state))


@pytest.mark.parametrize("items, events", [pytest.param(*p.values[:2], id=p.id) for p in SCORE_ROWS])
def test_score_old_vs_new(request, old_activity, items, events):
    _both(request, old_activity, build_state(items, events))


@pytest.mark.parametrize("items, events, collected_until", [pytest.param(*p.values[:3], id=p.id) for p in KEEP_ROWS])
def test_keep_old_vs_new(request, old_activity, items, events, collected_until):
    state = build_state(items, events, collected_until)
    if request.node.callspec.id.startswith("an event before the window"):
        state["events"][0]["observed_at"] = "2026-09-22T00:00:00Z"
    _both(request, old_activity, state)
