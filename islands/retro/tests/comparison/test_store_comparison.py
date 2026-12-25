"""RETRO-STORE-READ comparison (unlabelled): the old member's `Store` (agents/retro_pipeline.py, loaded read-only,
its `s5cmd` run replaced as each row says) and the new stores on every row of the `get`/`put` and `ledger()` tables, and on a value
each store wrote to a directory and the other reads. A difference needs a rulings.json entry."""

import importlib.util
import json
import subprocess
import sys

import pytest
from conftest import REPO
from rulings import check
from test_store import BUCKET, BUCKET_ROWS, DEFAULT, DIR_ROWS, LEDGER_DIR_ROWS, LEDGER_ROWS, lines

from retro_island.store import BucketStore, DirStore, StoreError

REQ = "RETRO-STORE-READ"
STAND_INS = {
    "AGENT_TS_BUCKET": BUCKET,
    "AGENT_TS_ENDPOINT": "http://garage.invalid:3900",
    "AGENT_TS_READER_ID": "stand-in-reader-id",
    "AGENT_TS_READER_SECRET": "stand-in-reader-secret",
    "AGENT_TS_WRITER_ID": "stand-in-writer-id",
    "AGENT_TS_WRITER_SECRET": "stand-in-writer-secret",
}


def _call(store, call, key, value):
    return lambda: store.get(key, DEFAULT) if call == "get" else store.put(key, json.loads(value))


