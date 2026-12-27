"""RETRO-STORE-READ (specs/pipeline.md) — no world. One case per row of the page's two tables: every input is a cell
of the row or a constant its legend names. The bucket store is given the `s5cmd` run the row's cells describe; nothing
here runs `s5cmd` or reaches the bucket."""

import json

import allure
import pytest
from conftest import rule

from retro_island.store import BucketStore, DirStore, StoreError

pytestmark = rule("RETRO-STORE-READ")

DEFAULT = "first run"
BUCKET = "agent-transcripts"
OBJECT = f"s3://{BUCKET}/_retro/platform/checkpoint.json"
COMMANDS = {"cat": f"cat {OBJECT}", "cp": f"cp <file> {OBJECT}"}
CHECKPOINT = '{"until": "2026-12-14T00:00:00Z"}'

BUCKET_ROWS = [
    pytest.param("—", "get", "platform/checkpoint.json", "—", "0", "{\"until\": \"2026-12-14T00:00:00Z\"}", "—", COMMANDS["cat"], "reader", "{\"until\": \"2026-12-14T00:00:00Z\"}", id="a held key reads its value"),
    pytest.param("—", "get", "platform/checkpoint.json", "—", "1", "—", "ERROR \"cat s3://agent-transcripts/_retro/platform/checkpoint.json\": given object s3://agent-transcripts/_retro/platform/checkpoint.json not found", COMMANDS["cat"], "reader", "the default", id="an absent key is a first run"),
    pytest.param("—", "get", "platform/checkpoint.json", "—", "1", "—", "NoSuchKey", COMMANDS["cat"], "reader", "the default", id="an absent key spelled `NoSuchKey` is a first run"),
    pytest.param("—", "get", "platform/checkpoint.json", "—", "1", "—", "The specified key does not exist.", COMMANDS["cat"], "reader", "the default", id="an absent key spelled by its message is a first run"),
    pytest.param("—", "get", "platform/checkpoint.json", "—", "1", "—", "AccessDenied", COMMANDS["cat"], "reader", "raises", id="⚖ an unreadable bucket never resets state"),
    pytest.param("—", "get", "platform/checkpoint.json", "—", "0", "not json", "—", COMMANDS["cat"], "reader", "raises", id="⚖ a held value that is not JSON raises"),
    pytest.param("—", "get", "platform/checkpoint.json", "—", "none", "—", "—", COMMANDS["cat"], "reader", "raises", id="⚖ a run with no answer raises"),
    pytest.param("—", "put", "platform/checkpoint.json", "{\"until\": \"2026-12-14T00:00:00Z\"}", "0", "—", "—", COMMANDS["cp"], "writer", "written", id="a write goes through the writer key"),
    pytest.param("—", "put", "platform/checkpoint.json", "{\"until\": \"2026-12-14T00:00:00Z\"}", "1", "—", "AccessDenied", COMMANDS["cp"], "writer", "raises", id="a failed write raises"),
]

DIR_ROWS = [
    pytest.param("—", "—", "get", "platform/checkpoint.json", "—", "the default", "—", id="an absent file is a first run"),
    pytest.param("—", "{\"until\": \"2026-12-14T00:00:00Z\"}", "get", "platform/checkpoint.json", "—", "{\"until\": \"2026-12-14T00:00:00Z\"}", "{\"until\": \"2026-12-14T00:00:00Z\"}", id="a held file reads its value"),
    pytest.param("—", "not json", "get", "platform/checkpoint.json", "—", "raises", "not json", id="⚖ a file that is not JSON raises"),
    pytest.param("—", "—", "put", "platform/checkpoint.json", "{\"until\": \"2026-12-14T00:00:00Z\"}", "written", "{\"until\": \"2026-12-14T00:00:00Z\"}", id="a write is held under its key"),
    pytest.param("—", "{\"until\": \"2026-12-07T00:00:00Z\", \"run_id\": \"r12\"}", "put", "platform/checkpoint.json", "{\"until\": \"2026-12-14T00:00:00Z\"}", "written", "{\"until\": \"2026-12-14T00:00:00Z\"}", id="a write replaces the held value whole"),
    pytest.param("—", "—", "put", "platform/runs/20261214T000000Z/bundle.json", "{\"series\": \"platform\"}", "written", "{\"series\": \"platform\"}", id="a write makes the directories its key names"),
]


def outcome(call, expected_result):
    """Run `call` (a zero-argument lambda) and check it against the row's `result?` cell."""
    if expected_result == "raises":
        with pytest.raises(StoreError):
            call()
        return
    got = call()
    if expected_result == "the default":
        assert got == DEFAULT
    elif expected_result == "written":
        assert got is None
    else:
        assert got == json.loads(expected_result)


