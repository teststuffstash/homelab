#!/usr/bin/env bash
# kube-reads-test.sh — agents/kube-reads.sh against a recorded `kubectl auth can-i --list` per
# namespace. The stub kubectl serves $FX/<namespace> (a missing file = the read fails) and
# $FX/.namespaces for `get namespaces -o name`; the script under test is the real one, run whole.
# Every expected text below is written out from the fixture rows above it, by the header's rules:
# a grant in BOTH probe namespaces is cluster-wide, anything else is that namespace's own; a change
# is any verb other than get/list/watch; kinds with the same verb set share one group.
# Rides `devbox run deep-dig-test` (the dig is a caller); alone: bash agents/kube-reads-test.sh
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="${KUBE_READS_SCRIPT:-$HERE/kube-reads.sh}"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
FX="$TMP/fx"; BIN="$TMP/bin"; mkdir -p "$BIN"
cat > "$BIN/kubectl" <<STUB
#!/bin/bash
echo "kubectl \$*" >> "$TMP/calls"
case "\$*" in
  "get namespaces -o name") [ -f "$FX/.namespaces" ] && sed 's#^#namespace/#' "$FX/.namespaces" || { echo Forbidden >&2; exit 1; };;
  "auth can-i --list -n "*) [ -f "$FX/\$5" ] && cat "$FX/\$5" || { echo Forbidden >&2; exit 1; };;
  *) exit 1;;
