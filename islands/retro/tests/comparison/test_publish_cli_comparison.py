"""RETRO-PUBLISH-CHECKPOINT command comparison (unlabelled): the old command, `python3 agents/retro_pipeline.py publish … --store <directory>`
(read-only), and the new one on every row of the second table; exit code, stdout, and the store's files after the run.
A difference needs a rulings.json entry."""

import json
import os
import subprocess

import pytest
from conftest import REPO
from rulings import check
from test_publish import snapshot
from test_publish_cli import ROWS, prepare, run

REQ = "RETRO-PUBLISH-CHECKPOINT"


def _normal(files):
    out = {}
    for k, v in files.items():
        d = json.loads(v)
        if k.endswith("publication.json"):
            d["findings"].pop("checked_at", None)
        out[k] = d
    return json.dumps(out, sort_keys=True)


def old_run(tmp_path, arguments, bundle_file, report_files):
    work, store, argv = prepare(tmp_path, arguments, bundle_file, report_files)
    p = subprocess.run(["python3", str(REPO / "agents" / "retro_pipeline.py"), "publish", *argv], cwd=work, capture_output=True, text=True, check=False, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    return f"exit {p.returncode}; stdout {p.stdout!r}; store {_normal(snapshot(store))}"


@pytest.mark.parametrize("row", ROWS, ids=[r[0] for r in ROWS])
def test_publish_cli(tmp_path, capsys, row):
    description, _world, arguments, bundle_file, report_files = row[:5]
    old = old_run(tmp_path / "old", arguments, bundle_file, report_files)
    code, out, _err, store = run(tmp_path / "new", capsys, arguments, bundle_file, report_files)
    check(REQ, description, old, f"exit {code}; stdout {out!r}; store {_normal(snapshot(store))}")
