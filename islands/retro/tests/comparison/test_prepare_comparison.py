"""RETRO-BUNDLE-FROZEN comparison (unlabelled): the old member's `prepare(args, store, temp)` (agents/retro_pipeline.py,
imported read-only) beside the component, on every row of the table. The old member reads the committed reports and
the commit from the tree above its own file, so it runs from a scratch copy of `agents/` beside a `docs/agents/retros/`
that holds the row's reports, in a fresh git repository with one commit. A difference needs a rulings.json entry."""

import importlib.util
import json
import shutil
import subprocess
import sys
from argparse import Namespace

import pytest
from conftest import REPO
from rulings import check
from test_prepare import NAMES, NOW, ROWS, START, decode, seed

from retro_island.prepare import prepare
from retro_island.store import DirStore
from retro_island.window import WindowRefused

REQ = "RETRO-BUNDLE-FROZEN"
SKIP = ("source_revision", "bundle_id")


def _load(path, name):
    sys.path.insert(0, str(path.parent))
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.path.remove(str(path.parent))
    return mod


def _seed(root, series, state, is_held, findings, ledger):
    seed(root, series, state[0], state[1], is_held, findings)
    (root / "_ledger.jsonl").write_text(json.dumps(START) + "\n" if ledger else "", encoding="utf-8")


def _scratch(tmp_path, reports):
    tree = tmp_path / "tree"
    shutil.copytree(REPO / "agents", tree / "agents", ignore=shutil.ignore_patterns("__pycache__", ".git"))
    (tree / "docs" / "agents" / "retros").mkdir(parents=True)
    for name in reports:
        (tree / "docs" / "agents" / "retros" / name).write_text("x\n", encoding="utf-8")
    for cmd in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "scratch"]):
        subprocess.run(["git", *cmd], cwd=tree, check=True, capture_output=True)
    return tree


@pytest.mark.parametrize(NAMES, ROWS)
def test_old_vs_new(request, tmp_path, world, series, checkpoint, activity_until, held, no_ledger, ledger, reports, prior_findings, outcome, storage_key, run_id, guard, task_count, previous_finding_ids, previous_findings_total):
    case = request.node.callspec.id
    cp, state, is_held, nolg, rows, findings, names = decode(checkpoint, activity_until, held, no_ledger, ledger, reports, prior_findings)
    old_store, new_store = tmp_path / "old", tmp_path / "new"
    for root in (old_store, new_store):
        root.mkdir()
        _seed(root, series, (cp, state), is_held, findings, bool(rows))
    tree = _scratch(tmp_path, names)
    pipeline = _load(tree / "agents" / "retro_pipeline.py", "old_retro_pipeline")
    activity = _load(REPO / "agents" / "retro_activity.py", "old_retro_activity")
    args = Namespace(series=series, now=NOW, min_tasks=0, no_ledger=nolg, output=str(tmp_path / "out.json"))
    work = tmp_path / "work"
    work.mkdir()

    def sample(state, window, covered_at):
        return activity.bundle(state, window["since"], window["until"], keep=40, covered_at=covered_at)

    try:
        pipeline.prepare(args, pipeline.Store(old_store), work)
        old_bundle = json.loads((old_store / series / "runs" / "20260928T000000Z" / "bundle.json").read_text(encoding="utf-8"))
        old_out = "bundle"
    except ValueError:
        old_bundle, old_out = None, "refused"
    except KeyError as e:
        old_bundle, old_out = None, f"KeyError: {e}"
    try:
        new_bundle = prepare(series, NOW, DirStore(new_store), sample=sample, ledger=lambda: rows, reports=names, revision="x", no_ledger=nolg)
        new_out = "bundle"
    except (WindowRefused, ValueError):
        new_bundle, new_out = None, "refused"

    def strip(b):
        return None if b is None else {k: v for k, v in b.items() if k not in SKIP}

    check(REQ, case, json.dumps([old_out, strip(old_bundle)], sort_keys=True), json.dumps([new_out, strip(new_bundle)], sort_keys=True))
