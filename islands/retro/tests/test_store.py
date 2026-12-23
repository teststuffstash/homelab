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
