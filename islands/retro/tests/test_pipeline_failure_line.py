"""The failure line of every action of `retro_island.pipeline` is one line, whatever text the failure holds. A bucket
store's failure holds the `s5cmd` run's stderr, which ends in a newline and may span lines; the rows of the pages run
over a directory store, whose failures are one line. The `s5cmd` run is replaced: nothing reaches the bucket."""

import json

import pytest
from test_publish import BLOCK, NOW, PR, SINCE, UNTIL, make_bundle

from retro_island import store
from retro_island.pipeline import main

FAILED = "retro pipeline failed: "
STDERR = 'ERROR "cat": AccessDenied\n\tstatus code: 403\n'

ARGUMENTS = {
    "accept": ["--decisions", "decisions.json"],
    "collect": ["--repo", "o/r"],
    "prepare": ["--no-ledger", "--output", "out.json"],
    "publish": ["--bundle", "b.json", "--report", "opus=opus.md", "--pr", PR],
    "reconcile": [],
}


def unreached(*args):
    raise AssertionError("GitHub or the claims are reached")


@pytest.mark.parametrize("action", ARGUMENTS)
def test_failure_line_is_one_line(tmp_path, capsys, monkeypatch, action):
    monkeypatch.setattr(store, "live_run", lambda args, key: (1, "", STDERR))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "decisions.json").write_text("{}", encoding="utf-8")
    (tmp_path / "b.json").write_text(json.dumps(make_bundle("platform", SINCE, UNTIL, "re-hashes")), encoding="utf-8")
    (tmp_path / "opus.md").write_text("# opus\n" + BLOCK, encoding="utf-8")

    code = main([action, *ARGUMENTS[action], "--now", NOW], unreached, unreached, claims=unreached)
    out, err = capsys.readouterr()

    assert code == 1
    assert out == ""
    last = err.splitlines()[-1]
    assert last.startswith(FAILED)
    assert 'ERROR "cat": AccessDenied status code: 403' in last
