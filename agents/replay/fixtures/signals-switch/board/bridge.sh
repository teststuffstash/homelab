# ── bridge ── the island's seam (scan_island_impl, scan_island_signals) beneath the block; curl must stay unused.
scan_island_impl() { echo new; }
scan_island_signals() {
  { printf 'CALL scan_island_signals'; printf ' [%s]' "$@"; printf '\n'; } >> "$REPLAY_ACTIONS"
  if [ "${1:-}" = board ]; then while IFS= read -r l; do printf 'STDIN %s\n' "$l" >> "$REPLAY_ACTIONS"; done; fi
  return 0
}
curl() { printf 'CALL curl %s\n' "$*" >> "$REPLAY_ACTIONS"; cat >/dev/null; return 0; }
item_class_push homelab 101 queued-ready machine master
item_class_push homelab 102 footprint-held none goal/x
item_class_flush
item_class_flush
