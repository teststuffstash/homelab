#!/usr/bin/env bash
# manifest-lint — schema-validate the raw manifests ArgoCD applies (platform-lane tier 1).
#
#   devbox run manifest-lint
#
# WHY: `argocd/resources/**` is the ONE path tier where CI is the only gate — it is deliberately
# unowned in CODEOWNERS, and a merge there IS the deploy. Until this existed the repo's required
# `ci` check was `argocd-validate-pins`, which proves a pinned OCI chart still renders and looks at
# nothing else: a hand-written Deployment with a typo'd field passed CI and failed at sync.
# "Automerge safety is a function of check coverage, not of the path"
# (docs/agents/iac-lane.md §The platform lane).
#
# HONESTY REQUIREMENT: kubeconform cannot check CRs whose CRD schema it doesn't have (ArgoCD
# Applications, AgentStacks, Prometheus rules...). Those are SKIPPED, not validated — and a check
# that reports success while skipping most of its input is the FU-125 / FU-108 / FU-131 failure
# class this platform keeps paying for. So the skip count is printed loudly every run, and a run
# where NOTHING was validated fails. CiliumNetworkPolicy/CiliumClusterwideNetworkPolicy left this
# class 2026-09-05 (homelab#1200): schema-validated below via a VENDORED CRD schema, not fetched —
# see scripts/schemas/README.md for why (offline CI, FU-197) and how to re-generate it on a Cilium
# bump. That schema only covers the CNPs that exist as literal top-level manifests; the CNPs
# rendered inside argocd/resources/agentstack/composition.yaml are go-templated strings inside a
# Crossplane Composition — kubeconform never sees them as a document, so this gate has no opinion
# on them (they stay hand-reviewed, same as the Composition's other embedded kinds).
set -euo pipefail
cd "$(dirname "$0")/.."

DIRS="${*:-argocd/resources argocd/platform}"
K8S_VERSION="${K8S_VERSION:-1.36.1}"

# scripts/schemas/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json is kubeconform's own
# CRD-schema layout (lowercase kind); `default` keeps the upstream fetch as the fallback for every
# built-in kind. Order matters: the local vendor is tried first so a CNP never round-trips to the
# network.
SCHEMA_LOCATIONS="-schema-location scripts/schemas/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json -schema-location default"

# YAML under these paths is INPUT to something else, never applied: helm values consumed by an
# Application, and kustomize configMapGenerator sources. Listed explicitly rather than auto-skipping
# every doc without a `kind:` — a real manifest that LOST its kind must still fail loudly.
# kustomization.yaml is excluded as a CLASS: kustomize input, not an applied resource — no schema
# exists for it upstream, so it only ever rode the missing-schema skip, and when GitHub raw returns
# a non-404 error for that guaranteed-miss fetch the whole lint reds (PR#1099, 2026-08-31; the
# uncached-schema-fetch flake class is FU-197).
NOT_MANIFESTS='argocd/platform/values/|argocd/resources/otel-collector/otel-config\.yaml|(^|/)kustomization\.yaml$'

echo "manifest-lint: kubeconform ${K8S_VERSION} over ${DIRS}"
files=$(find $DIRS -name '*.yaml' -o -name '*.yml' 2>/dev/null | grep -Ev "$NOT_MANIFESTS" | sort)
[ -n "$files" ] || { echo "manifest-lint: FAIL — no manifests found under ${DIRS}" >&2; exit 1; }

# -ignore-missing-schemas: skip unknown CRs rather than fail (we do not vendor every CRD schema).
# -strict: reject unknown fields in the kinds we DO know — that is the typo class this exists for.
out="$(printf '%s\n' "$files" | xargs kubeconform \
  -kubernetes-version "$K8S_VERSION" -strict -ignore-missing-schemas -summary $SCHEMA_LOCATIONS 2>&1)" || rc=$?
echo "$out"

# Summary line shape: "Summary: N resources found in M files - Valid: V, Invalid: I, Errors: E, Skipped: S"
valid=$(printf '%s' "$out" | sed -n 's/.*Valid: \([0-9]*\).*/\1/p' | tail -1)
skipped=$(printf '%s' "$out" | sed -n 's/.*Skipped: \([0-9]*\).*/\1/p' | tail -1)
: "${valid:=0}"; : "${skipped:=0}"

if [ "${rc:-0}" != "0" ]; then
  echo "manifest-lint: FAIL — kubeconform rejected a manifest (see above)" >&2
  exit 1
fi
if [ "$valid" -eq 0 ]; then
  echo "manifest-lint: FAIL — 0 resources validated (${skipped} skipped). A check that validates" >&2
  echo "  nothing must not report green; either the schemas broke or the paths moved." >&2
  exit 1
