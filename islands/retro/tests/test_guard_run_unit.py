"""The guard command beside its rows (unlabelled): what it uses when it is handed nothing, its usage errors, the wording a quiet
`prepare` gives a refusal, and its own GET and sender against a stand-in server on the loopback."""

import subprocess

import pytest
from conftest import REPO
from switch_support import Pushgateway, dead_url
from test_guard_run import Stands

from retro_island import guard


def test_handed_nothing_it_starts_the_entry_point_and_probes_with_kubectl(tmp_path, monkeypatch):
    started = []

    def run(argv, **kwargs):
        started.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(guard.subprocess, "run", run)
    assert guard.main(["--stack", "platform", "--work", str(tmp_path)]) == 0
    assert started == [
        ["kubectl", "get", "pods", "-n", "openrouter-operator", "-l", "app=agent-session", "--no-headers"],
        ["bash", str(REPO / "islands" / "retro" / "bin" / "pipeline.sh"), "prepare", "--series", "platform",
         "--output", str(tmp_path / "bundle.json"), "--min-tasks", "8"],
    ]


@pytest.mark.parametrize(
    "argv",
    [
        ["--work", "{work}"],
        ["--stack", "platform"],
        ["--stack", "platform", "--work", "{work}", "--dry-run"],
        ["--stack", "platform", "--work", "{work}", "--series"],
        ["--stack", "platform", "--work", "{work}", "--min-tasks", "-1"],
        ["--stack", "platform", "--work", "{work}", "--min-tasks", "8x"],
        ["--stack", "platform", "--work", "{work}", "--min-tasks", ""],
        ["--stack", "platform", "--work", "{work}/absent"],
        ["--stack", "platform", "--work", ""],
    ],
)
def test_a_usage_error_fails_before_any_probe(argv, tmp_path, capsys):
    stands = Stands()
    assert stands.main([a.format(work=tmp_path) for a in argv]) == 1
    assert capsys.readouterr().err.splitlines()[-1].startswith("GUARD FAILED: ")
    assert stands.probes == stands.starts == []


def test_a_quiet_prepare_leaves_no_refusal_line(tmp_path, capsys):
    stands = Stands(prepare_exit=3, answers=[200])
    stands.said = "GUARD REFUSED: 3 ledger task(s) emitted (< 8) — a quiet week; the window rolls forward\n"
    assert stands.main(["--stack", "platform", "--work", str(tmp_path)]) == 0
    assert capsys.readouterr().err == "guard: 3 ledger task(s) emitted (< 8) — a quiet week; the window rolls forward\n"


def test_a_failed_prepare_keeps_its_own_lines_and_ends_on_the_guards(tmp_path, capsys):
    stands = Stands(prepare_exit=1)
    stands.said = "GUARD REFUSED: 0 ledger tasks"
    assert stands.main(["--stack", "platform", "--work", str(tmp_path)]) == 1
    err = capsys.readouterr().err.splitlines()
    assert err[0] == "GUARD REFUSED: 0 ledger tasks" and err[-1].startswith("GUARD FAILED: ")


def test_its_own_get_and_sender(monkeypatch):
    monkeypatch.setenv("no_proxy", "*")
    for status in (200, 302, 400):
        server = Pushgateway(status)
        try:
            assert guard.http_get(f"{server.url}/api/v1/query", {"query": "max(g) > bool 1"}, 5)[0] == status
            assert guard.http_send("POST", f"{server.url}/metrics", "sample 1\n", 5) == status
            assert server.requests == [("GET", "/api/v1/query?query=max%28g%29+%3E+bool+1", b""), ("POST", "/metrics", b"sample 1\n")]
        finally:
            server.close()
    assert guard.http_get(dead_url(), {}, 5) == (None, None)
    assert guard.http_send("POST", dead_url(), "sample 1\n", 5) is None


@pytest.mark.parametrize(
    "failure, said",
    [
        (subprocess.CompletedProcess([], 1, "", "Error from server (Forbidden):\npods is forbidden\n"),
         "(exit 1): Error from server (Forbidden): pods is forbidden"),
        (FileNotFoundError("no kubectl"), "(exit 1): no kubectl"),
        (subprocess.TimeoutExpired("kubectl", 30), "(exit 1): Command 'kubectl' timed out after 30 seconds"),
    ],
)
def test_a_failed_probe_says_why_beside_the_refusal(failure, said, tmp_path, capsys):
    def run(argv, **kwargs):
        if isinstance(failure, Exception):
            raise failure
        return failure

    assert guard.main(["--stack", "platform", "--work", str(tmp_path)], run=run) == 1
    assert capsys.readouterr().out.splitlines() == [
        f"guard: the probe of openrouter-operator failed {said}",
        "GUARD REFUSED: the ride namespace openrouter-operator is busy, or its probe failed",
    ]


def test_an_unexpected_exception_says_its_type_and_where(tmp_path, capsys):
    def get(url, query, timeout):
        raise KeyError("data")

    stands = Stands()
    assert guard.main(["--stack", "platform", "--guard-expr", "up", "--work", str(tmp_path)], run=stands.run, get=get) == 1
    err = capsys.readouterr().err.splitlines()
    assert err[0] == "Traceback (most recent call last):"
    assert err[-1] == "GUARD FAILED: KeyError: 'data'"
