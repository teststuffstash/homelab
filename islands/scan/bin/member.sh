#!/usr/bin/env bash
# The switch-over glue (SCAN-SWITCH-SELECT, SCAN-SWITCH-REPORT; specs/switch-over.md): the ONE place that
# holds the selection of the island's member or the old script, the run, and the push to the Pushgateway.
# Sourced by each entry point under bin/:  scan_island_run <member> [<owner/repo>] [args…]
# The revert is the next line: set it to 1 and each pod's next clone of master runs the old scripts.
SCAN_ISLAND_FALLBACK_DEFAULT=0
# The stacks whose scan is the island's. Taking a name out is that stack's revert, from its next scan.
SCAN_ISLAND_STACKS="platform circles idp sleep oracle"

SCAN_ISLAND_BIN="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCAN_ISLAND_ROOT="$(cd "$SCAN_ISLAND_BIN/../../.." && pwd)"

# Which implementation the flag selects, `new` or `old` (SCAN-SWITCH-SELECT): unset or empty takes the default;
# 0 is the island's member, any other value the old code. agents/coordinator-scan.sh asks it before each signal.
scan_island_impl() { if [ "${SCAN_ISLAND_FALLBACK:-$SCAN_ISLAND_FALLBACK_DEFAULT}" = 0 ]; then echo new; else echo old; fi; }

# The signals' entry point, as the scan calls it (agents/coordinator-scan.sh; specs/switch-over.md).
scan_island_signals() { bash "$SCAN_ISLAND_BIN/signals.sh" "$@"; }

# The dispatch entry point, as the launcher calls it (agents/coordinator-session.sh; specs/switch-over.md).
scan_island_dispatch() { bash "$SCAN_ISLAND_BIN/dispatch.sh" "$@"; }

scan_island_run() {
  local member="$1"; shift
  local repo_arg="${1:-}" repo_label reported impl module script rc erred gateway ns_file now
  case "$member" in
    dispatch)      module=scan_island.dispatch;      script= ;;
    signals)       module=scan_island.signals;       script= ;;
    updater)       module=scan_island.updater;       script=update-pr-branch.sh ;;
    major-handoff) module=scan_island.major_handoff; script=major-handoff.sh ;;
    review-reflex) module=scan_island.review_tick;   script=review-reflex.sh ;;
    scan)          module=scan_island.scan.stack;    script=coordinator-scan.sh ;;
    switchboard)   module=scan_island.scan.wake.switchboard; script=coordinator-scan.sh ;;
    *) echo "scan-island: unknown member $member" >&2; return 2 ;;
  esac

  # Selection: scan_island_impl (above), the one home of the flag's reading.
  impl="$(scan_island_impl)"
  # The stack's run serves the stacks listed above, and never a janitor call: one Sensor serves every stack (SCAN-SWITCH-SELECT).
  if [ "$member" = scan ]; then
    case " $SCAN_ISLAND_STACKS " in *" ${SCAN_STACK:-none} "*) ;; *) impl=old ;; esac
    if [ "${SCAN_JANITOR:-}" = 1 ]; then impl=old; fi
  fi
  echo "scan-island: member=$member impl=$impl" >&2

  if [ "$impl" = new ]; then
    # The switchboard's member takes the ring as arguments, not the old script's: its five variables, unset = empty (SCAN-SWITCH-SELECT).
    if [ "$member" = switchboard ]; then
      set -- --repo "${SCAN_REPO:-}" --unit "${SCAN_UNIT:-}" --loop-ns "${SCAN_RING_NS:-}" --source "${SCAN_SOURCE:-}" --rail "${SCAN_RAIL:-}"
    fi
    PYTHONPATH="$SCAN_ISLAND_ROOT/islands/scan/src${PYTHONPATH:+:$PYTHONPATH}" python3 -m "$module" "$@"
  elif [ -n "$script" ]; then
    bash "$SCAN_ISLAND_ROOT/agents/$script" "$@"
  else
    true   # no old script (the signals, the dispatch): the caller runs its own old code
  fi
  rc=$?

  # Erred: the major handoff anything but 0, 3, 4 or 5; the dispatch anything but 0 or 3; every other member anything but 0.
  erred=1
  case "$member:$rc" in
    *:0 | major-handoff:3 | major-handoff:4 | major-handoff:5 | dispatch:3) erred=0 ;;
  esac

  # Report: AGENT_PUSHGATEWAY_URL set (empty = off); unset = the default gateway, in a pod only.
  if [ "${AGENT_PUSHGATEWAY_URL+set}" = set ]; then
    gateway="$AGENT_PUSHGATEWAY_URL"
  else
    ns_file="${SCAN_ISLAND_POD_NAMESPACE_FILE:-/var/run/secrets/kubernetes.io/serviceaccount/namespace}"
    gateway=""
    [ -e "$ns_file" ] && gateway="${SCAN_ISLAND_PUSHGATEWAY_DEFAULT:-http://prometheus-pushgateway.monitoring.svc.cluster.local:9091}"
  fi
  # The group's repo: the name of an <owner>/<repo> first argument, the stack without a `/`. Anything else with a `/`
  # is not reported: behind /repo/ a path becomes further grouping labels (SCAN-SWITCH-REPORT). C locale: ASCII ranges.
  reported=1 repo_label="${SCAN_STACK:-global}"
  case "$repo_arg" in
    */*) if (LC_ALL=C; [[ $repo_arg =~ ^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$ ]]); then repo_label="${repo_arg#*/}"; else reported=0; fi ;;
  esac
  if [ -n "$gateway" ] && [ "$reported" = 0 ]; then
    echo "scan-island: no report — first argument $repo_arg is not <owner>/<repo> — member=$member impl=$impl exit=$rc" >&2
  elif [ -n "$gateway" ]; then
    now="$(date +%s)"
    if ! printf '# TYPE scan_island_member_last_run_timestamp_seconds gauge\nscan_island_member_last_run_timestamp_seconds{impl="%s"} %s\n# TYPE scan_island_member_last_exit_code gauge\nscan_island_member_last_exit_code{impl="%s"} %s\n# TYPE scan_island_member_erred gauge\nscan_island_member_erred{impl="%s"} %s\n' \
        "$impl" "$now" "$impl" "$rc" "$impl" "$erred" |
      curl -fsS --max-time 10 -X PUT --data-binary @- \
        "$gateway/metrics/job/scan_island_member/member/$member/repo/$repo_label" >/dev/null; then
      echo "scan-island: signal push failed ($gateway) — member=$member impl=$impl exit=$rc" >&2
    fi
  fi
  return "$rc"
}
