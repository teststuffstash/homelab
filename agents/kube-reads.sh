#!/usr/bin/env bash
# kube-reads — the kube-API paragraph of an agent brief, GENERATED from what this pod's
# ServiceAccount can actually do, never written by hand.
#
# A brief that states permissions drifts from RBAC: the deep dig's brief said "nodes, events,
# deployments and CRDs are RBAC-denied by design" while its ServiceAccount held all of them through
# agent-read-infra, so it never tried those reads and reported false TOOL_GAPs instead. Rule: a brief
# names no permission; it prints this summary at render time plus the command to check anything else.
#
#   bash agents/kube-reads.sh                     # in a pod: this pod's own ServiceAccount
#   bash agents/kube-reads.sh --as <user> --ns <home>   # elsewhere: impersonate; <home> = the SA's namespace
#
# `kubectl auth can-i --list` answers for ONE namespace and mixes cluster-wide grants with that
# namespace's Role grants, unlabelled. So the list is read three times: in two namespaces no agent
# SA holds a Role in (KUBE_READS_PROBE_NS) — a kind readable in BOTH is cluster-wide — and in the
# SA's home namespace, whose extras are printed as "in <home> only". A grant restricted to named
# objects (resourceNames) is skipped: it is not a read of the kind. Never fails the caller: when a
# list read fails, it says so and leaves the agent the check command.
set -uo pipefail
AS=(); HOME_NS=""
while [ $# -gt 0 ]; do
  case "$1" in
    --as) AS=(--as="$2"); shift 2;;
    --ns) HOME_NS="$2"; shift 2;;
    *) echo "usage: kube-reads.sh [--as <user> --ns <home-namespace>]" >&2; exit 2;;
  esac
done
KUBECTL="${KUBECTL:-kubectl}"
SA_NS_FILE="${KUBE_READS_SA_NS_FILE:-/var/run/secrets/kubernetes.io/serviceaccount/namespace}"
[ -n "$HOME_NS" ] || HOME_NS="$(cat "$SA_NS_FILE" 2>/dev/null || true)"
read -r P1 P2 <<< "${KUBE_READS_PROBE_NS:-kube-public kube-node-lease}"
CHECK="kubectl auth can-i get <kind> -n <ns> — a \`no\` (or a Forbidden) is a fact to report, never an empty answer"

reads() { # <namespace> → the kinds readable there (get or list, whole-kind grants only), one per line
  local out
  out="$($KUBECTL auth can-i --list "${AS[@]}" -n "$1" 2>/dev/null)" || return 1
  printf '%s\n' "$out" | awk 'NR > 1 && $1 !~ /^\[/ && $1 !~ /^self(subject|rules)/ && $3 == "[]" && $0 ~ /\[[^]]*(get|list|\*)[^]]*\]$/ {print $1}' | sort -u
}
csv() { paste -sd, - | sed 's/,/, /g'; }

if ! a="$(reads "$P1")" || ! b="$(reads "$P2")"; then
  echo "kube API reads: not listed (auth can-i --list failed at render). Check before relying on a read: $CHECK."
  exit 0
fi
cluster="$(comm -12 <(printf '%s\n' "$a") <(printf '%s\n' "$b") | grep . || true)"
list="$(printf '%s\n' "$cluster" | grep . | csv || true)"
echo "kube API reads (this pod's ServiceAccount, listed at start) — in every namespace: ${list:-none}."
if [ -n "$HOME_NS" ] && h="$(reads "$HOME_NS")"; then
  extra="$(comm -23 <(printf '%s\n' "$h") <(printf '%s\n' "$cluster") | grep . || true)"
  [ -n "$extra" ] && echo "In $HOME_NS only: $(printf '%s\n' "$extra" | csv)."
fi
echo "Anything not listed, or another namespace: $CHECK."
