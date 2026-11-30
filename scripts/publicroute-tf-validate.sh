#!/usr/bin/env bash
# publicroute-tf-validate.sh — homelab CI gate (#1315). The PublicRoute Composition
# (argocd/resources/publicroute/composition.yaml) TEMPLATES Terraform into a provider-terraform
# Workspace that reconciles against the LIVE Cloudflare zones. kubeconform sees the Composition as
# a valid CR and never reads the module string inside, so PR #1312 shipped schema-invalid
# `cloudflare_ruleset` shapes twice, CI-green both times — and the merged round 3 still fails
# `tofu validate` for EVERY profile (v4 block syntax under the v5 provider, a phase name that does
# not exist, 2026-09-03 scratchpad run). The failure surface was "claim reconciles red after
# merge" — the expensive direction. This gate moves it to the PR:
#
#   1. RENDER each fixture XR through the real function pipeline (`crossplane composition render`,
#      the same function image + Crossplane engine version the cluster runs — one home for both
#      pins: argocd/resources/crossplane/functions.yaml + argocd/platform/crossplane.yaml);
#   2. EXTRACT every rendered Workspace's `spec.forProvider.module`;
#   3. `tofu validate` it against the Cloudflare provider version the ProviderConfig pins
#      (argocd/resources/crossplane/providerconfig.yaml — the gate reads the pin, never restates it).
#   Plus one NEGATIVE fixture: a hostname outside the namespace's delegated subtree must make the
#   template `fail` — the XRD's privilege boundary is a template guard, so prove it still fires.
#
# WAN-free by construction (the FU-130 class): the provider comes from nixpkgs via devbox.json
# (`terraform-providers.cloudflare_cloudflare`, served by the LAN nix cache / the runner warm store)
# through a `filesystem_mirror`. DOCKER-FREE since 2026-10-10 (S9 #1985): the render runs the
# pinned engine + function BINARIES pulled by digest through the LAN mirrors and hash-verified
# (scripts/xr-render-lib.sh, shared with `devbox run xr-render`) — no daemon, no per-job image
# pull (the dind shape cost ~130 s on the first fixture, run 33726331917), and it runs in the jail.
#
# Engine caveat: the cluster's provider-terraform v1.1.1 embeds Terraform 1.5.5; this gate
# validates with OpenTofu. Provider SCHEMA checks are identical (same provider binary), and every
# defect seen so far was a schema error. Only a language feature OpenTofu accepts and Terraform 1.5
# rejects would slip through — don't use tofu-only syntax in the Composition.
#
#   devbox run publicroute-tf-validate
#   registry/cache env: see scripts/xr-render-lib.sh (REGISTRY_MIRROR_GHCR/_DOCKER_IO, XR_RENDER_UPSTREAM=1)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"

COMPOSITION=argocd/resources/publicroute/composition.yaml
XRD=argocd/resources/publicroute/xrd.yaml
FUNCTIONS=argocd/resources/crossplane/functions.yaml
PROVIDERCONFIG=argocd/resources/crossplane/providerconfig.yaml
FIXTURES=scripts/fixtures/publicroute
# shellcheck source=scripts/xr-render-lib.sh
. scripts/xr-render-lib.sh

for tool in crossplane tofu yq jq curl; do
  command -v "$tool" >/dev/null || { echo "publicroute-tf-validate: FAIL — '$tool' not on PATH (devbox.json)" >&2; exit 1; }
done

work="$(mktemp -d)"; trap 'xr_stop; rm -rf "$work"' EXIT

