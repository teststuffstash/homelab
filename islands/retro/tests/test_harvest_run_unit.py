"""Unlabelled (no table row names these): what the command uses when it is handed nothing, its Pushgateway sender, and the
usage errors. No case reaches GitHub or the Pushgateway, and none starts the real entry point."""

import json
import subprocess

import pytest
from conftest import ISLAND, REPO
from harvest_run_world import Repo, isolate_git, pull, reporting_log
from switch_support import Pushgateway, dead_url

from retro_island import harvest


@pytest.fixture(autouse=True)
def _own_git(monkeypatch):
    isolate_git(monkeypatch)


def arguments(tmp, checkout) -> list[str]:
    (tmp / "bundle.json").write_text(json.dumps({"prepared_at": "2026-12-21T05:00:41Z", "run_id": "r17"}))
    (tmp / "log-a").write_text(reporting_log("claude", "claude/opus"))
    return ["--stack", "platform", "--harness-a", "claude", "--bundle", str(tmp / "bundle.json"), "--log-a", str(tmp / "log-a"),
            "--checkout", str(checkout)]


def test_handed_nothing(tmp_path, monkeypatch):
    repo = Repo(tmp_path)
    checkout = repo.clone()
    real_run, started, asked, sent = subprocess.run, [], [], []

    def run(argv, *args, **kwargs):
        if argv[0] == "git":
            return real_run(argv, *args, **kwargs)
        if argv[0] == "gh":
            asked.append(argv)
            created = argv[3] == "--method"
            body = json.dumps(pull("teststuffstash/homelab", 9) if created else [])
            head = "201 Created" if created else "200 OK"
            return subprocess.CompletedProcess(argv, 0, stdout=f"HTTP/2.0 {head}\r\n\r\n{body}".encode(), stderr=b"")
        started.append(argv)
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(harvest, "push_request", lambda *request: sent.append(request) or 200)
    assert harvest.main(arguments(tmp_path, checkout)) == 0
    (argv,) = started
    assert argv[:3] == ["bash", f"{REPO}/islands/retro/bin/pipeline.sh", "publish"]
    assert (ISLAND / "bin" / "pipeline.sh").is_file()
    assert [a[:3] for a in asked] == [["gh", "api", "-i"]] * 3
    assert [(m, t) for m, _u, _b, t in sent] == [("POST", 10)]


@pytest.mark.parametrize("answer", [200, 302, 400, 500])
def test_the_sender_answers_the_status(answer, monkeypatch):
    monkeypatch.setenv("no_proxy", "*")
    gateway = Pushgateway(answer)
    try:
        assert harvest.push_request("POST", f"{gateway.url}/metrics/job/x", "a 1\n", 10) == answer
        assert gateway.requests == [("POST", "/metrics/job/x", b"a 1\n")]
    finally:
        gateway.close()


def test_the_sender_has_no_answer(monkeypatch):
    monkeypatch.setenv("no_proxy", "*")
    assert harvest.push_request("POST", dead_url(), "a 1\n", 10) is None


@pytest.mark.parametrize(
    "change",
    [
        lambda a: a + ["--nope"],
        lambda a: a + ["--series"],
        lambda a: a[2:],
        lambda a: a[:2] + a[4:],
        lambda a: a[:4] + a[6:],
        lambda a: a[:-2],
        lambda a: a + ["--report", "r"],
    ],
    ids=["unknown", "no-value", "no-stack", "no-harness-a", "no-bundle", "no-checkout", "abbreviated"],
)
def test_usage(change, tmp_path, capsys):
    assert harvest.main(change(arguments(tmp_path, tmp_path / "absent"))) == 2


@pytest.mark.parametrize("bundle", ["[]", "{}", "not json"])
def test_a_bad_bundle_or_checkout_fails(bundle, tmp_path, capsys):
    argv = arguments(tmp_path, tmp_path / "absent")
    assert harvest.main(argv) == 1  # no clone
    (tmp_path / "bundle.json").write_text(bundle)
    assert harvest.main(argv) == 1
    assert all(line.startswith("HARVEST FAILED: ") for line in capsys.readouterr().err.splitlines())