fi
echo "manifest-lint: OK — ${valid} validated, ${skipped} SKIPPED (no local CRD schema: Applications,"
echo "  AgentStacks, PrometheusRules…). Skipped resources are NOT checked — vendoring those CRD"
echo "  schemas is what would close the gap (CiliumNetworkPolicy/CiliumClusterwideNetworkPolicy"
echo "  left this class 2026-09-05, homelab#1200 — see scripts/schemas/README.md)."

# ── XRD claim-spec defaults (G4 class fix, 2026-10-10) ───────────────────────────────────────
# A schema `default:` under an XRD's spec is stamped by the API server into every STORED XR that
# omits the field; the XR in git lacks it, so each ArgoCD app applying one sits OutOfSync — and
# `ignoreDifferences` cannot hide it under RespectIgnoreDifferences=true (it would never apply
# from git). Bitten each time a defaulted AgentStack field landed (#1688, #2184: every stack's
# agent-fixer app, docs/dependency-upgrades.md §Gap register G4). The rule: a field's default
# lives where it is READ (the Composition's template fallback), never in the schema. Allowlist
# only with an inline reason on the default line: `default: x # xrd-default-ok: <reason>`.
XRD_DEFAULTS_Q='select(.kind == "CompositeResourceDefinition") | .spec.versions[].schema.openAPIV3Schema.properties.spec
  | .. | select(tag == "!!map" and has("default") and (path | .[-1]) != "properties") | .default
  | select((line_comment | test("xrd-default-ok: *[^ ]")) | not) | path | join(".")'
xrd_bad=""
for f in $(printf '%s\n' "$files" | xargs grep -l '^kind: CompositeResourceDefinition' || true); do
  hits="$(yq -r "$XRD_DEFAULTS_Q" "$f")" || { echo "manifest-lint: FAIL — yq could not read XRD $f" >&2; exit 1; }
  [ -n "$hits" ] && xrd_bad="${xrd_bad}$(printf '%s\n' "$hits" | sed "s|^|    $f: |")"$'\n'
done
if [ -n "$xrd_bad" ]; then
  echo "manifest-lint: FAIL — schema default(s) under an XRD's spec (the G4 OutOfSync class). Move" >&2
  echo "  the default into the Composition where the field is read, or allowlist it inline with" >&2
  echo "  '# xrd-default-ok: <reason>' (docs/dependency-upgrades.md §Gap register G4):" >&2
  printf '%s' "$xrd_bad" >&2
  exit 1
fi
echo "manifest-lint: XRD claim-spec defaults OK (none un-allowlisted)"

