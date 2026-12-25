# ── stands in for everything between the admission and the create ── the launcher's own context-prefetch
# trap is read from its source, so a trap that loses the exit code turns a row red.
if [ -n "$PREFETCH_TRAP" ]; then
  eval "$(grep -E "^ +trap '.*PF_CM_CREATED.*GW_TRAP_HOOK" "$REPLAY_ROOT/agents/agent-session.sh")"
fi
[ -z "$END_WITH" ] || exit "$END_WITH"
POD_MANIFEST="$(mktemp)"; printf 'the-manifest\nsecond line\n' > "$POD_MANIFEST"
[ -z "$CRASH" ] || false
[ -z "$SIGNAL" ] || kill -TERM "$$"   # a real one: `exit 143` is not what the trap sees
