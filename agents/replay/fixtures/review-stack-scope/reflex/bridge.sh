# ── bridge ── HERE is the dir of the row's stacks.json. A row's env cannot hold spaces, so NAMED=1
# stands for an AGENT_REPOS naming one repo of each stack and one no stack lists.
HERE="$REPLAY_WORLD"
if [ -n "${NAMED:-}" ]; then AGENT_REPOS="alpha-app beta-app gamma-app other"; fi
