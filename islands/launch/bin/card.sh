#!/usr/bin/env bash
# The launch island's card switch-over glue (LAUNCH-CARD-SWITCH-SELECT, -SHADOW, -REPORT;
# specs/card-switch.md): which environment card a ride gets, the island's card run, the comparison
# by fact and the report to the Pushgateway. SOURCED by a launcher; it defines functions and
# variables and never exits, sets an option or installs a trap, so it is safe under the caller's
# `set -euo pipefail`.
#   launch_island_card_impl                                                   prints `new` or `old`
#   launch_island_card <card file> <claims file> <harness> <model> <launcher argv…>   rc 0 · 1
#   launch_island_card_shadow <old card file> <old NO_ARM> <claims file> <harness> <model> <launcher argv…>   always 0
# The flip and its revert are the next line: set it to 0 and the island's card is the one the worker
# reads; set it to 1 and it is the old one.
LAUNCH_ISLAND_CARD_FALLBACK_DEFAULT=1

_LAUNCH_ISLAND_CARD_BIN="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
_LAUNCH_ISLAND_CARD_ROOT="$(cd "$_LAUNCH_ISLAND_CARD_BIN/../../.." && pwd)"

# The push and label helpers are the admission glue's; a launcher that did not source it gets it here.
if ! declare -F _launch_island_push >/dev/null 2>&1 || ! declare -F _launch_island_label >/dev/null 2>&1; then
  # shellcheck disable=SC1091
  source "$_LAUNCH_ISLAND_CARD_BIN/member.sh"
fi

# The launcher's variables the card run is handed (the proxies are the card's `x-defaults`).
_LAUNCH_ISLAND_CARD_VARS="ROUNDS_MAX AGENT_BASE_IMAGE GROUND_RULES_FILE AGENT_PREFLIGHT AGENT_NIX_CACHE_URL AGENT_DEVBOX_SEARCH_HOST AGENT_MIRROR_DOCKER_IO AGENT_MIRROR_GHCR AGENT_MIRROR_MCR AGENT_PYPI_CACHE_URL AGENT_NPM_CACHE_URL"

# _launch_island_card_flag <name> <argv…> — the value of `--name` (the last one wins), `=` form not taken.
_launch_island_card_flag() {
  local want="--$1" found="" prev=""
  shift
  local w
  for w in "$@"; do
    if [ "$prev" = "$want" ]; then found="$w"; fi
    prev="$w"
  done
  printf '%s' "$found"
}

# Whose card a ride gets (LAUNCH-CARD-SWITCH-SELECT): `0` selects the island's; unset or empty takes
# the default line above; any other value falls back.
launch_island_card_impl() {
  local flag="${LAUNCH_ISLAND_CARD_FALLBACK:-$LAUNCH_ISLAND_CARD_FALLBACK_DEFAULT}"
  if [ "$flag" = 0 ]; then echo new; else echo old; fi
  return 0
}

# _launch_island_card_report <impl> <erred> <repo> — the card group.
_launch_island_card_report() {
  local now
  now="$(date +%s)"
  _launch_island_push "/metrics/job/launch_island_member/member/card/repo/$(_launch_island_label "$3")" \
"# TYPE launch_island_card_last_run_timestamp_seconds gauge
launch_island_card_last_run_timestamp_seconds{impl=\"$1\"} $now
# TYPE launch_island_card_erred gauge
launch_island_card_erred{impl=\"$1\"} $2
"
  return 0
}

# _launch_island_card_run <card file> <claims file> <harness> <model> <argv…> — the card run, nothing
# reported. rc 0: a card is in <card file>; rc 1: none (the card file is empty). The run's lines are
# left in <card file>.lines, one per line, for the caller to print or drop.
_launch_island_card_run() {
  local card_file="$1" claims="$2" harness="$3" model="$4" out="" rc=1 k v name outcome="" card="" have_card=""
  shift 4
  local -a env_args=() env_unset=() lines=() timer=() claims_args=()
  : > "$card_file" 2>/dev/null || true
  : > "$card_file.lines" 2>/dev/null || true
  for name in $_LAUNCH_ISLAND_CARD_VARS; do
    if [ "$name" = GROUND_RULES_FILE ] && [ -z "${GROUND_RULES_FILE:-}" ]; then
      env_args+=("GROUND_RULES_FILE=$_LAUNCH_ISLAND_CARD_ROOT/agents/ground-rules.md")
    elif [ -n "${!name+x}" ]; then
      env_args+=("$name=${!name}")
    else
      env_unset+=(-u "$name")
    fi
  done
  if [ -n "$claims" ]; then claims_args=(--claims "$claims"); fi
  if command -v timeout >/dev/null 2>&1; then timer=(timeout 30); fi
  out="$(mktemp)" || out=""
  if [ -n "$out" ]; then
    env ${env_unset[@]+"${env_unset[@]}"} "${env_args[@]}" PYTHONPATH="$_LAUNCH_ISLAND_CARD_ROOT/islands/launch/src${PYTHONPATH:+:$PYTHONPATH}" \
      ${timer[@]+"${timer[@]}"} python3 -m launch.card_run --out "$out" --harness "$harness" --model "$model" \
      --parser "$_LAUNCH_ISLAND_CARD_ROOT/agents/issue_body.py" --footprint "$_LAUNCH_ISLAND_CARD_ROOT/agents/footprint.sh" \
      ${claims_args[@]+"${claims_args[@]}"} -- "$@" </dev/null >/dev/null 2>&1 || true
    while IFS= read -r -d '' k && IFS= read -r -d '' v; do
      case "$k" in
        LINE) lines+=("$v") ;;
        CARD) card="$v"; have_card=1 ;;
        OUTCOME) outcome="$v" ;;
      esac
    done < "$out" || true
    rm -f "$out" "$out.part"
  fi
  if [ "$outcome" = card ] && [ -n "$have_card" ]; then
    printf '%s' "$card" > "$card_file" || true
    rc=0
  fi
  if [ "$outcome" = card ] || [ "$outcome" = no-card ]; then
    for v in ${lines[@]+"${lines[@]}"}; do printf '%s\n' "$v" >> "$card_file.lines"; done
  else
    echo "launch-card: no card — the card run ended without an answer" > "$card_file.lines"
  fi
  return "$rc"
}

