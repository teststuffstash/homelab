#!/bin/bash
# vendor-kyverno-policies — (re)fetch the kyverno/policies library rules that policy/component/
# carries, from ONE pinned commit of the `release-1.20` branch, each file rewritten as a generated
# header + the verbatim upstream body. scripts/component-check.sh evaluates them (report-only).
#
#   devbox run -- bash scripts/vendor-kyverno-policies.sh            # rewrite policy/component/ from the pin
#   devbox run -- bash scripts/vendor-kyverno-policies.sh --check    # exit 1 if a re-fetch would change anything
#
# TWO CALLERS, one script (the G12 shape — docs/renovate.md §Gotchas, scripts/upstream-alerts-refresh.sh
# is the first):
#   the seat   after editing MANIFEST below (add/drop a rule, change a local patch) — run, review, commit
#   Renovate   the `git-refs` customManager bumps KYVERNO_POLICIES_SHA below, then this script runs as
#              a `postUpgradeTasks` command on that branch (.github/renovate-global.json), so a library
#              bump is BORN with every vendored file re-fetched; component-check's report on the branch
#              shows what the new upstream text changes. The Renovate container is the SLIM image:
#              bash, curl, sed, awk, grep, coreutils — no yq, no jq, no devbox (and nothing to
#              `install-tool` here). Keep it that way.
#
# WHY release-1.20 (homelab#3704 residual, 2026-11-29). kyverno 1.20 removed execution of the legacy
# kyverno.io ClusterPolicy / PolicyException types, and `release-1.20` of the library removed every
# legacy sample (`.github/legacy-policy-migration.json` there: 462 removed). So every rule is now the
# `-vpol` CEL ValidatingPolicy — there is no legacy file left to pick. Until 2026-11-29 the set was
# `release-1.19` (operator ruling 2026-10-25: per rule the variant WITHOUT a behavioural gap, legacy
# where the migration audit marked the CEL file `partial`/`missing`). The audit's `partial` reasons
# for those rules are kept in each note below, and component-check's findings on this tree were
# compared before/after the move (the PR that made it). Two upstream files ship `Deny` (require-probes,
# check-deprecated-apis); the audit itself says "restore Audit", and PATCHES does exactly that.
# require-probes also gets the legacy scope back (DaemonSet/Deployment/StatefulSet, regular
# containers): upstream's wider scope added 30 findings on this tree, all Jobs/CronJobs or
# init containers.
# disallow-default-namespace reads `namespaceObject`, which no offline CLI run has; PATCHES reads
# `request.namespace` instead (the same namespace — what the legacy rule read). The vpol files load on the kyverno
# 1.19.2 CLI too. The library publishes no release tags, so the pin is
# a branch head; the REF moves with the kyverno CLI minor.
#
# PINS — the two lines below are read by Renovate (git-refs digest, depName kyverno/policies) and by
# scripts/dependency-coverage.py (class 18, docs/dependency-classes.yaml). Keep REF first, SHA next,
# no blank line between, bare 40-hex value.
KYVERNO_POLICIES_REF=release-1.20
KYVERNO_POLICIES_SHA=3a7e5e95cb2e19c91e928dbc232a5c182903fe53
#
# MANIFEST — one line per vendored file: `<upstream path>|<local file>|<choice>|<note>`.
#   choice  cel      the `-vpol` CEL ValidatingPolicy (the only kind release-1.20 ships)
#   note    free text for the header; the migration audit's verdict vs the legacy rule, its `reason`
#           quoted for every `partial`/`missing`
# Every rule is audit-only upstream (validationFailureAction: Audit / validationActions: [Audit]) —
# a rule that is not would need a local patch, which only PATCHES below may apply.
# Skipped on purpose (operator 2026-10-25): require-drop-all, require-drop-cap-net-raw (inside the PSS
# restricted profile component-check renders from the kyverno-policies chart), disallow-empty-ingress-
# host, disallow-helm-tiller, require-labels, application-prevent-default-project (platform
# Applications use `default` by design).
MANIFEST='
best-practices-vpol/require-pod-requests-limits/require-pod-requests-limits.yaml|require-pod-requests-limits.yaml|cel|audit: equivalent — "Both require nonempty CPU/memory requests and memory limits on every regular, init and ephemeral Pod container, with Audit/background behavior."
best-practices-vpol/disallow-latest-tag/disallow-latest-tag.yaml|disallow-latest-tag.yaml|cel|audit (vs the legacy rule used until 2026-11-29): PARTIAL — "Target checks explicit image tags and :latest only on regular containers; legacy checks regular, init and ephemeral containers in both rules. Init/ephemeral tag checks are omitted."
best-practices-vpol/require-ro-rootfs/require-ro-rootfs.yaml|require-ro-rootfs.yaml|cel|audit (vs the legacy rule used until 2026-11-29): PARTIAL — "Read-only-root-filesystem predicate is retained, but target requires it for init and ephemeral containers as well as regular containers; legacy checks only regular containers. This changes accepted workloads."
best-practices-vpol/require-probes/require-probes.yaml|require-probes.yaml|cel|audit (vs the legacy rule used until 2026-11-29): PARTIAL — "Target checks at least one liveness/readiness/startup probe, but changes Audit to Deny and expands regular containers to init/ephemeral containers. Its explicit CronJob match also reads spec.template rather than spec.jobTemplate.spec.template."
best-practices-vpol/restrict-image-registries/restrict-image-registries.yaml|restrict-image-registries.yaml|cel|audit (vs the legacy rule used until 2026-11-29): PARTIAL — "target mixes pods and pods/ephemeralcontainers in match resources and loses default controller autogeneration. CLI apply to a Deployment using example:test produced no target evaluation, whereas legacy Pod rules autogenerate controller checks." LOCAL PATCH: the allowlist (see PATCHES in scripts/vendor-kyverno-policies.sh)
best-practices-vpol/disallow-default-namespace/disallow-default-namespace.yaml|disallow-default-namespace.yaml|cel|audit (vs the legacy rule used until 2026-11-29): PARTIAL — "legacy disables autogen and explicitly limits controllers to DaemonSet/Deployment/Job/StatefulSet, while target leaves default autogeneration enabled, additionally covering ReplicaSet/ReplicationController/CronJob."
best-practices-vpol/check-deprecated-apis/check-deprecated-apis.yaml|check-deprecated-apis.yaml|cel|audit (vs the legacy rule used until 2026-11-29): PARTIAL — "Target covers the five removal cohorts (1.25/1.26/1.27/1.29/1.32) and relevant API versions/kinds, but validationActions=Deny changes the legacy Audit-only behavior."
best-practices-vpol/restrict-node-port/restrict-node-port.yaml|restrict-node-port.yaml|cel|audit: equivalent — "Same Service NodePort prohibition and Audit/background behavior."
best-practices-vpol/restrict-service-external-ips/restrict-service-external-ips.yaml|restrict-service-external-ips.yaml|cel|audit (vs the legacy rule used until 2026-11-29): PARTIAL — "Target allows explicitly empty externalIPs lists, whereas the legacy CEL requires the field to be absent and the pattern uses a negation anchor forbidding it."
best-practices-vpol/disallow-cri-sock-mount/disallow-cri-sock-mount.yaml|disallow-cri-sock-mount.yaml|cel|audit (vs the legacy rule used until 2026-11-29): PARTIAL — "Target checks all four socket families, but replaces exact negative path patterns with unanchored regular expressions with unescaped dots. For example a hostPath ending dockerXsock or /var/run/docker.sock.backup is newly rejected."
other-vpol/restrict-wildcard-verbs/restrict-wildcard-verbs.yaml|restrict-wildcard-verbs.yaml|cel|audit: equivalent — "Same Role/ClusterRole '"'"'*'"'"' verb prohibition."
other-vpol/restrict-wildcard-resources/restrict-wildcard-resources.yaml|restrict-wildcard-resources.yaml|cel|audit: equivalent — "Same Role/ClusterRole '"'"'*'"'"' resource prohibition."
other-vpol/restrict-escalation-verbs-roles/restrict-escalation-verbs-roles.yaml|restrict-escalation-verbs-roles.yaml|cel|audit (vs the legacy rule used until 2026-11-29): PARTIAL — "Target additionally rejects '"'"'*'"'"' in all three dimensions, so wildcard-only RBAC permissions change from permitted to prohibited." (restrict-wildcard-verbs/-resources already own the wildcard case)
other-vpol/restrict-binding-clusteradmin/restrict-binding-clusteradmin.yaml|restrict-binding-clusteradmin.yaml|cel|audit: equivalent — "Same roleRef.name != cluster-admin requirement on both binding kinds."
other-vpol/restrict-binding-system-groups/restrict-binding-system-groups.yaml|restrict-binding-system-groups.yaml|cel|audit: equivalent — "All three binding subject prohibitions retained: system:anonymous, system:unauthenticated and system:masters."
other-vpol/restrict-secret-role-verbs/restrict-secret-role-verbs.yaml|restrict-secret-role-verbs.yaml|cel|audit: equivalent — "Same get/list/watch prohibition for Secret rules in both Role and ClusterRole."
other-vpol/restrict-clusterrole-nodesproxy/restrict-clusterrole-nodesproxy.yaml|restrict-clusterrole-nodesproxy.yaml|cel|audit (vs the legacy rule used until 2026-11-29): PARTIAL — "Legacy flattening denies when nodes/proxy occurs in any rule and core API group occurs in any rule. Target correlates both in the same rule and dereferences rule.resources without guarding nonResourceURLs rules. Not the same accepted set." Measured on the move: the CEL rule no longer reads `resources: ["*"]` as nodes/proxy, so agent-read-infra and the five crossplane aggregate roles (their exemption dropped) stop being findings here; a wildcard resource stays a restrict-wildcard-resources finding
other-vpol/restrict-sa-automount-sa-token/restrict-sa-automount-sa-token.yaml|restrict-sa-automount-sa-token.yaml|cel|audit: equivalent — "Same ServiceAccount automountServiceAccountToken=false requirement."
other-vpol/prevent-bare-pods/prevent-bare-pods.yaml|prevent-bare-pods.yaml|cel|audit: equivalent — "Same Pod ownerReferences presence check with autogen disabled; no controller templates rejected as bare Pods."
argo-vpol/application-field-validation/application-field-validation.yaml|application-field-validation.yaml|cel|audit (vs the legacy rule used until 2026-11-29): MISSING — "No eligible CEL target validates Application source path/chart exclusivity and destination server/name exclusivity"; the CEL file landed on release-1.20 after the audit (kyverno/policies#1617/#1579)
argo-vpol/applicationset-name-matches-project/applicationset-name-matches-project.yaml|applicationset-name-matches-project.yaml|cel|audit (vs the legacy rule used until 2026-11-29): MISSING — "No eligible target matches ApplicationSet and requires spec.template.spec.project to equal metadata.name"; the CEL file landed on release-1.20 after the audit (kyverno/policies#1617/#1579)
'
# PATCHES — the ONLY edits applied to an upstream body, each a sed expression keyed by local file.
# restrict-image-registries ships a placeholder allowlist (`eu.foo.io/* | bar.io/*`, "requires
# customization"); ours is the platform's registry set: the three public registries the manifests
# pull from (ghcr.io, docker.io, quay.io), registry.k8s.io (metrics-server et al.), mcr.microsoft.com
# (the Playwright image class), the two platform services whose vendor publishes nowhere else
# (xpkg.crossplane.io — Crossplane packages; code.forgejo.org — Forgejo's images), the first-party
# push registry (registry.teststuff.net, ADR-121) and the ADR-091 pull-through mirror VIPs
# (192.168.40.20 docker.io · .21 ghcr · .31 mcr — SERVICES.md §Registry mirrors) that kata rides and
# VMs pull through. A bare `nginx:1.2` (implicit docker.io) is a finding by construction — the glob
# needs the host — and that is the reading, not a defect (2026-10-25 master: every registry finding
# but one is a bare Docker Hub ref; the one is infisical's redis subchart default on mirror.gcr.io).
REGISTRY_ALLOWLIST='ghcr.io/* | docker.io/* | quay.io/* | registry.k8s.io/* | mcr.microsoft.com/* | xpkg.crossplane.io/* | code.forgejo.org/* | registry.teststuff.net/* | 192.168.40.20/* | 192.168.40.21/* | 192.168.40.31/*'
patch_body() {   # patch_body <local file> <body file> — in place
  case "$1" in
    restrict-image-registries.yaml)
      # the glob list becomes the CEL prefix list the vpol body uses (`ghcr.io/*` == startsWith('ghcr.io/'))
      local cel; cel="$(printf '%s' "$REGISTRY_ALLOWLIST" | tr -d ' ' | tr '|' '\n' | sed "s#\*\$##; s#.*#container.image.startsWith('&')#" | paste -sd'|' | sed 's#|# || #g')"
      sed -i "s#container.image.startsWith('eu.foo.io/') || container.image.startsWith('bar.io/')#$cel#" "$2"
      grep -qF -- "$cel" "$2" || { echo "vendor-kyverno-policies: restrict-image-registries: upstream placeholder allowlist not found — the PATCH no longer applies, re-read the upstream file" >&2; exit 2; };;
    disallow-default-namespace.yaml)
      # upstream reads `namespaceObject`, which an offline CLI run never has (every Pod/controller is
      # an ERROR, not a verdict); `request.namespace` is the same namespace and survives autogen
      # (`object.metadata.namespace` does not: an autogen'd controller rule sees the pod template)
      sed -i "s#namespaceObject.metadata.name != 'default'#request.namespace != 'default'#" "$2"
      grep -qF "request.namespace != 'default'" "$2" || { echo "vendor-kyverno-policies: $1: the namespaceObject PATCH no longer applies, re-read the upstream file" >&2; exit 2; };;
    require-probes.yaml)
      # the migration audit's PARTIAL reasons, undone: upstream autogens onto jobs/cronjobs/replicasets
      # and checks init + ephemeral containers; the legacy rule (and this report until 2026-11-29)
      # covered DaemonSet/Deployment/StatefulSet and regular containers only
      sed -i -E 's#^(      controllers: )\["deployments", "statefulsets", "daemonsets", "jobs", "cronjobs", "replicasets"\]#\1["deployments", "statefulsets", "daemonsets"]#' "$2"
      sed -i 's#object.spec.containers + object.spec.?initContainers.orValue(\[\]) + object.spec.?ephemeralContainers.orValue(\[\])#object.spec.containers#' "$2"
      grep -qF 'controllers: ["deployments", "statefulsets", "daemonsets"]' "$2" && ! grep -q 'initContainers' "$2" \
        || { echo "vendor-kyverno-policies: $1: the controllers/containers PATCH no longer applies, re-read the upstream file" >&2; exit 2; }
      sed -i -E 's#^( {1,2})validationActions: \[ *"?Deny"? *\]#\1validationActions: [Audit]#' "$2"
      grep -qE '^ {1,2}validationActions: \[Audit\]' "$2" || { echo "vendor-kyverno-policies: $1: the Deny→Audit PATCH no longer applies, re-read the upstream file" >&2; exit 2; };;
    check-deprecated-apis.yaml)
      # upstream ships Deny; the migration audit's own remedy is "restore Audit" (the set is audit-only)
      sed -i -E 's#^( {1,2})validationActions: \[ *"?Deny"? *\]#\1validationActions: [Audit]#' "$2"
      grep -qE '^ {1,2}validationActions: \[Audit\]' "$2" || { echo "vendor-kyverno-policies: $1: the Deny→Audit PATCH no longer applies, re-read the upstream file" >&2; exit 2; };;
  esac
}
set -euo pipefail
cd "$(dirname "$0")/.."
DEST=policy/component
RAW="https://raw.githubusercontent.com/kyverno/policies/$KYVERNO_POLICIES_SHA"
CHECK=false
case "${1:-}" in
  --check) CHECK=true;;
  "") ;;
  -h|--help) sed -n '2,8p' "$0"; exit 0;;
  *) echo "vendor-kyverno-policies: unknown arg $1" >&2; exit 2;;
