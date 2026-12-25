"""What no row of RETRO-CELL-RUN reads (unlabelled): the command's defaults, the tee of a running hand-off and its process
group, the committed templates, the served model of a fallback log and the usage errors."""

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from cell_run_world import ESTIMATE, README, RETROS, Checkout, Start, excerpt
from conftest import ISLAND, REPO

from retro_island import cell
from retro_island.harvest_name import served_model


def bundle(tmp: Path, size: int = 0, run_id: str = "r18") -> str:
    value = {"run_id": run_id, "pad": ""}
    value["pad"] = "x" * max(0, size - len(json.dumps(value)))
    (tmp / "bundle.json").write_text(json.dumps(value))
    return str(tmp / "bundle.json")


class Seen:
    """Stands in for `subprocess.Popen`: records each start and starts nothing."""

    def __init__(self) -> None:
        self.starts: list[Start] = []

    def __call__(self, argv, env, **_kwargs):
        self.starts.append(Start(list(argv), env))
        return _Ended()


class _Ended:
    returncode = 0

    class stdout:
        @staticmethod
        def read1(_n):
            return b""

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


def handed_nothing(monkeypatch, argv: list[str]) -> Start:
    """One run of `main` with no root and no env; the real launcher is never started."""
    seen = Seen()
    monkeypatch.setattr(cell.subprocess, "Popen", seen)
    cell.main(argv)
    (start,) = seen.starts
    return start


def committed_excerpts() -> str:
    out = ""
    for name in (README, ESTIMATE):
        lines = (REPO / name).read_text(encoding="utf-8").split("\n")[:60]
        out += excerpt(Path(name).name, "".join(line + "\n" for line in lines))
    return out


def test_handed_nothing_it_starts_the_launcher_of_its_own_checkout(tmp_path, monkeypatch):
    start = handed_nothing(monkeypatch, ["--stack", "platform", "--cell", "claude", "--bundle", bundle(tmp_path), "--log", str(tmp_path / "l")])
    assert cell.ROOT == REPO
    assert start.argv[:3] == ["bash", str(REPO / "agents" / "agent-session.sh"), "openrouter-operator"]
    assert committed_excerpts() in start.brief  # the harness sources of the same checkout
    assert start.brief.startswith("# Retro brief — platform stack agent loop (r18)")  # and its template
    assert {k: v for k, v in start.env.items() if not k.startswith("AGENT_")} == {
        k: v for k, v in os.environ.items() if not k.startswith("AGENT_")
    }


def test_handed_nothing_it_counts_over_the_committed_reports(tmp_path, monkeypatch):
    report = tmp_path / "report.md"
    report.write_text("x\n" * 20)
    start = handed_nothing(monkeypatch, ["--stack", "platform", "--cell", "goose", "--review", str(report), "--log", str(tmp_path / "l")])
    numbers = [int(p.name.split("-platform-r")[1].split("-")[0]) for p in (REPO / RETROS).glob("*-platform-r[0-9]*-*.md")]
    assert start.argv[start.argv.index("--task") + 1] == f"retro-r{max(numbers) + 1}-xrev"


@pytest.mark.parametrize("review", [False, True], ids=["BRIEF", "CROSS-REVIEW"])
@pytest.mark.parametrize("series", ["platform", "feedback-triage"], ids=["own series", "named series"])
def test_the_committed_templates_leave_no_placeholder(tmp_path, monkeypatch, review, series):
    (tmp_path / "report.md").write_text("x\n" * 20)
    argv = ["--stack", "platform", "--series", series, "--cell", "claude", "--bundle", bundle(tmp_path, 60000), "--log", str(tmp_path / "l")]
    argv += ["--review", str(tmp_path / "report.md")] if review else []
    start = handed_nothing(monkeypatch, argv)
    assert os.path.getsize(tmp_path / "bundle.json") == 60000
    assert "{{" not in start.brief.replace("x" * 100, "")
    assert len(start.ride.encode("utf-8")) < cell.CEILING_BYTES