@pytest.mark.parametrize("world, call, key, value, exit, stdout, stderr, expected_command, expected_key_used, expected_result", BUCKET_ROWS)
def test_bucket_store(world, call, key, value, exit, stdout, stderr, expected_command, expected_key_used, expected_result):
    allure.dynamic.parameter("world", world)
    runs = []

    def run(args, key_used):
        file_holds = None
        if args[0] == "cp":
            with open(args[1], encoding="utf-8") as f:
                file_holds = json.load(f)
            args = [args[0], "<file>", *args[2:]]
        runs.append((" ".join(args), key_used, file_holds))
        if exit == "none":
            return None
        return int(exit), "" if stdout == "—" else stdout, "" if stderr == "—" else stderr

    store = BucketStore(BUCKET, run)
    if call == "get":
        outcome(lambda: store.get(key, DEFAULT), expected_result)
    else:
        outcome(lambda: store.put(key, json.loads(value)), expected_result)
        assert runs[0][2] == json.loads(value)
    assert [(c, k) for c, k, _ in runs] == [(expected_command, expected_key_used)]


@pytest.mark.parametrize("world, held, call, key, value, expected_result, expected_holds", DIR_ROWS)
def test_dir_store(tmp_path, world, held, call, key, value, expected_result, expected_holds):
    allure.dynamic.parameter("world", world)
    path = tmp_path / "platform" / "checkpoint.json"
    if held != "—":
        path.parent.mkdir(parents=True)
        path.write_text(held, encoding="utf-8")
    store = DirStore(tmp_path)
    if call == "get":
        outcome(lambda: store.get(key, DEFAULT), expected_result)
    else:
        outcome(lambda: store.put(key, json.loads(value)), expected_result)
    after = tmp_path / key
    if expected_holds == "—":
        assert not after.exists()
    elif expected_holds == "not json":
        assert after.read_text(encoding="utf-8") == "not json"
    else:
        assert json.loads(after.read_text(encoding="utf-8")) == json.loads(expected_holds)


LIST = f"ls s3://{BUCKET}/_retro/platform/runs/*/publication.json"
PLATFORM = ["platform/runs/20261214T000000Z/publication.json", "platform/runs/20261221T000000Z/publication.json"]
LISTING = "2026/12/21 05:47:08             88607  20261221T000000Z/publication.json\n2026/12/14 05:40:56             61828  20261214T000000Z/publication.json"

LIST_ROWS = [
    pytest.param("—", "0", LISTING, "—", LIST, "reader", PLATFORM, id="the publications of a series are listed in order"),
    pytest.param("—", "1", "—", f'ERROR "{LIST}": no object found', LIST, "reader", [], id="a series with no publication"),
    pytest.param("—", "1", "—", "AccessDenied", LIST, "reader", "raises", id="⚖ a list the bucket refuses is never an empty one"),
    pytest.param("—", "none", "—", "—", LIST, "reader", "raises", id="⚖ a list with no answer raises"),
    pytest.param("—", "1", "—", "NoSuchKey", LIST, "reader", "raises", id="⚖ a list that answers `NoSuchKey` is never an empty one"),
]

LIST_DIR_ROWS = [
    pytest.param("—", PLATFORM[::-1] + ["feedback-triage/runs/20261214T000000Z/publication.json"], PLATFORM, id="a directory lists its publications in order"),
    pytest.param("—", ["platform/runs/20261221T000000Z/bundle.json"], [], id="a run that was not published is not listed"),
]


@pytest.mark.parametrize("world, exit, stdout, stderr, expected_command, expected_key_used, expected_publications", LIST_ROWS)
def test_bucket_publications(world, exit, stdout, stderr, expected_command, expected_key_used, expected_publications):
    allure.dynamic.parameter("world", world)
    runs = []

    def run(args, key_used):
        runs.append((" ".join(args), key_used))
        if exit == "none":
            return None
        return int(exit), "" if stdout == "—" else stdout, "" if stderr == "—" else stderr

    store = BucketStore(BUCKET, run)
    if expected_publications == "raises":
        with pytest.raises(StoreError):
            store.publications("platform")
    else:
        assert store.publications("platform") == expected_publications
    assert runs == [(expected_command, expected_key_used)]


@pytest.mark.parametrize("world, held, expected_publications", LIST_DIR_ROWS)
def test_dir_publications(tmp_path, world, held, expected_publications):
    allure.dynamic.parameter("world", world)
    for key in held:
        (tmp_path / key).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / key).write_text("{}", encoding="utf-8")
    assert DirStore(tmp_path).publications("platform") == expected_publications


CHECKPOINTS_LIST = f"ls s3://{BUCKET}/_retro/*/checkpoint.json"
BOTH = "feedback-triage/checkpoint.json, platform/checkpoint.json"
CHECKPOINT_LISTING = "2026/12/21 05:47:08               237  platform/checkpoint.json / 2026/12/23 05:06:24               241  feedback-triage/checkpoint.json"

CHECKPOINT_ROWS = [
    pytest.param("—", "0", CHECKPOINT_LISTING, "—", CHECKPOINTS_LIST, "reader", BOTH, id="the checkpoints of all series are listed in order"),
    pytest.param("—", "1", "—", f'ERROR "{CHECKPOINTS_LIST}": no object found', CHECKPOINTS_LIST, "reader", "none", id="no series has published"),
    pytest.param("—", "1", "—", "AccessDenied", CHECKPOINTS_LIST, "reader", "raises", id="⚖ a checkpoint list the bucket refuses is never an empty one"),
    pytest.param("—", "none", "—", "—", CHECKPOINTS_LIST, "reader", "raises", id="⚖ a checkpoint list with no answer raises"),
]

