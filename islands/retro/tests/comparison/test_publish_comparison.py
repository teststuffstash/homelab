"""RETRO-PUBLISH-CHECKPOINT comparison (unlabelled): the old member's `publish(args, store, temp)` (agents/retro_pipeline.py,
imported read-only) beside the component, on every row of the first and `covered` tables. The old member runs over a `Store` of a temporary
`--store` directory holding the row's checkpoint, with the bundle and each report written to a temporary file. It compares
the outcome and the store's keys and values after the run, but `findings.checked_at` of a publication; on the `covered` table, the checkpoint's `covered_at`. A difference needs a rulings.json entry."""

import json
import re
import subprocess
import sys
from argparse import Namespace

import pytest
from conftest import REPO
from rulings import check
from test_publish import (
    COVERED_NAMES,
    COVERED_ROWS,
    NAMES,
    NOW,
    PR,
    REPORT_ROWS,
    ROWS,
    SERIES,
    SINCE,
    UNTIL,
    make_bundle,
    make_covered_bundle,
    make_listed_reports,
    make_reports,
    seed_checkpoint,
    seed_publication,
    snapshot,
)

from retro_island.publish import publish
from retro_island.store import DirStore

REQ = "RETRO-PUBLISH-CHECKPOINT"
WALL_CLOCK = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d+\+00:00")


def _old_module():
    sys.path.insert(0, str(REPO / "agents"))
    try:
        import importlib

        return importlib.import_module("retro_pipeline")
    finally:
        sys.path.remove(str(REPO / "agents"))


def _normal(files):
    out = {}
    for k, v in files.items():
        d = json.loads(v)
        if k.endswith("publication.json"):
            d["findings"].pop("checked_at", None)
        out[k] = d
    # the old member stamps a finding with the wall clock, the new one with `--now`: one word, so a ruling can state it
    return WALL_CLOCK.sub("<the wall clock>", json.dumps(out, sort_keys=True))


@pytest.mark.parametrize(NAMES, ROWS)
def test_old_vs_new(request, tmp_path, world, checkpoint, bundle_series, since, until, bundle_id, reports, outcome, checkpoint_after, report_defects):
    case = request.node.callspec.id
    bundle, given = make_bundle(bundle_series, since, until, bundle_id), make_reports(reports)
    old_root, new_root = tmp_path / "old", tmp_path / "new"
    for root in (old_root, new_root):
        root.mkdir()
        seed_checkpoint(root, checkpoint)
    _compare(case, tmp_path, old_root, new_root, bundle, given)


@pytest.mark.parametrize("row", REPORT_ROWS, ids=[r["id"] for r in REPORT_ROWS])
def test_reports_old_vs_new(tmp_path, row):
    old_root, new_root = tmp_path / "old", tmp_path / "new"
    for root in (old_root, new_root):
        root.mkdir()
        seed_publication(root, row["before"])
    _compare(row["id"], tmp_path, old_root, new_root, make_bundle(SERIES, SINCE, UNTIL, "re-hashes"), make_listed_reports(row["reports"]))


def _compare(case, tmp_path, old_root, new_root, bundle, given):
    old_mod, work = _old_module(), tmp_path / "work"
    work.mkdir()
    (work / "bundle.json").write_text(json.dumps(bundle), encoding="utf-8")
    entries = []
    for i, (model, text) in enumerate(given):
        p = work / f"report-{i}.md"
        p.write_text(text, encoding="utf-8")
        entries.append(f"{model}={p}")
    args = Namespace(series=SERIES, now=NOW, pr=PR, bundle=str(work / "bundle.json"), report=entries)
    try:
        old_mod.publish(args, old_mod.Store(old_root), work)
        old_out = "published"
    except ValueError:
        old_out = "refused"
    except subprocess.CalledProcessError as e:  # the old findings parser runs as a subprocess
        old_out = type(e).__name__
    try:
        publish(SERIES, NOW, DirStore(new_root), bundle=bundle, reports=given, pr=PR)
        new_out = "published"
    except ValueError:
        new_out = "refused"
    check(REQ, case, json.dumps([old_out, _normal(snapshot(old_root))]), json.dumps([new_out, _normal(snapshot(new_root))]))


@pytest.mark.parametrize(COVERED_NAMES, COVERED_ROWS)
def test_covered_at_old_vs_new(request, tmp_path, world, bundle_covered_at, expected_covered_at):
    case = request.node.callspec.id
    old_mod = _old_module()
    bundle, given = make_covered_bundle(bundle_covered_at), make_reports("opus (block)")
    (tmp_path / "bundle.json").write_text(json.dumps(bundle), encoding="utf-8")
    report = tmp_path / "report.md"
    report.write_text(given[0][1], encoding="utf-8")
    args = Namespace(series=SERIES, now=NOW, pr=PR, bundle=str(tmp_path / "bundle.json"), report=[f"{given[0][0]}={report}"])
    old_store = old_mod.Store(tmp_path / "old")
    old_mod.publish(args, old_store, tmp_path)
    new_store = DirStore(tmp_path / "new")
    publish(SERIES, NOW, new_store, bundle=bundle, reports=given, pr=PR)
    key = f"{SERIES}/checkpoint.json"
    check(REQ, case, old_store.get(key)["covered_at"], new_store.get(key)["covered_at"])
