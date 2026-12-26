"""RETRO-WINDOW-CUTOFF comparison (unlabelled): the old member's `prepare` (agents/retro_pipeline.py, run read-only from
the repo root over a `--store` directory holding the row's checkpoint) beside the component, on every row of the table.
A difference needs a rulings.json entry."""

import json
import subprocess
import sys

import pytest
from conftest import REPO
from rulings import check
from test_window import ROWS, RecordingStore, seeded

from retro_island.window import CheckpointError, WindowRefused, window

REQ = "RETRO-WINDOW-CUTOFF"
REFUSAL = "this weekly window is already published"


def _old(tmp_path, series, now, checkpoint_of, checkpoint_until):
    store = tmp_path / "store"
    for key, value in seeded(series, checkpoint_of, checkpoint_until).items():
        (store / key).parent.mkdir(parents=True)
        (store / key).write_text(json.dumps(value), encoding="utf-8")
    store.mkdir(exist_ok=True)
    out = tmp_path / "bundle.json"
    p = subprocess.run(
        [sys.executable, "agents/retro_pipeline.py", "prepare", "--store", str(store), "--series", series, "--no-ledger", "--now", now, "--output", str(out)],
        cwd=REPO, capture_output=True, text=True, check=False,
    )
    if p.returncode == 0:
        return json.dumps(json.loads(out.read_text(encoding="utf-8"))["window"], separators=(",", ":"))
    if p.returncode == 1 and REFUSAL in p.stderr:
        return "refused"
    return f"exit {p.returncode}: {p.stderr.strip().splitlines()[-1]}"  # the last line: a traceback names the checkout's paths


def _new(series, now, held):
    try:
        return json.dumps(window(series, now, RecordingStore(held)), separators=(",", ":"))
    except WindowRefused:
        return "refused"
    except CheckpointError:
        return "raises"


@pytest.mark.parametrize("world, series, now, checkpoint_of, checkpoint_until, expected_since, expected_until, expected_outcome", ROWS)
def test_old_vs_new(request, tmp_path, world, series, now, checkpoint_of, checkpoint_until, expected_since, expected_until, expected_outcome):
    old = _old(tmp_path, series, now, checkpoint_of, checkpoint_until)
    new = _new(series, now, seeded(series, checkpoint_of, checkpoint_until))
    check(REQ, request.node.callspec.id, old, new)
