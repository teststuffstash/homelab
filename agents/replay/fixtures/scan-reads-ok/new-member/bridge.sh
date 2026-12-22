# ── bridge ── the island's seam beneath the block; curl must stay unused.
scan_island_impl() { echo new; }
scan_island_signals() {
  { printf 'CALL scan_island_signals'; printf ' [%s]' "$@"; printf '\n'; } >> "$REPLAY_ACTIONS"
  if [ "${1:-}" = board ]; then while IFS= read -r l; do printf 'STDIN %s\n' "$l" >> "$REPLAY_ACTIONS"; done; fi
  return 0
}
curl() { printf 'CALL curl %s\n' "$*" >> "$REPLAY_ACTIONS"; cat >/dev/null; return 0; }
{
  echo "=== no row, reads succeeded ==="
  SCAN_READS_REPOS=2; SCAN_READS_FAILED=0
  item_class_flush --pass-complete
  echo "=== no row, a read failed ==="
  SCAN_READS_REPOS=2; SCAN_READS_FAILED=1
  item_class_flush --pass-complete
  echo "=== no row, early flush ==="
  SCAN_READS_REPOS=2; SCAN_READS_FAILED=0
  item_class_flush
  echo "=== a row, reads succeeded ==="
  item_class_push homelab 101 queued-ready machine master
  item_class_flush --pass-complete
  echo "=== end ==="
} >> "$REPLAY_ACTIONS"