esac
[[ "$KYVERNO_POLICIES_SHA" =~ ^[0-9a-f]{40}$ ]] || { echo "vendor-kyverno-policies: KYVERNO_POLICIES_SHA is not a 40-hex commit" >&2; exit 2; }
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT

fetch() {   # fetch <upstream path> <out>
  curl -fsSL --retry 3 -o "$2" "$RAW/$1" || { echo "vendor-kyverno-policies: fetch failed: $RAW/$1" >&2; exit 2; }
  [ -s "$2" ] || { echo "vendor-kyverno-policies: empty body: $1" >&2; exit 2; }
}
header() {   # header <upstream path> <local file> <choice> <note>
  local kind; kind=$(awk '/^kind:/{print $2; exit}' "$tmp/body")
  local patched=""; case "$2" in
    restrict-image-registries.yaml) patched=" — LOCAL PATCH applied (allowlist only; PATCHES in the script)";;
    require-probes.yaml) patched=" — LOCAL PATCH applied (Deny → Audit; legacy controller + container scope; PATCHES in the script)";;
    check-deprecated-apis.yaml) patched=" — LOCAL PATCH applied (Deny → Audit only; PATCHES in the script)";;
    disallow-default-namespace.yaml) patched=" — LOCAL PATCH applied (namespaceObject → request.namespace; PATCHES in the script)";;
  esac
  cat <<EOF