# ── the pins, each read from its one home ──────────────────────────────────────────────────────
# engine + functions: argocd/platform/crossplane.yaml + argocd/resources/crossplane/functions.yaml,
# read and digest-fetched by xr_start (scripts/xr-render-lib.sh) — the same bytes the cluster runs.
xr_start "$ROOT" "$work/xr" || exit 1
# pin_check <provider> <namespace> — the ProviderConfig pin must equal the nix-packaged provider
# (devbox profile): one is what the cluster applies, the other what this gate validates. Each
# provider is mirrored for tofu below. cloudflare (every claim) + http (the RUM drift read, FU-250).
pin_check() {
  local pin dir ver arch_dir m
  pin="$(yq -r '.spec.configuration' "$PROVIDERCONFIG" | awk "/$1 = \\{/,/\\}/" | sed -n 's/.*version *= *"\([^"]*\)".*/\1/p')"
  [ -n "$pin" ] || { echo "publicroute-tf-validate: FAIL — no $1 provider version pin in $PROVIDERCONFIG (required_providers.$1.version)" >&2; exit 1; }
  dir="$(ls -d "${DEVBOX_PACKAGES_DIR:?run via devbox}/libexec/terraform-providers/registry.terraform.io/$2/$1/"* 2>/dev/null | head -1 || true)"
  [ -n "$dir" ] || { echo "publicroute-tf-validate: FAIL — terraform-providers.$2_$1 not in the devbox profile" >&2; exit 1; }
  ver="$(basename "$dir")"
  [ "$ver" = "$pin" ] || { echo "publicroute-tf-validate: FAIL — ProviderConfig pins $1 $pin but devbox.json ships $ver; bump both together (one is what the cluster applies, the other is what this gate validates)" >&2; exit 1; }
  # tofu: provider from the nix filesystem mirror, no registry access. OpenTofu resolves
  # `<ns>/<name>` to registry.opentofu.org; the nix layout is keyed by registry.terraform.io (same
  # binaries). Real directories down to <os_arch> with the provider FILE symlinked in — tofu's
  # mirror walker does not descend into symlinked directories (run 33725934501).
  for arch_dir in "$dir"/*/; do
    m="$work/mirror/registry.opentofu.org/$2/$1/$ver/$(basename "$arch_dir")"
    mkdir -p "$m"; ln -s "$arch_dir"* "$m/"
  done
  printf '%s' "$pin"
}
cf_pin="$(pin_check cloudflare cloudflare)" || exit 1
http_pin="$(pin_check http hashicorp)" || exit 1
cat > "$work/tofu.rc" <<EOF
provider_installation {
  filesystem_mirror { path = "$work/mirror" }
}
EOF
export TF_CLI_CONFIG_FILE="$work/tofu.rc" TF_IN_AUTOMATION=1

render() { xr_render "$1" "$COMPOSITION" "$XRD" "$2"; }   # <xr-file> <out-file>; stderr → <out-file>.err

# Fixtures carry the XRD version they are written for (`*-v1alphaN-*`); only those matching the
# Composition's compositeTypeRef run — render refuses a mismatch, and the legacy set stays on
# disk as documentation when the XRD moves (goal #1302: v1alpha1 → v1alpha2). Zero matching
# fixtures of either kind is a FAIL: a version flip must bring its fixtures along.
xr_version="$(yq -r '.spec.compositeTypeRef.apiVersion' "$COMPOSITION")"
matches() { [ "$(yq -r '.apiVersion' "$1")" = "$xr_version" ]; }

echo "publicroute-tf-validate: crossplane ${XR_ENGINE_VERSION} + functions (digest-pinned binaries, docker-free), cloudflare ${cf_pin} + http ${http_pin} providers (nix), XR ${xr_version}"
validated=0
for xr in "$FIXTURES"/*-xr.yaml; do
  name="$(basename "$xr" -xr.yaml)"
  matches "$xr" || { echo "  --  $name (skipped: fixture is $(yq -r '.apiVersion' "$xr"), composition composes $xr_version)"; continue; }
  if ! render "$xr" "$work/$name.rendered.yaml"; then
    echo "publicroute-tf-validate: FAIL — render of fixture '$name' errored:" >&2; cat "$work/$name.rendered.yaml.err" >&2; exit 1
  fi
  # one tofu root per Workspace (the route's, and a consumer claim's RUM drift Workspace)
  nws="$(yq ea '[select(.kind == "Workspace")] | length' "$work/$name.rendered.yaml")"
  [ "$nws" -gt 0 ] || { echo "publicroute-tf-validate: FAIL — fixture '$name' rendered no Workspace module" >&2; exit 1; }
  n=0
  for i in $(seq 0 $((nws - 1))); do
    ws="$(yq ea "[select(.kind == \"Workspace\")] | .[$i] | .metadata.name" "$work/$name.rendered.yaml" | sed -n 1p)"
    d="$work/tf-$name-$i"; mkdir -p "$d"
    yq ea "[select(.kind == \"Workspace\")] | .[$i] | .spec.forProvider.module" "$work/$name.rendered.yaml" > "$d/main.tf"
    cat > "$d/versions.tf" <<EOF
terraform {
  required_providers {
    cloudflare = { source = "cloudflare/cloudflare", version = "${cf_pin}" }
    http       = { source = "hashicorp/http", version = "${http_pin}" }
  }
}
EOF
    tofu -chdir="$d" init -backend=false -input=false -no-color >/dev/null 2> "$d/init.err" \
      || { echo "publicroute-tf-validate: FAIL — tofu init for fixture '$name' Workspace $ws:" >&2; cat "$d/init.err" >&2; exit 1; }
    if ! out="$(tofu -chdir="$d" validate -no-color 2>&1)"; then
      echo "publicroute-tf-validate: FAIL — fixture '$name' Workspace $ws: the Composition renders Terraform the pinned providers (cloudflare ${cf_pin}, http ${http_pin}) reject:" >&2
      echo "$out" >&2
      echo "--- rendered module ($name, $ws) ---" >&2; nl -ba "$d/main.tf" >&2
      exit 1
    fi
    n=$((n + $(grep -c '^resource "' "$d/main.tf" || true)))
  done
  echo "  ok  $name ($nws Workspace(s), $n resource(s) validated)"
  validated=$((validated + 1))
done
[ "$validated" -gt 0 ] || { echo "publicroute-tf-validate: FAIL — no *-xr.yaml fixtures under $FIXTURES" >&2; exit 1; }

# ── negative: the subtree guard must still fire ──────────────────────────────────────────────
guarded=0
for xr in "$FIXTURES"/*-xr.must-fail.yaml; do
  [ -e "$xr" ] || continue
  name="$(basename "$xr" -xr.must-fail.yaml)"
  matches "$xr" || { echo "  --  $name (skipped: fixture is $(yq -r '.apiVersion' "$xr"), composition composes $xr_version)"; continue; }
  guarded=$((guarded + 1))
  if render "$xr" "$work/$name.rendered.yaml"; then
    echo "publicroute-tf-validate: FAIL — fixture '$name' was expected to FAIL rendering (template guard), but rendered" >&2; exit 1
  fi
  grep -q 'PublicRoute .*/.*:' "$work/$name.rendered.yaml.err" \
    || { echo "publicroute-tf-validate: FAIL — fixture '$name' failed for a reason other than the template guard:" >&2; cat "$work/$name.rendered.yaml.err" >&2; exit 1; }
  echo "  ok  $name (guard fired: $(grep -o 'PublicRoute [^"]*' "$work/$name.rendered.yaml.err" | head -1 | cut -c1-100))"
done
[ "$guarded" -gt 0 ] || { echo "publicroute-tf-validate: FAIL — no *-xr.must-fail.yaml fixture for $xr_version; the subtree guard is unproven" >&2; exit 1; }
echo "publicroute-tf-validate: OK — $validated fixture(s) render and validate against cloudflare ${cf_pin}; $guarded guard fixture(s) refused"