# The island's card (LAUNCH-CARD-SWITCH-SELECT). The run's lines go to stderr; a run that gives no
# card returns 1 and the launcher uses the old one.
launch_island_card() {
  [ $# -ge 4 ] || return 1
  local card_file="$1" claims="$2" repo rc=0
  repo="${5-}"
  _launch_island_card_run "$@" || rc=$?
  if [ -s "$card_file.lines" ]; then cat "$card_file.lines" >&2 || true; fi
  rm -f "$card_file.lines"
  if [ "$rc" = 0 ]; then
    _launch_island_card_report new 0 "$repo"
  else
    : > "$card_file" 2>/dev/null || true
    rc=1
    _launch_island_card_report new 1 "$repo"
  fi
  return "$rc"
}

# The comparison (LAUNCH-CARD-SWITCH-SHADOW), in a subshell: nothing of the caller's shell changes.
_launch_island_card_shadow_body() {
  local old_card="$1" no_arm="$2" claims="$3" harness="$4" model="$5" repo task new_card="" out="" now
  local result="" facts="" ruled="" diffs=0 uncompared=0 head k v
  shift 5
  repo="${1-}"
  task="$(_launch_island_card_flag task "$@")"
  [ -n "$task" ] || task=none
  _launch_island_card_report old 0 "$repo"
  [ "${LAUNCH_ISLAND_CARD_SHADOW:-}" != 0 ] || return 0

  local -a lines=() timer=()
  new_card="$(mktemp)" || new_card=""
  if [ -z "$new_card" ]; then
    result=unreadable
  elif ! _launch_island_card_run "$new_card" "$claims" "$harness" "$model" "$@"; then
    result=no-card
    while IFS= read -r v; do lines+=("$v"); done < "$new_card.lines" || true
  else
    out="$(mktemp)" || out=""
    if [ -n "$out" ]; then
      if command -v timeout >/dev/null 2>&1; then timer=(timeout 10); fi
      PYTHONPATH="$_LAUNCH_ISLAND_CARD_ROOT/islands/launch/src${PYTHONPATH:+:$PYTHONPATH}" \
        ${timer[@]+"${timer[@]}"} python3 -m launch.card_compare --out "$out" --no-arm "$no_arm" "$old_card" "$new_card" </dev/null >/dev/null 2>&1 || true
      local ended=""
      while IFS= read -r -d '' k && IFS= read -r -d '' v; do
        case "$k" in
          RESULT) result="$v" ;;
          FACTS) facts="$v" ;;
          RULED) ruled="$v" ;;
          LINE) lines+=("$v") ;;
          END) ended=1 ;;
        esac
      done < "$out" || true
      rm -f "$out" "$out.part"
      [ -n "$ended" ] || { result=unreadable; lines=(); }
    fi
  fi
  [ -z "$new_card" ] || rm -f "$new_card" "$new_card.lines"
  case "$result" in match | differs | unreadable | no-card) ;; *) result=unreadable; lines=() ;; esac

  head="launch-shadow: card repo=$repo task=$task result=$result"
  case "$result" in
    match) [ -z "$ruled" ] || head="$head ruled=$ruled" ;;
    differs)
      head="$head facts=$facts"
      [ -z "$ruled" ] || head="$head ruled=$ruled"
      diffs="$(printf '%s' "$facts" | awk -F, '{print NF}')"
      ;;
  esac
  case "$result" in no-card | unreadable) uncompared=1 ;; esac
  case "$diffs" in '' | *[!0-9]*) diffs=0 ;; esac
  echo "$head" >&2
  for v in ${lines[@]+"${lines[@]}"}; do echo "$v" >&2; done

  now="$(date +%s)"
  _launch_island_push "/metrics/job/launch_island_member/member/card-shadow/repo/$(_launch_island_label "$repo")" \
"# TYPE launch_island_card_shadow_last_run_timestamp_seconds gauge
launch_island_card_shadow_last_run_timestamp_seconds $now
# TYPE launch_island_card_shadow_differences gauge
launch_island_card_shadow_differences $diffs
# TYPE launch_island_card_shadow_uncompared gauge
launch_island_card_shadow_uncompared $uncompared
"
  if [ "$result" != match ]; then
    _launch_island_push "/metrics/job/launch_island_member/member/card-shadow-miss/repo/$(_launch_island_label "$repo")" \
"# TYPE launch_island_card_shadow_last_miss_timestamp_seconds gauge
launch_island_card_shadow_last_miss_timestamp_seconds $now
"
  fi
  return 0
}

# The shadow (LAUNCH-CARD-SWITCH-SHADOW): after the old launcher rendered its card; always returns 0.
launch_island_card_shadow() {
  [ $# -ge 5 ] || return 0
  ( _launch_island_card_shadow_body "$@" ) || true
  return 0
}
