#!/usr/bin/env bash
# shellcheck disable=SC2034  # the GW_* globals are this glue's OUTPUTS — read by the sourcing launcher
# The launch island's switch-over glue (LAUNCH-SWITCH-SELECT, -SHADOW, -REPORT; specs/switch-over.md):
# the ONE place that holds which admission answers a call, the island's run, the shadow comparison
# and the report to the Pushgateway. SOURCED by a launcher (an admission sets variables in its
# caller's shell, so it cannot be a script); it defines functions and variables and never exits,
# sets an option or installs a trap, so it is safe under the caller's `set -euo pipefail`.
#   launch_island_impl  <gw_admit argv…>    prints `new` or `old`
#   launch_island_admit <gw_admit argv…>    the island's gw_admit: rc 0 · 1 · 2 · 3, the GW_* outputs set
#   launch_island_shadow <rc> <request file> <http status> <reply file> <gw_admit argv…>   always 0
# The switch is the next line: at 0 each launcher pod's next clone of master runs the island's
# admission for a bound call; set it to 1 (the revert) and it runs the old one.
LAUNCH_ISLAND_FALLBACK_DEFAULT=0

LAUNCH_ISLAND_BIN="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LAUNCH_ISLAND_ROOT="$(cd "$LAUNCH_ISLAND_BIN/../../.." && pwd)"

# The GW_* outputs a function sets in the caller's shell (the helper's own, gateway-admit.sh).
_LAUNCH_ISLAND_OUTPUTS="GW_SESSION_ID GW_RAIL GW_HARNESS GW_MODEL GW_WIRE_MODEL GW_CONTEXT_TOKENS GW_EXPIRES_AT GW_ENV_KEYS GW_PULL_URL GW_PULL_PRELUDE GW_DEFER_REASON GW_RETRY_AFTER"

# _launch_island_flag <name> <argv…> — the value of `--name` (pairs, the last one wins), as gw_admit reads it.
_launch_island_flag() {
  local want="--$1" found="" k
  shift
  while [ $# -ge 2 ]; do
    k="$1"
    if [ "$k" = "$want" ]; then found="$2"; fi
    shift 2
  done
  printf '%s' "$found"
}

# _launch_island_label <value> — a Pushgateway path segment: `none` when empty, odd characters as `_`.
_launch_island_label() {
  local v="${1-}"
  [ -n "$v" ] || v=none
  printf '%s' "${v//[^A-Za-z0-9._-]/_}"
}

# Which admission answers a call (LAUNCH-SWITCH-SELECT): `0` selects the island's; unset or empty
# takes the default line above; any other value falls back. Only a bound call is ever the island's,
# and a canary run from the jail (AGENT_GATEWAY_CALLER_SA) is always the old one's.
launch_island_impl() {
  local flag="${LAUNCH_ISLAND_FALLBACK:-$LAUNCH_ISLAND_FALLBACK_DEFAULT}"
  if [ "$flag" = 0 ] && [ -n "$(_launch_island_flag bind "$@")" ] && [ -z "${AGENT_GATEWAY_CALLER_SA:-}" ]; then
    echo new
  else
    echo old
  fi
  return 0
}

# _launch_island_push <path> <body> — one PUT to the Pushgateway; a report, never a gate.
_launch_island_push() {
  local path="$1" body="$2" gateway ns_file
  if [ "${AGENT_PUSHGATEWAY_URL+set}" = set ]; then
    gateway="$AGENT_PUSHGATEWAY_URL"
  else
    ns_file="${LAUNCH_ISLAND_POD_NAMESPACE_FILE:-/var/run/secrets/kubernetes.io/serviceaccount/namespace}"
    gateway=""
    if [ -e "$ns_file" ]; then gateway="${LAUNCH_ISLAND_PUSHGATEWAY_DEFAULT:-http://prometheus-pushgateway.monitoring.svc.cluster.local:9091}"; fi
  fi
  [ -n "$gateway" ] || return 0
  if ! printf '%s' "$body" | curl -fsS --max-time 10 -X PUT --data-binary @- "$gateway$path" >/dev/null 2>&1; then
    echo "launch-island: signal push failed" >&2
  fi
  return 0
}

# _launch_island_report_member <impl> <rc> <erred> <stack> <role>
_launch_island_report_member() {
  local impl="$1" rc="$2" erred="$3" now
  now="$(date +%s)"
  _launch_island_push "/metrics/job/launch_island_member/member/admit/stack/$(_launch_island_label "$4")/role/$(_launch_island_label "$5")" \
"# TYPE launch_island_member_last_run_timestamp_seconds gauge
launch_island_member_last_run_timestamp_seconds{impl=\"$impl\"} $now
# TYPE launch_island_member_last_exit_code gauge
launch_island_member_last_exit_code{impl=\"$impl\"} $rc
# TYPE launch_island_member_erred gauge
launch_island_member_erred{impl=\"$impl\"} $erred
"
  return 0
}

# _launch_island_read_gw <file> — NUL-framed `name value` records into the shell variables they
# name; only GW_* names are taken.
_launch_island_read_gw() {
  local k v
  while IFS= read -r -d '' k && IFS= read -r -d '' v; do
    case "$k" in GW_*[!A-Z_]* | GW_) continue ;; GW_*) printf -v "$k" '%s' "$v" ;; esac
  done < "$1" || true
  return 0
}

# The island's admission (LAUNCH-SWITCH-SELECT): python3's verdict comes back in a file, so an
# exit code of 1 or 2 (a crash, a missing file) is never mistaken for a defer or a refusal.
launch_island_admit() {
  local out rc="" name stack role
  stack="$(_launch_island_flag stack "$@")"; role="$(_launch_island_flag role "$@")"
  for name in $_LAUNCH_ISLAND_OUTPUTS; do printf -v "$name" '%s' ""; done
  out="$(mktemp)" || out=""
  GW_RC=""
  if [ -n "$out" ]; then
    PYTHONPATH="$LAUNCH_ISLAND_ROOT/islands/launch/src${PYTHONPATH:+:$PYTHONPATH}" \
      python3 -m launch.switch admit --out "$out" -- "$@" || true
    _launch_island_read_gw "$out"
    rm -f "$out" "$out.part"
  fi
  rc="$GW_RC"
  unset GW_RC
  case "$rc" in
    0 | 1 | 2 | 3) ;;
    *)
      for name in $_LAUNCH_ISLAND_OUTPUTS; do printf -v "$name" '%s' ""; done
      GW_DEFER_REASON="island-member-failed"; GW_RETRY_AFTER="?"; rc=3
      echo "→ gateway(sessions): defer — [island-member-failed] retry_after=?s" >&2
      ;;
  esac
  case "$rc" in 2 | 3) _launch_island_report_member new "$rc" 1 "$stack" "$role" ;; *) _launch_island_report_member new "$rc" 0 "$stack" "$role" ;; esac
  return "$rc"
}

