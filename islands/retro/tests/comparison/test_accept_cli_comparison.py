"""RETRO-ACCEPT-QUEUE comparison (unlabelled): the old command, `python3 agents/retro_pipeline.py accept --store <directory> …`
(read-only), and the new one on the fourteen rows of the sixth table whose run reads nothing of GitHub; exit code and stdout.
A difference needs a rulings.json entry."""

import subprocess

import pytest
from conftest import REPO
from rulings import check
from test_accept_cli import ROWS, prepare, run

REQ = "RETRO-ACCEPT-QUEUE"
NO_GITHUB = {
    "a refusal before the plan prints no plan",
    "a finding state that is not JSON ends the command",
    "a decisions file that is not JSON ends the command",
    "`accept` without `--decisions` is a usage error",
    "a series that is not lower-case is a usage error",
    "a decisions file that holds no object ends the command",
    "a machine block the parser refuses ends the command",
    "a finding state that holds a list ends the command",
    "a finding that holds no `related_work` ends the command",
    "a finding state that holds `null` ends the command",
    "a `related_work` that is no list ends the command",
    "a finding whose `id` is no text ends the command",
    "stored decisions that are no object end the command",
    "stored receipts that are no object end the command",
}
CASES = [r for r in ROWS if r[0].removeprefix("⚖ ") in NO_GITHUB]


def old_run(tmp_path, state, given, args):
    argv, _ = prepare(tmp_path, state, given, args)
    p = subprocess.run(["python3", "agents/retro_pipeline.py", *argv], cwd=REPO, capture_output=True, text=True, check=False)
    return f"exit {p.returncode}; stdout {p.stdout!r}"


@pytest.mark.parametrize("row", CASES, ids=[r[0] for r in CASES])
def test_accept_cli(tmp_path, capsys, row):
    description, _world, state, given, args, github = row[:6]
    old = old_run(tmp_path / "old", state, given, args)
    code, out, _err, _files = run(tmp_path / "new", capsys, state, given, args, github)
    check(REQ, description, old, f"exit {code}; stdout {out!r}")