# ── kustomization completeness (homelab#694, 2026-08-20) ─────────────────────────────────────
# The agent-coordinator app is kustomize-rendered (FU-152): a manifest present in the directory
# but absent from `resources:` produces the WORST drift shape — ArgoCD reads Synced+Healthy while
# the resource silently does not exist (bitten twice: FU-152's origin; #692's Sensor absent until
# #693). Every *.yaml in a kustomized dir must be listed (kustomization.yaml itself excepted).
# shellcheck disable=SC2043  # a one-entry list today; a new kustomized dir joins it
for kdir in agents/coordinator; do
  kfile="$kdir/kustomization.yaml"
  [ -f "$kfile" ] || continue
  missing=""
  for f in "$kdir"/*.yaml "$kdir"/*.yml; do
    [ -e "$f" ] || continue
    base="$(basename "$f")"
    [ "$base" = "kustomization.yaml" ] && continue
    grep -qE "^[[:space:]]*-[[:space:]]+${base}[[:space:]]*$" "$kfile" || missing="${missing}${base}"$'\n'
  done
  if [ -n "$missing" ]; then
    echo "manifest-lint: FAIL — manifest(s) in ${kdir}/ absent from ${kfile} resources: (the" >&2
    echo "  Synced-but-nonexistent drift, homelab#694/#693):" >&2
    printf '%s' "$missing" | sed 's/^/    /' >&2
    exit 1
  fi
  echo "manifest-lint: kustomization completeness OK (${kdir})"
done

# ── agent image-pin equality (FU-152 ruling, homelab#2566; both images since FU-328) ──────────
# FU-152's ruling: an agent image has more than one home, held equal by a rule. The agent-images
# Component (argocd/components/agent-images/kustomization.yaml — one flow-style `newTag` line per
# image) supplies the tag to every kustomize consumer (agents/coordinator/, the lease reader + hooks
# reference the images UNTAGGED), but kustomize cannot reach the literals OUTSIDE them — the
# per-stack loop CronWorkflows in argocd/resources/agentstack/composition.yaml and the
# registry-cache gc-mirrors CronJob — nor images.env beside the Component, which the launchers
# source. Those are hand-written pins, and they drifted: on 2026-10-14 the Composition sat at
# 2026.8.7 and gc-mirrors at 2026.7.25 while the kustomize newTag was 2026.10.12, because the
# deploy-pin sweep rewrote only the two kustomize-reachable files. A stale literal is invisible:
# ArgoCD reports Synced+Healthy and the CronWorkflow runs a two-month-old toolchain. FU-328 made
# the Component's line and images.env TWO files one deploy-pin writes per image — the same rule
# holds them equal, for agent-base exactly as for agent-coordinator.
#
# The rule, per image in AGENT_PIN_IMAGES: every TAGGED `<image>:<tag>` literal in the repo's
# manifests equals the Component's newTag for that image. Scope is the manifests (*.yaml/*.yml)
# plus any images.env — the pin homes the sweep writes. Deliberately NOT in scope, each for a
# reason:
#   * `*/fixtures/*` — frozen test worlds (gate-drift.sh's is_test() convention); a fixture that pins
#     an old tag is the POINT of the fixture.
#   * the `:latest` fallback default in agents/{coordinator,reviewer}-session.sh — a runtime default,
#     not a pin, and not a manifest.
#   * UNTAGGED references (agents/coordinator/*.yaml, chart-revert, the lease reader + hooks,
#     github-mirror) — kustomize supplies those tags; there is no literal to compare. (chart-revert's own
#     deliberately lagging `newTag` is a block-style kustomize entry, not a literal: not compared.)
AGENT_PIN_COMPONENT='argocd/components/agent-images/kustomization.yaml'
AGENT_PIN_IMAGES='registry.teststuff.net/agent-coordinator registry.teststuff.net/agent-base'

# agent_pin_newtag <root> <image> — the Component's newTag for <image> (empty if absent).
agent_pin_newtag() {
  yq -r ".images[]? | select(.name == \"$2\") | .newTag" "$1/$AGENT_PIN_COMPONENT" 2>/dev/null | head -1
}

# agent_pin_check <root> <image> — paths relative to <root> on stdin. Prints one `file:line: tag`
# line per literal of <image> that disagrees with the newTag; returns 1 if any (0 when all agree).
agent_pin_check() {
  local root="$1" image="$2" image_re want f hit ln tag bad=0
  image_re="$(printf '%s' "$image" | sed 's/[.]/\\./g')"
  want="$(agent_pin_newtag "$root" "$image")"
  if [ -z "$want" ] || [ "$want" = null ]; then
    echo "manifest-lint: FAIL — no newTag for ${image} in ${AGENT_PIN_COMPONENT}: the pin's" >&2
    echo "  source of truth is missing or unreadable, so equality cannot be checked (fail closed)." >&2
    return 1
  fi
  while IFS= read -r f; do
    [ -n "$f" ] || continue
    [ -f "$root/$f" ] || continue
    while IFS= read -r hit; do
      [ -n "$hit" ] || continue
      ln="${hit%%:*}"; tag="${hit##*:}"
      if [ "$tag" != "$want" ]; then
        printf '    %s:%s: %s (newTag is %s)\n' "$f" "$ln" "$tag" "$want"
        bad=1
      fi
    done < <(grep -nEo "${image_re}:[^\"'[:space:]]+" "$root/$f" || true)
  done
  return "$bad"
}

# --self-test: the equality rule must FAIL on a mismatched literal and PASS on an aligned tree, for
# EACH image. Runs on EVERY invocation (a temp tree and a few greps) so the failure branch is
# exercised in the same CI run whose verdict depends on it — a gate whose negative path never runs
# is decoration (the agents-registration-lint probe-control pattern).
agent_pin_self_test() {
  local d out rc=0 C B ctag btag old files
  C='registry.teststuff.net/agent-coordinator'; B='registry.teststuff.net/agent-base'
  ctag='2026.10.12-gd303a3b5bd8d.27'; btag='2026.12.7-g8adf6c117731.145'; old='2026.8.7-gd6dc9ced82f2'
  d="$(mktemp -d)"
  mkdir -p "$d/argocd/components/agent-images" "$d/argocd/resources/agentstack" "$d/argocd/resources/registry-cache"
  aligned() {   # the aligned tree: the Component (flow style, as the deploy-pins write it) + the literals
    printf 'images:\n  # c\n  - { name: %s, newTag: %s }\n  # b\n  - { name: %s, newTag: %s }\n' "$C" "$ctag" "$B" "$btag" > "$d/$AGENT_PIN_COMPONENT"
    printf 'kind: X\nimage: %s:%s\nimage: %s:%s\n' "$C" "$ctag" "$B" "$btag" > "$d/argocd/resources/agentstack/composition.yaml"
    printf 'kind: X\nimage: %s:%s\n' "$C" "$ctag" > "$d/argocd/resources/registry-cache/gc-mirrors.yaml"
    printf 'AGENT_BASE_IMAGE=%s:%s\n# c\nAGENT_COORDINATOR_IMAGE=%s:%s\n' "$B" "$btag" "$C" "$ctag" > "$d/argocd/components/agent-images/images.env"
  }
  files="$AGENT_PIN_COMPONENT
argocd/resources/agentstack/composition.yaml
argocd/resources/registry-cache/gc-mirrors.yaml
argocd/components/agent-images/images.env"
  # expect_fail <image> <want-in-output> <what> — the current tree must fail for <image>, naming it.
  expect_fail() {
    local frc=0
    out="$(printf '%s\n' "$files" | agent_pin_check "$d" "$1" 2>&1)" || frc=$?
    case "$frc:$out" in
      0:*) echo "manifest-lint: SELF-TEST FAILED — $3 passed (exit 0) instead of failing" >&2; rc=1;;
      *"$2"*) ;;
      *) echo "manifest-lint: SELF-TEST FAILED — $3 did not fail naming $2 (got: ${out:-<no output>})" >&2; rc=1;;
    esac
  }
  # positive control: the aligned tree passes, for both images.
  aligned
  for img in "$C" "$B"; do
    if ! printf '%s\n' "$files" | agent_pin_check "$d" "$img" >/dev/null; then
      echo "manifest-lint: SELF-TEST FAILED — the aligned fixture did not pass for $img" >&2; rc=1
    fi
  done
  # negative control 1: a stale coordinator literal in a manifest fails AND names file:line.
  aligned; sed -i "s#$C:$ctag#$C:$old#" "$d/argocd/resources/agentstack/composition.yaml"
  expect_fail "$C" "argocd/resources/agentstack/composition.yaml:2:" "a stale coordinator Composition literal"
  # negative control 2: images.env is IN scope (the FU-152 ruling names it explicitly).
  aligned; sed -i "s#$C:$ctag#$C:$old#" "$d/argocd/components/agent-images/images.env"
  expect_fail "$C" "argocd/components/agent-images/images.env:3:" "a stale AGENT_COORDINATOR_IMAGE"
  # negative control 3 (FU-328): agent-base is held the same way — a stale AGENT_BASE_IMAGE fails…
  aligned; sed -i "s#$B:$btag#$B:$old#" "$d/argocd/components/agent-images/images.env"
  expect_fail "$B" "argocd/components/agent-images/images.env:1:" "a stale AGENT_BASE_IMAGE"
  # … and so does a stale agent-base Composition literal.
  aligned; sed -i "s#$B:$btag#$B:$old#" "$d/argocd/resources/agentstack/composition.yaml"
  expect_fail "$B" "argocd/resources/agentstack/composition.yaml:3:" "a stale agent-base Composition literal"
  # negative control 4 (FU-328): the Component line moved WITHOUT images.env (a half-bumped pin).
  aligned; sed -i "s#name: $B, newTag: $btag#name: $B, newTag: $old#" "$d/$AGENT_PIN_COMPONENT"
  expect_fail "$B" "argocd/components/agent-images/images.env:1:" "a Component agent-base line ahead of images.env"
  # negative control 5: no newTag for an image is a FAIL, not a silent pass (fail closed) — each image.
  for img in "$C" "$B"; do
    aligned; grep -vF "name: $img," "$d/$AGENT_PIN_COMPONENT" > "$d/k.tmp" && mv "$d/k.tmp" "$d/$AGENT_PIN_COMPONENT"
    if printf '%s\n' "$files" | agent_pin_check "$d" "$img" >/dev/null 2>&1; then
      echo "manifest-lint: SELF-TEST FAILED — a missing newTag for $img passed instead of failing closed" >&2; rc=1
    fi
  done
  rm -rf "$d"
  return "$rc"
}
agent_pin_self_test || exit 1

# The scan set: tracked manifests + any images.env, minus the frozen fixture worlds. `--others` so a
# locally-added-but-unstaged manifest is seen too (CI's tree is fully committed either way).
pin_files="$(git ls-files -z --cached --others --exclude-standard | tr '\0' '\n' \
  | grep -E '(\.ya?ml$|(^|/)images\.env$)' | grep -Ev '(^|/)fixtures/' || true)"
[ -n "$pin_files" ] || { echo "manifest-lint: FAIL — the agent image pin scan selected no files; the file list is broken (fail closed)" >&2; exit 1; }
for img in $AGENT_PIN_IMAGES; do
  if ! pin_out="$(printf '%s\n' "$pin_files" | agent_pin_check . "$img")"; then
    echo "manifest-lint: FAIL — ${img} image literal(s) disagree with ${AGENT_PIN_COMPONENT}'s" >&2
    echo "  newTag (FU-152/FU-328: one pin, several homes, one rule — the deploy-pin writes them together):" >&2
    printf '%s\n' "$pin_out" >&2
    exit 1
  fi
done
echo "manifest-lint: agent image pins OK (every agent-coordinator / agent-base literal equals the Component's newTag)"