# VENDORED from github.com/kyverno/policies — $1
# ref: $KYVERNO_POLICIES_REF @ $KYVERNO_POLICIES_SHA — GENERATED by scripts/vendor-kyverno-policies.sh; do not hand-edit (a
# Renovate SHA bump re-runs the script; the seat runs it after editing its MANIFEST). Body below the
# header is the upstream file verbatim$patched.
# license: Apache-2.0, Copyright The Kyverno Authors — copy in policy/component/LICENSE-kyverno-policies
# (Apache-2.0 §4(a); one-way compatible with this repo's AGPL-3.0; upstream ships no NOTICE file).
# choice: $3 ($kind) — $4
# Evaluated report-only by scripts/component-check.sh.
EOF
}

# the generated set, built in $tmp/out
mkdir -p "$tmp/out"
n=0
while IFS='|' read -r path local choice note; do
  [ -n "$path" ] || continue
  n=$((n+1))
  fetch "$path" "$tmp/body"
  patch_body "$local" "$tmp/body"
  grep -qE '^ {1,2}(validationFailureAction: Audit|validationActions:( \[Audit\]| *$))' "$tmp/body" \
    || { echo "vendor-kyverno-policies: $path is not Audit (after PATCHES) — refusing (the set is audit-only; add a PATCH deliberately or drop the rule)" >&2; exit 2; }
  if grep -qE '^ {1,2}validationActions: *$' "$tmp/body"; then
    grep -A1 -E '^ {1,2}validationActions: *$' "$tmp/body" | grep -qE '^ +- Audit$' \
      || { echo "vendor-kyverno-policies: $path validationActions is not [Audit]" >&2; exit 2; }
  fi
  { header "$path" "$local" "$choice" "$note"; cat "$tmp/body"; } > "$tmp/out/$local"
