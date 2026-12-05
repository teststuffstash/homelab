# ── bridge ── the island's seam (scan_island_impl, scan_island_signals) beneath the block; curl must stay unused.
scan_island_impl() { echo new; }
scan_island_signals() {
  { printf 'CALL scan_island_signals'; printf ' [%s]' "$@"; printf '\n'; } >> "$REPLAY_ACTIONS"
  if [ "${1:-}" = board ]; then while IFS= read -r l; do printf 'STDIN %s\n' "$l" >> "$REPLAY_ACTIONS"; done; fi
  return 0
}
curl() { printf 'CALL curl %s\n' "$*" >> "$REPLAY_ACTIONS"; cat >/dev/null; return 0; }
dp_now() { printf '%s' "${DP_NOW:?the fixture must pin DP_NOW}"; }
DISPATCH_PHASE_T0=1786464900
DISPATCH_PHASE_MARK=1786464900
DP_NOW=1786464930 dispatch_phase circles queued-dispatch fix master
DP_NOW=1786465000 dispatch_phase oracle-fleet
