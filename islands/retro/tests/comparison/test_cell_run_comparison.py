"""RETRO-CELL-RUN comparison (unlabelled): the old `agents/retro-session.sh`, run whole and unedited in a scratch copy of the
checkout whose `agents/agent-session.sh` is a recorder, beside the command against the same recorder over the same bundle.
It reads hand-offs, not verdicts. A difference needs a rulings.json entry.

The scratch copy holds the committed templates and harness sources, and fixed stand-ins for the committed reports, so that the
counted run ids do not move with each week's harvest."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from cell_run_world import ESTIMATE, README, RECORDER, RETROS, starts
from conftest import REPO
from rulings import check, check_known

from retro_island import cell

REQ = "RETRO-CELL-RUN"
COPIED = [f"agents/{n}" for n in ("retro-session.sh", "argv-guard.sh", "kube.sh", "retro-project.sh", "resolve-model.sh", "retro-report-floor.sh")]
COPIED += [README, ESTIMATE] + [f"{RETROS}/{n}" for n in ("BRIEF.md", "SERIES-BRIEF.md", "CROSS-REVIEW.md")]
REPORTS = ("platform-r9", "feedback-triage-r3")  # counted: platform r10, feedback-triage r4
REPORT = "# a report under review\n" + "".join(f"finding {i}: grounded\n" for i in range(25))
VARIABLES = ("AGENT_GATEWAY", "AGENT_GATEWAY_ROLE", "AGENT_GATEWAY_FALLBACK_EXIT", "RETRO_GH_SECRET", "RETRO_PG_SECRET", "AGENT_PR_OPEN")
# case → stack, series, cell, the bundle's run id (None = a cross-review), the exit of the first hand-off
CASES = {
    "platform claude": ("platform", None, "claude", "r1", 0),
    "platform goose": ("platform", None, "goose", "r1", 0),
    "platform claude refused": ("platform", None, "claude", "r1", 75),
    "oracle feedback-triage": ("oracle", "feedback-triage", "claude", "r9", 0),
    "platform cross-review": ("platform", None, "goose", None, 0),
}
ITEMS = ("starts", "arguments", "task keys", "brief", "rest of --run", "variables")


def scratch(tmp: Path) -> Path:
    root = tmp / "copy"
    for name in COPIED:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / name, root / name)
    for series_run in REPORTS:
        (root / RETROS / f"2026-12-21-{series_run}-opus.md").write_text("a report\n")
    (root / "agents" / "agent-session.sh").write_text(RECORDER)
    return root


def hand_offs(tmp: Path, root: Path, side: str, case: str) -> list:
    stack, series, harness, run_id, first_exit = CASES[case]
    record = tmp / f"record-{side}"
    record.mkdir()
    (record / "rc.1").write_text(str(first_exit))
    env = {"PATH": os.environ["PATH"], "TMPDIR": str(tmp), "RECORD": str(record), "RETRO_GH_SECRET": "retro-git", "RETRO_PG_SECRET": "pg"}
    bundle, report = tmp / "bundle.json", tmp / "report.md"
    bundle.write_text(json.dumps({"run_id": run_id, "tasks": [{"rank": 1, "issue": "a task"}]}))
    report.write_text(REPORT)
    given = ["--series", series] if series else []
    if run_id is None:
        given += ["--review", str(report)]
    if side == "old":
        given += [] if run_id is None else ["--ledger", str(bundle)]
        command = ["bash", str(root / "agents" / "retro-session.sh"), stack, "--cell", harness, *given]
        done = subprocess.run(command, env=env, capture_output=True, text=True, check=False, timeout=90)
        assert done.returncode == first_exit, done.stderr  # the old launcher ends with its one hand-off's status
    else:
        given += [] if run_id is None else ["--bundle", str(bundle)]
        cell.main(["--stack", stack, "--cell", harness, "--log", str(tmp / "ride.log"), *given], root=root, env=env)
    return starts(record)


def arguments(start) -> str:
    """Every argument, less the values of --task and --run."""
    argv = list(start.argv)
    for name in ("--run", "--task"):
        del argv[argv.index(name) + 1]
    return " ".join(argv)


def facts(found: list) -> dict[str, str]:
    return {
        "starts": str(len(found)),
        "arguments": "; ".join(arguments(s) for s in found),
        "task keys": ", ".join(s.option("--task") for s in found),
        "brief": "\x00".join(s.brief for s in found),
        "rest of --run": "; ".join(s.ride.split("' | base64 -d", 1)[1] for s in found),
        "variables": "; ".join(" ".join(f"{k}={s.env.get(k, '<unset>')}" for k in VARIABLES) for s in found),
    }


def shape(brief: str) -> str:
    """A brief that differs, in the words of its ruling."""
    return f"header {'kept' if '<!--' in brief else 'left out'}, report {brief.count(REPORT)} time(s)"


@pytest.mark.parametrize("case", CASES)
def test_old_vs_new(tmp_path, case):
    root = scratch(tmp_path)
    old, new = (facts(hand_offs(tmp_path, root, side, case)) for side in ("old", "new"))
    assert int(old["starts"]) == 1
    for item in ITEMS:
        a, b = old[item], new[item]
        if item == "brief" and a != b and new["starts"] != old["starts"]:
            assert set(b.split("\x00")) == {a}  # the second start carries the same brief
            a, b = f"{old['starts']} brief", f"{new['starts']} briefs, the same"
        elif item == "brief" and a != b:
            assert a.split("-->", 1)[1].lstrip() == b  # the header is the whole difference
            a, b = shape(a), shape(b)
        check(REQ, f"{case}: {item}", a, b)


def test_every_ruling_names_a_case():
    check_known(REQ, {f"{case}: {item}" for case in CASES for item in ITEMS})
