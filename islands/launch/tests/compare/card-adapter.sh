# shellcheck shell=bash
# Test-side adapter: stands at `agents/agent-session.sh` in the env-card families' comparison's
# throwaway copy of the replay harness. Its `REPLAY:render_env_card` clause defines `render_env_card` (the
# name the fixtures' own parts call) and hands the launcher variables the fixture set to
# `card-adapter.py`, which reads them into `ground_rules.py`, `card_facts.py` and `card.py` and prints
# the card on stdout and the block's stderr line on stderr. It decides nothing itself.
# >>>REPLAY:render_env_card>>>
render_env_card() {
  (
    # The fixtures set these as shell variables, not exported ones: hand each one that is set on, by name.
    for _v in GROUND_RULES_FILE ROUND ROUNDS_MAX HARNESS MODEL EGRESS_ENFORCE EGRESS_PROFILE DOCKER \
      DOCKER_BY_PATH DOCKER_PATHS BASE_REF RESEARCH_RECIPE CONTEXT_REPOS TASK AGENT_PREFLIGHT MCP_ENDPOINT \
      AGENT_BASE_IMAGE AGENT_MIRROR_DOCKER_IO AGENT_MIRROR_GHCR AGENT_MIRROR_MCR AGENT_NIX_CACHE_URL \
      AGENT_DEVBOX_SEARCH_HOST AGENT_PYPI_CACHE_URL AGENT_NPM_CACHE_URL; do
      if [ -n "${!_v+x}" ]; then export "${_v?}"; fi
    done
    exec "${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/card-adapter.py"
  )
}
# <<<REPLAY:render_env_card<<<