esac
STUB
chmod +x "$BIN/kubectl"
PASS=0; FAIL=0
ok()  { PASS=$((PASS + 1)); printf '  ok   %s\n' "$1"; }
bad() { FAIL=$((FAIL + 1)); printf '  FAIL %s\n' "$1"; [ $# -lt 2 ] || printf '%s\n' "$2" | sed 's/^/       /'; }
same() { # <name> <expected> <got>
  [ "$2" = "$3" ] && ok "$1" || bad "$1" "$(diff <(printf '%s\n' "$2") <(printf '%s\n' "$3"))"
}
row() { printf '%-34s %-22s %-18s %s\n' "$1" "${4:-[]}" "[${3:-}]" "[$2]"; } # <resource> <verbs> [names] [non-resource urls]
base() { # the rows every ServiceAccount has: the header, the self-reviews, one non-resource URL, two cluster-wide reads
  echo 'Resources                          Non-Resource URLs      Resource Names     Verbs'
  row selfsubjectaccessreviews.authorization.k8s.io create
  row selfsubjectrulesreviews.authorization.k8s.io create
  row '' get '' '[/healthz]'
  row pods 'get list watch'
  row nodes 'get list'
}
world() { rm -rf "$FX"; mkdir -p "$FX"; : > "$TMP/calls"; for n in "$@"; do base > "$FX/$n"; done; printf '%s\n' "$@" > "$FX/.namespaces"; }
run() { PATH="$BIN:$PATH" KUBE_READS_SA_NS_FILE="$TMP/sa-ns" bash "$SCRIPT" "$@" 2>"$TMP/err"; }
echo agents > "$TMP/sa-ns"
CHK='kubectl auth can-i get <kind> -n <ns> — a `no` (or a Forbidden) is a fact to report, never an empty answer'
NOTE="A grant listed here is what RBAC allows, not permission to act: this brief's rules decide what you may change."
HEAD="kube API changes that RBAC grants this ServiceAccount (every verb other than get/list/watch) — in every namespace:"
READS="kube API reads (this pod's ServiceAccount, listed at start) — in every namespace: nodes, pods."
LAST="Anything not listed, or another namespace: $CHK."

printf '\033[1m── kube-reads ──\033[0m\n'

# 1. no changes anywhere. Four namespaces, the same base rows in each: reads = nodes, pods cluster-wide;
#    the home's one extra read (configmaps get) is "in agents only"; a read limited to a named object
#    (secrets [get] on `tok`) is NOT a read of the kind. No verb but get/list/watch → changes "none".
world kube-public kube-node-lease agents kube-system
row configmaps 'get list' >> "$FX/agents"; row secrets get tok >> "$FX/agents"
out="$(run)"; rc=$?
[ "$rc" = 0 ] && ok "exits 0" || bad "exit" "rc=$rc"
same "no changes: the reads paragraph, then changes 'none' with the namespace count and the fixed sentence" "$READS
In agents only: configmaps.
$LAST
$HEAD none.
Namespaces checked for changes: all 4. $NOTE" "$out"
same "the reads paragraph is the first three lines, unchanged" "$READS
In agents only: configmaps.
$LAST" "$(printf '%s\n' "$out" | sed -n 1,3p)"
! grep -vxE 'kubectl (auth can-i --list -n [a-z0-9-]+|get namespaces -o name)' "$TMP/calls" | grep -q . \
  && ok "every kubectl call is a read with no client flag (auth can-i --list -n <ns>, get namespaces -o name)" || bad "calls" "$(cat "$TMP/calls")"
same "each namespace's list is read exactly once" "kubectl auth can-i --list -n agents
kubectl auth can-i --list -n kube-node-lease
kubectl auth can-i --list -n kube-public
kubectl auth can-i --list -n kube-system" "$(grep 'can-i' "$TMP/calls" | sort)"

# 2. namespaced changes at home: configmaps get/list/create/patch and workflowtaskresults create/patch in
#    agents → same verb set (create, patch), one group; get and list are not changes.
world kube-public kube-node-lease agents kube-system
row configmaps 'get list create patch' >> "$FX/agents"; row workflowtaskresults.argoproj.io 'create patch' >> "$FX/agents"
same "changes at home: named under the home namespace, kinds with one verb set grouped" "$READS
In agents only: configmaps.
$LAST
$HEAD none.
Changes in agents only: configmaps, workflowtaskresults.argoproj.io (create, patch).
Namespaces checked for changes: all 4. $NOTE" "$(run)"

# 3. a change in ANOTHER namespace, on a subresource: pods/exec create in kube-system only. The reads
#    paragraph cannot see it (pods/exec has no get/list); the changes paragraph names the namespace.
world kube-public kube-node-lease agents kube-system
row pods/exec create >> "$FX/kube-system"
same "a subresource grant in another namespace (pods/exec in kube-system) is found and named" "$READS
$LAST
$HEAD none.
Changes in kube-system only: pods/exec (create).
Namespaces checked for changes: all 4. $NOTE" "$(run)"

# 4. a change limited to named objects is SHOWN, marked; two rows of one kind with different names stay apart.
world kube-public kube-node-lease agents kube-system
row configmaps 'get patch' 'ledger seen' >> "$FX/agents"; row configmaps delete old >> "$FX/agents"
same "a resourceNames-limited change is shown, marked as limited to the named objects" "$READS
$LAST
$HEAD none.
Changes in agents only: configmaps [only objects named: ledger, seen] (patch); configmaps [only objects named: old] (delete).
Namespaces checked for changes: all 4. $NOTE" "$(run)"

# 5. cluster-wide changes (present in BOTH probe namespaces, here in all four): pods get/list/watch/create/delete
#    and pods/log create/delete share (create, delete); secrets `*` is its own group; deployments.apps/scale
#    update+patch → (patch, update). The home adds workflows delete on top; a cluster-wide grant is not
#    repeated under a namespace.
world kube-public kube-node-lease agents kube-system
for n in kube-public kube-node-lease agents kube-system; do
  { echo 'Resources                          Non-Resource URLs      Resource Names     Verbs'
    row pods 'get list watch create delete'; row pods/log 'create delete'; row nodes 'get list'
    row secrets '*'; row deployments.apps/scale 'update patch'; } > "$FX/$n"
done
row workflows.argoproj.io 'get list delete' >> "$FX/agents"
same "cluster-wide changes: verbs per kind, grouped by verb set, '*' kept, not repeated per namespace" "kube API reads (this pod's ServiceAccount, listed at start) — in every namespace: nodes, pods, secrets.
In agents only: workflows.argoproj.io.
$LAST
$HEAD deployments.apps/scale (patch, update); pods, pods/log (create, delete); secrets (*).
Changes in agents only: workflows.argoproj.io (delete).
Namespaces checked for changes: all 4. $NOTE" "$(run)"

# 6. the same extra in two namespaces is one sentence; the home namespace leads, the rest by name.
world kube-public kube-node-lease agents stack-b stack-a
row workflows.argoproj.io create >> "$FX/stack-a"; row workflows.argoproj.io create >> "$FX/stack-b"; row configmaps patch >> "$FX/agents"
same "namespaces with the same extras share one sentence; home first" "$READS
$LAST
$HEAD none.
Changes in agents only: configmaps (patch). Changes in stack-a, stack-b only: workflows.argoproj.io (create).
Namespaces checked for changes: all 5. $NOTE" "$(run)"

# 7. --ns names the home namespace (the jail's impersonating form), over the ServiceAccount file.
world kube-public kube-node-lease agents other
row configmaps patch >> "$FX/other"
same "--ns sets the home namespace" "Changes in other only: configmaps (patch)." "$(run --ns other | sed -n 4p)"

# 8a. failed list read, at the probes: both paragraphs say so, with their check commands; exit 0.
world agents; rm "$FX/.namespaces"
out="$(run)"; rc=$?
same "probe read fails: both paragraphs say not listed, each with its check command; still exit 0 (rc=$rc)" "0
kube API reads: not listed (auth can-i --list failed at render). Check before relying on a read: $CHK.
kube API changes: not listed either. See every grant in one namespace: kubectl auth can-i --list -n <ns>. $NOTE" "$rc
$out"

# 8b. one namespace's list fails during the sweep: it is named as not shown, and not counted (4 of 5 read).
world kube-public kube-node-lease agents kube-system broken; rm "$FX/broken"
row pods/exec create >> "$FX/kube-system"
out="$(run)"; rc=$?
same "a namespace whose list read fails is named as not shown (rc=$rc)" "0
Changes in kube-system only: pods/exec (create).
Namespaces checked for changes: 4 of 5. Not listed (the read failed), so not shown: broken — see one with: kubectl auth can-i --list -n <ns>. $NOTE" "$rc
$(printf '%s\n' "$out" | sed -n '4,$p')"

# 8c. the namespace list cannot be read: only the home and the declared set (KUBE_READS_WRITE_NS) are
#     checked, and the output says the rest is NOT shown — kube-system's exec grant is found only when declared.
world kube-public kube-node-lease agents kube-system; rm "$FX/.namespaces"
row pods/exec create >> "$FX/kube-system"; row configmaps patch >> "$FX/agents"
same "namespaces unlistable, nothing declared: home only, and the gap is stated" "$HEAD none.
Changes in agents only: configmaps (patch).
Namespaces checked for changes: kube-public, kube-node-lease, agents — the namespace list could not be read, so changes granted in any other namespace are not shown; see one namespace with: kubectl auth can-i --list -n <ns>. $NOTE" "$(run | sed -n '3,$p')"
: > "$TMP/calls"
same "namespaces unlistable, kube-system declared: its grant is shown, the gap still stated" "$HEAD none.
Changes in agents only: configmaps (patch). Changes in kube-system only: pods/exec (create).
Namespaces checked for changes: kube-public, kube-node-lease, agents, kube-system — the namespace list could not be read, so changes granted in any other namespace are not shown; see one namespace with: kubectl auth can-i --list -n <ns>. $NOTE" "$(KUBE_READS_WRITE_NS=kube-system run | sed -n '3,$p')"

# 9. the callers' embeddings. The responder flattens with tr '\n' ' ' into one paragraph
#    (responder-argo.yaml); the dig and intake indent every line after the first (sed '2,$s/^/…/').
world kube-public kube-node-lease agents kube-system
row configmaps 'get list create patch' >> "$FX/agents"; row pods/exec create >> "$FX/kube-system"
same "flattened (the responder's tr): one paragraph of whole sentences" "$READS In agents only: configmaps. $LAST $HEAD none. Changes in agents only: configmaps (create, patch). Changes in kube-system only: pods/exec (create). Namespaces checked for changes: all 4. $NOTE " "$(run | tr '\n' ' ')"
same "indented (the dig's and intake's sed): six lines, every one after the first indented" "kube API reads
      In agents only
      Anything not l
      kube API chang
      Changes in age
      Namespaces che" "$(run | sed '2,$s/^/      /' | awk '{ print substr($0, 1, NR == 1 ? 14 : 20) }')"

printf '%d passed, %d failed\n' "$PASS" "$FAIL"
[ "$FAIL" = 0 ]
