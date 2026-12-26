"""The live `run` of the bucket store (unlabelled — proves no requirement row). `s5cmd` itself is never run:
the subprocess is replaced."""

import subprocess

import pytest

from retro_island import store as st

ENV = {
    "AGENT_TS_ENDPOINT": "http://garage.invalid:3900",
    "AGENT_TS_READER_ID": "reader-id",
    "AGENT_TS_READER_SECRET": "reader-secret",
    "AGENT_TS_WRITER_ID": "writer-id",
    "AGENT_TS_WRITER_SECRET": "writer-secret",
}


@pytest.fixture(autouse=True)
def env(monkeypatch):
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)


def test_run_command_and_keys(monkeypatch):
    calls = []

    def fake(argv, **kw):
        calls.append((argv, kw))
        return subprocess.CompletedProcess(argv, 0, stdout="{}", stderr="")

    monkeypatch.setattr(st.subprocess, "run", fake)
    assert st.live_run(["cat", "s3://b/_retro/k"], "reader") == (0, "{}", "")
    assert st.live_run(["cp", "f", "s3://b/_retro/k"], "writer") == (0, "{}", "")
    (a1, k1), (a2, k2) = calls
    assert a1 == ["s5cmd", "--endpoint-url", ENV["AGENT_TS_ENDPOINT"], "cat", "s3://b/_retro/k"]
    assert a2[:3] == ["s5cmd", "--endpoint-url", ENV["AGENT_TS_ENDPOINT"]]
    assert (k1["env"]["AWS_ACCESS_KEY_ID"], k1["env"]["AWS_SECRET_ACCESS_KEY"], k1["env"]["AWS_REGION"]) == ("reader-id", "reader-secret", "garage")
    assert (k2["env"]["AWS_ACCESS_KEY_ID"], k2["env"]["AWS_SECRET_ACCESS_KEY"]) == ("writer-id", "writer-secret")
    assert k1["timeout"] == 120


@pytest.mark.parametrize("failure", [subprocess.TimeoutExpired("s5cmd", 120), FileNotFoundError("s5cmd")], ids=["timeout", "cannot start"])
def test_run_with_no_answer_raises(monkeypatch, failure):
    def fake(argv, **kw):
        raise failure

    monkeypatch.setattr(st.subprocess, "run", fake)
    assert st.live_run(["cat", "x"], "reader") is None
    bucket = st.BucketStore("agent-transcripts")
    with pytest.raises(st.StoreError):
        bucket.get("platform/checkpoint.json", "d")
    with pytest.raises(st.StoreError):
        bucket.put("platform/checkpoint.json", {"a": 1})
