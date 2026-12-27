#!/usr/bin/env bash
# The launch island's launcher switch-over glue (LAUNCH-SWITCH-RIDE-SELECT, -SHADOW, -REPORT;
# specs/launcher-switch.md): whose launcher a ride gets, the island's planned pod compared with the old
# launcher's and the report to the Pushgateway. SOURCED by a launcher; it defines functions and variables
# and never ends, sets an option or installs a trap on sourcing or in the shadow, so it is safe under the
# caller's `set -euo pipefail`. Only `launch_island_ride` takes the caller's place.
#   launch_island_ride_impl <launcher argv…>                                     prints `new` or `old`
#   launch_island_ride <launcher argv…>                                          does not return
#   launch_island_ride_shadow <old answer> <old manifest file> <launcher argv…>  always 0
# The switch is the next line: at 0 the island's launcher takes every ride it can make, from each
# launcher pod's next clone of master; set it to 1 (the revert) and the old one takes them.
LAUNCH_ISLAND_RIDE_FALLBACK_DEFAULT=0

_LAUNCH_ISLAND_RIDE_BIN="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
_LAUNCH_ISLAND_RIDE_ROOT="$(cd "$_LAUNCH_ISLAND_RIDE_BIN/../../.." && pwd)"

# The push and label helpers and the GW_* names are the admission glue's.
if ! declare -F _launch_island_push >/dev/null 2>&1 || ! declare -F _launch_island_label >/dev/null 2>&1; then
  # shellcheck disable=SC1091
  source "$_LAUNCH_ISLAND_RIDE_BIN/member.sh"
fi

# Whether the island's launcher can make a launch of this form (LAUNCH-SWITCH-RIDE-SELECT), the flag apart:
# a recipe ride, or a command ride that the dispatch run takes. A flag's value is never a flag's name (the
# parse refuses that), so the word after `--run` or `--task` is its value.
_launch_island_ride_selectable() {
  [ "${AGENT_GATEWAY-}" = sessions ] || return 1
  [ -z "${AGENT_GATEWAY_FALLBACK_EXIT:-}" ] || return 1
  local w prev="" recipe="" run="" text="" task="" task_set=""
  for w in "$@"; do
    case "$prev" in
      --run) text="$w" ;;
      --task) task="$w"; task_set=1 ;;
    esac
    case "$w" in
      --recipe) recipe=1 ;;
      --run) run=1 ;;
    esac
    prev="$w"
  done
  [ -z "$recipe" ] || return 0
  [ -n "$run" ] || return 1
  [[ "$text" =~ [^[:space:]] ]] || return 1
  if [ -n "$task_set" ] && [[ ! "$task" =~ ^((canary|retro|capture-codex)-.+|adhoc.*)$ ]]; then return 1; fi
  [ -z "${RETRO_GH_SECRET:-}" ] && [ -z "${RETRO_PG_SECRET:-}" ]
}

# Whose launcher a ride gets: `0` selects the island's; unset or empty takes the default line above; any
# other value falls back.
launch_island_ride_impl() {
  local flag="${LAUNCH_ISLAND_RIDE_FALLBACK:-$LAUNCH_ISLAND_RIDE_FALLBACK_DEFAULT}"
  if [ "$flag" = 0 ] && _launch_island_ride_selectable "$@"; then echo new; else echo old; fi
  return 0
}

