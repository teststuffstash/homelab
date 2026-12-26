#!/usr/bin/env bash
# The retro island's switch-over glue (RETRO-SWITCH-SELECT, RETRO-SWITCH-REPORT; specs/switch-over.md):
# the ONE place that holds the choice between the island's member and the old script, the run, and the
# report to the Pushgateway. Sourced by bin/pipeline.sh:  retro_island_run <action> [args…]
# and by bin/guard-expr.sh and bin/report-floor.sh:  retro_island_exec <module> <interpreter> <old script> [args…]
# It defines functions and variables only: no option is set and no trap installed.
# The revert is the next line: set it to 1 and each pod's next clone of master runs the old script.
RETRO_ISLAND_FALLBACK_DEFAULT=0

RETRO_ISLAND_BIN="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RETRO_ISLAND_ROOT="$(cd "$RETRO_ISLAND_BIN/../../.." && pwd)"

# The entry point's list: the actions it starts the island's member for. The others start the old script;
# collect and prepare have their members, and each joins in the pull request that switches it.
retro_island_has_member() { case "$1" in publish | reconcile | accept) return 0 ;; *) return 1 ;; esac; }

# Which implementation an action starts, `new` or `old` (RETRO-SWITCH-SELECT): unset or empty takes the
# default line; 0 is the island's member, any other value the old script.
retro_island_impl() {
  if retro_island_has_member "$1" && retro_island_flag_is_new; then
    echo new
  else
    echo old
  fi
}

# The series a run reports under: `--series X` / `--series=X` (the last wins), else platform; `collect`
# serves every series and reports as platform; a value that is no series name is `invalid`.
retro_island_series() {
  local action="$1" series=platform want=0 a
  shift
  if [ "$action" = collect ]; then echo platform; return 0; fi
  for a in "$@"; do
    if [ "$want" = 1 ]; then series="$a"; want=0; continue; fi
    case "$a" in
      --series) want=1 ;;
      --series=*) series="${a#--series=}" ;;
    esac
  done
  case "$series" in
    "" | *[!a-z0-9-]*) series=invalid ;;
  esac
  echo "$series"
}

retro_island_run() {
  local action="${1:-}" impl series rc erred gateway ns_file now
  case "$action" in
    collect | prepare | publish | reconcile | accept) ;;
    *) echo "retro-island: usage: pipeline.sh <collect|prepare|publish|reconcile|accept> [args…]" >&2; return 2 ;;
  esac
  impl="$(retro_island_impl "$action")"
  echo "retro-island: member=$action impl=$impl" >&2

  rc=0
  if [ "$impl" = new ]; then
    # PYTHONSAFEPATH: `-m` would import from the caller's working directory first, which can be another repo's checkout.
    PYTHONSAFEPATH=1 PYTHONPATH="$RETRO_ISLAND_ROOT/islands/retro/src${PYTHONPATH:+:$PYTHONPATH}" python3 -m retro_island.pipeline "$@" || rc=$?
  else
    python3 "$RETRO_ISLAND_ROOT/agents/retro_pipeline.py" "$@" || rc=$?
  fi

  # Erred: anything but 0; prepare's exit 3 is a quiet week.
  erred=1
  case "$action:$rc" in
    *:0 | prepare:3) erred=0 ;;
  esac

  # Report: AGENT_PUSHGATEWAY_URL set (empty = off); unset = the default gateway, in a pod only.
  if [ "${AGENT_PUSHGATEWAY_URL+set}" = set ]; then
    gateway="$AGENT_PUSHGATEWAY_URL"
  else
    ns_file="${RETRO_ISLAND_POD_NAMESPACE_FILE:-/var/run/secrets/kubernetes.io/serviceaccount/namespace}"
    gateway=""
    if [ -e "$ns_file" ]; then gateway="${RETRO_ISLAND_PUSHGATEWAY_DEFAULT:-http://prometheus-pushgateway.monitoring.svc.cluster.local:9091}"; fi
  fi
  if [ -n "$gateway" ]; then
    series="$(retro_island_series "$@")"
    now="$(date +%s)"
    if ! printf '# TYPE retro_island_member_last_run_timestamp_seconds gauge\nretro_island_member_last_run_timestamp_seconds{impl="%s"} %s\n# TYPE retro_island_member_last_exit_code gauge\nretro_island_member_last_exit_code{impl="%s"} %s\n# TYPE retro_island_member_erred gauge\nretro_island_member_erred{impl="%s"} %s\n' \
        "$impl" "$now" "$impl" "$rc" "$impl" "$erred" |
      curl -fsS --max-time 10 -X PUT --data-binary @- \
        "$gateway/metrics/job/retro_island_member/member/$action/series/$series" >/dev/null 2>&1; then
      echo "retro-island: signal push failed ($gateway) — member=$action impl=$impl exit=$rc" >&2
    fi
  fi
  return "$rc"
}

# The flag's one reading: unset or empty takes the default line; only 0 is the island's member.
retro_island_flag_is_new() { [ "${RETRO_ISLAND_FALLBACK:-$RETRO_ISLAND_FALLBACK_DEFAULT}" = 0 ]; }

# The two verdict commands (bin/guard-expr.sh, bin/report-floor.sh): the same flag, no stderr line of their
# own and no push. `exec`, so the arguments, the streams and the exit code are the started command's.
retro_island_exec() {
  local module="$1" interpreter="$2" old="$3"
  shift 3
  if retro_island_flag_is_new; then
    # PYTHONSAFEPATH: `-m` would import from the caller's working directory first, which can be another repo's checkout.
    PYTHONSAFEPATH=1 PYTHONPATH="$RETRO_ISLAND_ROOT/islands/retro/src${PYTHONPATH:+:$PYTHONPATH}" exec python3 -m "$module" "$@"
  fi
  exec "$interpreter" "$RETRO_ISLAND_ROOT/$old" "$@"
}
