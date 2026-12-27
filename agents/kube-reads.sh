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
# namespace's Role grants, unlabelled. So the list is read in two namespaces no agent SA holds a
# Role in (KUBE_READS_PROBE_NS) — a grant present in BOTH is cluster-wide — and in the SA's home
# namespace, whose extra reads are printed as "in <home> only". A READ restricted to named objects
# (resourceNames) is skipped: it is not a read of the kind.
#
# CHANGES (every verb other than get/list/watch — create, update, patch, delete, deletecollection,
# `*`, and subresources such as pods/exec) are printed after the reads, grouped by identical verb
# sets. A write Role can sit in ANY namespace (the responder's pods/exec is in kube-system), so the
# list is read in EVERY namespace the SA can list and each namespace's extras are named; an SA that
# cannot list namespaces gets its home namespace plus KUBE_READS_WRITE_NS (space-separated), and
# the output says the rest is not shown. A change restricted to named objects IS shown, marked —
# a restricted write is still a write. The list states what RBAC grants, never what a brief allows:
# the last sentence says so, and each brief's own rules stay the authority.
#
# Never fails the caller: when a list read fails, it says so and leaves the agent the check command.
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

WCHECK="kubectl auth can-i --list -n <ns>"
NOTE="A grant listed here is what RBAC allows, not permission to act: this brief's rules decide what you may change."
T="$(mktemp -d 2>/dev/null)" || T=""
trap '[ -z "$T" ] || rm -rf "$T"' EXIT

fetch() { # <namespace> → the SA's rule list there, kept in $T/<namespace>; non-zero when the read fails
  [ -n "$T" ] || return 1
  [ -f "$T/$1" ] && return 0
  $KUBECTL auth can-i --list "${AS[@]}" -n "$1" > "$T/$1.part" 2>/dev/null && mv "$T/$1.part" "$T/$1"
}
reads() { # <namespace> → the kinds readable there (get or list, whole-kind grants only), one per line
  fetch "$1" || return 1
  awk 'NR > 1 && $1 !~ /^\[/ && $1 !~ /^self(subject|rules)/ && $3 == "[]" && $0 ~ /\[[^]]*(get|list|\*)[^]]*\]$/ {print $1}' "$T/$1" | sort -u
}
changes() { # <namespace> → one "<kind>\t<resourceNames>\t<verb>" line per verb other than get/list/watch
  fetch "$1" || return 1
  awk 'NR > 1 { split($0, p, /[][]/); k = p[1]; gsub(/[ \t]/, "", k)
         if (k == "" || k ~ /^self(subject|rules)/) next
         n = split(p[6], v, " "); for (i = 1; i <= n; i++) if (v[i] !~ /^(get|list|watch)$/) print k "\t" p[4] "\t" v[i] }' "$T/$1" | LC_ALL=C sort -u
}
csv() { paste -sd, - | sed 's/,/, /g'; }
grants() { # sorted changes lines → "kind, kind (verb, verb); kind (verb)": kinds grouped by identical verb sets
  awk -F'\t' '{ k = $1; if ($2 != "") { nm = $2; gsub(/ /, ", ", nm); k = k " [only objects named: " nm "]" }
                if (!(k in vs)) ks[++nk] = k; vs[k] = (vs[k] == "" ? "" : vs[k] ", ") $3 }
       END { for (i = 1; i <= nk; i++) { s = vs[ks[i]]; if (!(s in g)) ss[++ns] = s; g[s] = (g[s] == "" ? "" : g[s] ", ") ks[i] }
             for (i = 1; i <= ns; i++) printf "%s%s (%s)", (i > 1 ? "; " : ""), g[ss[i]], ss[i] }'
}

if ! a="$(reads "$P1")" || ! b="$(reads "$P2")"; then
  echo "kube API reads: not listed (auth can-i --list failed at render). Check before relying on a read: $CHECK."
  echo "kube API changes: not listed either. See every grant in one namespace: $WCHECK. $NOTE"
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

# ── changes ──────────────────────────────────────────────────────────────────────────────────────
wcluster="$(LC_ALL=C comm -12 <(changes "$P1") <(changes "$P2"))"
echo "kube API changes that RBAC grants this ServiceAccount (every verb other than get/list/watch) — in every namespace: $(printf '%s\n' "$wcluster" | grep . | grants | grep . || echo none)."
if all="$($KUBECTL get namespaces -o name "${AS[@]}" 2>/dev/null)" && [ -n "$all" ]; then
  swept="all"; nss="$(printf '%s\n' "$all" | sed 's#^namespace/##')"
else
  swept="some"; nss="$(printf '%s\n' ${KUBE_READS_WRITE_NS:-})"
fi
# the home namespace first, then the rest by name; the lists are read eight at a time
nss="$(printf '%s\n' "$nss" | grep . | grep -vxF -e "$HOME_NS" -e "$P1" -e "$P2" | LC_ALL=C sort -u)"
[ -z "$HOME_NS" ] || nss="$(printf '%s\n%s\n' "$HOME_NS" "$nss" | grep .)"
i=0; for n in $nss; do fetch "$n" & i=$((i + 1)); [ $((i % 8)) -ne 0 ] || wait; done; wait
count=2; total=2; failed=""; : > "$T/.extras"
for n in $nss; do
  total=$((total + 1))
  if w="$(changes "$n")"; then
    count=$((count + 1)); x="$(LC_ALL=C comm -23 <(printf '%s\n' "$w") <(printf '%s\n' "$wcluster") | grep . | grants)"
    [ -z "$x" ] || printf '%s\t%s\n' "$n" "$x" >> "$T/.extras"
  else failed="${failed:+$failed, }$n"; fi
done
# namespaces holding the same extras share one sentence
awk -F'\t' '{ if (!($2 in g)) o[++m] = $2; g[$2] = (g[$2] == "" ? "" : g[$2] ", ") $1 }
     END { for (i = 1; i <= m; i++) printf "%sChanges in %s only: %s.", (i > 1 ? " " : ""), g[o[i]], o[i]; if (m) print "" }' "$T/.extras"
if [ "$swept" = all ]; then cover="Namespaces checked for changes: $([ "$count" = "$total" ] && echo all || echo "$count of") $total."
else cover="Namespaces checked for changes: $(printf '%s\n' "$P1" "$P2" $nss | csv) — the namespace list could not be read, so changes granted in any other namespace are not shown; see one namespace with: $WCHECK."; fi
[ -z "$failed" ] || cover="$cover Not listed (the read failed), so not shown: $failed — see one with: $WCHECK."
echo "$cover $NOTE"
