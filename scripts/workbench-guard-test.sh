#!/usr/bin/env bash
# workbench-guard-test — the decision table of argocd/resources/agentstack/workbench-workflow-guard.yaml
# (the two ValidatingAdmissionPolicies that keep a stack workbench's Workflows off agentstack-loop).
# Each row of scripts/fixtures/workbench-guard/cases.tsv patches a base fixture with a yq expression,
# runs it through `kyverno apply` of the live policy file as the row's requester, then asserts the
# verdict and, for a refusal, the clause from kyverno's message. No cluster.
#
#   devbox run -- bash scripts/workbench-guard-test.sh
set -uo pipefail

ROOT="${DEVBOX_PROJECT_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
POLICY="$ROOT/argocd/resources/agentstack/workbench-workflow-guard.yaml"
FIX="$ROOT/scripts/fixtures/workbench-guard"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
fails=0; n=0
ok()  { n=$((n + 1)); echo "  ok $*"; }
bad() { n=$((n + 1)); echo "  FAIL $*"; fails=$((fails + 1)); }

# Name-only Workflow CRD stub (kyverno CLI maps kind → resource from it). Written here, not committed —
# a CRD-shaped file in the tree is a cluster-scoped power object to the iac-sentinel.
printf -- '---\napiVersion: apiextensions.k8s.io/v1\nkind: CustomResourceDefinition\nmetadata: {name: workflows.argoproj.io}\nspec:\n  group: argoproj.io\n  scope: Namespaced\n  names: {kind: Workflow, plural: workflows}\n  versions:\n    - name: v1alpha1\n      served: true\n      storage: true\n      schema: {openAPIV3Schema: {type: object, x-kubernetes-preserve-unknown-fields: true}}\n' > "$TMP/crds.yaml"

yq 'select(.metadata.name == "workbench-workflow-name")' "$POLICY" > "$TMP/wf.yaml"
yq 'select(.metadata.name == "workbench-pod-identity")' "$POLICY" > "$TMP/pod.yaml"
for p in wf pod; do
  [ "$(grep -c '^kind: ValidatingAdmissionPolicy$' "$TMP/$p.yaml")" -eq 1 ] || { echo "workbench-guard-test: policy $p not found in $POLICY"; exit 1; }
done

userinfo() {  # userinfo <key> → a kyverno UserInfo file for that requester
  local u
  case "$1" in
    wb)   u=system:serviceaccount:oracle-fleet:oracle-workbench ;;
    cwb)  u=system:serviceaccount:circles:circles-workbench ;;
    loop) u=system:serviceaccount:oracle-agents:agentstack-loop ;;
    ctl)  u=system:serviceaccount:argo:argo-workflow-controller ;;
    *)    return 1 ;;
  esac
  printf 'apiVersion: cli.kyverno.io/v1alpha1\nkind: UserInfo\nmetadata: {name: requester}\nuserInfo:\n  username: %s\n' "$u" > "$TMP/user.yaml"
}

verdict() {  # verdict <policy-file> <resource-file> → $GOT = pass|fail|skip|error, kyverno output in $KOUT
  KOUT="$(kyverno apply "$1" --crd-paths "$TMP/crds.yaml" --resource "$2" --userinfo "$TMP/user.yaml" 2>&1)"
  local sum p f e
  sum="$(grep -oE 'pass: [0-9]+, fail: [0-9]+, warn: [0-9]+, error: [0-9]+' <<<"$KOUT" | head -1)"
  [ -n "$sum" ] || { GOT=error; return; }
  p="$(sed -E 's/pass: ([0-9]+).*/\1/' <<<"$sum")"; f="$(sed -E 's/.*fail: ([0-9]+).*/\1/' <<<"$sum")"
  e="$(sed -E 's/.*error: ([0-9]+).*/\1/' <<<"$sum")"
  if [ "$e" -gt 0 ]; then GOT=error; elif [ "$f" -gt 0 ]; then GOT=fail; elif [ "$p" -gt 0 ]; then GOT=pass; else GOT=skip; fi
}

rows=0
while IFS=$'\t' read -r case want clause base user patch; do
  case "$case" in ''|'#'*) continue ;; esac
  rows=$((rows + 1))
  src="$FIX/base-$base.yaml"
  [ -f "$src" ] || { bad "$case: no base $base"; continue; }
  userinfo "$user" || { bad "$case: unknown user $user"; continue; }
  yq "$patch" "$src" > "$TMP/case.yaml" 2>"$TMP/yq.err" || { bad "$case: yq patch failed: $(head -1 "$TMP/yq.err")"; continue; }
  if [ "$patch" != "." ] && cmp -s <(yq . "$src") "$TMP/case.yaml"; then bad "$case: patch changed nothing"; continue; fi
  verdict "$TMP/$base.yaml" "$TMP/case.yaml"
  if [ "$GOT" != "$want" ]; then
    bad "$case: want $want, got $GOT"; grep -E 'failed|Error|^[0-9]+ - ' <<<"$KOUT" | sed 's/^/      /'; continue
  fi
  if [ "$want" = fail ]; then
    tag="workbench-workflow-name ($clause)"; [ "$clause" = b ] && tag="workbench-pod-identity ($clause)"
    grep -qF "$tag" <<<"$KOUT" || { bad "$case: refused, but not by $tag"; grep -E '^[0-9]+ - ' <<<"$KOUT" | sed 's/^/      /'; continue; }
  fi
  ok "$case → $want${clause#-}"
done < "$FIX/cases.tsv"
if [ "$rows" -ge 15 ]; then ok "decision table has $rows rows"; else bad "decision table has only $rows rows"; fi

echo "workbench-guard-test: $((n - fails))/$n passed"
[ "$fails" -eq 0 ]
