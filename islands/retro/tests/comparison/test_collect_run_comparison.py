"""RETRO-COLLECT-RUN comparison (unlabelled): the old command, `python3 agents/retro_pipeline.py collect --repo o/r … --store <directory>`
(read-only, with a stand-in `gh`), and the new one on every row of the page's first table. Compared per row: the exit code, stdout,
and the cells `since?`, `collected_until?`, `events?` and `error?`. Left out: the failure's text and `observed_at`, which the old
command stamps from its own clock. A `no answer` is a `gh` that ends non-zero with a text the old member does not retry, so that it
waits no real time. A difference needs a rulings.json entry."""

import json
import os
import subprocess
from urllib.parse import parse_qsl

import pytest
from conftest import REPO
from rulings import check, check_known
from test_collect_run import FAILED, ROWS, lay_out, main, no_claims, snapshot

REQ = "RETRO-COLLECT-RUN"
GH = """#!/bin/sh
echo "$2" >> "$GH_LOG"
if [ "$GH_ANSWERS" != empty ]; then echo "no answer" >&2; exit 1; fi
printf '[]'
"""


def describe(code, out, err, root, before, endpoints):
    since = [q["since"] for q in (dict(parse_qsl(e.partition("?")[2])) for e in endpoints) if "since" in q]
    error = any(line.startswith(FAILED) for line in err.splitlines())
    parts = [f"exit {code}", f"stdout {out.strip() or '—'}", f"since {since[0] if since else '—'}"]
    if snapshot(root) == before:
        parts += ["collected_until —", "events —"]
    else:
        state = json.loads((root / "activity.json").read_text(encoding="utf-8"))
        names = sorted((e["id"].rsplit(":", 1)[1] for e in state["events"]), reverse=True)
        parts += [f"collected_until {state['collected_until']}", f"events {', '.join(names) or 'none'}"]
    return "; ".join(parts + [f"error {error}"])


def old_run(tmp_path, held, checkpoints, answers, now):
    root = tmp_path / "store"
    lay_out(root, held, checkpoints)
    before = snapshot(root)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    gh = bindir / "gh"
    gh.write_text(GH)
    gh.chmod(0o755)
    log = tmp_path / "gh.log"
    log.touch()
    env = dict(os.environ, PATH=f"{bindir}{os.pathsep}{os.environ['PATH']}", GH_LOG=str(log), GH_ANSWERS=answers, PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run(["python3", "agents/retro_pipeline.py", "collect", "--repo", "o/r", "--store", str(root), "--now", now], cwd=REPO, env=env, capture_output=True, text=True, check=False)
    return describe(p.returncode, p.stdout, p.stderr, root, before, log.read_text().splitlines())


def new_run(tmp_path, capsys, held, checkpoints, answers, now):
    root = tmp_path / "store"
    lay_out(root, held, checkpoints)
    before = snapshot(root)
    endpoints = []

    def get(path, query):
        endpoints.append(path + "?" + "&".join(f"{k}={v}" for k, v in query.items()))
        return (200, "[]") if answers == "empty" else (None, None)

    code = main(["collect", "--repo", "o/r", "--store", str(root), "--now", now], get, claims=no_claims, wait=lambda seconds: None)
    out, err = capsys.readouterr()
    return describe(code, out, err, root, before, endpoints)


@pytest.mark.parametrize("row", ROWS, ids=[r[0] for r in ROWS])
def test_collect_run(tmp_path, capsys, row):
    description, _world, held, checkpoints, answers, now = row[:6]
    old = old_run(tmp_path / "old", held, checkpoints, answers, now)
    check(REQ, description, old, new_run(tmp_path / "new", capsys, held, checkpoints, answers, now))


def test_rulings_name_rows():
    check_known(REQ, {r[0] for r in ROWS})
