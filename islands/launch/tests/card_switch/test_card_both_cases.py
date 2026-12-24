"""LAUNCH-CARD-SWITCH-SHADOW: the 6 rows of "Both cards of one dispatch" — one case per row.

Each case renders the old card with the old launcher's `render_env_card` clause, cut unedited out of
`agents/agent-session.sh`, then calls `launch_island_card_shadow` from the real `bin/card.sh`, which runs the
real `python3 -m launch.card_run` and the real comparison. Only `gh`, the registry and the Pushgateway are
stand-ins (`card_run_support`, `card_support`)."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import allure
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "card_run"))  # the card run's own stand-ins

from card_run_support import CLAIMS, STAND_IN, R, issue_json, registry, world_answers  # noqa: E402
from card_support import BASH, DRIVER, SCRUB, Server, rows  # noqa: E402

from conftest import REPO, rule  # noqa: E402
from gh_worlds import load_gh_world  # noqa: E402

ROWS = {r.id: r for r in rows("Both cards of one dispatch")}
SESSION = REPO / "agents" / "agent-session.sh"
RULES_FILE = REPO / "agents" / "ground-rules.md"
VARS = ("HARNESS MODEL ROUND TASK BASE_REF EGRESS_ENFORCE EGRESS_PROFILE DOCKER DOCKER_BY_PATH DOCKER_PATHS GOAL_CARD "
        "SPECS_PROCESS SPECS_PROCESS_MOUNT IV_CARD MCP_ENDPOINT AGENT_BASE_IMAGE CONTEXT_REPOS RESEARCH_RECIPE").split()


def _clause() -> str:
    """The old launcher's card clause, byte for byte."""
    text = SESSION.read_text(encoding="utf-8")
    start = text.index("# >>>REPLAY:render_env_card>>>\n")
    end = text.index("# <<<REPLAY:render_env_card<<<\n") + len("# <<<REPLAY:render_env_card<<<\n")
    return text[start:end]


def _goal_expression() -> str:
    """The old launcher's own jq expression that makes `GOAL_CARD` from the Goal's number, title and body."""
    text = SESSION.read_text(encoding="utf-8")
    m = re.search(r"--json number,title,body --jq '(.*?)' 2>/dev/null \|\| true\)\"", text, re.S)
    assert m
    return m.group(1)


def _block(cell: str) -> str:
    keys = cell.split("; ")
    assert all(re.fullmatch(r"[A-Za-z]+: .+", k) for k in keys), cell
    return "---\n" + "\n".join(keys) + "\n---\n\nFix it.\n"


def _old_card(tmp: Path, argv: list[str], block: str | None, world: str, side: str) -> tuple[Path, str]:
    """The old card, and the old launcher's NO_ARM, for the dispatch."""
    repo = argv[0]
    claim = next(r for r in CLAIMS["C1"]["items"][0]["spec"]["repos"] if r["name"] == repo)
    fixer = claim.get("fixer", {})
    task = argv[argv.index("--task") + 1] if "--task" in argv else ""
    base = "master"
    if block:
        m = re.search(r"(?m)^Base: (\S+)$", block)
        base = m.group(1) if m else base
    goal = ""
    if task:
        parent = load_gh_world(world).answers[f"GET /repos/teststuffstash/{repo}/issues/{task.removeprefix('issue-')}/parent"]
        got = subprocess.run(["jq", "-r", '{number,title,body} | ' + _goal_expression()], input=json.dumps(parent),
                             capture_output=True, text=True, check=True).stdout
        goal = got.rstrip("\n")  # a command substitution drops the trailing line breaks
    values = {
        "HARNESS": "claude", "MODEL": "claude/opus", "ROUND": "1", "TASK": task, "BASE_REF": base,
        "EGRESS_ENFORCE": "true" if fixer.get("egress", {}).get("enforce") else "",
        "EGRESS_PROFILE": fixer.get("egress", {}).get("profile", ""), "DOCKER": "1" if fixer.get("docker") else "",
        "GOAL_CARD": goal,
        "CONTEXT_REPOS": " ".join(argv[i + 1] for i, w in enumerate(argv) if w == "--context-repo"),
    }
    no_arm = "1" if "--no-arm" in argv else ""
    for cell in side.split(", ") if side != "—" else []:
        name, _, value = cell.partition("=")
        assert name in ("NO_ARM", "DOCKER") and value == "1", cell
        if name == "NO_ARM":
            no_arm = value
        else:
            values["DOCKER"] = value
    script = tmp / "old.sh"
    lines = ["set -u", *(f"{k}={shlex.quote(values.get(k, ''))}" for k in VARS), f"GROUND_RULES_FILE={shlex.quote(str(RULES_FILE))}",
             "HERE=/nonexistent", _clause(), "render_env_card"]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    card = tmp / "old-card.txt"
    with card.open("wb") as out:
        subprocess.run([BASH, str(script)], stdout=out, stderr=subprocess.DEVNULL, check=True)
    return card, no_arm