# The shadow run (LAUNCH-SWITCH-SHADOW): compares the island's admission with the old one's answer on
# the same call, sending nothing, reading no token and changing nothing in the caller's shell. It
# reports the old run (LAUNCH-SWITCH-REPORT) and always returns 0.
launch_island_shadow() {
  [ $# -ge 4 ] || return 0
  local old_rc="$1" req_file="$2" status="$3" reply_file="$4" stack role task out="" result="" diffs=0 line name
  shift 4
  [ -n "$(_launch_island_flag bind "$@")" ] || return 0   # an unbound reply holds the session token: not shadowed
  stack="$(_launch_island_flag stack "$@")"; role="$(_launch_island_flag role "$@")"; task="$(_launch_island_flag task "$@")"
  _launch_island_report_member old "$old_rc" 0 "$stack" "$role"
  [ "${LAUNCH_ISLAND_SHADOW:-}" != 0 ] || return 0

  out="$(mktemp)" || out=""
  if [ -n "$out" ]; then
    local -a env_args=()
    for name in $_LAUNCH_ISLAND_OUTPUTS; do env_args+=("LAUNCH_ISLAND_OLD_$name=${!name-}"); done
    local -a timer=()
    if command -v timeout >/dev/null 2>&1; then timer=(timeout 10); fi
    env "${env_args[@]}" PYTHONPATH="$LAUNCH_ISLAND_ROOT/islands/launch/src${PYTHONPATH:+:$PYTHONPATH}" \
      ${timer[@]+"${timer[@]}"} python3 -m launch.switch shadow --out "$out" "$old_rc" "$req_file" "$status" "$reply_file" -- "$@" 2>/dev/null || true
    # LINE records repeat: collect them in order
    local -a lines=()
    local k v
    while IFS= read -r -d '' k && IFS= read -r -d '' v; do
      case "$k" in
        RESULT) result="$v" ;;
        DIFFERENCES) diffs="$v" ;;
        LINE) lines+=("$v") ;;
      esac
    done < "$out" || true
    rm -f "$out" "$out.part"
    case "$result" in match | differs | unreadable) ;; *) result="" ;; esac
    case "$diffs" in '' | *[!0-9]*) diffs=0 ;; esac
    if [ -z "$result" ]; then
      result=unreadable; diffs=0
      lines=("launch-shadow: admit stack=$(_launch_island_flag stack "$@") role=$(_launch_island_flag role "$@") task=$task result=unreadable")
    fi
    for line in ${lines[@]+"${lines[@]}"}; do echo "$line" >&2; done
  else
    result=unreadable
    echo "launch-shadow: admit stack=$stack role=$role task=$task result=unreadable" >&2
  fi

  local unreadable=0 now
  [ "$result" != unreadable ] || unreadable=1
  now="$(date +%s)"
  _launch_island_push "/metrics/job/launch_island_member/member/admit-shadow/stack/$(_launch_island_label "$stack")/role/$(_launch_island_label "$role")" \
"# TYPE launch_island_shadow_last_run_timestamp_seconds gauge
launch_island_shadow_last_run_timestamp_seconds $now
# TYPE launch_island_shadow_differences gauge
launch_island_shadow_differences $diffs
# TYPE launch_island_shadow_unreadable gauge
launch_island_shadow_unreadable $unreadable
"
  if [ "$result" != match ]; then
    _launch_island_push "/metrics/job/launch_island_member/member/admit-shadow-miss/stack/$(_launch_island_label "$stack")/role/$(_launch_island_label "$role")" \
"# TYPE launch_island_shadow_last_miss_timestamp_seconds gauge
launch_island_shadow_last_miss_timestamp_seconds $now
"
  fi
  return 0
}
