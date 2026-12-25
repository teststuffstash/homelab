"""RETRO-BUNDLE-FROZEN command comparison (unlabelled): the old command, `python3 agents/retro_pipeline.py prepare … --store <directory>`
(read-only), and the new one on every row of the page's second table. Compared per row: the exit code, stdout, the kind of
stderr, the output file and the store's files. A bundle's `bundle_id` hashes the checkout's commit, so it is compared as
"re-hashes"; every field of a bundle but `schema_version` and `bundle_id` is compared whole. A difference needs a
rulings.json entry."""

import hashlib
import json
import os
import subprocess

import pytest
from conftest import REPO
from rulings import check, check_known
from test_prepare import ROWS as FUNCTION_ROWS
from test_prepare_cli import ROWS, lay_out, main, snapshot

REQ = "RETRO-BUNDLE-FROZEN"


def _error(err):
    lines = err.splitlines()
    if not lines:
        return "—"
    if lines[0].startswith("usage: "):
        return "usage"
    if lines[-1].startswith("retro pipeline failed: "):
        return "failed"
    head, found, _ = lines[0].partition("ledger task(s)")
    return head + found if found else "other"


def describe(code, out, err, output, store, before):
    """(what the run shows, its bundle without the two fields described in words)."""
    after = snapshot(store)
    added = sorted(k for k in after if k not in before)
    changed = sorted(k for k in before if after.get(k) != before[k])
    bundle, shown = None, "none"
    if output.exists():
        bundle = json.loads(output.read_text(encoding="utf-8"))
        rest = {k: v for k, v in bundle.items() if k != "bundle_id"}
        held_id = bundle.get("bundle_id")  # a held value may have none
        hashes = held_id == hashlib.sha256(json.dumps(rest, sort_keys=True).encode()).hexdigest()
        shown = f"schema_version {bundle.get('schema_version', 'none')}, bundle_id {'none' if held_id is None else 're-hashes' if hashes else 'as held'}"
        out = out if held_id is None else out.replace(held_id, "<its bundle_id>")
        bundle = {k: v for k, v in bundle.items() if k not in ("schema_version", "bundle_id")}
    text = f"exit {code}; stdout {out.strip() or '—'}; stderr {_error(err)}; output {shown}; added {', '.join(added) or 'none'}; changed {', '.join(changed) or 'none'}"
    return text, bundle


@pytest.mark.parametrize("row", ROWS, ids=[r[0] for r in ROWS])
def test_prepare_cli(tmp_path, capsys, row):
    description, _world, arguments, checkpoint, activity_until, held, ledger = row[:7]

    store, output, argv = lay_out(tmp_path / "old", arguments, checkpoint, activity_until, held, ledger)
    before = snapshot(store)
    p = subprocess.run(["python3", str(REPO / "agents" / "retro_pipeline.py"), "prepare", *argv], cwd=REPO, capture_output=True, text=True, check=False, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    old, old_bundle = describe(p.returncode, p.stdout, p.stderr, output, store, before)

    store, output, argv = lay_out(tmp_path / "new", arguments, checkpoint, activity_until, held, ledger)
    before = snapshot(store)
    code = main(["prepare", *argv])
    out, err = capsys.readouterr()
    new, new_bundle = describe(code, out, err, output, store, before)

    if old_bundle is not None and new_bundle is not None:  # one bundle alone shows in the `output` of the two texts
        assert old_bundle == new_bundle
    check(REQ, description, old, new)


def test_rulings_name_rows():
    check_known(REQ, {r[0] for r in ROWS} | {r.id for r in FUNCTION_ROWS})