@pytest.mark.parametrize("row", [pytest.param(r, marks=rule("LAUNCH-CARD-SWITCH-SHADOW"), id=r.id) for r in ROWS.values()])
def test_both_cards_of_one_dispatch(row, tmp_path: Path) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    argv = row["argv"].split()
    block = None if row["issue"] == "—" else _block(row["issue"])
    with allure.step(f"given the old launcher's own clause rendering the card of {row['argv']} ({row['old side']})"):
        old_card, no_arm = _old_card(tmp_path, argv, block, row["world"], row["old side"])
        assert old_card.stat().st_size > 0
    answers = world_answers(row["world"])
    if block:
        n = int(argv[argv.index("--task") + 1].removeprefix("issue-"))
        answers[R + f"/issues/{n}"] = {"status": 200, "body": issue_json(n, block), "exit": 0}
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "gh").write_text(STAND_IN.format(python=sys.executable), encoding="utf-8")
    (bindir / "gh").chmod(0o755)
    (bindir / "python3").symlink_to(sys.executable)
    (tmp_path / "answers.json").write_text(json.dumps(answers), encoding="utf-8")
    claims = tmp_path / "claims.json"
    claims.write_text(json.dumps(CLAIMS["C1"]), encoding="utf-8")
    reg, reg_server = registry()
    push = Server()
    env = {k: v for k, v in os.environ.items() if k not in SCRUB}
    env.update({
        "PATH": f"{bindir}:{env['PATH']}", "NO_PROXY": "*", "TMPDIR": str(tmp_path), "HOME": str(tmp_path),
        "GH_STANDIN_LOG": str(tmp_path / "gh.log"), "GH_STANDIN_ANSWERS": str(tmp_path / "answers.json"),
        "LAUNCH_ISLAND_REGISTRY_URL": reg.url, "AGENT_PUSHGATEWAY_URL": push.url,
        "GROUND_RULES_FILE": str(RULES_FILE), "ROOT": str(REPO), "PRESET": str(tmp_path / "preset"),
        "RESULT": str(tmp_path / "result"),
    })
    (tmp_path / "preset").write_text("", encoding="utf-8")
    (tmp_path / "result").write_bytes(b"")
    driver = tmp_path / "driver.sh"
    driver.write_text(DRIVER, encoding="utf-8")
    try:
        with allure.step("when launch_island_card_shadow is called with the real card run"):
            proc = subprocess.run([BASH, str(driver), "launch_island_card_shadow", str(old_card), no_arm, str(claims), "claude",
                                   "claude/opus", *argv], env=env, capture_output=True, text=True, cwd=tmp_path, check=False, timeout=120)
    finally:
        reg_server.shutdown()
        push.close()
    log = tmp_path / "gh.log"
    assert "UNANSWERED" not in (log.read_text(encoding="utf-8") if log.exists() else ""), log.read_text(encoding="utf-8")
    line = next((ln for ln in proc.stderr.splitlines() if ln.startswith("launch-shadow: card ")), "")
    with allure.step(f"then the result is {row['result?']}"):
        assert "result=" in line, proc.stderr
        assert line.partition("result=")[2] == row["result?"].removeprefix("result="), proc.stderr
        assert line.partition(" result=")[0].startswith(f"launch-shadow: card repo={argv[0]} task=")