done <<<"$MANIFEST"
[ "$n" -gt 0 ] || { echo "vendor-kyverno-policies: empty MANIFEST" >&2; exit 2; }
fetch LICENSE "$tmp/out/LICENSE-kyverno-policies"

# what is vendored today = every file whose first line carries the VENDORED marker, plus the license
committed=$(grep -l '^# VENDORED from github.com/kyverno/policies' "$DEST"/*.yaml 2>/dev/null || true)
if $CHECK; then
  rc=0
  for f in "$tmp/out"/*; do
    b=$(basename "$f")
    if [ ! -f "$DEST/$b" ]; then echo "vendor-kyverno-policies --check: MISSING $DEST/$b"; rc=1
    elif ! cmp -s "$f" "$DEST/$b"; then echo "vendor-kyverno-policies --check: DRIFT $DEST/$b (re-fetch at $KYVERNO_POLICIES_SHA differs)"; diff -u "$DEST/$b" "$f" | sed -n '1,20p' || true; rc=1; fi
  done
  for f in $committed; do
    [ -f "$tmp/out/$(basename "$f")" ] || { echo "vendor-kyverno-policies --check: STALE $f (vendored, but not in MANIFEST)"; rc=1; }
  done
  [ "$rc" -eq 0 ] && echo "vendor-kyverno-policies --check: $n policies + LICENSE in sync with $KYVERNO_POLICIES_REF @ ${KYVERNO_POLICIES_SHA:0:12}"
  exit "$rc"
fi
for f in $committed; do rm -f "$f"; done
cp "$tmp/out"/* "$DEST/"
echo "vendor-kyverno-policies: wrote $n policies + LICENSE-kyverno-policies to $DEST/ from $KYVERNO_POLICIES_REF @ ${KYVERNO_POLICIES_SHA:0:12}"