def test_a_fallback_log_names_the_model_the_harvest_reads(tmp_path):
    checkout = Checkout(tmp_path)
    checkout.hand_off(1, 75, "gateway admission refused rc=2 — old-proxy fallback")  # no newline at its end
    checkout.hand_off(2, 0, "BEGIN-RETRO-REPORT\n" + "x\n" * 20 + "END-RETRO-REPORT")
    log = tmp_path / "ride.log"
    assert checkout.run(["--stack", "platform", "--cell", "claude", "--bundle", bundle(tmp_path), "--log", str(log)]) == 0
    assert served_model(log.read_text(encoding="utf-8")) == "opus"


def test_lines_reach_stdout_while_the_hand_off_runs_in_the_commands_group(tmp_path):
    checkout = Checkout(tmp_path)
    go = tmp_path / "go"
    # The hand-off prints its group, waits for the test to have read that line, then ends.
    (checkout.root / "agents" / "agent-session.sh").write_text(
        'echo "group $(ps -o pgid= $$ 2>/dev/null || cut -d" " -f5 /proc/$$/stat)"\n'
        f'for _ in $(seq 600); do [ -e "{go}" ] && exit 0; sleep 0.05; done\nexit 9\n'
    )
    argv = ["--stack", "platform", "--cell", "claude", "--bundle", bundle(tmp_path), "--log", str(tmp_path / "ride.log")]
    script = "import sys\nfrom pathlib import Path\nfrom retro_island.cell import main\nmain(sys.argv[2:], root=Path(sys.argv[1]))"
    env = checkout.env(PYTHONPATH=str(ISLAND / "src"))
    with subprocess.Popen(
        [sys.executable, "-c", script, str(checkout.root), *argv], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True
    ) as command:
        watchdog = threading.Timer(60, command.kill)
        watchdog.start()
        try:
            assert command.stdout.readline().startswith("→ platform r18 cell claude".encode())
            said = command.stdout.readline().decode().split()
            assert command.poll() is None and not go.exists()
            assert said == ["group", str(command.pid)]  # the command leads its group, so a signal to it reaches both
        finally:
            go.touch()
            command.communicate()
            watchdog.cancel()


USAGE = {
    "an unknown argument": ["--stack", "platform", "--cell", "claude", "--bundle", "b", "--nope"],
    "an abbreviated argument": ["--stack", "platform", "--cell", "claude", "--bund", "b"],
    "an argument without its value": ["--stack", "platform", "--cell", "claude", "--bundle"],
    "no --stack": ["--cell", "claude", "--bundle", "b"],
    "no --cell": ["--stack", "platform", "--bundle", "b"],
    "neither --bundle nor --review": ["--stack", "platform", "--cell", "claude"],
    "a named series' cross-review without --bundle": ["--stack", "oracle", "--series", "t", "--cell", "claude", "--review", "r"],
    "a cell with an empty model": ["--stack", "platform", "--cell", "claude:", "--bundle", "b"],
    "a series of other characters": ["--stack", "oracle", "--series", "A_b", "--cell", "claude", "--bundle", "b"],
    "a --deep-dive-k of zero": ["--stack", "platform", "--cell", "claude", "--bundle", "b", "--deep-dive-k", "0"],
    "a --deep-dive-k that is no number": ["--stack", "platform", "--cell", "claude", "--bundle", "b", "--deep-dive-k", "3.5"],
}


@pytest.mark.parametrize("argv", USAGE.values(), ids=USAGE)
def test_a_usage_error_leaves_the_log_alone(tmp_path, capsys, argv):
    checkout = Checkout(tmp_path)
    log = tmp_path / "ride.log"
    log.write_text("earlier\n")
    assert checkout.run(["--log", str(log), *argv]) == 2
    assert capsys.readouterr().err.splitlines()[-1].startswith("CELL REFUSED: ")
    assert log.read_text() == "earlier\n" and checkout.starts() == []


def test_a_run_without_log_is_a_usage_error(tmp_path, capsys):
    assert Checkout(tmp_path).run(["--stack", "platform", "--cell", "claude", "--bundle", "b"]) == 2
    assert capsys.readouterr().err.startswith("CELL REFUSED: ")
