"""RETRO-RECONCILE-RUN comparison (unlabelled): the old command, `python3 agents/retro_pipeline.py reconcile --store <directory>`
(read-only, with a stand-in `gh` that answers as the row's `issue` cell says), and the new one on every row of the page's table.
Compared per row: the exit code, whether `findings.json` was written, and the cells `findings?`, `dispositions?`, `occurrences?`,
`work?`, `defects?` and `reads?`. Left out, because the old command differs on every run: stdout, the stderr texts, `first_seen_at`,
both `checked_at` and `reason`. A difference needs a rulings.json entry."""

import json
import os
import subprocess

import pytest
from conftest import REPO
from rulings import check, check_known
from test_reconcile_run import NOW, ROWS, cells_of, lay_out, run

REQ = "RETRO-RECONCILE-RUN"
ANSWER = json.dumps({"state": "open", "updated_at": "2026-12-20T00:00:00Z", "labels": [], "title": "t", "body": "text"})
GH = """#!/bin/sh
echo "$*" >> "$GH_LOG"
[ "$GH_ISSUE" = open ] || exit 1
printf '%s' "$GH_ANSWER"
"""


def describe(code, root, before, reads):
    path = root / "platform" / "findings.json"
    written = path.exists() and path.read_bytes() != before
    parts = [f"exit {code}", f"written {written}"]
    if written:
        parts += [f"{k} {v}" for k, v in cells_of(json.loads(path.read_text())).items()]
    return "; ".join(parts + [f"reads {reads}"])


def old_run(tmp_path, publications, held, decisions, issue):
    root = tmp_path / "store"
    lay_out(root, publications, held, decisions)
    path = root / "platform" / "findings.json"
    before = path.read_bytes() if path.exists() else None
    bindir = tmp_path / "bin"
    bindir.mkdir()
    gh = bindir / "gh"
    gh.write_text(GH)
    gh.chmod(0o755)
    log = tmp_path / "gh.log"
    log.touch()
    env = dict(os.environ, PATH=f"{bindir}{os.pathsep}{os.environ['PATH']}", GH_LOG=str(log), GH_ISSUE="open" if issue == "open" else "none", GH_ANSWER=ANSWER)
    p = subprocess.run(["python3", "agents/retro_pipeline.py", "reconcile", "--series", "platform", "--store", str(root), "--now", NOW], cwd=REPO, env=env, capture_output=True, text=True, check=False)
    return describe(p.returncode, root, before, len(log.read_text().splitlines()))


@pytest.mark.parametrize("row", ROWS, ids=[r[0] for r in ROWS])
def test_reconcile_run(tmp_path, capsys, row):
    description, _world, publications, held, decisions, issue = row[:6]
    old = old_run(tmp_path / "old", publications, held, decisions, issue)
    code, _out, _err, root, before, reads = run(tmp_path / "new", capsys, publications, held, decisions, issue)
    check(REQ, description, old, describe(code, root, before.get("platform/findings.json"), len(reads)))


def test_rulings_name_rows():
    check_known(REQ, {r[0] for r in ROWS})