# _launch_island_ride_report <impl> <repo> — the ride group.
_launch_island_ride_report() {
  _launch_island_push "/metrics/job/launch_island_member/member/ride/repo/$(_launch_island_label "$2")" \
"# TYPE launch_island_ride_last_run_timestamp_seconds gauge
launch_island_ride_last_run_timestamp_seconds{impl=\"$1\"} $(date +%s)
"
  return 0
}

# The cluster the island's runs talk to is the old launcher's (agents/kube.sh): its checkout's
# tofu/kubeconfig when that is there, and its devbox's kubectl when PATH has none. Sets them in the
# current shell, so it is called only where the caller's shell is not kept.
_launch_island_ride_cluster() {
  if [ -f "$_LAUNCH_ISLAND_RIDE_ROOT/tofu/kubeconfig" ]; then
    export KUBECONFIG="$_LAUNCH_ISLAND_RIDE_ROOT/tofu/kubeconfig"
  fi
  if ! type -P kubectl >/dev/null 2>&1; then
    export PATH="$PATH:$_LAUNCH_ISLAND_RIDE_ROOT/.devbox/nix/profile/default/bin"
  fi
}

# The island's launcher in the caller's place: its signals and its exit code are the ride's.
launch_island_ride() {
  _launch_island_ride_report new "${1-}"
  _launch_island_ride_cluster
  exec env PYTHONPATH="$_LAUNCH_ISLAND_RIDE_ROOT/islands/launch/src${PYTHONPATH:+:$PYTHONPATH}" \
    python3 -m launch.launch_run --checkout "$_LAUNCH_ISLAND_RIDE_ROOT" -- "$@"
}

# The comparison, run in a subshell: nothing of the caller's shell changes.
_launch_island_ride_shadow_body() {
  local old="$1" manifest="$2" repo task="" prev="" w dir="" name
  local ride=recipe result="" facts="" ruled="" diffs=0 uncompared=0 ended="" head k v now
  shift 2
  _launch_island_ride_selectable "$@" || return 0
  [ -n "${GW_SESSION_ID:-}" ] || return 0   # no session: not compared, not reported
  repo="${1-}"
  for w in "$@"; do
    if [ "$prev" = --task ]; then task="$w"; fi
    if [ "$w" = --run ]; then ride="command"; fi
    prev="$w"
  done
  [ -n "$task" ] || task=none
  _launch_island_ride_report old "$repo"
  [ "${LAUNCH_ISLAND_RIDE_SHADOW:-}" != 0 ] || return 0

  _launch_island_ride_cluster   # this body is a subshell: the caller keeps its own values
  local -a lines=() plan_timer=() timer=()
  if command -v timeout >/dev/null 2>&1; then plan_timer=(timeout -s KILL 60); timer=(timeout -s KILL 10); fi
  umask 077
  dir="$(mktemp -d)" || dir=""
  if [ -n "$dir" ]; then
    local src="$_LAUNCH_ISLAND_RIDE_ROOT/islands/launch/src${PYTHONPATH:+:$PYTHONPATH}"
    {
      for name in $_LAUNCH_ISLAND_OUTPUTS; do printf '%s\0%s\0' "$name" "${!name-}"; done
      printf 'BIND\0%s\0' "$repo/agentstack-worker/${GW_POD-}"
    } > "$dir/admission" || true
    PYTHONPATH="$src" ${plan_timer[@]+"${plan_timer[@]}"} python3 -m launch.plan_run --out "$dir/plan" \
      --checkout "$_LAUNCH_ISLAND_RIDE_ROOT" --admission "$dir/admission" -- "$@" </dev/null >/dev/null 2>&1 || true
    if [ "$old" = pod ]; then
      ${timer[@]+"${timer[@]}"} kubectl -n "$repo" create --dry-run=client -o json -f - \
        2>/dev/null < "$manifest" > "$dir/old.json" || rm -f "$dir/old.json"
    fi
    PYTHONPATH="$src" ${timer[@]+"${timer[@]}"} python3 -m launch.launcher_compare --out "$dir/result" \
      --ride "$ride" --old-answer "$old" --old "$dir/old.json" --plan "$dir/plan" --admission "$dir/admission" \
      </dev/null >/dev/null 2>&1 || true
    if [ -f "$dir/result" ]; then
      while IFS= read -r -d '' k && IFS= read -r -d '' v; do
        case "$k" in
          RESULT) result="$v" ;;
          FACTS) facts="$v" ;;
          RULED) ruled="$v" ;;
          LINE) lines+=("$v") ;;
          END) ended=1 ;;
        esac
      done < "$dir/result" || true
    fi
    rm -rf "$dir"
  fi
  [ -n "$ended" ] || { result=unreadable; lines=(); }
  case "$result" in match | differs | no-plan | unreadable) ;; *) result=unreadable; lines=() ;; esac

  head="launch-shadow: ride repo=$repo task=$task result=$result"
  if [ "$result" = differs ]; then
    head="$head facts=$facts"
    diffs="$(printf '%s\n' "$facts" | awk -F, '{print NF}')"
  fi
  case "$result" in match | differs) [ -z "$ruled" ] || head="$head ruled=$ruled" ;; esac
  case "$result" in no-plan | unreadable) uncompared=1 ;; esac
  case "$diffs" in '' | *[!0-9]*) diffs=0 ;; esac
  echo "$head" >&2
  for v in ${lines[@]+"${lines[@]}"}; do printf '%s\n' "$v" >&2; done

  now="$(date +%s)"
  _launch_island_push "/metrics/job/launch_island_member/member/ride-shadow/repo/$(_launch_island_label "$repo")" \
"# TYPE launch_island_ride_shadow_last_run_timestamp_seconds gauge
launch_island_ride_shadow_last_run_timestamp_seconds $now
# TYPE launch_island_ride_shadow_differences gauge
launch_island_ride_shadow_differences $diffs
# TYPE launch_island_ride_shadow_uncompared gauge
launch_island_ride_shadow_uncompared $uncompared
"
  if [ "$result" != match ]; then
    _launch_island_push "/metrics/job/launch_island_member/member/ride-shadow-miss/repo/$(_launch_island_label "$repo")" \
"# TYPE launch_island_ride_shadow_last_miss_timestamp_seconds gauge
launch_island_ride_shadow_last_miss_timestamp_seconds $now
"
  fi
  return 0
}

# The shadow: beside the old launcher's own create or end; always returns 0.
launch_island_ride_shadow() {
  [ $# -ge 2 ] || return 0
  ( _launch_island_ride_shadow_body "$@" ) || true
  return 0
}
