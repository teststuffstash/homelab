"""The live transport of the act's port (unlabelled — proves no requirement row). `gh` itself is never run."""

from __future__ import annotations

import json
import subprocess

import pytest

from retro_island import gh_transport as gt

HEAD = b"HTTP/2.0 200 OK\nContent-Type: application/json; charset=utf-8\r\nX-Github-Request-Id: 1\r\n\r\n"
HEAD201 = b"HTTP/2.0 201 Created\nServer: github.com\r\n\r\n"
HEAD404 = b"HTTP/2.0 404 Not Found\nServer: github.com\r\n\r\n"


def fake(raw: bytes):
    calls: list = []

    def run(argv, stdin):
        calls.append((list(argv), stdin))
        return raw

    return run, calls


def test_get_plain():
    run, calls = fake(HEAD + b'{"state": "open"}')
    assert gt.get("/repos/o/r/issues/7", {}, run) == (200, '{"state": "open"}')
    assert calls == [(["api", "-i", "repos/o/r/issues/7"], None)]


def test_get_query():
    run, calls = fake(HEAD + b"{}")
    q = {"q": 'repo:o/r is:issue in:body "retro-finding:rf-0000000000000000"', "per_page": "100"}
    gt.get("/search/issues", q, run)
    assert calls == [
        (
            [
                "api",
                "-i",
                "search/issues?q=repo%3Ao%2Fr+is%3Aissue+in%3Abody+%22retro-finding%3Arf-0000000000000000%22&per_page=100",
            ],
            None,
        )
    ]


def test_send():
    body = b'{"html_url": "https://github.com/o/r/issues/3"}'
    run, calls = fake(HEAD201 + body)
    payload = {"title": "a finding", "body": "téxt", "labels": ["task/build"]}
    assert gt.send("/repos/o/r/issues", payload, run) == (201, body.decode())
    assert len(calls) == 1
    argv, stdin = calls[0]
    assert argv == ["api", "-i", "--method", "POST", "repos/o/r/issues", "--input", "-"]
    assert json.loads(stdin.decode("utf-8")) == payload


def test_patch():
    run, calls = fake(HEAD + b"{}")
    assert gt.patch("/repos/o/r/pulls/7", {"body": "téxt"}, run) == (200, "{}")
    ((argv, stdin),) = calls
    assert argv == ["api", "-i", "--method", "PATCH", "repos/o/r/pulls/7", "--input", "-"]
    assert json.loads(stdin.decode("utf-8")) == {"body": "téxt"}


def test_get_404():
    run, _ = fake(HEAD404 + b'{"message":"Not Found"}')
    assert gt.get("/repos/o/r/issues/0", {}, run) == (404, '{"message":"Not Found"}')


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"gh: connection refused\n",
        b"HTTP/2.0 200 OK\nServer: github.com\r\n",
        HEAD + b"\xff",
    ],
    ids=["nothing", "no-status-line", "no-blank-line", "not-utf-8"],
)
def test_no_answer(raw):
    run, _ = fake(raw)
    assert gt.get("/repos/o/r/issues/7", {}, run) == (None, None)
    assert gt.send("/repos/o/r/issues/7/labels", {"labels": ["agent-fix"]}, run) == (None, None)


@pytest.mark.parametrize(
    "err",
    [OSError("no gh"), subprocess.TimeoutExpired("gh", 120)],
    ids=["gh-missing", "gh-timeout"],
)
def test_gh_raises(monkeypatch, err):
    def boom(*a, **k):
        raise err

    monkeypatch.setattr(subprocess, "run", boom)
    assert gt._gh(["api", "-i", "repos/o/r/issues/7"], None) == b""


def test_gh_call(monkeypatch):
    seen: list = []

    def fake_run(*args, **kwargs):
        seen.append((args, kwargs))
        return subprocess.CompletedProcess(args[0], 1, stdout=b"out", stderr=b"err")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert gt._gh(["api", "-i", "repos/o/r/issues/7"], b"in") == b"out"
    assert seen == [
        (
            (["gh", "api", "-i", "repos/o/r/issues/7"],),
            {"input": b"in", "capture_output": True, "check": False, "timeout": 120},
        )
    ]
