# ── bridge ── the variables the two blocks read, named as retro-session.sh sets them upstream
# (STACK/CELL off argv, PROJECT from retro-project.sh, RUN_ID/BRIEF/RUN/REVIEW from the assembly).
HERE="$REPLAY_ROOT/agents"
STACK="${STACK:?fixture must pin STACK}"; CELL="${CELL:?fixture must pin CELL}"
PROJECT="openrouter-operator"; RUN_ID="r10"; REVIEW="${REVIEW:-}"
# The series knobs (homelab#3140), as the launcher derives them for the stack's own retro: the
# series IS the stack and the task key is the plain `retro-rN`.
SERIES="$STACK"; TASK_KEY="retro-${RUN_ID}"
BRIEF="$REPLAY_ROOT/agents/replay/fixtures/retro-gateway-cell/brief.md"
RUN="claude -p 'Read /tmp/retro-brief.md'"
date() { echo 2026-11-02; }
# The caller identity: pinned here so a token mounted where the suite runs never decides a row.
unset AGENT_GATEWAY_CALLER_SA
case "${TOKEN:-absent}" in
  present) export AGENT_GATEWAY_CALLER_TOKEN_FILE="$BRIEF";;                  # any readable file
  *)       export AGENT_GATEWAY_CALLER_TOKEN_FILE="/fixture-no-gateway-token";;
esac
# The hand-off seam: the agent-session.sh call, recorded with the gateway env it was given; it exits
# the row's HANDOFF_RC.
bash() {
  printf 'CALL bash %s [AGENT_GATEWAY=%s AGENT_GATEWAY_ROLE=%s AGENT_GATEWAY_FALLBACK_EXIT=%s CALLER_SA=%s]\n' \
    "${*#"$REPLAY_ROOT"/}" "${AGENT_GATEWAY:-}" "${AGENT_GATEWAY_ROLE:-}" "${AGENT_GATEWAY_FALLBACK_EXIT:-}" "${AGENT_GATEWAY_CALLER_SA:-}" >> "$REPLAY_ACTIONS"
  return "$HANDOFF_RC"
}