CHECKPOINT_DIR_ROWS = [
    pytest.param("—", "platform/checkpoint.json, feedback-triage/checkpoint.json, platform/runs/20261221T000000Z/bundle.json", BOTH, id="a directory lists the checkpoints of all series in order"),
    pytest.param("—", "platform/runs/20261221T000000Z/bundle.json", "none", id="a series that has not published is not listed"),
]


@pytest.mark.parametrize("world, exit, stdout, stderr, expected_command, expected_key_used, expected_checkpoints", CHECKPOINT_ROWS)
def test_bucket_checkpoints(world, exit, stdout, stderr, expected_command, expected_key_used, expected_checkpoints):
    allure.dynamic.parameter("world", world)
    runs = []

    def run(args, key_used):
        runs.append((" ".join(args), key_used))
        if exit == "none":
            return None
        return int(exit), "" if stdout == "—" else stdout.replace(" / ", "\n"), "" if stderr == "—" else stderr

    store = BucketStore(BUCKET, run)
    if expected_checkpoints == "raises":
        with pytest.raises(StoreError):
            store.checkpoints()
    else:
        assert (", ".join(store.checkpoints()) or "none") == expected_checkpoints
    assert runs == [(expected_command, expected_key_used)]


@pytest.mark.parametrize("world, held, expected_checkpoints", CHECKPOINT_DIR_ROWS)
def test_dir_checkpoints(tmp_path, world, held, expected_checkpoints):
    allure.dynamic.parameter("world", world)
    for key in held.split(", "):
        (tmp_path / key).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / key).write_text("{}", encoding="utf-8")
    assert (", ".join(DirStore(tmp_path).checkpoints()) or "none") == expected_checkpoints



LEDGER = f"cat s3://{BUCKET}/_ledger.jsonl"
TWO_LINES = '{"key": "homelab#1"} / {"key": "homelab#2"}'
TWO_KEYS = "homelab#1, homelab#2"

LEDGER_ROWS = [
    pytest.param("—", "0", TWO_LINES, "—", LEDGER, "reader", TWO_KEYS, id="the ledger is read from beside the series' keys"),
    pytest.param("—", "1", "—", f'ERROR "{LEDGER}": given object s3://{BUCKET}/_ledger.jsonl not found', LEDGER, "reader", "none", id="⚖ a ledger the bucket does not hold has no rows"),
    pytest.param("—", "1", "—", "AccessDenied", LEDGER, "reader", "raises", id="a ledger the bucket refuses raises"),
    pytest.param("—", "0", '{"key": "homelab#1"} / not json', "—", LEDGER, "reader", "raises", id="⚖ a ledger line that is not JSON raises"),
    pytest.param("—", "none", "—", "—", LEDGER, "reader", "raises", id="⚖ a ledger read with no answer raises"),
]

LEDGER_DIR_ROWS = [
    pytest.param("—", '{"key": "homelab#1"} / (blank) / {"key": "homelab#2"}', TWO_KEYS, id="a directory's ledger is read, a blank line is no row"),
    pytest.param("—", "—", "none", id="⚖ a directory with no ledger has no rows"),
    pytest.param("—", '{"key": "homelab#1"} / not json', "raises", id="⚖ a directory's ledger line that is not JSON raises"),
]


def lines(cell):
    """The text of a `stdout` or `held` cell: its lines, separated by ` / `, `(blank)` being an empty one."""
    return "" if cell == "—" else "".join(("" if line == "(blank)" else line) + "\n" for line in cell.split(" / "))


def check_rows(store, expected_rows):
    if expected_rows == "raises":
        with pytest.raises(StoreError):
            store.ledger()
    else:
        assert (", ".join(row["key"] for row in store.ledger()) or "none") == expected_rows


@pytest.mark.parametrize("world, exit, stdout, stderr, expected_command, expected_key_used, expected_rows", LEDGER_ROWS)
def test_bucket_ledger(world, exit, stdout, stderr, expected_command, expected_key_used, expected_rows):
    allure.dynamic.parameter("world", world)
    runs = []

    def run(args, key_used):
        runs.append((" ".join(args), key_used))
        if exit == "none":
            return None
        return int(exit), lines(stdout), "" if stderr == "—" else stderr

    check_rows(BucketStore(BUCKET, run), expected_rows)
    assert runs == [(expected_command, expected_key_used)]


@pytest.mark.parametrize("world, held, expected_rows", LEDGER_DIR_ROWS)
def test_dir_ledger(tmp_path, world, held, expected_rows):
    allure.dynamic.parameter("world", world)
    if held != "—":
        (tmp_path / "_ledger.jsonl").write_text(lines(held), encoding="utf-8")
    check_rows(DirStore(tmp_path), expected_rows)
