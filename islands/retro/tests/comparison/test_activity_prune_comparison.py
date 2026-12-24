"""RETRO-ACTIVITY-PRUNE comparison (unlabelled): the old member beside the component, on the rows of both tables, read-only.

- Floor rows: the two arguments `--prune-until` / `--prune-covered-at` that `collect` of agents/retro_pipeline.py builds for the
  collector (read from the command it builds, the collector not started — `CollectPruneTests` of agents/retro-pipeline-test.py
  reads them so), against `prune_floor`.
- Prune rows that have a floor: `prune` of agents/retro_activity.py (it changes the state it is given and answers the number of
  events it dropped), against `prune`. The row without a floor has no counterpart: the old action does not call `prune` then.

A difference needs a rulings.json entry."""

import argparse
import importlib.util
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest
from conftest import REPO
from rulings import check
from test_activity_prune import FLOOR, FLOOR_ROWS, PRUNE_ROWS, build_state, checkpoint

from retro_island.activity_prune import prune, prune_floor

REQ = "RETRO-ACTIVITY-PRUNE"
NOW = "2026-10-12T00:00:00Z"


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, REPO / "agents" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def old_pipeline():
    import sys
    sys.path.insert(0, str(REPO / "agents"))  # the old member imports its siblings by name
    try:
        return _load("old_retro_pipeline_prune", "retro_pipeline.py")
    finally:
        sys.path.remove(str(REPO / "agents"))


@pytest.fixture(scope="module")
def old_activity():
    return _load("old_retro_activity_prune", "retro_activity.py")


@pytest.mark.parametrize("checkpoints, until, covered_at", [pytest.param(*p.values, id=p.id) for p in FLOOR_ROWS])
def test_floor_old_vs_new(request, old_pipeline, checkpoints, until, covered_at):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        store = old_pipeline.Store(str(root / "store"))
        store.put("activity.json", {"version": 1, "events": [], "items": {}, "collected_until": NOW, "observed_at": NOW})
        for series, u, c in checkpoints:
            store.put(f"{series}/checkpoint.json", checkpoint(u, c))
        calls = []
        with patch.object(old_pipeline, "run", side_effect=lambda *a, **k: calls.append(a) or ""):
            old_pipeline.collect(argparse.Namespace(now=NOW, repo=[]), store, root)
    cmd = list(calls[0])
    old = ({"until": cmd[cmd.index("--prune-until") + 1], "covered_at": cmd[cmd.index("--prune-covered-at") + 1]}
           if "--prune-until" in cmd else None)
    new = prune_floor([checkpoint(u, c) for _, u, c in checkpoints])
    check(REQ, request.node.callspec.id, json.dumps(old, sort_keys=True), json.dumps(new, sort_keys=True))


def _shape(state, dropped):
    return {"events": sorted(state["events"], key=lambda e: e["id"]), "items": sorted(state["items"]), "dropped": dropped}


@pytest.mark.parametrize("floor, items, events, events_kept, items_kept", [pytest.param(*p.values, id=p.id) for p in PRUNE_ROWS if p.values[0]])
def test_prune_old_vs_new(request, old_activity, floor, items, events, events_kept, items_kept):
    state = build_state(items, events)
    new_state = prune(build_state(items, events), FLOOR)
    dropped = old_activity.prune(state, FLOOR["until"], FLOOR["covered_at"])
    check(REQ, request.node.callspec.id, json.dumps(_shape(state, dropped), sort_keys=True),
          json.dumps(_shape(new_state, len(events) - len(new_state["events"])), sort_keys=True))
