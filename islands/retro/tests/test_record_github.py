"""The GitHub recorder and the github-refs world (unlabelled — proves no requirement row)."""

from __future__ import annotations

import json
import re

import pytest

from retro_island import record_github as rg
from retro_island import worlds

HEAD = b"HTTP/2.0 200 OK\nContent-Type: application/json; charset=utf-8\r\nX-Github-Request-Id: 1\r\n\r\n"
NOW = "2026-01-02T03:04:05Z"
REPO = ("api", "repos/o/r")


def fake(answers: dict, repo=(0, b'{"private": false}')):
    calls: list = []
    table = {REPO: repo, **answers}

    def run(argv):
        calls.append(list(argv))
        return table.get(tuple(argv), (1, b""))

    return run, calls


def test_split_answer():
    assert rg.split_answer(HEAD + b'{"number": 7}') == (200, b'{"number": 7}')
    assert rg.split_answer(b"HTTP/2.0 404 Not Found\nServer: github.com\r\n\r\n{}") == (404, b"{}")
    assert rg.split_answer(HEAD + b"a\r\n\r\nb") == (200, b"a\r\n\r\nb")


@pytest.mark.parametrize(
    "raw",
    [b"", b'{"number": 7}', b"HTTP/2.0 200 OK\nServer: github.com\r\n", b"gh: Not Found\r\n\r\n{}"],
    ids=["empty", "no-head", "no-blank-line", "not-a-status-line"],
)
def test_split_answer_refuses(raw):
    with pytest.raises(rg.Refused):
        rg.split_answer(raw)


def test_record_issue():
    run, calls = fake({("api", "-i", "repos/o/r/issues/7"): (0, HEAD + b'{"number": 7}')})
    got = rg.record("/repos/o/r/issues/7", run, NOW, "t")
    assert got == {
        "surface": "github",
        "request": {"method": "GET", "path": "/repos/o/r/issues/7", "query": {}},
        "recorded_at": NOW,
        "recorded_by": "t",
        "status": 200,
        "body": '{"number": 7}',
    }
    assert list(got) == ["surface", "request", "recorded_at", "recorded_by", "status", "body"]
    assert calls == [["api", "repos/o/r"], ["api", "-i", "repos/o/r/issues/7"]]


def test_record_404_is_an_answer():
    run, _ = fake(
        {("api", "-i", "repos/o/r/pulls/8"): (1, b'HTTP/2.0 404 Not Found\nServer: github.com\r\n\r\n{"message":"Not Found"}')}
    )
    got = rg.record("/repos/o/r/pulls/8", run, NOW, "t")
    assert got["status"] == 404 and got["body"] == '{"message":"Not Found"}'
    assert worlds.parse(json.dumps(got))


@pytest.mark.parametrize(
    "path",
    [
        "repos/o/r/issues/7",
        "/repos/o/r/issues/7/comments",
        "/repos/o/r/issues/7?per_page=1",
        "/repos/o/r/commits/7",
        "/repos/o/issues/7",
        "/repos/o/r/issues/x",
    ],
)
def test_bad_path_refused_without_a_call(path):
    run, calls = fake({})
    with pytest.raises(rg.Refused):
        rg.record(path, run, NOW, "t")
    assert calls == []


@pytest.mark.parametrize(
    "repo",
    [(0, b'{"private": true}'), (0, b"{}"), (0, b"nope"), (1, b"")],
    ids=["private", "no-key", "not-json", "failed"],
)
def test_repo_not_public_refused(repo):
    run, calls = fake({}, repo=repo)
    with pytest.raises(rg.Refused):
        rg.record("/repos/o/r/issues/7", run, NOW, "t")
    assert calls == [["api", "repos/o/r"]]


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param((0, b""), id="empty"),
        pytest.param((0, b'{"number": 7}'), id="no-head"),
        pytest.param((0, HEAD + b'{"body": "ghp_' + b"A" * 20 + b'"}'), id="token"),
        pytest.param((0, HEAD + b"\xff"), id="not-utf8"),
    ],
)
def test_bad_read_refused(answer):
    run, calls = fake({("api", "-i", "repos/o/r/issues/7"): answer})
    with pytest.raises(rg.Refused):
        rg.record("/repos/o/r/issues/7", run, NOW, "t")
    assert len(calls) == 2


def test_main(tmp_path, capsys):
    run, _ = fake({("api", "-i", "repos/o/r/issues/7"): (0, HEAD + b'{"number": 7}')})
    out = tmp_path / "w" / "e.json"
    args = ["--path", "/repos/o/r/issues/7", "--out", str(out), "--recorded-by", "t"]
    assert rg.main(args, run) == 0
    assert capsys.readouterr().out == "recorded e.json: 200\n"
    e = worlds.load_path(out)
    assert (e.surface, e.status, e.body, e.request.query) == ("github", 200, '{"number": 7}', {})
    text = out.read_text(encoding="utf-8")
    assert text == json.dumps(json.loads(text), indent=2, ensure_ascii=False) + "\n"
    assert rg.main(args, run) == 2
    assert capsys.readouterr().err == f"REFUSED: the entry exists: {out}\n"
    assert out.read_text(encoding="utf-8") == text
    other = tmp_path / "w" / "q.json"
    assert rg.main(["--path", "/repos/o/q/issues/7", "--out", str(other), "--recorded-by", "t"], run) == 2
    assert not other.exists()


R = "/repos/teststuffstash/homelab"
WANT = {
    "issue-open": (R + "/issues/3730", 200),
    "issue-closed": (R + "/issues/3429", 200),
    "pr-merged": (R + "/pulls/3337", 200),
    "missing": (R + "/issues/0", 404),
    "down": (R + "/issues/3730", None),
}


def test_world_entries():
    assert sorted(p.stem for p in (worlds.WORLDS / "github-refs").glob("*.json")) == sorted(WANT)


@pytest.mark.parametrize("name", sorted(WANT))
def test_world_entry(name):
    e = worlds.load("github-refs", name)
    assert (e.surface, e.request.method, e.request.query) == ("github", "GET", {})
    assert (e.request.path, e.status) == WANT[name]
    assert (e.body is None) == (name == "down")
    if e.body is not None:
        assert isinstance(json.loads(e.body), dict)
        assert re.search(r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_", e.body) is None


def _body(name):
    return json.loads(worlds.load("github-refs", name).body)


def test_world_says():
    o, c, m, x = (_body(n) for n in ("issue-open", "issue-closed", "pr-merged", "missing"))
    assert (o["number"], o["state"], "pull_request" in o) == (3730, "open", False)
    assert (c["number"], c["state"], c["state_reason"], c["closed_at"], "pull_request" in c) == (
        3429, "closed", "completed", "2026-11-29T21:16:49Z", False)
    assert (m["number"], m["state"], m["merged"], m["merged_at"]) == (3337, "closed", True, "2026-11-15T20:28:47Z")
    assert x["message"] == "Not Found"
