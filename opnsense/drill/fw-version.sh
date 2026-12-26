# shellcheck shell=bash
# The rebuild drill's firmware-version helpers (FU-297; docs/opnsense-test-vm.md §The rebuild drill,
# "What the drill builds"). Sourced by scripts/opnsense-drill.sh and scripts/opnsense-test-vm-bootstrap.sh;
# self-test: bash opnsense/drill/fw-version-test.sh (the drill runs it before it trusts a reading).
#
# The drill builds at the version PROD's MASTER runs. That version is read from the box belt's
# `mgmt_router_firmware_info{node,version}` (mgmt/scripts/mgmt-probe.sh check_firmware — the one
# reader of the routers' running firmware), never a second API read.

# fw_point <product_version> — the MINT directory a version lives in: the release with any hotfix
# suffix dropped (26.7.5 → 26.7.5, 26.7.6_3 → 26.7.6, 26.7.10p2 → 26.7.10, 26.7 → 26.7).
# pkg.opnsense.org keeps one frozen repo per release, <ABI>/<SERIES>/MINT/<point>/latest, holding
# that release's LAST hotfix. Prints nothing (rc 1) for anything else.
fw_point() {
  [[ "${1:-}" =~ ^([0-9]+\.[0-9]+(\.[0-9]+)?)([_p][0-9]+)?$ ]] || return 1
  printf '%s\n' "${BASH_REMATCH[1]}"
}

# fw_series <product_version> — X.Y (rc 1 if not a version).
fw_series() {
  [[ "${1:-}" =~ ^([0-9]+\.[0-9]+)(\.[0-9]+)?([_p][0-9]+)?$ ]] || return 1
  printf '%s\n' "${BASH_REMATCH[1]}"
}

# fw_info_version <node> < node_exporter text — the running version the belt read for <node>, only
# while that node's mgmt_router_firmware_read_ok is 1 (an unread node publishes no currency series,
# and a stale info line must never pass for a reading). Label order is not assumed (node_exporter
# sorts labels). Prints nothing (rc 1) when there is no usable reading.
fw_info_version() {
  local node="$1" text v
  text="$(cat)"
  grep -Eq "^mgmt_router_firmware_read_ok\{([^}]*,)?node=\"$node\"(,[^}]*)?\} 1$" <<<"$text" || return 1
  v="$(grep -E "^mgmt_router_firmware_info\{([^}]*,)?node=\"$node\"(,[^}]*)?\} 1$" <<<"$text" \
       | sed -n 's/.*[{,]version="\([^"]*\)".*/\1/p' | head -1)"
  fw_point "$v" >/dev/null || return 1
  printf '%s\n' "$v"
}
