# ── bridge ── the step holds REPO (the row's) and PR. `jq` is shadowed only to point the pod's
# literal stacks path at the row's file. `exec` is shadowed to record the session start: nothing
# under /work/homelab is run.
PR=7
jq() {
  local a; local -a args=()
  for a in "$@"; do
    [ "$a" = /work/homelab/agents/stacks.json ] && a="$REPLAY_WORLD/stacks.json"
    args+=("$a")
  done
  command jq "${args[@]}"
}
exec() { printf 'CALL %s\n' "$*" >> "$REPLAY_ACTIONS"; }