def _old():
    path = str(REPO / "agents")
    sys.path.insert(0, path)
    try:
        spec = importlib.util.spec_from_file_location("old_retro_pipeline", REPO / "agents" / "retro_pipeline.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.path.remove(path)
    return mod


@pytest.fixture
def stand_ins(monkeypatch):
    for k, v in STAND_INS.items():
        monkeypatch.setenv(k, v)


def _verdict(call):
    try:
        got = call()
    except (StoreError, subprocess.CalledProcessError, OSError, ValueError):  # what the old member raises on its run or parse
        return "raises"
    return "written" if got is None else json.dumps(got) if got != DEFAULT else "the default"


def _old_bucket(call, key, value, exit, stdout, stderr):
    """(command, key used, result) of the old Store whose `s5cmd` run answers the row's exit and streams."""
    old = _old()
    seen = []

    def run(*args, env=None, **kw):
        assert args[:3] == ("s5cmd", "--endpoint-url", STAND_INS["AGENT_TS_ENDPOINT"])
        rest = list(args[3:])
        if rest[0] == "cp":
            rest[1] = "<file>"
        used = "reader" if env["AWS_ACCESS_KEY_ID"] == STAND_INS["AGENT_TS_READER_ID"] else "writer"
        seen.append((" ".join(rest), used))
        if exit == "none":
            raise FileNotFoundError("s5cmd")
        if int(exit) != 0:
            raise subprocess.CalledProcessError(int(exit), list(args), "", "" if stderr == "—" else stderr)
        return "" if stdout == "—" else stdout

    old.run = run
    store = old.Store()
    result = _verdict(_call(store, call, key, value))
    return COMMANDS_OF(seen), result


def COMMANDS_OF(seen):
    return " / ".join(f"{c} ({k})" for c, k in seen)


@pytest.mark.parametrize("world, call, key, value, exit, stdout, stderr, expected_command, expected_key_used, expected_result", BUCKET_ROWS)
def test_bucket_store(stand_ins, world, call, key, value, exit, stdout, stderr, expected_command, expected_key_used, expected_result):
    old_runs, old_result = _old_bucket(call, key, value, exit, stdout, stderr)
    seen = []

    def run(args, key_used):
        if args[0] == "cp":
            args = [args[0], "<file>", *args[2:]]
        seen.append((" ".join(args), key_used))
        if exit == "none":
            return None
        return int(exit), "" if stdout == "—" else stdout, "" if stderr == "—" else stderr

    store = BucketStore(BUCKET, run)
    new_result = _verdict(_call(store, call, key, value))
    description = next(r.id for r in BUCKET_ROWS if r.values == (world, call, key, value, exit, stdout, stderr, expected_command, expected_key_used, expected_result))
    check(REQ, description, f"{old_runs}; {old_result}", f"{COMMANDS_OF(seen)}; {new_result}")


def _after(path, held):
    if not path.exists():
        return "—"
    text = path.read_text()
    try:
        return json.dumps(json.loads(text))
    except ValueError:
        return "not json" if text == held else f"text {text!r}"


@pytest.mark.parametrize("world, held, call, key, value, expected_result, expected_holds", DIR_ROWS)
def test_dir_store(tmp_path, stand_ins, world, held, call, key, value, expected_result, expected_holds):
    description = next(r.id for r in DIR_ROWS if r.values == (world, held, call, key, value, expected_result, expected_holds))
    answers = []
    for name, make in (("old", lambda root: _old().Store(local=root)), ("new", DirStore)):
        root = tmp_path / name
        (root / "platform").mkdir(parents=True)
        if held != "—":
            (root / "platform" / "checkpoint.json").write_text(held)
        result = _verdict(_call(make(root), call, key, value))
        answers.append(f"{result}; holds {_after(root / key, held)}")
    check(REQ, description, *answers)


def _ledger_verdict(store):
    try:
        return json.dumps(store.ledger())
    except (StoreError, subprocess.CalledProcessError, OSError, ValueError):
        return "raises"


@pytest.mark.parametrize("world, exit, stdout, stderr, expected_command, expected_key_used, expected_rows", LEDGER_ROWS)
def test_bucket_ledger(request, stand_ins, world, exit, stdout, stderr, expected_command, expected_key_used, expected_rows):
    old, seen_old, seen_new = _old(), [], []

    def old_run(*args, env=None, **kw):
        used = "reader" if env["AWS_ACCESS_KEY_ID"] == STAND_INS["AGENT_TS_READER_ID"] else "writer"
        seen_old.append((" ".join(args[3:]), used))
        if exit == "none":
            raise FileNotFoundError("s5cmd")
        if int(exit) != 0:
            raise subprocess.CalledProcessError(int(exit), list(args), "", "" if stderr == "—" else stderr)
        return lines(stdout)

    def new_run(args, key_used):
        seen_new.append((" ".join(args), key_used))
        if exit == "none":
            return None
        return int(exit), lines(stdout), "" if stderr == "—" else stderr

    old.run = old_run
    old_result, new_result = _ledger_verdict(old.Store()), _ledger_verdict(BucketStore(BUCKET, new_run))
    check(REQ, request.node.callspec.id, f"{COMMANDS_OF(seen_old)}; {old_result}", f"{COMMANDS_OF(seen_new)}; {new_result}")


@pytest.mark.parametrize("world, held, expected_rows", LEDGER_DIR_ROWS)
def test_dir_ledger(request, tmp_path, stand_ins, world, held, expected_rows):
    if held != "—":
        (tmp_path / "_ledger.jsonl").write_text(lines(held), encoding="utf-8")
    check(REQ, request.node.callspec.id, _ledger_verdict(_old().Store(local=tmp_path)), _ledger_verdict(DirStore(tmp_path)))


VALUES = [{"until": "2026-12-14T00:00:00Z"}, {"a": [1, 2, {"b": None}], "t": "é\n"}, [], "text", 7]


@pytest.mark.parametrize("value", VALUES, ids=[json.dumps(v) for v in VALUES])
def test_a_value_the_other_wrote(tmp_path, stand_ins, value):
    key = "platform/runs/20261214T000000Z/bundle.json"
    old_root, new_root = tmp_path / "old", tmp_path / "new"
    _old().Store(local=old_root).put(key, value)
    DirStore(new_root).put(key, value)
    new_reads_old = DirStore(old_root).get(key, DEFAULT)
    old_reads_new = _old().Store(local=new_root).get(key, DEFAULT)
    check(REQ, "a value the old member wrote reads in the new store", json.dumps(value), json.dumps(new_reads_old))
    check(REQ, "a value the new store wrote reads in the old member", json.dumps(value), json.dumps(old_reads_new))
