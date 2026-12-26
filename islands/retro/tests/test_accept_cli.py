"""RETRO-ACCEPT-QUEUE (specs/findings.md) — no world. One case per row of the page's sixth table: every input
is a cell of the row or a constant its legend names, and the one call is `main` of the command. GitHub is the
two callables the command is given; the parser is the checkout's `agents/issue_body.py`."""

import json

import allure
import pytest
from conftest import rule
from test_accept_entry import BODY, IDS, LETTER, decisions_of

from retro_island.pipeline import main

pytestmark = rule("RETRO-ACCEPT-QUEUE")

NOW = "2026-12-22T05:00:00Z"
HEADERS = "world, state, given, args, github, expected_stdout, expected_stderr, expected_exit, expected_files"
FAILED = "retro pipeline failed: "
REFUSAL = "decision IDs must name existing findings"

ROWS = [
    ("the plan is printed and nothing is written", "—", "a, b", "a canonical", "accept --decisions", "answers", "a queue, b skip", "—", 0, "none"),
    ("with `--apply` the run is recorded", "—", "a, b", "a canonical", "accept --decisions --apply", "answers", "a queue, b skip", "—", 0, "decisions, acceptance"),
    ("a refusal before the plan prints no plan", "—", "a, b", "c canonical", "accept --decisions", "answers", "—", f"`{REFUSAL}`", 1, "none"),
    ("⚖ a refusal after the plan leaves the plan on stdout", "—", "a, b", "a canonical, b new work", "accept --decisions --apply", "answers", "a queue, b create-and-queue", "`new findings require a --batch or origin_issue before filing`", 1, "none"),
    ("⚖ an unsent write ends the command without a plan", "—", "a, b", "a canonical", "accept --decisions --apply", "labels answer 500", "—", "the failure's text", 1, "decisions"),
    ("⚖ a finding state that is not JSON ends the command", "—", "not json", "a canonical", "accept --decisions", "answers", "—", "a store failure", 1, "none"),
    ("a decisions file that is not JSON ends the command", "—", "a, b", "not json", "accept --decisions", "answers", "—", "the failure's text", 1, "none"),
    ("`accept` without `--decisions` is a usage error", "—", "a, b", "—", "accept", "answers", "—", "usage", 2, "none"),
    ("a series that is not lower-case is a usage error", "—", "a, b", "a canonical", "accept --series Platform --decisions", "answers", "—", "usage", 2, "none"),
    ("⚖ a decisions file that holds no object ends the command", "—", "a, b", "a list", "accept --decisions", "answers", "—", "the failure's text", 1, "none"),
    ("⚖ a machine block the parser refuses ends the command", "—", "a, b", "b refused block", "accept --decisions", "answers", "—", "the failure's text", 1, "none"),
    ("⚖ a finding state that holds a list ends the command", "—", "a list", "a canonical", "accept --decisions", "answers", "—", "a store failure", 1, "none"),
    ("⚖ a finding that holds no `related_work` ends the command", "—", "a without related_work, b", "a canonical", "accept --decisions", "answers", "—", "a store failure", 1, "none"),
    ("⚖ a finding state that holds `null` ends the command", "—", "null", "a canonical", "accept --decisions", "answers", "—", "a store failure", 1, "none"),
    ("⚖ a `related_work` that is no list ends the command", "—", "a with related_work null, b", "a canonical", "accept --decisions", "answers", "—", "a store failure", 1, "none"),
    ("⚖ a finding whose `id` is no text ends the command", "—", "a, b with id a list", "a canonical", "accept --decisions", "answers", "—", "a store failure", 1, "none"),
    ("⚖ stored decisions that are no object end the command", "—", "a, b and decisions 1", "a canonical", "accept --decisions", "answers", "—", "a store failure", 1, "none"),
    ("⚖ stored receipts that are no object end the command", "—", "a, b and receipts 1", "a canonical", "accept --decisions", "answers", "—", "a store failure", 1, "none"),
]


def issue_answer():
    return json.dumps({"state": "open", "labels": [], "title": "a finding", "body": BODY})


def gh(github):
    def get(path, query):
        assert path in {f"/repos/o/r/issues/{n}" for n in (2, 4, 6)}, f"unexpected GET {path}"
        return 200, issue_answer()

    def send(path, payload):
        if path.endswith("/labels") and github == "labels answer 500":
            return 500, None
        return 200, "[]"

    return get, send


def held(state):
    """{file name: its text} for a `state` cell."""
    texts = {"not json": "not json", "a list": "[]", "null": "null"}
    if state in texts:
        return {"findings.json": texts[state]}
    a, b = ({"id": IDS[c], "related_work": []} for c in "ab")
    extra = {}
    if state == "a without related_work, b":
        del a["related_work"]
    elif state == "a with related_work null, b":
        a["related_work"] = None
    elif state == "a, b with id a list":
        b["id"] = [1]
    elif state == "a, b and decisions 1":
        extra = {"decisions.json": "1"}
    elif state == "a, b and receipts 1":
        extra = {"acceptance-receipts.json": "1"}
    else:
        assert state == "a, b", state
    return {"findings.json": json.dumps({"schema_version": 1, "findings": [a, b]}), **extra}


def prepare(tmp_path, state, given, args):
    """The store directory and decisions file of a row, and the argv of its run."""
    platform = tmp_path / "store" / "platform"
    platform.mkdir(parents=True)
    for name, text in held(state).items():
        (platform / name).write_text(text)
    argv = args.split()
    if given != "—":
        file = tmp_path / "decisions.json"
        texts = {"not json": "not json", "a list": "[]"}
        file.write_text(texts[given] if given in texts else json.dumps(decisions_of(given)))
        argv.insert(argv.index("--decisions") + 1, str(file))
    return argv + ["--store", str(tmp_path / "store"), "--now", NOW], platform


def run(tmp_path, capsys, state, given, args, github):
    argv, platform = prepare(tmp_path, state, given, args)
    get, send = gh(github)
    code = main(argv, get, send)
    out, err = capsys.readouterr()
    before = held(state)
    files = sorted(p.name for p in platform.iterdir() if p.name not in before or p.read_text() != before[p.name])
    return code, out, err, files


@pytest.mark.parametrize(HEADERS, [pytest.param(*row[1:], id=row[0]) for row in ROWS])
def test_accept_cli(tmp_path, capsys, world, state, given, args, github, expected_stdout, expected_stderr, expected_exit, expected_files):
    allure.dynamic.parameter("world", world)
    code, out, err, files = run(tmp_path, capsys, state, given, args, github)
    assert code == expected_exit
    plan = "—" if out == "" else ", ".join(LETTER[e["id"]] + " " + e["action"] for e in json.loads(out))
    assert plan == expected_stdout
    lines = err.splitlines()
    if expected_stderr == "—":
        assert lines == []
    elif expected_stderr == "usage":
        assert any(ln.startswith("usage:") for ln in lines) and not any(ln.startswith(FAILED) for ln in lines)
    elif expected_stderr == "the failure's text":
        assert len(lines) == 1 and lines[0].startswith(FAILED) and len(lines[0]) > len(FAILED)
    elif expected_stderr == "a store failure":
        assert len(lines) == 1 and lines[0].startswith(FAILED) and len(lines[0]) > len(FAILED) and lines[0] != FAILED + REFUSAL
    else:
        assert lines == [FAILED + expected_stderr.strip("`")]
    written = [{"decisions.json": "decisions", "acceptance.json": "acceptance"}[f] for f in files]
    assert set(written) == (set() if expected_files == "none" else set(expected_files.split(", ")))
