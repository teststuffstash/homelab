"""RETRO-GUARD-RUN (specs/guard.md) — world prom-instant where a row names it. One case per row of the page's table, its cells
read from the page: the command's `main` with the row's arguments; the probe, the entry point, the GET, the sender, the wait
and the clock are stand-ins."""

import json
import subprocess

import allure
import pytest
from conftest import SPECS, rule
from switch_support import rows
from test_harvest_name import thread

from retro_island import worlds
from retro_island.guard import main

pytestmark = rule("RETRO-GUARD-RUN")

PAGE = SPECS / "guard.md"
RUNS = rows("What does a run of the guard do?", PAGE)
SCHEMA = json.loads((SPECS / "guard.schema.json").read_text(encoding="utf-8"))
QUERY = SCHEMA["$defs"]["guard_query"]["properties"]
E = "max(g) > bool 604800"
RUNNING = "agent-homelab-issue-1-r1   1/1   Running   0     5m\n"
NAMESPACE = {"platform": "openrouter-operator", "oracle": "oracle-fleet"}
PUSH_URL = "http://prometheus-pushgateway.monitoring.svc.cluster.local:9091/metrics/job/platform-retro/series/{}/outcome/quiet"
FROZEN = b"frozen by the stand-in\n"


class Stands:
    """What one run of the command is handed, and what was asked of each."""

    def __init__(self, probe: str = "idle", prepare_exit: int | None = 0, answers=(), entry=None, frozen: bytes | None = FROZEN) -> None:
        self.probe, self.prepare_exit, self.answers, self.entry, self.frozen = probe, prepare_exit, list(answers), entry, frozen
        self.probes: list[list[str]] = []
        self.starts: list[list[str]] = []
        self.queries: list[tuple[str, dict, int]] = []
        self.pushes: list[tuple[str, str]] = []
        self.said = ""

    def run(self, argv, **kwargs):
        if argv[0] == "kubectl":
            self.probes.append(argv)
            if self.probe == "no end":
                raise subprocess.TimeoutExpired(argv, kwargs["timeout"])
            return subprocess.CompletedProcess(argv, 0, RUNNING if self.probe == "running" else "", "")
        self.starts.append(argv)
        assert self.prepare_exit is not None, f"the entry point was started: {argv}"
        if self.prepare_exit == 0 and self.frozen is not None:
            with open(argv[argv.index("--output") + 1], "wb") as out:
                out.write(self.frozen)
        return subprocess.CompletedProcess(argv, self.prepare_exit, "", self.said)

    def get(self, url, query, timeout):
        self.queries.append((url, query, timeout))
        return self.entry.status, self.entry.body

    def send(self, method, url, body, timeout):
        self.pushes.append((method, url))
        return self.answers.pop(0)

    def main(self, argv: list[str]) -> int:
        return main(argv, run=self.run, get=self.get, send=self.send, wait=lambda s: None, clock=lambda: 1798002384)


@pytest.mark.parametrize("row", RUNS, ids=[r["id"] for r in RUNS])
def test_a_run_of_the_guard(row, tmp_path, capsys):
    thread(row)
    argv = ["--stack", row["stack"], "--work", str(tmp_path)]
    for option, cell in (("--series", row["series"]), ("--guard-expr", row["guard-expr"]), ("--min-tasks", row["min-tasks"])):
        if cell != "—":
            argv += [option, {"empty": "", "E": E}.get(cell, cell)]
    entry = None if row["PROM_VALUE"] == "—" else worlds.load(row["world"], row["PROM_VALUE"])
    stands = Stands(
        probe=row["probe"],
        prepare_exit=None if row["prepare exit"] == "—" else int(row["prepare exit"]),
        answers=[None if row[c] == "no answer" else int(row[c]) for c in ("answer 1", "answer 2") if row[c] != "—"],
        entry=entry,
    )
    with allure.step("When: the guard command runs"):
        rc = stands.main(argv)
        out, err = capsys.readouterr()
        allure.attach(f"{argv!r}\nrc {rc}\n--- stdout\n{out}--- stderr\n{err}", "the run")

    with allure.step(f"Then: expected_probes = {row['probes?']}"):
        assert len(stands.probes) == int(row["probes?"])
        assert [p[4] for p in stands.probes] == [NAMESPACE[row["stack"]] for _ in stands.probes]
    with allure.step(f"Then: expected_queries = {row['queries?']}"):
        assert stands.queries == [(QUERY["url"]["const"], {"query": E}, QUERY["timeout_seconds"]["const"])] * int(row["queries?"])
    with allure.step(f"Then: expected_prepare_args = {row['prepare_args?']}"):
        args = [" ".join(s[s.index("prepare") + 1 :]).replace(str(tmp_path), "<work>") for s in stands.starts]
        assert (args or ["not started"]) == [row["prepare_args?"]]
    with allure.step(f"Then: expected_pushes = {row['pushes?']}"):
        count, _, series = row["pushes?"].partition(" to ")
        assert stands.pushes == [("POST", PUSH_URL.format(series))] * int(count)
    quiet, bundle = tmp_path / "quiet", tmp_path / "bundle.json"
    with allure.step(f"Then: expected_quiet = {row['quiet?']}"):
        assert (quiet.read_text() if quiet.exists() else "—") == ("—" if row["quiet?"] == "—" else f"{row['quiet?']}\n")
    with allure.step(f"Then: expected_evidence = {row['evidence?']}"):
        if row["evidence?"] == "—":
            assert not bundle.exists()
        elif row["evidence?"] == "as prepare left it":
            assert bundle.read_bytes() == FROZEN
        else:
            assert json.loads(bundle.read_text()) == json.loads(row["evidence?"])
    with allure.step(f"Then: expected_rc = {row['rc?']}"):
        assert rc == int(row["rc?"])
        assert rc in SCHEMA["properties"]["exit"]["enum"]
    with allure.step(f"Then: expected_says = {row['says?']}"):
        refused = [ln for ln in out.splitlines() if ln.startswith("GUARD REFUSED: ")]
        failed = [ln for ln in (out + err).splitlines() if ln.startswith("GUARD FAILED: ")]
        if row["says?"] == "GUARD REFUSED: …":
            assert len(refused) == 1 and NAMESPACE[row["stack"]] in refused[0]
        elif row["says?"] == "GUARD FAILED: …":
            assert err.splitlines()[-1].startswith("GUARD FAILED: ")
        else:
            assert not failed
            assert not [ln for ln in (out + err).splitlines() if ln.startswith("GUARD REFUSED: ")]
