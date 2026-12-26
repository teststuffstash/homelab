# ── bridge ── the block reads the pod's clone by its literal path; `jq` is shadowed only to point
# that one argument at the row's stacks.json. The filters run as shipped.
jq() {
  local a; local -a args=()
  for a in "$@"; do
    [ "$a" = /work/homelab/agents/stacks.json ] && a="$REPLAY_WORLD/stacks.json"
    args+=("$a")
  done
  command jq "${args[@]}"
}
