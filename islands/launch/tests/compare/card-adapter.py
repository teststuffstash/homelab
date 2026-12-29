"""Command-line shim from the env-card families' `render_env_card` clause to the island's card.

Reads the launcher variables the fixture set (the reading is the old clause's, variable by variable),
hands the ground-rules file to `ground_rules.py`, the ride to `card_facts.py` for its lines and the lines to
`card.py`; prints the card on stdout and the block's stderr line on stderr. It translates only: it holds
no card text and makes no choice a row of `specs/context.md` makes.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from launch import card_facts as f
from launch.card import CardParts, card
from launch.ground_rules import ground_rules

PROXIES = tuple(f.PROXY_DEFAULTS)


def main(env: dict[str, str]) -> int:
    path = env.get("GROUND_RULES_FILE", "")
    block = ground_rules(path, lambda p: Path(p).read_bytes())
    enforced = env.get("EGRESS_ENFORCE") == "true"
    if env.get("DOCKER"):
        docker = f.docker_line(True)
    elif env.get("DOCKER_BY_PATH") == "not-reached":
        docker = f.docker_not_reached_line([env.get("DOCKER_PATHS", "")])
    else:
        docker = f.docker_line(False)
    base = env.get("BASE_REF", "")
    parts = CardParts(
        ground_rules=block.block,
        package_proxies=f.package_proxies_line(enforced, {k: env[k] for k in PROXIES if k in env}),
        context_repos=f.context_repos_line(env.get("CONTEXT_REPOS", "").split()),
        docker=docker,
        egress=f.egress_line(enforced, env.get("EGRESS_PROFILE", "")),
        web_research=f.web_research_line(env.get("HARNESS", "")),
        round=f.round_line(int(env["ROUND"]), env.get("ROUNDS_MAX")),
        write_scope=f.write_scope_line(bool(env.get("RESEARCH_RECIPE"))),
        base=f.base_line(base, armed=False),
        issue_context=f.issue_context_line(env.get("TASK", ""), env.get("AGENT_PREFLIGHT") != "0"),
        feedback=f.feedback_lines(env.get("MCP_ENDPOINT", ""), env.get("HARNESS", ""), env.get("MODEL", ""),
                                  env.get("AGENT_BASE_IMAGE", "")),
    )
    sys.stdout.write(card(parts))
    if block.stderr:
        print(block.stderr, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(dict(os.environ)))
