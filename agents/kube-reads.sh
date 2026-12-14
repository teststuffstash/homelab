#!/usr/bin/env bash
# kube-reads — the kube-API paragraph of an agent brief, GENERATED from what this pod's
# ServiceAccount can actually do, never written by hand.
#
# A brief that states permissions drifts from RBAC: the deep dig's brief said "nodes, events,
# deployments and CRDs are RBAC-denied by design" while its ServiceAccount held all of them through
# agent-read-infra, so it never tried those reads and reported false TOOL_GAPs instead. Rule: a brief
# names no permission; it prints this summary at render time plus the command to check anything else.
#
#   bash agents/kube-reads.sh                 # in a pod: this pod's own ServiceAccount
#   bash agents/kube-reads.sh --as <user>     # elsewhere: impersonate (e.g. system:serviceaccount:ns:sa)
#
# Prints the kinds the identity may get/list (cluster-wide grants; a namespace-only grant shows only
# when -n names that namespace — the check command covers it). Never fails the caller: when the
# --list read itself fails, it says so and leaves the agent the command.
set -uo pipefail
AS=(); NS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --as) AS=(--as="$2"); shift 2;;
    -n)   NS=(-n "$2"); shift 2;;
    *) echo "usage: kube-reads.sh [--as <user>] [-n <ns>]" >&2; exit 2;;
  esac
done
KUBECTL="${KUBECTL:-kubectl}"
CHECK="kubectl auth can-i get <kind> -n <ns> — a \`no\` (or a Forbidden) is a fact to report, never an empty answer"
if ! out="$($KUBECTL auth can-i --list "${AS[@]}" "${NS[@]}" 2>/dev/null)"; then
  echo "kube API reads: not listed (auth can-i --list failed at render). Check before relying on a read: $CHECK."
  exit 0
fi
reads="$(printf '%s\n' "$out" | awk 'NR > 1 && $1 !~ /^\[/ && $1 !~ /^self(subject|rules)/ && $0 ~ /\[[^]]*(get|list|\*)[^]]*\]$/ {print $1}' \
  | sort -u | paste -sd, - | sed 's/,/, /g')"
echo "kube API reads (this pod's ServiceAccount, listed at start): ${reads:-none}."
echo "Anything not listed, or in a namespace a namespace-only grant may cover: $CHECK."
