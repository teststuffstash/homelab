# ── bridge ── what the launcher holds at its ring: HERE (the row's stacks.json), STRIKE_APPLIES (a
# tasked ride) and the row's PROJECT. `curl` is recorded, never executed.
HERE="$REPLAY_WORLD"
STRIKE_APPLIES=1
AGENT_LOOP_WEBHOOK="http://doorbell.test"
curl() {
  printf 'CALL curl %s\n' "$*" >> "$REPLAY_ACTIONS"
}
