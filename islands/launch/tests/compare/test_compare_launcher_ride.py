"""The old side of two ruled differences, taken from `agents/agent-session.sh` as it stands, in place, and held
against the island's through the launcher shadow itself (Acceptance 4 of #5370). The file is read, never edited.

No case carries a `rule()` label: the rows of the page state these differences on a made-up manifest."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

from conftest import REPO
from launch.card import CardParts, card
from launch.card_facts import base_line, round_line
from launch.goal_card import goal_card
from launch.pod_place import pod_place
from launch.recipe import Recipe, splice_recipe
from launcher_switch.ride_support import ARGV, BASH, GW, Case, agent, planned, pod, with_command

OLD = (REPO / "agents" / "agent-session.sh").read_text(encoding="utf-8")


def bash(script: str, env: dict[str, str] | None = None, cwd: Path | None = None) -> str:
    return subprocess.run([BASH, "-c", script], env={**os.environ, **(env or {})}, cwd=cwd, capture_output=True,
                          text=True, check=True).stdout


def yaml_of(text: str):
    """The YAML the sidecar block is written in: block maps and lists, flow maps and lists, `|` texts, comments."""
    lines = text.split("\n")

    def bare(s: str) -> str:
        return re.sub(r"\s+#[^\"']*$", "", s).strip()

    def scalar(s: str):
        s = s.strip()
        if s.startswith("{"):
            return {k.strip(): scalar(v) for k, v in (p.split(":", 1) for p in split(s[1:-1]))}
        if s.startswith("["):
            return [scalar(p) for p in split(s[1:-1])]
        if s.startswith('"'):
            return s[1:-1]
        return {"true": True, "false": False}.get(s, s)

    def split(s: str) -> list[str]:
        return re.findall(r'(?:"[^"]*"|\{[^}]*\}|\[[^\]]*\]|[^,"{\[])+', s)

    def indent(i: int) -> int:
        return len(lines[i]) - len(lines[i].lstrip())

    def skip(i: int) -> int:
        while i < len(lines) and (not lines[i].strip() or lines[i].lstrip().startswith("#")):
            i += 1
        return i

    def block(i: int):
        i = skip(i)
        depth = indent(i)
        out = [] if lines[i].lstrip().startswith("- ") else {}
        while i < len(lines) and indent(i) == depth:
            body = lines[i].strip()
            if isinstance(out, list):
                item = bare(body[2:])
                if item == "|":
                    j = i + 1
                    while j < len(lines) and (not lines[j].strip() or indent(j) > depth):
                        j += 1
                    pad = indent(i + 1)
                    out.append("\n".join(ln[pad:] for ln in lines[i + 1:j]).rstrip("\n") + "\n")
                    i = skip(j)
                elif re.match(r"[A-Za-z]+:( |$)", item):
                    lines[i] = lines[i].replace("- ", "  ", 1)
                    value, i = block(i)
                    out.append(value)
                else:
                    out.append(scalar(item))
                    i = skip(i + 1)
                continue
            key, rest = body.split(":", 1)
            rest = bare(rest) if not rest.strip().startswith("#") else ""
            if rest:
                out[key], i = scalar(rest), skip(i + 1)
            else:
                out[key], i = block(i + 1)
        return out, i

    return block(0)[0]


def old_sidecar() -> dict:
    start = OLD.index("  DIND_CONTAINER=\"$(cat <<'DIND'\n")
    last = OLD.index('  DIND_CONTAINER="${DIND_CONTAINER//__MIRROR_MCR_HOST__/', start)
    block = OLD[start:OLD.index("\n", last)]
    sizes = re.search(r"\*\)\n\s+AGENT_REQUESTS=[^\n]*\n\s+(DIND_REQUESTS=[^\n]*?);;", OLD)[1]
    mirrors = 'MIRROR_DOCKER_IO=http://192.168.40.20; MIRROR_GHCR=http://192.168.40.21; MIRROR_MCR=http://192.168.40.31'
    text = bash(f"{mirrors}; {sizes}\n{block}\nprintf '%s' \"$DIND_CONTAINER\"")
    return yaml_of(text)["initContainers"][0]


def shadow(tmp_path: Path, old: dict, new: dict) -> str:
    case = Case(tmp_path)
    case.preset = dict(GW)
    case.plan_records = planned(new)
    (tmp_path / "old.yaml").write_text(json.dumps(old), encoding="utf-8")
    run = case.run("launch_island_ride_shadow", ["pod", str(tmp_path / "old.yaml"), *ARGV])
    assert run.reached and run.rc == 0 and run.same
    return run.stderr


def line(result: str) -> str:
    return f"launch-shadow: ride repo=homelab task=issue-42 {result}\n"


def test_the_old_sidecar_block_against_the_islands(tmp_path: Path) -> None:
    old, new = pod(), pod()
    old["spec"]["initContainers"] = [old_sidecar()]
    new["spec"]["initContainers"] = pod_place(None, {}, "claude", True).init_containers
    assert shadow(tmp_path, old, new) == line("result=match ruled=containers")


GOAL = {"number": 278, "title": "Goal: a title", "body": "## Goal\n\nthe goal\n\nmore of it\n\n## Acceptance\n\n1. done"}


@pytest.mark.parametrize("goal", [None, GOAL], ids=["a card without a Goal", "a Goal with an empty line in it"])
def test_the_old_splice_against_the_islands(goal, tmp_path: Path) -> None:
    text = card(CardParts(
        ground_rules="- ground rule one", package_proxies="- **Package proxies (x):** y", docker="- **Docker: NO.**",
        egress="- **Egress: x**", web_research="- **Web research: x**", round=round_line(1, "5"),
        write_scope="- **Write scope:** x", base=base_line("master", True), issue_context="- **Issue context:** x",
        goal=goal_card(goal).rstrip("\n") if goal else ""))
    (tmp_path / "card").write_text(text, encoding="utf-8")
    splice = OLD.split('  RECIPE_WITH_CARD="$(mktemp)"\n', 1)[1].split("\n  fi\n", 1)[0] + "\n  fi\n"
    old_recipe = bash('render_env_card() { cat "$CARD_IN"; }\nRECIPE=.agents/fix.yaml\nRECIPE_WITH_CARD="$(mktemp)"\n'
                      f'{splice}cat "$RECIPE_WITH_CARD"; rm -f "$RECIPE_WITH_CARD"',
                      {"CARD_IN": str(tmp_path / "card"), "TMPDIR": str(tmp_path)}, cwd=REPO)
    raw = (REPO / ".agents" / "fix.yaml").read_text(encoding="utf-8")
    new_recipe = splice_recipe(Recipe(".agents/fix.yaml", raw, "none"), text, lambda _text: (0, "")).text
    assert old_recipe != new_recipe
    old, new = with_command(pod(), recipe=old_recipe), with_command(pod(), recipe=new_recipe)
    assert agent(old) != agent(new)
    assert shadow(tmp_path, old, new) == line("result=match ruled=files")
