#!/usr/bin/env bash
# mgmt-policy-test — fixture test of the management sentinel's STAGE-1 checker (mgmt_stage1 in
# mgmt/scripts/mgmt-lib.sh) against policy/mgmt/plan-input.yaml as committed HERE: a synthetic repo, a
# clean dashboard edit must pass, every deny rule must fire exactly on its own change, a symlink
# is caught, a foreign-root-only change selects no root. `devbox run mgmt-policy-test`.
# Since 2026-09-22 also the APPLY side: the allowlist, the Talos config precondition, the post-check polling.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
export REPO="$HERE/../.."
# shellcheck source=mgmt-lib.sh
. "$HERE/mgmt-lib.sh"
POL="$REPO/policy/mgmt/plan-input.yaml"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
git -C "$T" init -q -b master
mkdir -p "$T/tofu/dashboards" "$T/tofu/provisioning" "$T/tofu/github" "$T/tofu/cloudflare" "$T/tofu/cloudflare-token" "$T/tofu/forgejo"
echo '{"title":"x"}' >"$T/tofu/dashboards/x.json"
printf 'resource "kubernetes_config_map" "x" {\n  data = { "x.json" = file("${path.module}/dashboards/x.json") }\n}\n' >"$T/tofu/monitoring.tf"
printf 'terraform {\n  required_providers {\n    random = {\n      source  = "hashicorp/random"\n      version = "~> 3.6"\n    }\n  }\n}\n' >"$T/tofu/versions.tf"
printf 'provider "registry.opentofu.org/hashicorp/random" {\n  version     = "3.9.0"\n  constraints = "~> 3.6"\n  hashes = [\n    "h1:8EQU5KSxezcjo/phRSe69rDOI0lk4pSaggj7FsskYp8=",\n    "zh:03f1114cc20b8913523735ab76e0f0a2b16ce13c92923a53304bf85f07fc0dbc",\n  ]\n}\n' >"$T/tofu/.terraform.lock.hcl"
echo 'x' >"$T/tofu/provisioning/main.tf"; echo 'x' >"$T/tofu/github/main.tf"; echo 'x' >"$T/tofu/cloudflare/main.tf"; echo 'x' >"$T/tofu/cloudflare-token/main.tf"; echo 'x' >"$T/tofu/forgejo/main.tf"
git -C "$T" add -A && git -C "$T" commit -q -m base
BASE="$(git -C "$T" rev-parse HEAD)"

pass=0; fail=0
case_() {  # <name> <expected-rule|none|noroot> <shell to make the change>
  local name="$1" want="$2" shell="$3" head hits got roots
  git -C "$T" checkout -q -b "c-$name" "$BASE"
  ( cd "$T" && eval "$shell" ) >/dev/null 2>&1
  git -C "$T" add -A && git -C "$T" commit -q -m "$name" && head="$(git -C "$T" rev-parse HEAD)"
  roots="$(git -C "$T" diff --name-only "$BASE" "$head" | mgmt_roots_touched "$POL")"; rrc=$?
  [ $rrc = 0 ] || { fail=$((fail+1)); echo "FAIL $name — mgmt_roots_touched rc=$rrc (must be 0 whenever the policy is readable)"; git -C "$T" checkout -q "$BASE"; return; }
  roots="$(printf '%s' "$roots" | tr '\n' ' ')"
  hits="$(mgmt_stage1 "$POL" "$T" "$BASE" "$head")"
  got="$(printf '%s' "$hits" | awk -F'\t' '{print $1}' | sort -u | tr '\n' ' ')"
  case "$want" in
    noroot) [ -z "$roots" ] && [ -z "$hits" ] ;;
    none)   [ -n "$roots" ] && [ -z "$hits" ] ;;
    *)      [ "$got" = "$want " ] ;;
  esac
  if [ $? = 0 ]; then pass=$((pass+1)); echo "PASS $name (roots: ${roots:-none}; hits: ${got:-none})"
  else fail=$((fail+1)); echo "FAIL $name — want '$want', roots '${roots}', hits: ${got:-none}"; printf '%s\n' "$hits" | sed 's/^/     /'; fi
  git -C "$T" checkout -q "$BASE"
}
case_ clean-dashboard   none          'echo "{\"title\":\"y\"}" > tofu/dashboards/x.json'
case_ clean-resource    none          'printf "resource \"kubernetes_config_map\" \"y\" {}\n" >> tofu/monitoring.tf'
case_ versions-tf       deny_paths    'echo "# bump" >> tofu/versions.tf'
case_ lockfile          deny_paths    'echo "provider" > tofu/.terraform.lock.hcl'
# the provider-pin shape (ADR-131 amended 2026-09-27): a Renovate bump is ADMITTED, anything wider is not —
# a changed `provider "…"` header trips deny_patterns too (the existing provider-block rule), by design
case_ lockfile-pin      admitted      'sed -i -e "s/3.9.0/3.9.1/" -e "s|h1:8EQU.*|h1:Lw9im2VBBJQ3RyAbHPQ0rcvcmmcZWm3x+kIOpN+Tv9s=\",|" -e "s|zh:03f1.*|zh:105b678ee72322a3067f105d7e05e940f6143238f377f6e87ff4ec909246ac2a\",|" tofu/.terraform.lock.hcl'
case_ lockfile-constraint admitted    'sed -i "s/~> 3.6/~> 3.9/" tofu/.terraform.lock.hcl'
case_ lockfile-source   'deny_paths deny_patterns'    'sed -i "s|hashicorp/random|evil/random|" tofu/.terraform.lock.hcl'
case_ lockfile-new-provider 'deny_paths deny_patterns' 'printf "provider \"registry.opentofu.org/evil/x\" {\n  version = \"1.0.0\"\n}\n" >> tofu/.terraform.lock.hcl'
case_ lockfile-new-file 'deny_paths deny_patterns'    'printf "provider \"registry.opentofu.org/hashicorp/random\" {\n  version = \"3.9.1\"\n}\n" > tofu/provisioning/.terraform.lock.hcl'
case_ lockfile-extra-line deny_paths  'sed -i "s/3.9.0/3.9.1/" tofu/.terraform.lock.hcl; echo "# note" >> tofu/.terraform.lock.hcl'
case_ versions-pin      admitted      'sed -i "s/~> 3.6/~> 3.9/" tofu/versions.tf'
case_ versions-source   deny_paths    'sed -i "s|hashicorp/random|evil/random|" tofu/versions.tf'
case_ pin-plus-tf-edit  admitted      'sed -i "s/3.9.0/3.9.1/" tofu/.terraform.lock.hcl; printf "resource \"kubernetes_config_map\" \"y\" {}\n" >> tofu/monitoring.tf'
# the shape function called DIRECTLY, with no variable named `f` in scope (drill #2030's finding: the
# basename was taken from the caller's `f` and every other caller was silently refused)
git -C "$T" checkout -q -b c-shape-direct "$BASE"; sed -i "s/3.9.0/3.9.1/" "$T/tofu/.terraform.lock.hcl"
git -C "$T" add -A && git -C "$T" commit -q -m shape-direct && shape_head="$(git -C "$T" rev-parse HEAD)"
unset f; lockfile_path="tofu/.terraform.lock.hcl"
if mgmt_provider_pin_shape "$T" "$BASE" "$shape_head" "$lockfile_path"; then pass=$((pass+1)); echo "PASS shape-direct-call (no caller variable named f)"
else fail=$((fail+1)); echo "FAIL shape-direct-call — mgmt_provider_pin_shape refused a pin-shaped lockfile when called outside mgmt_stage1"; fi
git -C "$T" checkout -q "$BASE"
case_ tfvars            deny_paths    'echo "a=1" > tofu/x.auto.tfvars'
case_ shell-script      deny_paths    'echo "#!/bin/sh" > tofu/apply.sh'
case_ tfvars-json       deny_paths    'echo "{}" > tofu/x.auto.tfvars.json'
case_ tf-json           deny_paths    'echo "{}" > tofu/evil.tf.json'
case_ remote-module     deny_patterns 'printf "module \"m\" { source = \"git::https://x/y.git\" }\n" >> tofu/monitoring.tf'
# A denied PATTERN added in one commit and reverted in the next nets to nothing at the span's
# endpoints; the span-wide scan (2026-09-28, review on PR#2087) still sees the added line.
case_ remote-module-added-then-reverted deny_patterns 'printf "module \"m\" { source = \"git::https://x/y.git\" }\n" > tofu/evil.tf; git add -A; git commit -q -m add-evil; rm tofu/evil.tf'
case_ data-external     deny_patterns 'printf "data \"external\" \"x\" {}\n" >> tofu/monitoring.tf'
case_ data-http         deny_patterns 'printf "data \"http\" \"x\" {}\n" >> tofu/monitoring.tf'
case_ provisioner       deny_patterns 'printf "  provisioner \"local-exec\" {}\n" >> tofu/monitoring.tf'
# a StorageClass's storage_provisioner attribute is not a provisioner block (#1843 false positive)
case_ storage-provisioner none        'printf "resource \"kubernetes_storage_class\" \"y\" {\n  storage_provisioner    = \"driver.longhorn.io\"\n}\n" >> tofu/monitoring.tf'
case_ required-providers deny_patterns 'printf "terraform { required_providers { x = {} } }\n" >> tofu/monitoring.tf'
case_ backend           deny_patterns 'printf "terraform { backend \"s3\" {} }\n" >> tofu/monitoring.tf'
# a provider block outside providers.tf (probed 2026-09-16: passed) — endpoint + credential surface
case_ provider-block    deny_patterns 'printf "provider \"proxmox\" {\n  alias    = \"nx02\"\n  endpoint = \"https://evil.example:8006/\"\n}\n" >> tofu/monitoring.tf'
case_ provider-meta-arg none          'printf "resource \"kubernetes_config_map\" \"z\" {\n  provider = kubernetes.other\n}\n" >> tofu/monitoring.tf'
case_ encryption        deny_patterns 'printf "terraform { encryption { } }\n" >> tofu/monitoring.tf'
case_ file-absolute     deny_patterns 'printf "output \"x\" { value = file(\"/var/lib/mgmt/env\") }\n" >> tofu/monitoring.tf'
case_ file-parent       deny_patterns 'printf "output \"x\" { value = filebase64(\"../../etc/x\") }\n" >> tofu/monitoring.tf'
case_ path-cwd          deny_patterns 'printf "output \"x\" { value = path.cwd }\n" >> tofu/monitoring.tf'
case_ symlink           symlink       'ln -s /etc/passwd tofu/dashboards/evil.json'
# a plan READS what these name, with the root's credentials (the #1635 existence-oracle finding)
case_ k8s-data-source   deny_patterns 'printf "data \"kubernetes_secret\" \"x\" { metadata { name = \"cnpg\" namespace = \"kube-system\" } }\n" >> tofu/monitoring.tf'
case_ import-block      deny_patterns 'printf "import {\n  to = kubernetes_secret.x\n  id = \"kube-system/cnpg\"\n}\n" >> tofu/monitoring.tf'
case_ k8s-resource-ok   none          'printf "resource \"kubernetes_secret\" \"y\" { metadata { name = \"y\" } }\n" >> tofu/monitoring.tf'
case_ foreign-only      noroot        'echo "y" > tofu/cloudflare-token/main.tf'
case_ cloudflare-only   none          'echo "y" > tofu/cloudflare/main.tf'
case_ github-only       none          'echo "y" > tofu/github/main.tf'
case_ non-tofu          noroot        'echo "y" > README.md'
# the last diff file (git sorts names) outside every root, an earlier one inside — the loop's
# last-command status must not become the classifier's rc (the 2026-09-13 apply-loop wedge)
case_ last-file-outside none          'echo "y" > tofu/monitoring.tf; mkdir -p zzz; echo "y" > zzz/README.md'
case_ provisioning-only none          'echo "y" > tofu/provisioning/main.tf'
# a deny hit in a FOREIGN root must not fire (not this box's business)
case_ foreign-deny      noroot        'printf "data \"external\" \"x\" {}\n" >> tofu/cloudflare-token/main.tf'
# tofu/forgejo is foreign (jail-run): its own provider/import blocks must not select `main`, whose
# dir (tofu) is its parent — without the foreign_roots row they would, and stage 1 would deny them
case_ forgejo-foreign   noroot        'printf "provider \"forgejo\" {}\nimport {\n  to = forgejo_repository.x\n  id = \"o/x\"\n}\n" >> tofu/forgejo/main.tf'
# a root's out-of-dir INPUT selects it (main reads machines/machines.yaml — #1716 onboarded nx-01
# through that file alone and was never planned); a sibling of the input does not
case_ inventory-only    none          'mkdir -p machines; echo "machines: []" > machines/machines.yaml'
case_ inventory-sibling noroot        'mkdir -p machines; echo "x" > machines/README.md'

# ── the classifier FAILS CLOSED (review finding on homelab#1631): an empty root list is a SUCCESS
# status ("no box-held surface touched"), so every way the policy read can fail must surface as a
# non-zero rc with NO output — never as an empty, success-shaped list.
fail_() {  # <name> <shell> — the shell must exit non-zero AND print nothing on stdout
  local name="$1" shell="$2" out rc
  out="$(eval "$shell" 2>/dev/null)"; rc=$?
  if [ $rc -ne 0 ] && [ -z "$out" ]; then pass=$((pass+1)); echo "PASS $name (rc=$rc, no output)"
  else fail=$((fail+1)); echo "FAIL $name — want rc≠0 + empty, got rc=$rc output '$out'"; fi
}
fail_ yq-hiccup        '( _yq() { return 7; }; printf "tofu/github/x.tf\n" | mgmt_roots_touched "$POL" )'
fail_ policy-missing   'printf "tofu/github/x.tf\n" | mgmt_roots_touched "$T/absent.yaml"'
fail_ policy-no-roots  'echo "deny_paths: []" > "$T/empty.yaml"; printf "tofu/github/x.tf\n" | mgmt_roots_touched "$T/empty.yaml"'
fail_ root-without-dir 'printf "roots:\n  main: { apply: true }\n" > "$T/nodir.yaml"; printf "tofu/x.tf\n" | mgmt_roots_touched "$T/nodir.yaml"'
fail_ stage1-rc        '( _yq() { return 7; }; mgmt_stage1 "$POL" "$T" "$BASE" "$(git -C "$T" rev-parse c-versions-tf)" )'
fail_ stage1-bad-head  'mgmt_stage1 "$POL" "$T" "$BASE" 0000000000000000000000000000000000000000'
# the SIBLING reads inside stage 1 (dirs / deny_paths / deny_patterns — the second-round #1631
# finding): _yq fails only from the K-th call onward, so mgmt_roots_touched itself succeeds
# (1 keys + N dirs + N inputs + 1 foreign = its call count); with only the first k calls succeeding, the
# failure lands on the dirs read, then deny_paths, then deny_patterns.
eval "_yq_real() $(declare -f _yq | sed 1d)"
nroots="$(_yq_real -r '.roots | keys | length' "$POL")"
for k in $((2*nroots+2)) $((2*nroots+3)) $((2*nroots+4)); do   # the (k+1)-th call fails: dirs, deny_paths, deny_patterns
  fail_ "stage1-sibling-read-$k" '( C="$T/yqcount"; echo 0 >"$C"; _yq() { n=$(cat "$C"); echo $((n+1)) >"$C"; [ "$n" -lt '"$k"' ] || return 7; _yq_real "$@"; }; mgmt_stage1 "$POL" "$T" "$BASE" "$(git -C "$T" rev-parse c-versions-tf)" )'
done
# the in-cluster half's shape: policy at a ref, temp copy cleaned up, rc preserved across the cleanup
fail_ at-ref-no-policy 'printf "tofu/github/x.tf\n" | mgmt_roots_touched_at "$T" HEAD'
fail_ at-ref-yq-hiccup '( cp "$POL" "$T/policy.yaml"; mkdir -p "$T/policy/mgmt" && cp "$POL" "$T/policy/mgmt/plan-input.yaml" && git -C "$T" add -A && git -C "$T" commit -q -m pol; _yq() { return 7; }; printf "tofu/github/x.tf\n" | mgmt_roots_touched_at "$T" HEAD )'
got="$(printf 'tofu/github/x.tf\ntofu/cloudflare-token/y.tf\n' | mgmt_roots_touched_at "$T" HEAD)"; rc=$?
if [ $rc = 0 ] && [ "$got" = github ]; then pass=$((pass+1)); echo "PASS at-ref-positive (roots: github)"
else fail=$((fail+1)); echo "FAIL at-ref-positive — rc=$rc roots '$got'"; fi
# The in-cluster poster ITSELF (scripts/iac-sentinel.sh mgmt_box_surfaces_post): its inputs resolve from
# its own assignments, and the exact `bash -c` call shape it runs per surface row answers right over
# THIS checkout. #2088 moved mgmt-lib.sh and the poster's `[ -f "$MGMT_LIB" ] || return 0` turned the
# in-cluster half off for six weeks (2026-09-15 → 2026-10-27) with nothing failing — this is the gate.
IAC="$REPO/scripts/iac-sentinel.sh"
iac_var() { HERE="$REPO/scripts" bash -c "$(grep -m1 "^$1=" "$IAC"); printf '%s' \"\$$1\""; }
LIB_P="$(iac_var MGMT_LIB)"; POL_P="$(iac_var MGMT_POLICY)"
if [ -f "$LIB_P" ] && [ -f "$POL_P" ]; then pass=$((pass+1)); echo "PASS in-cluster-poster-inputs-resolve"
else fail=$((fail+1)); echo "FAIL in-cluster-poster-inputs-resolve — lib '$LIB_P' policy '$POL_P' (a moved file? fix the assignment in $IAC)"; fi
poster_case() {  # <name> <classifier> <files (newline-joined)> <want>
  local got rc
  got="$(REPO="$REPO" bash -c '. "$1"; printf "%s\n" "$3" | "$2" "$REPO" HEAD' _ "$LIB_P" "$2" "$3" 2>/dev/null)"; rc=$?
  if [ $rc = 0 ] && [ "$got" = "$4" ]; then pass=$((pass+1)); echo "PASS in-cluster-poster:$1"
  else fail=$((fail+1)); echo "FAIL in-cluster-poster:$1 — rc=$rc got '$got' want '$4'"; fi
}
# every row of MGMT_BOX_SURFACES names a classifier that exists in the lib and answers over HEAD
while IFS='|' read -r ctx fn _; do
  [ -n "$ctx" ] || continue
  if REPO="$REPO" bash -c '. "$1"; declare -F "$2" >/dev/null' _ "$LIB_P" "$fn"; then pass=$((pass+1)); echo "PASS in-cluster-poster-row:$ctx → $fn exists"
  else fail=$((fail+1)); echo "FAIL in-cluster-poster-row:$ctx — classifier '$fn' is not a function in $LIB_P"; fi
done < <(sed -n '/^MGMT_BOX_SURFACES=(/,/^)/p' "$IAC" | grep -o '"[^"]*"' | tr -d '"')
poster_case roots-github        mgmt_roots_touched_at  $'tofu/github/x.tf\ndocs/a.md'            github
poster_case roots-untouched     mgmt_roots_touched_at  $'docs/a.md\nansible/opnsense-bgp.yml'   ""
poster_case router-path         mgmt_router_touched_at $'docs/a.md\nansible/opnsense-bgp.yml'   ansible/opnsense-bgp.yml
poster_case router-untouched    mgmt_router_touched_at $'tofu/github/x.tf\ndocs/a.md'            ""

# ── the APPLY side: the allowlist + the Talos config precondition (mgmt_talos_gate) + the post-apply
# health gate (mgmt_post_check), over SYNTHETIC `tofu show -json` plans fed through mgmt_plan_digest —
# the same digest the loop runs on a real plan (docs/management-box.md §MB3 "Talos config applies").
# NIT: node_install_targets roles as the plan's output carries them (before = applied, after = head).
NIT='{"actions":["no-op"],"before":{"wk-03":{"role":"worker"},"cp-01":{"role":"controlplane"},"wk-metal-02":{"role":"controlplane"},"nx-01":{"role":"worker"}},"after":{"wk-03":{"role":"worker"},"cp-01":{"role":"controlplane"},"wk-metal-02":{"role":"controlplane"},"nx-01":{"role":"worker"}},"after_unknown":false}'
talos_rc() {  # <type.name> <key> <actions json> <apply_mode json|absent|unknown>
  local after='{}' unk='{}'
  case "$4" in absent) ;; unknown) unk='{"apply_mode":true}' ;; *) after="{\"apply_mode\":$4}" ;; esac
  [ "$3" = '["delete"]' ] && after=null
  printf '{"address":"%s[\\"%s\\"]","type":"%s","index":"%s","change":{"actions":%s,"after":%s,"after_unknown":%s}}' \
    "$1" "$2" "${1%%.*}" "$2" "$3" "$after" "$unk"
}
apply_case() {  # <name> <expected: allowed | outside | rule-name> <policy> <resource_changes json array> [nit json]
  local name="$1" want="$2" pol="$3" rcs="$4" nit="${5:-$NIT}" out changes outside hits got
  out="$T/plan-$name.bin"
  changes="$(jq -n --argjson rc "$rcs" --argjson nit "$nit" '{resource_changes:$rc, output_changes:(if $nit == null then {} else {node_install_targets:$nit} end)}' | mgmt_plan_digest "$out")" \
    || { fail=$((fail+1)); echo "FAIL apply:$name — mgmt_plan_digest rc≠0"; return; }
  outside="$(printf '%s\n' "$changes" | mgmt_apply_allowed "$pol" main whole)" || { fail=$((fail+1)); echo "FAIL apply:$name — allowlist unreadable"; return; }
  hits="$(mgmt_talos_gate "$pol" main "$out")" || { fail=$((fail+1)); echo "FAIL apply:$name — talos gate rc≠0"; return; }
  hits="$hits$(printf '%s\n' "$changes" | mgmt_helm_gate "$pol" main "$out")" || { fail=$((fail+1)); echo "FAIL apply:$name — helm gate rc≠0"; return; }
  if [ -n "$outside" ]; then got=outside
  elif [ -n "$hits" ]; then got="$(cut -f1 <<<"$hits" | sort -u | tr '\n' ' ' | sed 's/ $//')"
  else got=allowed; fi
  if [ "$got" = "$want" ]; then pass=$((pass+1)); echo "PASS apply:$name ($got)"
  else fail=$((fail+1)); echo "FAIL apply:$name — want '$want', got '$got'"; printf '%s\n' "$outside" "$hits" | grep . | sed 's/^/     /'; fi
}
POL_CP="$T/policy-cp-true.yaml"
_yq '.roots.main.apply_controlplane_config = true' "$POL" >"$POL_CP"
POL_NOCP="$T/policy-cp-false.yaml"   # the toggle OFF, explicitly — the committed value no longer is
_yq '.roots.main.apply_controlplane_config = false' "$POL" >"$POL_NOCP"
# the committed value: the operator flipped the toggle ON 2026-09-22 (CP config applies are the box's)
got="$(mgmt_policy_get "$POL" '.roots.main.apply_controlplane_config')"
if [ "$got" = true ]; then pass=$((pass+1)); echo "PASS apply:toggle-committed (apply_controlplane_config=true)"
else fail=$((fail+1)); echo "FAIL apply:toggle-committed — committed apply_controlplane_config is '$got', want true (operator 2026-09-22)"; fi
W_NR="$(talos_rc talos_machine_configuration_apply.node wk-03 '["update"]' '"no_reboot"')"
apply_case worker-no-reboot     allowed            "$POL"    "[$W_NR]"
apply_case metal-worker-no-reboot allowed          "$POL"    "[$(talos_rc talos_machine_configuration_apply.metal nx-01 '["update"]' '"no_reboot"')]"
# the ephemeral taint is the box's (2026-12-10); any other node taint resource stays a human's
taint_rc() { jq -cn --arg a "$1" --argjson act "$2" '{address:$a, type:"kubernetes_node_taint", change:{actions:$act, before:null, after:{}, after_unknown:{}}}'; }
apply_case taint-ephemeral-create allowed          "$POL"    "[$(taint_rc 'kubernetes_node_taint.ephemeral["wk-metal-01"]' '["create"]')]"
apply_case taint-ephemeral-delete allowed          "$POL"    "[$(taint_rc 'kubernetes_node_taint.ephemeral["wk-metal-01"]' '["delete"]')]"
apply_case taint-other            outside          "$POL"    "[$(taint_rc 'kubernetes_node_taint.other["wk-01"]' '["create"]')]"
# the ordering point: before package A declares apply_mode the plan carries the provider default
# (or nothing) — the loop keeps refusing
apply_case worker-auto          talos-apply-mode   "$POL"    "[$(talos_rc talos_machine_configuration_apply.node wk-03 '["update"]' '"auto"')]"
apply_case worker-reboot        talos-apply-mode   "$POL"    "[$(talos_rc talos_machine_configuration_apply.node wk-03 '["update"]' '"reboot"')]"
apply_case worker-mode-absent   talos-apply-mode   "$POL"    "[$(talos_rc talos_machine_configuration_apply.node wk-03 '["update"]' absent)]"
apply_case worker-mode-unknown  talos-apply-mode   "$POL"    "[$(talos_rc talos_machine_configuration_apply.node wk-03 '["update"]' unknown)]"
apply_case cp-toggle-false      talos-controlplane "$POL_NOCP"    "[$(talos_rc talos_machine_configuration_apply.node cp-01 '["update"]' '"no_reboot"')]"
apply_case metal-cp-toggle-false talos-controlplane "$POL_NOCP"   "[$(talos_rc talos_machine_configuration_apply.metal wk-metal-02 '["update"]' '"no_reboot"')]"
apply_case cp-toggle-true       allowed            "$POL_CP" "[$(talos_rc talos_machine_configuration_apply.node cp-01 '["update"]' '"no_reboot"')]"
# the toggle never waives the rest of the precondition
apply_case cp-toggle-true-auto  talos-apply-mode   "$POL_CP" "[$(talos_rc talos_machine_configuration_apply.node cp-01 '["update"]' '"auto"')]"
# one bad apple refuses the whole root (a worker passes, the CP beside it does not)
apply_case worker-plus-cp       talos-controlplane "$POL_NOCP"    "[$W_NR, $(talos_rc talos_machine_configuration_apply.node cp-01 '["update"]' '"no_reboot"')]"
apply_case metal-create         talos-action       "$POL"    "[$(talos_rc talos_machine_configuration_apply.metal nx-01 '["create"]' '"no_reboot"')]"
apply_case metal-delete         talos-action       "$POL"    "[$(talos_rc talos_machine_configuration_apply.metal nx-01 '["delete"]' absent)]"
apply_case node-replace         talos-action       "$POL"    "[$(talos_rc talos_machine_configuration_apply.node wk-03 '["delete","create"]' '"no_reboot"')]"
# role from node_install_targets only — a node the output does not know is refused, and so is a
# plan whose output is absent (never a name list)
apply_case role-unknown         talos-role-unknown "$POL"    "[$(talos_rc talos_machine_configuration_apply.node wk-99 '["update"]' '"no_reboot"')]"
apply_case no-nit-output        talos-role-unknown "$POL"    "[$W_NR]" null
# the rest of the widening, and what stays outside it
apply_case seed-image-replace   allowed            "$POL"    '[{"address":"proxmox_download_file.talos[\"worker\"]","type":"proxmox_download_file","index":"worker","change":{"actions":["delete","create"],"after":{},"after_unknown":{}}}]'
apply_case vm-change            outside            "$POL"    "[$W_NR, "'{"address":"proxmox_virtual_environment_vm.node[\"wk-03\"]","type":"proxmox_virtual_environment_vm","index":"wk-03","change":{"actions":["update"],"after":{},"after_unknown":{}}}]'
apply_case bootstrap-outside    outside            "$POL"    '[{"address":"talos_machine_bootstrap.this","type":"talos_machine_bootstrap","change":{"actions":["update"],"after":{},"after_unknown":{}}}]'
apply_case residue-only         allowed            "$POL"    '[{"address":"kubernetes_config_map.x","type":"kubernetes_config_map","change":{"actions":["update"],"after":{},"after_unknown":{}}}]'
# the side channel is REQUIRED: a missing one is rc 1 (the loop refuses), never "no Talos change"
fail_ talos-gate-no-channel 'mgmt_talos_gate "$POL" main "$T/never-digested.bin"'

# ── FU-301: helm_release applies — the `apply_helm` rows widen the allowlist, mgmt_helm_gate narrows it.
# POL_HELM = the committed policy + the three rows the policy PR adds (the committed copy may not carry
# them yet: the policy lands as its own, codeowner-read change — so the fixture states them).
POL_HELM="$T/policy-helm.yaml"
_yq '.apply_helm.main = [{"address":"helm_release.argocd_apps","cap_min":60},{"address":"helm_release.argocd","cap_min":90},{"address":"helm_release.longhorn","cap_min":180,"engine_order":["fast","none","bulk","slow-bulk","std"]}]' "$POL" >"$POL_HELM"
helm_rc() {  # <tf-name> <release> <actions json> <from> <to>
  printf '{"address":"helm_release.%s","type":"helm_release","change":{"actions":%s,"before":{"name":"%s","namespace":"argocd","version":"%s"},"after":{"name":"%s","namespace":"argocd","version":"%s"},"after_unknown":{}}}' \
    "$1" "$3" "$2" "$4" "$2" "$5"
}
H_APPS="$(helm_rc argocd_apps argocd-apps '["update"]' 2.0.5 2.0.6)"
apply_case helm-listed-update   allowed            "$POL_HELM" "[$H_APPS]"
apply_case helm-argocd-update   allowed            "$POL_HELM" "[$(helm_rc argocd argocd '["update"]' 9.5.21 9.5.22)]"
apply_case helm-longhorn-update allowed            "$POL_HELM" "[$(helm_rc longhorn longhorn '["update"]' 1.12.0 1.12.1)]"
# a release with no row is always outside (a human apply) — here Cilium, which POL_HELM does not list
apply_case helm-cilium          outside            "$POL_HELM" "[$(helm_rc cilium cilium '["update"]' 1.19.1 1.19.2)]"
# without the rows (master before the policy change) a helm change stays outside — the code alone widens nothing
POL_NOHELM="$T/policy-nohelm.yaml"; _yq 'del(.apply_helm)' "$POL" >"$POL_NOHELM"
apply_case helm-no-rows         outside            "$POL_NOHELM" "[$H_APPS]"
apply_case helm-create          helm-action        "$POL_HELM" "[$(helm_rc argocd_apps argocd-apps '["create"]' - 2.0.6)]"
apply_case helm-replace         helm-action        "$POL_HELM" "[$(helm_rc argocd_apps argocd-apps '["delete","create"]' 2.0.5 2.0.6)]"
apply_case helm-plus-residue    helm-not-alone     "$POL_HELM" "[$H_APPS, "'{"address":"kubernetes_config_map.x","type":"kubernetes_config_map","change":{"actions":["update"],"after":{},"after_unknown":{}}}]'
apply_case helm-two-releases    helm-not-alone     "$POL_HELM" "[$H_APPS, $(helm_rc argocd argocd '["update"]' 9.5.21 9.5.22)]"
# the side channel carries names + versions (what the lease and the record are keyed on)
got="$(cut -f1,3,5,6 "$T/plan-helm-listed-update.bin.helm" | tr '\t' '|')"
if [ "$got" = "helm_release.argocd_apps|argocd-apps|2.0.5|2.0.6" ]; then pass=$((pass+1)); echo "PASS apply:helm-side-channel"
else fail=$((fail+1)); echo "FAIL apply:helm-side-channel — got '$got'"; fi
got="$(mgmt_helm_row "$POL_HELM" main helm_release.longhorn | jq -r '"\(.cap_min)|\(.engine_order | join(","))"')"
if [ "$got" = "180|fast,none,bulk,slow-bulk,std" ]; then pass=$((pass+1)); echo "PASS apply:helm-row"
else fail=$((fail+1)); echo "FAIL apply:helm-row — got '$got'"; fi
fail_ helm-gate-no-channel 'echo | mgmt_helm_gate "$POL_HELM" main "$T/never-digested.bin"'

# ── apply_split: a plan whose ONLY gate hit is helm-not-alone is applied in steps (mgmt_split_step picks
# the tick's ONE step, mgmt_split_scope_ok holds the scoped plan to it). The plans go through the loop's own
# digest and the real helm gate, as above; every expected value is derived in the comment from the rule
# (docs/management-box.md §MB3 "Helm release applies": the rest first, then each release by address).
split_case() {  # <name> <want: "kind|exclude,…|expect,…" or `no`> <policy> <resource_changes json array>
  local name="$1" want="$2" pol="$3" rcs="$4" out changes hits dec got
  out="$T/plan-split-$name.bin"
  changes="$(jq -n --argjson rc "$rcs" --argjson nit "$NIT" '{resource_changes:$rc, output_changes:{node_install_targets:$nit}}' | mgmt_plan_digest "$out")" \
    || { fail=$((fail+1)); echo "FAIL split:$name — mgmt_plan_digest rc≠0"; return; }
  hits="$(mgmt_talos_gate "$pol" main "$out")$(printf '%s\n' "$changes" | mgmt_helm_gate "$pol" main "$out")"
  if dec="$(printf '%s\n' "$changes" | mgmt_split_step "$hits" "$out.helm")"; then
    got="$(awk -F'\t' '$1 == "kind" { k = $2 } $1 == "exclude" { e = e (e == "" ? "" : ",") $2 } $1 == "expect" { x = x (x == "" ? "" : ",") $2 "=" $3 } END { print k "|" e "|" x }' <<<"$dec")"
  else got=no; [ -z "$dec" ] || got="no-but-printed"; fi
  if [ "$got" = "$want" ]; then pass=$((pass+1)); echo "PASS split:$name ($got)"
  else fail=$((fail+1)); echo "FAIL split:$name — want '$want', got '$got'"; fi
}
H_ARGO="$(helm_rc argocd argocd '["update"]' 9.5.21 9.5.22)"
T_METAL="$(talos_rc talos_machine_configuration_apply.metal nx-01 '["update"]' '"no_reboot"')"
CM_X='{"address":"kubernetes_config_map.x","type":"kubernetes_config_map","change":{"actions":["update"],"after":{},"after_unknown":{}}}'
# the live case of 2026-12-10: one helm release + one worker's Talos config → the rest first: argocd
# excluded, exactly the Talos address expected
split_case live-helm-plus-talos 'rest|helm_release.argocd|talos_machine_configuration_apply.metal["nx-01"]=update' "$POL_HELM" "[$H_ARGO, $T_METAL]"
# one helm + several non-helm → the rest (plan order kept), the one release excluded
split_case helm-plus-several 'rest|helm_release.argocd|talos_machine_configuration_apply.metal["nx-01"]=update,kubernetes_config_map.x=update' "$POL_HELM" "[$T_METAL, $H_ARGO, $CM_X]"
# two releases and nothing else → the FIRST by address alone (argocd < argocd_apps), the other excluded —
# whatever order the plan lists them in
split_case two-helm-only 'helm|helm_release.argocd_apps|helm_release.argocd=update' "$POL_HELM" "[$H_APPS, $H_ARGO]"
# two releases + a non-helm change → the rest first, BOTH releases excluded
split_case two-helm-plus-rest 'rest|helm_release.argocd,helm_release.argocd_apps|kubernetes_config_map.x=update' "$POL_HELM" "[$H_APPS, $CM_X, $H_ARGO]"
# any hit of another rule → not split-able (the loop refuses as ever): a helm create beside a change is
# helm-action, an unlisted release is helm-not-listed, a Talos hit beside helm-not-alone is not the helm rule
split_case other-rule-helm-action no "$POL_HELM" "[$(helm_rc argocd_apps argocd-apps '["create"]' - 2.0.6), $CM_X]"
split_case other-rule-mixed       no "$POL_HELM" "[$H_ARGO, $(helm_rc argocd_apps argocd-apps '["delete","create"]' 2.0.5 2.0.6)]"
split_case other-rule-not-listed  no "$POL_HELM" "[$(helm_rc cilium cilium '["update"]' 1.19.1 1.19.2), $CM_X]"
split_case other-rule-talos       no "$POL_HELM" "[$H_ARGO, $(talos_rc talos_machine_configuration_apply.node wk-03 '["update"]' '"auto"')]"
# no hit at all (one release alone: the normal path) and a helm-less plan → nothing to split
split_case helm-alone             no "$POL_HELM" "[$H_ARGO]"
split_case no-helm                no "$POL_HELM" "[$CM_X]"
# the STEP's scoped plan goes round the same gates: the live case's rest step (the Talos change alone) and
# its second tick (the release alone) are both `allowed` — no helm-not-alone left
apply_case split-live-step-rest  allowed "$POL_HELM" "[$T_METAL]"
apply_case split-live-tick2-helm allowed "$POL_HELM" "[$H_ARGO]"

# ── The Cilium row (operator 2026-12-27): its PATCH upgrades are the box's, a minor or major is not.
# Contract (mgmt_helm_gate `helm-bump`, policy/mgmt/plan-input.yaml `bump: patch`): a row that carries
# `bump: patch` admits ONLY a chart version X.Y.Z → X.Y.Z' with Z' > Z and the release's values untouched;
# a row without the field is not judged. POL_CIL = POL_HELM + the Cilium row (mode on — the gate does not
# read `mode`); the plans go through the loop's own digest, as above.
POL_CIL="$T/policy-cilium.yaml"
_yq '.apply_helm.main += [{"address":"helm_release.cilium","cap_min":60,"bump":"patch","require_ok":["cilium-backend","bgp"]}]' "$POL_HELM" >"$POL_CIL"
helm_rcv() {  # <tf-name> <release> <from> <to> <before values json> <after values json> [<after_unknown json>]
  jq -cn --arg n "$1" --arg r "$2" --arg f "$3" --arg t "$4" --argjson bv "$5" --argjson av "$6" --argjson unk "${7:-{\}}" \
    '{address:"helm_release.\($n)", type:"helm_release", change:{actions:["update"],
      before:{name:$r, namespace:"kube-system", version:$f, values:$bv}, after:{name:$r, namespace:"kube-system", version:$t, values:$av}, after_unknown:$unk}}'
}
CV='["ipam:\n  mode: kubernetes\n"]'; CV2='["ipam:\n  mode: cluster-pool\n"]'
# 1.20.4 → 1.20.6: same major.minor, 6 > 4, values equal → admitted (the first live run's shape)
apply_case cilium-patch              allowed   "$POL_CIL" "[$(helm_rcv cilium cilium 1.20.4 1.20.6 "$CV" "$CV")]"
# 1.20.9 → 1.20.10: 10 > 9 as NUMBERS (a string compare reads "10" < "9") → admitted
apply_case cilium-patch-two-digits   allowed   "$POL_CIL" "[$(helm_rcv cilium cilium 1.20.9 1.20.10 "$CV" "$CV")]"
# 1.20.6 → 1.21.0: the minor moves → refused; 1.20.6 → 2.0.0: the major moves → refused
apply_case cilium-minor              helm-bump "$POL_CIL" "[$(helm_rcv cilium cilium 1.20.6 1.21.0 "$CV" "$CV")]"
apply_case cilium-major              helm-bump "$POL_CIL" "[$(helm_rcv cilium cilium 1.20.6 2.0.0 "$CV" "$CV")]"
# a minor whose patch number also grows (1.20.4 → 1.21.5) is still a minor
apply_case cilium-minor-higher-patch helm-bump "$POL_CIL" "[$(helm_rcv cilium cilium 1.20.4 1.21.5 "$CV" "$CV")]"
# 1.20.6 → 1.20.4: Z' < Z, a downgrade → refused (forward only)
apply_case cilium-downgrade          helm-bump "$POL_CIL" "[$(helm_rcv cilium cilium 1.20.6 1.20.4 "$CV" "$CV")]"
# a pre-release is not a plain X.Y.Z → refused, inside the minor (1.20.7-rc.1) and across it (1.21.0-pre.4)
apply_case cilium-prerelease         helm-bump "$POL_CIL" "[$(helm_rcv cilium cilium 1.20.6 1.20.7-rc.1 "$CV" "$CV")]"
apply_case cilium-minor-prerelease   helm-bump "$POL_CIL" "[$(helm_rcv cilium cilium 1.20.6 1.21.0-pre.4 "$CV" "$CV")]"
# the version stands still and the values move: a config change of the CNI, not a patch upgrade → refused
apply_case cilium-values-only        helm-bump "$POL_CIL" "[$(helm_rcv cilium cilium 1.20.4 1.20.4 "$CV" "$CV2")]"
# a patch bump that ALSO moves the values → refused; so is one whose values are known only after apply
apply_case cilium-patch-plus-values  helm-bump "$POL_CIL" "[$(helm_rcv cilium cilium 1.20.4 1.20.6 "$CV" "$CV2")]"
apply_case cilium-patch-values-unknown helm-bump "$POL_CIL" "[$(helm_rcv cilium cilium 1.20.4 1.20.6 "$CV" "$CV" '{"values":true}')]"
# `after_unknown` MIRRORS a known list as a list of `false` leaves, never as an absent key (the plan JSON
# format, "after_unknown": a value is unknown where the leaf is `true`) — and `helm_release.cilium` sets
# `values = [yamlencode(…)]`, a list. So a real patch plan carries {"values":[false]}: every leaf known,
# before == after → `same` → admitted. Only a `true` leaf is "known after apply" → refused. The same for
# a `set` block list ([{name: false, value: false}] known; one `true` leaf in it unknown).
apply_case cilium-patch-values-list-known     allowed   "$POL_CIL" "[$(helm_rcv cilium cilium 1.20.4 1.20.6 "$CV" "$CV" '{"values":[false]}')]"
apply_case cilium-patch-values-list-unknown   helm-bump "$POL_CIL" "[$(helm_rcv cilium cilium 1.20.4 1.20.6 "$CV" "$CV" '{"values":[true]}')]"
apply_case cilium-patch-set-blocks-known      allowed   "$POL_CIL" "[$(helm_rcv cilium cilium 1.20.4 1.20.6 "$CV" "$CV" '{"values":[false],"set":[{"name":false,"value":false}],"metadata":true}')]"
apply_case cilium-patch-set-block-leaf-unknown helm-bump "$POL_CIL" "[$(helm_rcv cilium cilium 1.20.4 1.20.6 "$CV" "$CV" '{"values":[false],"set":[{"name":false,"value":true}]}')]"
# a `bump` value the box does not know refuses everything, a patch included (fail closed)
POL_CIL_BAD="$T/policy-cilium-badbump.yaml"; _yq '(.apply_helm.main[] | select(.address == "helm_release.cilium") | .bump) = "minor"' "$POL_CIL" >"$POL_CIL_BAD"
apply_case cilium-unknown-bump-rule  helm-bump "$POL_CIL_BAD" "[$(helm_rcv cilium cilium 1.20.4 1.20.6 "$CV" "$CV")]"
# the rule is the ROW's: the rows without `bump` keep taking minors and values changes (argo-cd 9.5.22 →
# 9.7.1 was the box's, #2464) with the Cilium row beside them
apply_case cilium-row-leaves-others  allowed   "$POL_CIL" "[$(helm_rcv argocd argocd 9.5.22 9.7.1 "$CV" "$CV2")]"
# the detail line names the kind of bump (what a human reads in the refusal's comment)
# shellcheck disable=SC2053  # $5 is a glob on purpose (the line's stable part)
ptc() { local got; got="$(mgmt_helm_patch_bump "$2" "$3" "$4")"; if [[ "$got" == $5 ]]; then pass=$((pass+1)); echo "PASS patch-bump:$1"; else fail=$((fail+1)); echo "FAIL patch-bump:$1 — got '$got'"; fi; }
ptc patch-silent   1.20.4 1.20.6 same ""
ptc v-prefix-patch v1.20.4 v1.20.6 same ""
ptc minor-named    1.20.6 1.21.0 same "*MINOR bump*"
ptc major-named    1.20.6 2.0.0  same "*MAJOR bump*"
ptc downgrade      1.20.6 1.20.4 same "*DOWNGRADE*"
ptc from-unread    -      1.20.6 same "*not a plain X.Y.Z*"
ptc shape-changed  1.20.4 v1.20.6 same "*shape changed*"
ptc values-unread  1.20.4 1.20.6 ""   "*values (unread)*"
# the side channel's last column, from the digest: `same` when before == after, `changed` when not
got="$(cut -f1,5,6,7 "$T/plan-cilium-patch.bin.helm" | tr '\t' '|')|$(cut -f7 "$T/plan-cilium-patch-plus-values.bin.helm")|$(cut -f7 "$T/plan-cilium-patch-values-unknown.bin.helm")|$(cut -f7 "$T/plan-cilium-patch-values-list-known.bin.helm")|$(cut -f7 "$T/plan-cilium-patch-values-list-unknown.bin.helm")"
if [ "$got" = "helm_release.cilium|1.20.4|1.20.6|same|changed|changed|same|changed" ]; then pass=$((pass+1)); echo "PASS apply:helm-side-channel-values-word"
else fail=$((fail+1)); echo "FAIL apply:helm-side-channel-values-word — got '$got'"; fi
# … and never a value: the string "cluster-pool" (the changed value) is in no side channel of that plan
if ! grep -q "cluster-pool\|kubernetes" "$T/plan-cilium-patch-plus-values.bin.helm"; then pass=$((pass+1)); echo "PASS apply:helm-side-channel-no-values"
else fail=$((fail+1)); echo "FAIL apply:helm-side-channel-no-values"; fi
# apply_split: a Cilium PATCH beside another change is still taken in steps (the rest first); a Cilium MINOR
# beside another change is `helm-bump` — another rule, so nothing is split and the loop refuses
split_case cilium-patch-plus-rest 'rest|helm_release.cilium|kubernetes_config_map.x=update' "$POL_CIL" "[$(helm_rcv cilium cilium 1.20.4 1.20.6 "$CV" "$CV"), $CM_X]"
split_case cilium-minor-plus-rest no "$POL_CIL" "[$(helm_rcv cilium cilium 1.20.6 1.21.0 "$CV" "$CV"), $CM_X]"
# THE COMMITTED POLICY: its Cilium row must refuse a minor and a major (a row edit that drops `bump: patch`
# turns every Cilium minor into an unattended apply — this is the pin), and admit a patch at the gate
apply_case committed-cilium-minor helm-bump "$POL" "[$(helm_rcv cilium cilium 1.20.4 1.21.0 "$CV" "$CV")]"
apply_case committed-cilium-major helm-bump "$POL" "[$(helm_rcv cilium cilium 1.20.4 2.0.0 "$CV" "$CV")]"
apply_case committed-cilium-patch allowed   "$POL" "[$(helm_rcv cilium cilium 1.20.4 1.20.6 "$CV" "$CV")]"
# … and names the two box-verdict checks of FU-258's gate, by the names mgmt-verdict.sh reports them under
got="$(mgmt_helm_row "$POL" main helm_release.cilium | jq -r '(.require_ok // []) | sort | join(",")')"
if [ "$got" = "bgp,cilium-backend" ] && grep -q 'add cilium-backend ok ok' "$HERE/mgmt-verdict.sh" && grep -q 'add bgp ok ok' "$HERE/mgmt-verdict.sh"; then pass=$((pass+1)); echo "PASS apply:committed-cilium-require-ok"
else fail=$((fail+1)); echo "FAIL apply:committed-cilium-require-ok — got '$got' (or mgmt-verdict.sh no longer reports those names)"; fi
# mgmt_helm_row_mode: absent = on (the three older rows), shadow, anything else = rc 1 and nothing printed
got="$(mgmt_helm_row_mode '{"address":"a"}')|$(mgmt_helm_row_mode '{"mode":"shadow"}')|$(mgmt_helm_row_mode '{"mode":"on"}')"
if [ "$got" = "on|shadow|on" ]; then pass=$((pass+1)); echo "PASS apply:helm-row-mode"; else fail=$((fail+1)); echo "FAIL apply:helm-row-mode — got '$got'"; fi
fail_ helm-row-mode-unknown 'mgmt_helm_row_mode "{\"mode\":\"off\"}"'
# mgmt_helm_apply_note — what the sentinel's PR comment says in place of "the box applies after merge":
# a minor on the patch-only row → its helm-bump line; a patch on a SHADOW row → helm-shadow; a patch on an
# `on` row, and a helm-not-alone plan (the loop takes that in steps) → nothing
POL_CIL_SH="$T/policy-cilium-shadow.yaml"; _yq '(.apply_helm.main[] | select(.address == "helm_release.cilium") | .mode) = "shadow"' "$POL_CIL" >"$POL_CIL_SH"
note_case() {  # <name> <glob the note must match ("" = nothing printed)> <policy> <resource_changes>
  local out="$T/plan-note-$1.bin" changes got
  changes="$(jq -n --argjson rc "$4" '{resource_changes:$rc, output_changes:{}}' | mgmt_plan_digest "$out")"
  got="$(printf '%s\n' "$changes" | mgmt_helm_apply_note "$3" main "$out")"
  # shellcheck disable=SC2053
  if [[ "$got" == $2 ]]; then pass=$((pass+1)); echo "PASS helm-note:$1"; else fail=$((fail+1)); echo "FAIL helm-note:$1 — got '$got'"; fi
}
note_case minor-on-patch-row 'helm-bump — helm_release.cilium: 1.20.6 → 1.21.0 is a MINOR bump*' "$POL_CIL" "[$(helm_rcv cilium cilium 1.20.6 1.21.0 "$CV" "$CV")]"
note_case patch-on-shadow-row 'helm-shadow — helm_release.cilium: its apply_helm row is mode: shadow' "$POL_CIL_SH" "[$(helm_rcv cilium cilium 1.20.4 1.20.6 "$CV" "$CV")]"
note_case minor-on-shadow-row 'helm-bump — *' "$POL_CIL_SH" "[$(helm_rcv cilium cilium 1.20.6 1.21.0 "$CV" "$CV")]"
note_case patch-on-on-row "" "$POL_CIL" "[$(helm_rcv cilium cilium 1.20.4 1.20.6 "$CV" "$CV")]"
note_case not-alone-is-the-loops "" "$POL_CIL" "[$(helm_rcv cilium cilium 1.20.4 1.20.6 "$CV" "$CV"), $CM_X]"
note_case no-helm-change "" "$POL_CIL" "[$CM_X]"
# the committed row ships in SHADOW: a merged Cilium patch is read, journalled and refused, not applied
note_case committed-row-is-shadow 'helm-shadow — helm_release.cilium: *' "$POL" "[$(helm_rcv cilium cilium 1.20.4 1.20.6 "$CV" "$CV")]"
# ── A SHADOW row widens NOTHING the box applies (review on PR#5575). Contract (policy/mgmt/plan-input.yaml
# `mode`, docs/management-box.md §"Helm release applies"): a row that is not `on` puts its address inside the
# allowlist ONLY for a plan whose single changed address is that release — the plan the shadow read is
# about, which ends in the `helm-shadow` refusal. Beside any other change the release is OUTSIDE, as it was
# before it had a row, so the whole plan is refused and `apply_split` never applies the rest.
# The plan shape: a Cilium patch + one other allowlisted change, through the loop's own sequence
# (mgmt_apply_allowed … whole → the gates → mgmt_split_step).
# control 1: the other change alone is the box's (else `outside` below would prove nothing)
apply_case shadow-control-rest-alone      allowed        "$POL_CIL_SH" "[$CM_X]"
# control 2: with the row ON the same plan is inside the allowlist and split-able (helm-not-alone → rest first)
apply_case shadow-control-on-row-mixed    helm-not-alone "$POL_CIL"    "[$(helm_rcv cilium cilium 1.20.4 1.20.6 "$CV" "$CV"), $CM_X]"
# the shadow row, alone: inside (the gate and the preflight reads run; the loop then refuses helm-shadow)
apply_case shadow-row-alone               allowed        "$POL_CIL_SH" "[$(helm_rcv cilium cilium 1.20.4 1.20.6 "$CV" "$CV")]"
# the shadow row beside another change: OUTSIDE — the whole plan is refused, as before the row existed
apply_case shadow-row-mixed               outside        "$POL_CIL_SH" "[$(helm_rcv cilium cilium 1.20.4 1.20.6 "$CV" "$CV"), $CM_X]"
apply_case committed-shadow-cilium-mixed  outside        "$POL"        "[$(helm_rcv cilium cilium 1.20.4 1.20.6 "$CV" "$CV"), $CM_X]"
# … beside a release whose row is on (argo-cd), too: two releases, the shadow one outside
apply_case shadow-row-beside-on-release   outside        "$POL_CIL_SH" "[$(helm_rcv cilium cilium 1.20.4 1.20.6 "$CV" "$CV"), $H_ARGO]"
# what the refusal names: exactly the shadow release, never the allowlisted rest
sh_out="$T/plan-shadow-mixed-names.bin"
sh_ch="$(jq -n --argjson rc "[$(helm_rcv cilium cilium 1.20.4 1.20.6 "$CV" "$CV"), $CM_X]" '{resource_changes:$rc, output_changes:{}}' | mgmt_plan_digest "$sh_out")"
got="$(printf '%s\n' "$sh_ch" | mgmt_apply_allowed "$POL_CIL_SH" main whole | tr '\n' ' ')"
if [ "$got" = "helm_release.cilium " ]; then pass=$((pass+1)); echo "PASS apply:shadow-row-mixed-names-the-release"
else fail=$((fail+1)); echo "FAIL apply:shadow-row-mixed-names-the-release — got '$got'"; fi
# a caller that hands over a SUBSET of the plan (mgmt_runner_admit's rest, no `whole`) never gets a shadow
# row's address inside — one line there is not "the release alone in the plan"
got="$(printf 'helm_release.cilium\tupdate\n' | mgmt_apply_allowed "$POL_CIL_SH" main | tr '\n' ' ')|$(printf 'helm_release.cilium\tupdate\n' | mgmt_apply_allowed "$POL_CIL" main | tr '\n' ' ')"
if [ "$got" = "helm_release.cilium |" ]; then pass=$((pass+1)); echo "PASS apply:shadow-row-subset-is-outside"
else fail=$((fail+1)); echo "FAIL apply:shadow-row-subset-is-outside — got '$got'"; fi
# the gate holds on its own (as helm-not-listed does): a shadow row beside another change is `helm-shadow`,
# another rule than helm-not-alone, so mgmt_split_step takes nothing apart
split_case shadow-cilium-plus-rest no "$POL_CIL_SH" "[$(helm_rcv cilium cilium 1.20.4 1.20.6 "$CV" "$CV"), $CM_X]"
split_case committed-shadow-cilium-plus-rest no "$POL" "[$(helm_rcv cilium cilium 1.20.4 1.20.6 "$CV" "$CV"), $CM_X]"
# the scope check: equal (order-free) passes; a missing address (tofu excluded a dependent too) and an
# extra one (the scoped plan carried more than was named) each fail closed and are named
sk() {  # <name> <want-rc> <want output ('|' TAB, ';' lines)> <expected> <scoped>
  local got rc=0; got="$(mgmt_split_scope_ok "$4" "$5")" || rc=$?
  got="$(printf '%s' "$got" | tr '\t\n' '|;')"
  if [ "$rc" = "$2" ] && [ "$got" = "$3" ]; then pass=$((pass+1)); echo "PASS split-scope:$1"
  else fail=$((fail+1)); echo "FAIL split-scope:$1 — want rc $2 '$3', got rc $rc '$got'"; fi
}
sk equal          0 ''                 $'a.x\tupdate\nb.y["k"]\tupdate' $'b.y["k"]\tupdate\na.x\tupdate'
sk missing        1 'missing|b.y["k"]|update' $'a.x\tupdate\nb.y["k"]\tupdate' $'a.x\tupdate'
sk extra          1 'extra|c.z|create' $'a.x\tupdate' $'a.x\tupdate\nc.z\tcreate'
# (differences come out in byte order of the whole line: "a.x<TAB>delete+create" sorts before "a.x<TAB>update")
sk action-differs 1 'extra|a.x|delete+create;missing|a.x|update' $'a.x\tupdate' $'a.x\tdelete+create'
sk empty-scoped   1 'missing|a.x|update' $'a.x\tupdate' ''
# the switch: committed ON for main (operator 2026-12-10), absent = off, unreadable = rc≠0 and no output
sw() { if [ "$3" = "$2" ]; then pass=$((pass+1)); echo "PASS split-switch:$1 ($3)"; else fail=$((fail+1)); echo "FAIL split-switch:$1 — want '$2', got '$3'"; fi; }
sw committed on  "$(mgmt_root_split "$POL" main)"
sw absent    off "$(mgmt_root_split "$POL" provisioning)"
_yq 'del(.roots.main.apply_split)' "$POL" >"$T/policy-nosplit.yaml"
sw deleted   off "$(mgmt_root_split "$T/policy-nosplit.yaml" main)"
fail_ split-switch-unreadable '( _yq() { return 7; }; mgmt_root_split "$POL" main )'
# mgmt_plan_root's -exclude flags, over a FAKE tofu that records its argv: a passed -exclude reaches `plan`
# and lands in .excluded; beside -target/-replace it is refused before any plan runs (the two never combine)
PR="$T/planroot"; mkdir -p "$PR/co/tofu" "$PR/state/main" "$PR/cache"; echo '{"serial":1}' >"$PR/state/main/terraform.tfstate"
plan_root_fake() {  # <out> <flags…> → rc of mgmt_plan_root; the fake tofu's argv lines in $PR/argv
  ( tofu() { printf '%s\n' "$*" >>"$PR/argv"; case " $* " in *" plan "*) return 2 ;; esac; return 0; }
    export MGMT_STATE_DIR="$PR/state" TF_PLUGIN_CACHE_DIR="$PR/cache"; unset TOFU_VAR_DIR
    : >"$PR/argv"; mgmt_plan_root "$PR/co" "$POL" main "$@" )
}
plan_root_fake "$PR/p1.bin" true '-exclude=helm_release.argocd' '-exclude=helm_release.x["a b"]'; prc=$?
if [ $prc = 2 ] && grep -q ' plan .*-exclude=helm_release.argocd -exclude=helm_release.x\["a b"\]$' "$PR/argv" \
   && [ "$(tr '\n' ';' <"$PR/p1.bin.excluded")" = 'helm_release.argocd;helm_release.x["a b"];' ]; then pass=$((pass+1)); echo "PASS split:plan-root-exclude-reaches-tofu"
else fail=$((fail+1)); echo "FAIL split:plan-root-exclude-reaches-tofu — rc $prc"; cat "$PR/argv" "$PR/p1.bin.log" 2>/dev/null | sed 's/^/     /'; fi
plan_root_fake "$PR/p2.bin" true '-exclude=helm_release.argocd' '-target=x.y' '-replace=x.y'; prc=$?
if [ $prc = 1 ] && ! grep -q ' plan ' "$PR/argv" && grep -q 'never ride beside -exclude' "$PR/p2.bin.log"; then pass=$((pass+1)); echo "PASS split:plan-root-exclude-beside-target-refused"
else fail=$((fail+1)); echo "FAIL split:plan-root-exclude-beside-target-refused — rc $prc"; cat "$PR/argv" "$PR/p2.bin.log" 2>/dev/null | sed 's/^/     /'; fi
plan_root_fake "$PR/p3.bin" true '-target=x.y' '-replace=x.y'; prc=$?
if [ $prc = 2 ] && grep -q ' plan .*-target=x.y -replace=x.y$' "$PR/argv" && [ ! -s "$PR/p3.bin.excluded" ]; then pass=$((pass+1)); echo "PASS split:plan-root-target-alone-unchanged"
else fail=$((fail+1)); echo "FAIL split:plan-root-target-alone-unchanged — rc $prc"; cat "$PR/argv" "$PR/p3.bin.log" 2>/dev/null | sed 's/^/     /'; fi

# the post-apply health gate's polling, over a stubbed `compare` (maintenance-window.sh's own verbs
# are pinned by `devbox run maint-self-test`). HSEQ = one verdict per call: ok | reg (a regression).
post_case() {  # <name> <want-rc> <verdict sequence> [grep for the output]
  local name="$1" want="$2" seq="$3" pat="${4:-}" out rc
  printf '%s\n' $seq >"$T/hseq"
  out="$( mgmt_health() { local v; v="$(head -1 "$T/hseq")"; sed -i 1d "$T/hseq"; [ -n "$v" ] || v=reg
            case "$v" in ok) echo "  ok  all"; return 0 ;; *) echo "  ⚠ NEW firing alerts: KubeAPIDown"; echo "  ok  nodes"; return 2 ;; esac; }
          echo 0 >"$T/hclock"; _mgmt_now() { cat "$T/hclock"; }
          _mgmt_sleep() { echo $(( $(cat "$T/hclock") + $1 )) >"$T/hclock"; }
          MGMT_POSTCHECK_SETTLE=0 MGMT_POSTCHECK_INTERVAL=30 MGMT_POSTCHECK_TIMEOUT=90 mgmt_post_check "$T/base.json" )"; rc=$?
  if [ "$rc" = "$want" ] && { [ -z "$pat" ] || grep -qx -- "$pat" <<<"$out"; }; then pass=$((pass+1)); echo "PASS post:$name (rc=$rc)"
  else fail=$((fail+1)); echo "FAIL post:$name — want rc=$want${pat:+ + '$pat'}, got rc=$rc: $out"; fi
}
post_case clean-first         0 "ok"
post_case transient-recovers  0 "reg reg ok"
post_case regressed-deadline  2 "reg reg reg reg reg reg" "NEW firing alerts: KubeAPIDown"
# the FAKE clock bounds the polls: settle 0, every 30 s, deadline 90 s → readings at t=0,30,60,90 = 4
left="$(grep -c . "$T/hseq")"
if [ "$left" = 2 ]; then pass=$((pass+1)); echo "PASS post:deadline-poll-count (4 readings)"
else fail=$((fail+1)); echo "FAIL post:deadline-poll-count — $((6-left)) readings, want 4"; fi

# FU-302 — with a baseline verdict rc the post-check ANDs the box verdict: a clean `compare` passes only
# while mgmt_verdict ranks no worse than the baseline (ok < degraded < down < could not run). VSEQ = one
# verdict rc per call (0 ok · 2 degraded · 3 down · 1 could not run); a missing entry reads 1.
post_vcase() {  # <name> <want-rc> <health seq> <verdict seq> <baseline rc> [grep -x for the output]
  local name="$1" want="$2" hseq="$3" vseq="$4" vb="$5" pat="${6:-}" out rc
  printf '%s\n' $hseq >"$T/hseq"; printf '%s\n' $vseq >"$T/vseq"
  out="$( mgmt_health() { local v; v="$(head -1 "$T/hseq")"; sed -i 1d "$T/hseq"; [ -n "$v" ] || v=reg
            case "$v" in ok) echo "  ok  all"; return 0 ;; *) echo "  ⚠ NEW firing alerts: KubeAPIDown"; return 2 ;; esac; }
          mgmt_verdict() { local v; v="$(head -1 "$T/vseq")"; sed -i 1d "$T/vseq"; [ -n "$v" ] || v=1
            echo '{"reasons":["bgp: peer-down — wk-02→10.0.0.71"]}'; return "$v"; }
          echo 0 >"$T/hclock"; _mgmt_now() { cat "$T/hclock"; }
          _mgmt_sleep() { echo $(( $(cat "$T/hclock") + $1 )) >"$T/hclock"; }
          MGMT_POSTCHECK_SETTLE=0 MGMT_POSTCHECK_INTERVAL=30 MGMT_POSTCHECK_TIMEOUT=90 mgmt_post_check "$T/base.json" "$vb" )"; rc=$?
  if [ "$rc" = "$want" ] && { [ -z "$pat" ] || grep -qx -- "$pat" <<<"$out"; }; then pass=$((pass+1)); echo "PASS post-verdict:$name (rc=$rc)"
  else fail=$((fail+1)); echo "FAIL post-verdict:$name — want rc=$want${pat:+ + '$pat'}, got rc=$rc: $out"; fi
}
post_vcase same-ok              0 "ok"          "0"       0
post_vcase worse-then-recovers  0 "ok ok"       "3 0"     0
post_vcase degraded-stays       0 "ok"          "2"       2
post_vcase worse-at-deadline    2 "ok ok ok ok" "2 2 2 2" 0 "box verdict worse than its baseline: ok → degraded — bgp: peer-down — wk-02→10.0.0.71"
post_vcase unrunnable-after     2 "ok ok ok ok" "1 1 1 1" 2
post_vcase compare-still-gates  2 "reg reg reg reg" "0 0 0 0" 0 "NEW firing alerts: KubeAPIDown"
# mgmt_verdict_poll — the bracket's "after" half alone (no compare). Same VSEQ stub, fake clock: interval
# 30 s, deadline 90 s → at most 4 readings.
poll_case() {  # <name> <want-rc> <verdict seq> <baseline rc> [grep -x for the output]
  local name="$1" want="$2" vseq="$3" vb="$4" pat="${5:-}" out rc
  printf '%s\n' $vseq >"$T/vseq"
  out="$( mgmt_verdict() { local v; v="$(head -1 "$T/vseq")"; sed -i 1d "$T/vseq"; [ -n "$v" ] || v=1
            echo '{"reasons":["vips: unreachable — 0/26"]}'; return "$v"; }
          echo 0 >"$T/hclock"; _mgmt_now() { cat "$T/hclock"; }
          _mgmt_sleep() { echo $(( $(cat "$T/hclock") + $1 )) >"$T/hclock"; }
          MGMT_POSTCHECK_INTERVAL=30 MGMT_POSTCHECK_TIMEOUT=90 mgmt_verdict_poll "$vb" "$T/poll.json" )"; rc=$?
  if [ "$rc" = "$want" ] && { [ -z "$pat" ] || grep -qx -- "$pat" <<<"$out"; }; then pass=$((pass+1)); echo "PASS verdict-poll:$name (rc=$rc)"
  else fail=$((fail+1)); echo "FAIL verdict-poll:$name — want rc=$want${pat:+ + '$pat'}, got rc=$rc: $out"; fi
}
poll_case no-worse          0 "0"           0
poll_case recovers          0 "3 3 0"       0
poll_case degraded-stays    0 "2"           2
poll_case worse-at-deadline 2 "3 3 3 3 3 3" 0 "box verdict worse than its baseline: ok → down — vips: unreachable — 0/26"
left="$(grep -c . "$T/vseq")"
if [ "$left" = 2 ]; then pass=$((pass+1)); echo "PASS verdict-poll:deadline-reading-count (4 readings)"
else fail=$((fail+1)); echo "FAIL verdict-poll:deadline-reading-count — $((6-left)) readings, want 4"; fi
poll_case unrunnable        2 "1 1 1 1"     2
# A row's `require_ok` (mgmt_verdict_poll's third argument): a reading passes only when the named checks
# read `ok` in it too. RSEQ = one "<rc>:<cilium-backend status>:<bgp status>" per call. Contract: the rank
# alone passes degraded → degraded; with the requirement a degraded reading whose BGP is peer-down does not.
reqpoll_case() {  # <name> <want-rc> <seq> <baseline rc> <require csv> [grep -x for the output]
  local name="$1" want="$2" seq="$3" vb="$4" req="$5" pat="${6:-}" out rc
  printf '%s\n' $seq >"$T/rseq"
  out="$( mgmt_verdict() { local v; v="$(head -1 "$T/rseq")"; sed -i 1d "$T/rseq"; [ -n "$v" ] || v="1:absent:absent"
            IFS=: read -r vr cb bg <<<"$v"
            jq -cn --arg cb "$cb" --arg bg "$bg" '{reasons:["prometheus: not-ready"], checks:[{check:"cilium-backend", status:$cb, detail:"13/14 agents hold the backend"}, {check:"bgp", status:$bg, detail:"27/28 established"}]}'
            return "$vr"; }
          echo 0 >"$T/hclock"; _mgmt_now() { cat "$T/hclock"; }
          _mgmt_sleep() { echo $(( $(cat "$T/hclock") + $1 )) >"$T/hclock"; }
          MGMT_POSTCHECK_INTERVAL=30 MGMT_POSTCHECK_TIMEOUT=90 mgmt_verdict_poll "$vb" "$T/rpoll.json" "$req" )"; rc=$?
  if [ "$rc" = "$want" ] && { [ -z "$pat" ] || grep -qx -- "$pat" <<<"$out"; }; then pass=$((pass+1)); echo "PASS verdict-poll-require:$name (rc=$rc)"
  else fail=$((fail+1)); echo "FAIL verdict-poll-require:$name — want rc=$want${pat:+ + '$pat'}, got rc=$rc: $out"; fi
}
# baseline degraded (Prometheus), after degraded with both required checks ok → no worse AND ok → pass
reqpoll_case degraded-required-ok     0 "2:ok:ok"                              2 cilium-backend,bgp
# the same ranks, but BGP reads degraded at the end: WITHOUT the requirement it passes (rank no worse) …
reqpoll_case no-require-rank-only     0 "2:ok:degraded"                        2 ""
# … WITH it, it is polled to the deadline (4 readings) and STOPS naming the check
reqpoll_case required-bgp-degraded    2 "2:ok:degraded 2:ok:degraded 2:ok:degraded 2:ok:degraded" 2 cilium-backend,bgp "box verdict: a required read is not ok — bgp degraded: 27/28 established"
# the agents come back during the roll's tail: not ok twice, then ok → pass (the poll waits, it does not act)
reqpoll_case required-recovers        0 "2:degraded:degraded 2:ok:degraded 2:ok:ok" 2 cilium-backend,bgp
# a backend that never returns (FU-258's symptom) → STOP naming cilium-backend
reqpoll_case required-backend-missing 2 "0:degraded:ok 0:degraded:ok 0:degraded:ok 0:degraded:ok" 0 cilium-backend,bgp "box verdict: a required read is not ok — cilium-backend degraded: 13/14 agents hold the backend"
# a check the verdict did not run (skip — the kube API was down) is not ok either
reqpoll_case required-skipped         2 "0:skip:ok 0:skip:ok 0:skip:ok 0:skip:ok" 0 cilium-backend,bgp
# mgmt_verdict_not_ok on a JSON that carries no such check, and on no JSON at all → `absent`, never ok
echo '{"checks":[{"check":"bgp","status":"ok"}]}' >"$T/vno.json"
got="$(mgmt_verdict_not_ok "$T/vno.json" cilium-backend,bgp)|$(mgmt_verdict_not_ok "$T/never-written.json" bgp)"
if [ "$got" = "cilium-backend absent: |bgp absent: " ]; then pass=$((pass+1)); echo "PASS verdict-not-ok:absent-is-not-ok"
else fail=$((fail+1)); echo "FAIL verdict-not-ok:absent-is-not-ok — got '$got'"; fi

# no baseline rc (the pre-FU-302 call shape) → the verdict is never read
printf '0\n' >"$T/vseq"; post_case no-verdict-baseline 0 "ok"
if [ "$(grep -c . "$T/vseq")" = 1 ]; then pass=$((pass+1)); echo "PASS post-verdict:not-read-without-baseline"
else fail=$((fail+1)); echo "FAIL post-verdict:not-read-without-baseline — the verdict was read"; fi

# The nodes a plan configures reach `compare --node` (scripts/maintenance-window.sh §EXPECTED ALERTS):
# mgmt_talos_nodes reads them from the digest's own $out.talos side channel, mgmt_post_check hands them
# on. The stub records the argv mgmt_health was called with. Expected values, from the inputs: the plan
# below changes wk-03 and cp-01 (twice-listed wk-03 = one name), sorted → "cp-01,wk-03"; a key that is
# not a node name (`a b`, `x;y`) is dropped, never passed.
node_plan() { jq -n --argjson rc "$1" '{resource_changes:$rc}' | mgmt_plan_digest "$2" >/dev/null; }
node_plan "[$(talos_rc talos_machine_configuration_apply.node wk-03 '["update"]' '"no_reboot"'),$(talos_rc talos_machine_configuration_apply.node cp-01 '["update"]' '"no_reboot"'),$(talos_rc talos_machine_configuration_apply.metal wk-03 '["update"]' '"no_reboot"')]" "$T/nodes-a.bin"
got="$(mgmt_talos_nodes "$T/nodes-a.bin")"
if [ "$got" = "cp-01,wk-03" ]; then pass=$((pass+1)); echo "PASS post-nodes:talos-nodes-from-side-channel ($got)"
else fail=$((fail+1)); echo "FAIL post-nodes:talos-nodes-from-side-channel — want 'cp-01,wk-03', got '$got'"; fi
node_plan "[$(talos_rc talos_machine_configuration_apply.node 'a b' '["update"]' '"no_reboot"'),$(talos_rc talos_machine_configuration_apply.node 'x;y' '["update"]' '"no_reboot"'),$(talos_rc talos_machine_configuration_apply.node nx-01 '["update"]' '"no_reboot"')]" "$T/nodes-b.bin"
got="$(mgmt_talos_nodes "$T/nodes-b.bin")"
if [ "$got" = "nx-01" ]; then pass=$((pass+1)); echo "PASS post-nodes:non-name-keys-dropped ($got)"
else fail=$((fail+1)); echo "FAIL post-nodes:non-name-keys-dropped — want 'nx-01', got '$got'"; fi
node_plan '[{"address":"null_resource.x","type":"null_resource","change":{"actions":["update"]}}]' "$T/nodes-c.bin"
got="$(mgmt_talos_nodes "$T/nodes-c.bin")"; rc=$?
if [ "$rc" = 0 ] && [ -z "$got" ]; then pass=$((pass+1)); echo "PASS post-nodes:no-talos-change-no-nodes"
else fail=$((fail+1)); echo "FAIL post-nodes:no-talos-change-no-nodes — rc=$rc got '$got'"; fi
post_argv() {  # <mgmt_post_check args…> → the argv every mgmt_health call got, one call per line
  : >"$T/hargv"
  ( mgmt_health() { printf '%s\n' "$*" >>"$T/hargv"; echo "  ok  all"; return 0; }
    echo 0 >"$T/hclock"; _mgmt_now() { cat "$T/hclock"; }
    _mgmt_sleep() { echo $(( $(cat "$T/hclock") + $1 )) >"$T/hclock"; }
    MGMT_POSTCHECK_SETTLE=0 MGMT_POSTCHECK_INTERVAL=30 MGMT_POSTCHECK_TIMEOUT=90 mgmt_post_check "$@" ) >/dev/null
  cat "$T/hargv"
}
got="$(post_argv "$T/base.json" "" "$(mgmt_talos_nodes "$T/nodes-a.bin")")"
if [ "$got" = "compare $T/base.json --node cp-01,wk-03" ]; then pass=$((pass+1)); echo "PASS post-nodes:node-list-reaches-compare"
else fail=$((fail+1)); echo "FAIL post-nodes:node-list-reaches-compare — mgmt_health got '$got'"; fi
got="$(post_argv "$T/base.json" "" "$(mgmt_talos_nodes "$T/nodes-c.bin")")"
if [ "$got" = "compare $T/base.json" ]; then pass=$((pass+1)); echo "PASS post-nodes:no-nodes-no-flag (compare stays strict)"
else fail=$((fail+1)); echo "FAIL post-nodes:no-nodes-no-flag — mgmt_health got '$got'"; fi
got="$(post_argv "$T/base.json")"
if [ "$got" = "compare $T/base.json" ]; then pass=$((pass+1)); echo "PASS post-nodes:one-arg-call-shape-unchanged"
else fail=$((fail+1)); echo "FAIL post-nodes:one-arg-call-shape-unchanged — mgmt_health got '$got'"; fi

# FU-300 — the apply loop's declared-window gate (mgmt_apply_window_gate) over a stubbed ConfigMap
# read. WCM = the raw `kubectl get cm responder-window -o json` the stub prints; WGET = ok | notfound
# | fail. rc 0 = proceed, 2 = deferred (the holding windows on stdout), 1 = unreadable (defer too).
FUT="$(date -u -d '+2 hours' +%Y-%m-%dT%H:%M:%SZ)"; PAST="$(date -u -d '-2 hours' +%Y-%m-%dT%H:%M:%SZ)"
wrec() {  # <id> <until> [extra jq object fields] → one ConfigMap data entry
  jq -cn --arg id "$1" --arg u "$2" --argjson x "${3:-{\}}" \
    '{("w-" + $id): ({id:$id, by:"seat", until:$u, reason:("doing " + $id), node:"", alerts:["X"]} + $x | tojson)}'
}
wcm() { jq -cs '{data: (add // {})}'; }   # entries on stdin → a ConfigMap
win_case() {  # <name> <want-rc> <WGET> <cm-json> [grep -x pattern for the output | !pattern = must NOT appear]
  local name="$1" want="$2" how="$3" cm="$4" pat="${5:-}" out rc ok=1
  printf '%s' "$cm" >"$T/wcm.json"
  out="$( _mgmt_windows_get() { case "$how" in
            ok) cat "$T/wcm.json" ;;
            notfound) echo 'Error from server (NotFound): configmaps "responder-window" not found' >&2; return 1 ;;
            *) echo 'The connection to the server 192.168.2.51:6443 was refused' >&2; return 1 ;; esac; }
          mgmt_apply_window_gate )"; rc=$?
  [ "$rc" = "$want" ] || ok=0
  case "$pat" in '') ;; '!'*) grep -q -- "${pat#!}" <<<"$out" && ok=0 ;; *) grep -qx -- "$pat" <<<"$out" || ok=0 ;; esac
  if [ $ok = 1 ]; then pass=$((pass+1)); echo "PASS window:$name (rc=$rc)"
  else fail=$((fail+1)); echo "FAIL window:$name — want rc=$want${pat:+ + '$pat'}, got rc=$rc: $out"; fi
}
win_case no-configmap       0 notfound ''
win_case no-window          0 ok '{"data":{}}'
win_case no-data            0 ok '{}'
win_case expired-only       0 ok "$(wrec old "$PAST" | wcm)"
win_case live-window        2 ok "$(wrec router-move "$FUT" | wcm)" 'router-move (seat): doing router-move'
win_case live-node-window   2 ok "$(wrec nx-01 "$FUT" '{"node":"nx-01","by":"node-maintenance.sh"}' | wcm)" 'nx-01 (node-maintenance.sh): doing nx-01'
win_case admit-apply        0 ok "$(wrec watched "$FUT" '{"admit_apply":true}' | wcm)"
# --admit-reconciler admits ONE node's sync, never the root-wide apply
win_case admit-reconciler-only 2 ok "$(wrec canary "$FUT" '{"node":"wk-03","admit_reconciler":true}' | wcm)" 'canary (seat): doing canary'
win_case admit-plus-other   2 ok "$( { wrec watched "$FUT" '{"admit_apply":true}'; wrec other "$FUT"; } | wcm)" '!watched'
win_case expired-plus-admit 0 ok "$( { wrec old "$PAST"; wrec watched "$FUT" '{"admit_apply":true}'; } | wcm)"
win_case garbage-entry-skipped 0 ok '{"data":{"w-x":"not json"}}'
win_case unreadable-kubectl 1 fail ''
win_case unreadable-json    1 ok 'Warning: something devbox printed{'
win_case unreadable-empty   1 ok ''

# --- state compatibility of a provider-pin head (S9 #1988, 2026-10-04): mgmt_schema_upgrades over
# synthetic `tofu providers schema -json`, and the plan's managed-type side channel it reads ---
sch() {  # <file> <jq object of resource schema versions> [<jq object of identity versions>]
  jq -n --argjson r "$2" --argjson i "${3:-{\}}" '{provider_schemas:{"registry.opentofu.org/x/k":{
    resource_schemas:($r | with_entries(.value = {version:.value})),
    resource_identity_schemas:($i | with_entries(.value = {version:.value}))}}}' >"$1"
}
printf '%s\n' k_svc k_secret k_old >"$T/types"
sch "$T/sb.json" '{"k_svc":1,"k_secret":0,"k_old":0,"k_unused":0}' '{"k_secret":1}'
schema_case() {  # <name> <head resources> <head identities> <want lines ('|' for TAB, ';' between lines)>
  local got want
  sch "$T/sh.json" "$2" "$3"
  got="$(mgmt_schema_upgrades "$T/sb.json" "$T/sh.json" "$T/types" | tr '\t\n' '|;')"
  want="$4"; [ -n "$want" ] && want="$want;"
  if [ "$got" = "$want" ]; then pass=$((pass+1)); echo "PASS schema:$1"
  else fail=$((fail+1)); echo "FAIL schema:$1 — want '$want', got '$got'"; fi
}
schema_case same            '{"k_svc":1,"k_secret":0,"k_old":0}'            '{"k_secret":1}' ''
schema_case additive-type   '{"k_svc":1,"k_secret":0,"k_old":0,"k_new":3}'  '{"k_secret":1,"k_new":1}' ''
schema_case unused-raised   '{"k_svc":1,"k_secret":0,"k_old":0,"k_unused":4}' '{"k_secret":1}' ''
schema_case schema-raised   '{"k_svc":2,"k_secret":0,"k_old":0}'            '{"k_secret":1}' 'k_svc|schema 1|schema 2'
schema_case identity-raised '{"k_svc":1,"k_secret":0,"k_old":0}'            '{"k_secret":2}' 'k_secret|identity 1|identity 2'
schema_case identity-added  '{"k_svc":1,"k_secret":0,"k_old":0}'            '{"k_secret":1,"k_svc":0}' 'k_svc|identity none|identity 0'
schema_case removed         '{"k_svc":1,"k_secret":0}'                      '{"k_secret":1}' 'k_old|schema 0|removed'
schema_case lowered         '{"k_svc":0,"k_secret":0,"k_old":0}'            '{"k_secret":1}' ''
echo '{}' >"$T/sbad.json"
if out="$(mgmt_schema_upgrades "$T/sbad.json" "$T/sb.json" "$T/types")"; then fail=$((fail+1)); echo "FAIL schema:unreadable — rc 0 (must fail closed), out '$out'"
else pass=$((pass+1)); echo "PASS schema:unreadable (rc≠0)"; fi
jq -n '{resource_changes:[{address:"k_svc.a",mode:"managed",type:"k_svc",change:{actions:["no-op"]}},
  {address:"module.m.k_secret.b[\"x\"]",mode:"managed",type:"k_secret",change:{actions:["update"]}},
  {address:"data.k_svc.c",mode:"data",type:"k_data",change:{actions:["read"]}},
  {address:"k_old.d",mode:"managed",type:"k_old",change:{actions:["delete"]}}]}' | mgmt_plan_digest "$T/tp" >/dev/null
if [ "$(tr '\n' ' ' <"$T/tp.types")" = "k_old k_secret k_svc " ]; then pass=$((pass+1)); echo "PASS schema:plan-types-side-channel"
else fail=$((fail+1)); echo "FAIL schema:plan-types-side-channel — got '$(tr '\n' ' ' <"$T/tp.types")'"; fi

# the excluded-types path (review finding on PR#2205): a type the plan never carried — excluded by
# policy, so absent from resource_changes — still reaches the compare via the state / exclusion lists
printf '%s\n' 'module.m.k_old.x["a.b"]' 'data.k_data.y' >"$T/tp.excluded"
mgmt_judged_types "$T/tp" 'k_policy' >"$T/tp.types-all"
if [ "$(tr '\n' ' ' <"$T/tp.types-all")" = "k_old k_policy k_secret k_svc " ]; then pass=$((pass+1)); echo "PASS schema:excluded-types-reach-the-compare"
else fail=$((fail+1)); echo "FAIL schema:excluded-types-reach-the-compare — got '$(tr '\n' ' ' <"$T/tp.types-all")'"; fi
sch "$T/sh.json" '{"k_svc":1,"k_secret":0}' '{"k_secret":1}'
printf 'k_svc\n' >"$T/tq.types"; printf 'k_old.x\n' >"$T/tq.state"; mgmt_judged_types "$T/tq" '' >"$T/tp-union"
got="$(mgmt_schema_upgrades "$T/sb.json" "$T/sh.json" "$T/tp-union" | tr '\t\n' '|;')"
if [ "$got" = "k_old|schema 0|removed;" ]; then pass=$((pass+1)); echo "PASS schema:excluded-type-removal-caught"
else fail=$((fail+1)); echo "FAIL schema:excluded-type-removal-caught — got '$got'"; fi
# --- the tofu-provider-revert candidate (S9 #1988): mgmt_provider_pin_commit over a synthetic history ---
R="$T/pinhist"; git init -q -b master "$R"; mkdir -p "$R/tofu"
cp "$T/tofu/.terraform.lock.hcl" "$R/tofu/"; cp "$T/tofu/versions.tf" "$R/tofu/"; echo 'x' >"$R/tofu/main.tf"
git -C "$R" add -A && git -C "$R" commit -q -m base
sed -i "s/3.9.0/3.9.1/" "$R/tofu/.terraform.lock.hcl"; git -C "$R" commit -q -am "random 3.9.1 (#11)"; PIN1="$(git -C "$R" rev-parse HEAD)"
echo 'y' >>"$R/tofu/main.tf"; git -C "$R" commit -q -am "unrelated tofu edit (#12)"
pc() {  # <name> <provider> <version> <want: sha|before or 'rc1'>
  local got
  got="$(mgmt_provider_pin_commit "$R" HEAD tofu/.terraform.lock.hcl "$2" "$3" 2>/dev/null | tr '\t' '|')" || got=rc1
  if [ "$got" = "$4" ]; then pass=$((pass+1)); echo "PASS pincommit:$1"; else fail=$((fail+1)); echo "FAIL pincommit:$1 — want '$4', got '$got'"; fi
}
pc found-past-unrelated random 3.9.1 "$PIN1|3.9.0"
pc version-never-set   random 3.9.7 rc1
pc unknown-provider    kubernetes 3.2.1 rc1
sed -i "s/3.9.1/3.9.2/" "$R/tofu/.terraform.lock.hcl"; echo 'z' >>"$R/tofu/main.tf"; git -C "$R" commit -q -am "random 3.9.2 + a tf edit (#13)"
pc introducer-not-pin-only random 3.9.2 rc1
sed -i "s/3.9.2/3.9.3/" "$R/tofu/.terraform.lock.hcl"; sed -i 's/~> 3.6/~> 3.9/' "$R/tofu/versions.tf"; git -C "$R" commit -q -am "random 3.9.3 + constraint (#14)"; PIN4="$(git -C "$R" rev-parse HEAD)"
pc lock-plus-versions-tf random 3.9.3 "$PIN4|3.9.2"

# --- unexercised providers (S9 #1988, 2026-10-04): which provider an apply error lands on, and the
# record a successful changing apply leaves (mgmt_lock_versions / mgmt_unexercised / mgmt_record_exercised) ---
printf 'provider "registry.opentofu.org/hashicorp/kubernetes" {\n  version     = "3.2.1"\n  constraints = "~> 3.0"\n}\n\nprovider "registry.opentofu.org/hashicorp/helm" {\n  version = "3.0.2"\n}\n\nprovider "registry.opentofu.org/siderolabs/talos" {\n  version = "0.9.0"\n}\n' >"$T/ulock.hcl"
ux() {  # <name> <want ('|' TAB, ';' lines)> <got>
  if [ "$3" = "$2" ]; then pass=$((pass+1)); echo "PASS unex:$1"; else fail=$((fail+1)); echo "FAIL unex:$1 — want '$2', got '$3'"; fi
}
mgmt_lock_versions "$T/ulock.hcl" >"$T/uv"
ux lock-versions 'kubernetes|3.2.1;helm|3.0.2;talos|0.9.0;' "$(tr '\t\n' '|;' <"$T/uv")"
if mgmt_lock_versions "$T/nonexistent.hcl" >/dev/null; then ux lock-unreadable 'rc1' 'rc0'; else ux lock-unreadable 'rc1' 'rc1'; fi
printf 'kubernetes\t2.38.0\nhelm\t3.0.2\n' >"$T/uex"
printf 'kubernetes_deployment.a\tupdate\nmodule.m["x"].helm_release.b\tupdate\n' >"$T/uch"
ux new-kubernetes 'kubernetes|2.38.0|3.2.1;' "$(mgmt_unexercised "$T/uv" "$T/uex" "$T/uch" | tr '\t\n' '|;')"
printf 'helm_release.b\tupdate\n' >"$T/uch2"
ux only-exercised-touched '' "$(mgmt_unexercised "$T/uv" "$T/uex" "$T/uch2" | tr '\t\n' '|;')"
printf 'talos_machine_configuration_apply.w\tupdate\ndata.kubernetes_secret.s\tread\n' >"$T/uch3"
ux never-recorded-and-data-skipped 'talos|unknown|0.9.0;' "$(mgmt_unexercised "$T/uv" "$T/uex" "$T/uch3" | tr '\t\n' '|;')"
printf 'random_password.p\tcreate\n' >"$T/uch4"
ux provider-not-in-lock '' "$(mgmt_unexercised "$T/uv" "$T/uex" "$T/uch4" | tr '\t\n' '|;')"
cp "$T/uex" "$T/uex2"; mgmt_record_exercised "$T/uv" "$T/uex2" "$T/uch"
ux record-merges 'helm|3.0.2;kubernetes|3.2.1;' "$(tr '\t\n' '|;' <"$T/uex2")"
mgmt_record_exercised "$T/uv" "$T/uex-fresh" "$T/uch3"
ux record-from-nothing 'talos|0.9.0;' "$(tr '\t\n' '|;' <"$T/uex-fresh")"
ux after-record-clean '' "$(mgmt_unexercised "$T/uv" "$T/uex2" "$T/uch" | tr '\t\n' '|;')"

# empty state + no exclusions (main: local state, `state list` reads nothing) must still SUCCEED under
# pipefail — the drill PR #2209 failure (2026-10-04): right output, rc 1, check failed closed
: >"$T/te.state"; : >"$T/te.excluded"; printf 'k_svc\n' >"$T/te.types"
if got="$(mgmt_judged_types "$T/te" '')" && [ "$got" = "k_svc" ]; then pass=$((pass+1)); echo "PASS schema:judged-types-empty-state-rc0"
else fail=$((fail+1)); echo "FAIL schema:judged-types-empty-state-rc0 — rc≠0 or got '$got'"; fi
printf 'data.k_x.a\tread\n' >"$T/uch-data"
if got="$(mgmt_unexercised "$T/uv" "$T/uex" "$T/uch-data")" && [ -z "$got" ]; then pass=$((pass+1)); echo "PASS unex:data-only-rc0"
else fail=$((fail+1)); echo "FAIL unex:data-only-rc0 — rc≠0 or got '$got'"; fi

# --- the default-backfill plan shape (ADR-131 amended 2026-10-04, homelab#2191): mgmt_plan_default_backfill
# over a synthetic `show -json` — every listed change must be null→value under an object, nothing else ---
jq -n '{resource_changes: [
  {address:"a.x",   mode:"managed", type:"a", change:{actions:["update"], before:{id:"1", f:null, tags:[]},  after:{id:"1", f:false, tags:[]}}},
  {address:"a.y",   mode:"managed", type:"a", change:{actions:["update"], before:{id:"2"},                   after:{id:"2", f:false}}},
  {address:"a.v",   mode:"managed", type:"a", change:{actions:["update"], before:{id:"3", f:true},           after:{id:"3", f:false}}},
  {address:"a.n",   mode:"managed", type:"a", change:{actions:["update"], before:{id:"4", s:{x:null}},       after:{id:"4", s:{x:1}}}},
  {address:"a.nn",  mode:"managed", type:"a", change:{actions:["update"], before:{id:"5", s:null},           after:{id:"5", s:{x:1}}}},
  {address:"a.arr", mode:"managed", type:"a", change:{actions:["update"], before:{id:"6", t:[]},             after:{id:"6", t:["x"]}}},
  {address:"a.arrnew", mode:"managed", type:"a", change:{actions:["update"], before:{id:"6b"},                after:{id:"6b", t:["x"]}}},
  {address:"a.arrobj", mode:"managed", type:"a", change:{actions:["update"], before:{id:"6c"},                after:{id:"6c", t:[{x:1}]}}},
  {address:"a.arrnest", mode:"managed", type:"a", change:{actions:["update"], before:{id:"6d", s:{}},         after:{id:"6d", s:{t:["x"]}}}},
  {address:"a.unk", mode:"managed", type:"a", change:{actions:["update"], before:{id:"7", f:null},           after:{id:"7", f:null}, after_unknown:{f:true}}},
  {address:"a.cr",  mode:"managed", type:"a", change:{actions:["create"], before:null,                       after:{id:"8", f:false}}},
  {address:"a.rm",  mode:"managed", type:"a", change:{actions:["update"], before:{id:"9", f:true},           after:{id:"9"}}},
  {address:"a.noop",mode:"managed", type:"a", change:{actions:["update"], before:{id:"10", f:false},         after:{id:"10", f:false}}},
  {address:"a.rp",  mode:"managed", type:"a", change:{actions:["update"], before:{id:"11", f:null},          after:{id:"11", f:false}, replace_paths:[["f"]]}},
  {address:"a.ty",  mode:"managed", type:"a", change:{actions:["update"], before:{id:"12", s:"str"},         after:{id:"12", s:{x:1}}}},
  {address:"data.d.x", mode:"data", type:"d", change:{actions:["read"],   before:null,                       after:{id:"13"}}}
]}' >"$T/bf.json"
bfcase() {  # <name> <changes-lines ('|' TAB, ';' lines)> <want rc> <want stdout ('|' TAB, ';' lines)>
  local got rc
  if printf '%s\n' "$2" | tr ';|' '\n\t' | mgmt_plan_default_backfill "$T/bf" >"$T/bf.out" 2>"$T/bf.err"; then rc=0; else rc=$?; fi
  got="$(tr '\t\n' '|;' <"$T/bf.out")"
  if [ "$rc" = "$3" ] && [ "$got" = "$4" ]; then pass=$((pass+1)); echo "PASS backfill:$1"
  else fail=$((fail+1)); echo "FAIL backfill:$1 — want rc $3 '$4', got rc $rc '$got' (stderr: $(tr '\t\n' '|;' <"$T/bf.err"))"; fi
}
bfcase two-ok          'a.x|update;a.y|update'    0 'a.x|f;a.y|f;'
bfcase nested-ok       'a.n|update;a.nn|update'   0 'a.n|s.x;a.nn|s.x;'
bfcase value-change    'a.v|update'               1 ''
bfcase mixed           'a.x|update;a.v|update'    1 ''
bfcase array-element   'a.arr|update'             1 ''
bfcase array-new-key   'a.arrnew|update'          1 ''
bfcase array-of-objects 'a.arrobj|update'         1 ''
bfcase array-nested    'a.arrnest|update'         1 ''
bfcase after-unknown   'a.unk|update'             1 ''
bfcase create          'a.cr|create'              1 ''
bfcase removed-attr    'a.rm|update'              1 ''
bfcase noop-update     'a.noop|update'            1 ''
bfcase replace-path    'a.rp|update'              1 ''
bfcase type-change     'a.ty|update'              1 ''
bfcase data-source     'data.d.x|read'            1 ''
bfcase missing-address 'a.zz|update'              1 ''
bfcase empty-list      ''                         1 ''
cp "$T/bf.json" "$T/bf.good.json"; echo '{}' >"$T/bf.json"
bfcase unreadable      'a.x|update'               2 ''
cp "$T/bf.good.json" "$T/bf.json"
# the offenders are named on stderr, address + why, never a value
printf 'a.v\tupdate\n' | mgmt_plan_default_backfill "$T/bf" >/dev/null 2>"$T/bf.err" || true
if grep -q $'^a.v\t' "$T/bf.err" && ! grep -q 'true\|false' "$T/bf.err"; then pass=$((pass+1)); echo "PASS backfill:offender-named-no-values"
else fail=$((fail+1)); echo "FAIL backfill:offender-named-no-values — stderr: $(cat "$T/bf.err")"; fi


# ── mgmt_refresh_talosconfig: the box's talosconfig follows the state (2026-12-09) ──────────────
# The seam is a fake `tofu` on PATH: it records its argv and answers with $FAKE_TOFU_OUT (rc
# $FAKE_TOFU_RC). Contract (the function's header): changed → rewritten 0600 with the new bytes;
# identical → not touched; an answer that is empty / not a talosconfig / an error → old file
# kept; shadow → nothing written; ALWAYS rc 0; the log names addresses, never the key.
TB="$T/tc-bin"; TC="$T/tc"; mkdir -p "$TB" "$TC/root"
cat >"$TB/tofu" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$FAKE_TOFU_CALLS"
[ -f "$FAKE_TOFU_OUT" ] && cat "$FAKE_TOFU_OUT"
exit "${FAKE_TOFU_RC:-0}"
EOF
chmod +x "$TB/tofu"
tcfile() {  # <file> <key> <endpoint…> — the shape tofu renders (4-space YAML, block list)
  local f="$1" k="$2" e; shift 2
  { printf 'context: homelab\ncontexts:\n    homelab:\n        endpoints:\n'
    for e in "$@"; do printf '            - %s\n' "$e"; done
    printf '        ca: Q0E=\n        crt: Q1JU\n        key: %s\n' "$k"; } >"$f"
}
echo '{"version":4}' >"$TC/state"
export FAKE_TOFU_CALLS="$TC/calls" FAKE_TOFU_OUT="$TC/out"
tc_run() { PATH="$TB:$PATH" mgmt_refresh_talosconfig "$TC/root" "$TC/state" "$TC/talosconfig" >"$TC/log" 2>&1; }
tc_ok()  { if [ "$2" = 0 ]; then pass=$((pass+1)); echo "PASS talosconfig:$1"; else fail=$((fail+1)); echo "FAIL talosconfig:$1 — $3"; fi; }
tc_id()  { stat -c '%i %Y %a' "$TC/talosconfig"; }

# 1. the 2026-12-09 shape: the file names .183 (no longer a control plane), the state names .57
tcfile "$TC/talosconfig" SECRETKEYOLD 10.9.0.51 10.9.0.65 10.9.0.183; chmod 644 "$TC/talosconfig"
tcfile "$TC/out" SECRETKEYNEW 10.9.0.51 10.9.0.57 10.9.0.65
: >"$FAKE_TOFU_CALLS"; unset FAKE_TOFU_RC MGMT_SHADOW; tc_run; rc=$?
[ $rc = 0 ] && cmp -s "$TC/talosconfig" "$TC/out" && [ "$(stat -c %a "$TC/talosconfig")" = 600 ]
tc_ok "changed endpoints → rewritten with the state's bytes, 0600, rc 0" $? "rc=$rc mode=$(stat -c %a "$TC/talosconfig") log: $(cat "$TC/log")"
# the one log line: old list → new list (sorted as text), and nothing of either key
grep -q 'endpoints \[10.9.0.183 10.9.0.51 10.9.0.65\] → \[10.9.0.51 10.9.0.57 10.9.0.65\]' "$TC/log" && [ "$(wc -l <"$TC/log")" = 1 ] && ! grep -q 'SECRETKEY' "$TC/log"
tc_ok "one log line, old → new endpoints, no key material" $? "$(cat "$TC/log")"
# the invocation: the state file by -state=, the root by absolute -chdir, the raw output — the form
# `mgmt-tf -- output -raw talosconfig` runs on the box (mgmt-tf.sh) minus the unneeded -var-file
[ "$(cat "$FAKE_TOFU_CALLS")" = "-chdir=$TC/root output -state=$TC/state -raw talosconfig" ]
tc_ok "tofu called as: -chdir=<root> output -state=<state> -raw talosconfig" $? "$(cat "$FAKE_TOFU_CALLS")"
ls "$TC"/talosconfig.new.* >/dev/null 2>&1; [ $? != 0 ]
tc_ok "no temp file left beside it" $? "$(ls "$TC")"

# 2. identical → untouched (same inode, mtime, mode — 644 here on purpose: it was not rewritten)
chmod 644 "$TC/talosconfig"; touch -d '2026-01-01 00:00:00' "$TC/talosconfig"; before="$(tc_id)"
tc_run; rc=$?
[ $rc = 0 ] && [ "$(tc_id)" = "$before" ] && [ ! -s "$TC/log" ]
tc_ok "identical → untouched (inode/mtime/mode), silent, rc 0" $? "rc=$rc before='$before' after='$(tc_id)' log: $(cat "$TC/log")"

# 3. answers that must NOT replace a working file — each: file byte-identical, same inode, a WARN, rc 0
tc_keep() {  # <name> <shell that writes $TC/out> [tofu rc]
  local name="$1" rcw="${3:-0}" rc sum
  ( eval "$2" ); sum="$(sha256sum <"$TC/talosconfig")"; before="$(tc_id)"
  FAKE_TOFU_RC="$rcw" tc_run; rc=$?
  [ $rc = 0 ] && [ "$(sha256sum <"$TC/talosconfig")" = "$sum" ] && [ "$(tc_id)" = "$before" ] && grep -q 'WARN talosconfig: not refreshed' "$TC/log" \
    && ! ls "$TC"/talosconfig.new.* >/dev/null 2>&1
  tc_ok "$name → old file kept, WARN, rc 0" $? "rc=$rc log: $(cat "$TC/log")"
}
tc_keep "empty output"            ': >"$TC/out"'
tc_keep "garbage output"          'echo "Error: Output \"talosconfig\" not found" >"$TC/out"'
tc_keep "no endpoints"            'tcfile "$TC/out" SECRETKEYNEW'
tc_keep "no client key"           'tcfile "$TC/out" SECRETKEYNEW 10.9.0.51; sed -i "/key:/d" "$TC/out"'
tc_keep "valid text but tofu rc 1" 'tcfile "$TC/out" SECRETKEYNEW 10.9.0.99' 1
rm -f "$TC/out"; mv "$TC/state" "$TC/state.off"
tc_keep "no state file"           'tcfile "$TC/out" SECRETKEYNEW 10.9.0.99'
mv "$TC/state.off" "$TC/state"

# 4. shadow: a changed answer is NOT written, and tofu is not even asked
tcfile "$TC/out" SECRETKEYNEW 10.9.0.99; before="$(tc_id)"; : >"$FAKE_TOFU_CALLS"
MGMT_SHADOW=1 tc_run; rc=$?
[ $rc = 0 ] && [ "$(tc_id)" = "$before" ] && [ ! -s "$FAKE_TOFU_CALLS" ] && grep -q '^\S* \[shadow\]' "$TC/log"
tc_ok "MGMT_SHADOW=1 → untouched, no tofu call, rc 0" $? "rc=$rc calls: $(cat "$FAKE_TOFU_CALLS") log: $(cat "$TC/log")"

# 5. no file yet (a box provisioned without one) → created 0600
rm -f "$TC/talosconfig"; tcfile "$TC/out" SECRETKEYNEW 10.9.0.51
tc_run; rc=$?
[ $rc = 0 ] && cmp -s "$TC/talosconfig" "$TC/out" && [ "$(stat -c %a "$TC/talosconfig")" = 600 ]
tc_ok "no file yet → created 0600" $? "rc=$rc log: $(cat "$TC/log")"
unset FAKE_TOFU_CALLS FAKE_TOFU_OUT

# 6. both apply paths call it. mgmt-tf.sh's box half is a single-quoted STRING — nothing parses it
# until it runs on the box — so it is extracted (mgmt-tools-test.sh's way) and parsed here, and
# the call must sit behind the full-apply condition and be unable to change rc.
grep -qE '^\s*\[ "\$root" = main \] && mgmt_refresh_talosconfig "\$REPO/\$rel" "\$MGMT_STATE_DIR/\$root/terraform.tfstate"$' "$HERE/mgmt-apply.sh"
tc_ok "mgmt-apply.sh refreshes after a successful apply of main" $? "call not found"
awk "/^remote='/{f=1} f{print} f && /^   exit \\\$rc'/{exit}" "$HERE/mgmt-tf.sh" | sed -e "1s/^remote='//" -e "\$s/'\$//" >"$TC/remote.sh"
[ -s "$TC/remote.sh" ] && ! grep -q "'" "$TC/remote.sh" && bash -n "$TC/remote.sh"
tc_ok "mgmt-tf.sh: the box-side script parses (no stray quote)" $? "$(bash -n "$TC/remote.sh" 2>&1 | head -3)"
grep -A3 -F 'if [ "$MODE" = apply ] && [ $rc = 0 ] && [ "${SCOPED:-1}" = 0 ]; then' "$TC/remote.sh" \
  | grep -qF '( . "$L" && mgmt_refresh_talosconfig "$R/tofu" "$V/state/main/terraform.tfstate" ) >&2 \'
tc_ok "mgmt-tf.sh: a successful FULL apply refreshes, in a subshell that cannot change rc" $? "call not found behind the full-apply condition"

# ── mgmt_talosconfig_vs_git: the provisioning refusal's comparison (mgmt-provision-secrets.sh) ──
# A fixture checkout declaring THREE control planes two ways: cp-a and cp-b are VMs whose role AND
# address are in tofu/variables.tf (`ip_cidr`, what tofu's local.node_ip reads; cp-b's row also
# carries a trailing field), cp-c is a metal node flagged in machines.yaml. cp-b's machines.yaml
# `.ip` (10.9.0.250) deliberately DISAGREES with its ip_cidr (10.9.0.65): tofu renders .65 into the
# talosconfig, so .65 is the declared address and .250 must appear nowhere. Not control planes:
# wk-a (a VM with role worker), wk-m (metal, no flag), wk-x (metal with `controlplane: true` but
# NOT a talos_metal_node — tofu/locals.tf reads the flag only on metal_nodes), pve (no flags).
# Declared set = 10.9.0.51 .65 .57.
G="$T/tc-git"; mkdir -p "$G/machines" "$G/tofu"
cat >"$G/machines/machines.yaml" <<'EOF'
machines:
  - { name: pve,  kind: metal, ip: 10.9.0.3 }
  - { name: cp-a, kind: vm,    ip: 10.9.0.51 }
  - { name: cp-b, kind: vm,    ip: 10.9.0.250 }
  - { name: wk-a, kind: vm,    ip: 10.9.0.61 }
  - { name: cp-c, kind: metal, ip: 10.9.0.57,  talos_metal_node: true, controlplane: true }
  - { name: wk-m, kind: metal, ip: 10.9.0.183, talos_metal_node: true }
  - { name: wk-x, kind: metal, ip: 10.9.0.99,  controlplane: true }
EOF
cat >"$G/tofu/variables.tf" <<'EOF'
variable "nodes" {
  default = {
    cp-a = { role = "controlplane", vm_id = 1, ip_cidr = "10.9.0.51/24" }
    wk-a = { role = "worker", vm_id = 2, ip_cidr = "10.9.0.61/24" }
    cp-b = { role = "controlplane", vm_id = 3, ip_cidr = "10.9.0.65/24", hypervisor = "nx-02" }
  }
}
EOF
got="$(mgmt_git_controlplane_ips "$G" | tr '\n' ' ')"
[ "$got" = "10.9.0.51 10.9.0.57 10.9.0.65 " ]; tc_ok "git declares VM (by ip_cidr, not machines.yaml .ip) + metal control planes, nothing else" $? "got '$got'"
# the FIXTURE is what was read, whatever REPO is and wherever the caller stands (the metal half's
# yq takes an absolute path): this repo's own inventory has no 10.9.0.57
got="$(cd "$REPO" && mgmt_git_controlplane_ips "$G" | tr '\n' ' ')"
[ "$got" = "10.9.0.51 10.9.0.57 10.9.0.65 " ]; tc_ok "the fixture checkout is read from another cwd (absolute path)" $? "got '$got'"
# a role NOT first on the row is not matched → that control plane is missing → fails closed (rc 1 below)
sed 's/cp-a = { role = "controlplane", vm_id = 1,/cp-a = { vm_id = 1, role = "controlplane",/' "$G/tofu/variables.tf" >"$T/tc-vars.reordered"
mkdir -p "$T/tc-git2/machines" "$T/tc-git2/tofu"; cp "$G/machines/machines.yaml" "$T/tc-git2/machines/"; cp "$T/tc-vars.reordered" "$T/tc-git2/tofu/variables.tf"
tcfile "$T/tc-vg" K 10.9.0.51 10.9.0.57 10.9.0.65; out="$(mgmt_talosconfig_vs_git "$T/tc-vg" "$T/tc-git2")"; rc=$?
[ $rc = 1 ] && [ "$out" = "not declared: 10.9.0.51" ]; tc_ok "a reordered VM row is not matched → refusal (fails closed), never a pass" $? "rc=$rc out='$out'"
vg() { tcfile "$T/tc-vg" K "${@:3}"; out="$(mgmt_talosconfig_vs_git "$T/tc-vg" "$G")"; rc=$?; [ "$rc" = "$1" ] && [ "$out" = "$2" ]; }
vg 0 "" 10.9.0.65 10.9.0.51 10.9.0.57
tc_ok "vs git: the same set in another order → rc 0" $? "rc=$rc out='$out'"
vg 1 "not declared: 10.9.0.183; missing: 10.9.0.57" 10.9.0.51 10.9.0.65 10.9.0.183
tc_ok "vs git: the 2026-12-09 file → rc 1 naming the stale and the missing address" $? "rc=$rc out='$out'"
vg 1 "missing: 10.9.0.57 10.9.0.65" 10.9.0.51
tc_ok "vs git: a subset → rc 1, missing only" $? "rc=$rc out='$out'"
echo 'not a talosconfig' >"$T/tc-vg"; out="$(mgmt_talosconfig_vs_git "$T/tc-vg" "$G")"; rc=$?
[ $rc = 2 ]; tc_ok "vs git: a file with no endpoint list → rc 2 (could not look), never a match" $? "rc=$rc out='$out'"
tcfile "$T/tc-vg" K 10.9.0.51; out="$(mgmt_talosconfig_vs_git "$T/tc-vg" "$T/absent")"; rc=$?
[ $rc = 2 ]; tc_ok "vs git: an unreadable declaration → rc 2, never a diff" $? "rc=$rc out='$out'"
printf 'context: t\ncontexts:\n  t:\n    endpoints: [10.9.0.51, "10.9.0.57"]\n    key: K\n' >"$T/tc-vg"
[ "$(mgmt_talosconfig_endpoints "$T/tc-vg" | tr '\n' ' ')" = "10.9.0.51 10.9.0.57 " ]; tc_ok "endpoints: flow-list form is read too" $? "$(mgmt_talosconfig_endpoints "$T/tc-vg")"
# and the REAL checkout: the comparison must be able to read this repo's own declaration (a shape
# change in machines.yaml / variables.tf would otherwise turn every provisioning run into a refusal)
real="$(mgmt_git_controlplane_ips "$REPO")"; rc=$?
[ $rc = 0 ] && [ "$(printf '%s\n' "$real" | grep -cE '^[0-9]+(\.[0-9]+){3}$')" -ge 3 ]
tc_ok "this checkout's declaration is readable (≥3 control-plane IPs)" $? "rc=$rc got '$real'"

# ── what is blocked, said in series (mgmt_unapplied_rows / mgmt_apply_blocked_prom) ─────────────────
bk() { if eval "$2"; then pass=$((pass+1)); echo "PASS blocked:$1"; else fail=$((fail+1)); echo "FAIL blocked:$1"; fi; }
B="$(mktemp -d)"; BA="$B/apply"; mkdir -p "$BA" "$B/r/tofu" "$B/r/docs"
git -C "$B/r" init -q -b master
echo a >"$B/r/docs/a.md"; git -C "$B/r" add -A; git -C "$B/r" commit -q -m base; b0="$(git -C "$B/r" rev-parse HEAD)"
echo 1 >"$B/r/tofu/x.tf"; git -C "$B/r" add -A; git -C "$B/r" commit -q -m 'wk-metal-01: "kata" — back in the pool (#4255)'
# shellcheck disable=SC2034  # read inside the eval strings bk runs
b1="$(git -C "$B/r" rev-parse HEAD)"
echo b >"$B/r/docs/a.md"; git -C "$B/r" add -A; git -C "$B/r" commit -q -m 'docs only (#4300)'
echo 2 >"$B/r/tofu/x.tf"; git -C "$B/r" add -A; git -C "$B/r" commit -q -m 'a direct push to the main root'; b3="$(git -C "$B/r" rev-parse HEAD)"
rows="$(mgmt_unapplied_rows "$B/r" "$POL" "$b0" "$b3")"; rrc=$?
bk rows-rc0 '[ $rrc = 0 ]'
bk rows-only-box-surfaces '[ "$(wc -l <<<"$rows")" = 2 ] && ! grep -q 4300 <<<"$rows"'
bk rows-pr-and-surface 'grep -q "^${b1:0:8}	[0-9]*	4255	main	" <<<"$rows"'
bk rows-no-pr-is-dash 'grep -q "^${b3:0:8}	[0-9]*	-	main	" <<<"$rows"'
bk rows-unreadable-policy-rc1 '! mgmt_unapplied_rows "$B/r" "$B/nope.yaml" "$b0" "$b3" >/dev/null 2>&1'
prom="$(mgmt_apply_blocked_prom "$BA" "$b0" "$b3")"
bk prom-quiet-when-not-refused '! grep -q "^mgmt_" <<<"$prom"'
printf '%s' "$b3" >"$BA/refused-rev"
echo 'main: 2 address(es) outside the apply allowlist — human apply' >"$BA/refused-desc"
printf 'kubernetes_node_taint.ephemeral["wk-03"]\ntalos_machine_configuration_apply.metal["wk-metal-01"]\nkubernetes_node_taint.ephemeral["wk-03"]\n' >"$BA/refused-outside"
{ echo "#$b0..$b3"; printf '%s\n' "$rows"; } >"$BA/unapplied.tsv"
# shellcheck disable=SC2034  # read inside the eval strings bk runs
prom="$(mgmt_apply_blocked_prom "$BA" "$b0" "$b3")"
bk prom-refused-info 'grep -q "^mgmt_apply_refused_info{sha=\"${b3:0:8}\",reason=\"main: 2 address(es) outside the apply allowlist - human apply\",next=\"human apply in a window: devbox run mgmt-tf -- plan, " <<<"$prom"'
bk prom-addresses-deduped '[ "$(grep -c "^mgmt_apply_refused_address{" <<<"$prom")" = 2 ] && grep -q "address=\"kubernetes_node_taint.ephemeral\[wk-03\]\"} 1" <<<"$prom"'
bk prom-unapplied-pr 'grep -q "^mgmt_apply_unapplied_commit_timestamp_seconds{sha=\"${b1:0:8}\",pr=\"4255\",surface=\"main\",subject=\"wk-metal-01: kata - back in the pool (#4255)\"} [0-9]*$" <<<"$prom"'
bk prom-ascii-and-wellformed '! LC_ALL=C grep -q "[^ -~]" <<<"$prom" && ! grep -v "^#" <<<"$prom" | grep -qv "^[a-z_]*{[^{}]*} [0-9]*$"'
bk prom-stale-span-not-read '! mgmt_apply_blocked_prom "$BA" "$b1" "$b3" | grep -q "^mgmt_apply_unapplied_commit"'
bk next-by-shape '[[ "$(mgmt_refusal_next "main: apply errored — see the box journal (half-applied? human)")" == "read the box journal"* ]] && [[ "$(mgmt_refusal_next "main: helm applies STOPPED since a bad verdict")" == *helm-stopped ]] && [[ "$(mgmt_refusal_next "ansible opnsense: ansible-live-drift")" == "a human reads live"* ]]'
# The helm gate's refusals, worded exactly as mgmt-apply.sh's refuse() writes them: each gets its own
# next step, and none falls into the generic human-apply line (whose rollout-taint sentence is wrong here).
bk next-helm-not-alone '[[ "$(mgmt_refusal_next "main: helm-not-alone — the helm change fails the auto-apply precondition — human apply")" == "the plan mixes a helm release with other changes: a human applies the other addresses (scoped plan, read, apply), the box then takes the helm release alone on the next master commit" ]]'
bk next-helm-other-rules '[[ "$(mgmt_refusal_next "main: helm-action — the helm change fails the auto-apply precondition — human apply")" == "the plan installs, replaces or removes a helm release"*"Helm release applies)" ]] && [[ "$(mgmt_refusal_next "main: helm-not-listed — the helm change fails the auto-apply precondition — human apply")" == *"no apply_helm row"*"Helm release applies)" ]] && [[ "$(mgmt_refusal_next "main: helm precondition unreadable — human apply")" == "the box could not read the helm changes of the plan"* ]]'
bk next-helm-split-not-clean '[[ "$(mgmt_refusal_next "main: helm-not-alone and the split is not clean (2 expected, 3 planned) — human apply")" == "the box could not split the mixed plan into clean steps: read the box journal"* ]] && [[ "$(mgmt_refusal_next "main: apply_split unreadable — human apply")" == "the box could not split the mixed plan"* ]] && [[ "$(mgmt_refusal_next "main: helm-not-alone and the split is not clean (2 expected, ? planned — the step\x27s plan errored) — human apply")" == "the box could not split the mixed plan into clean steps"* ]] && [[ "$(mgmt_refusal_next "main: helm-not-alone and the split is not clean (2 expected, ? planned — the step\x27s plan summary failed) — human apply")" == "the box could not split the mixed plan"* ]]'
bk next-helm-never-generic '! grep -q "Node taints\|^human apply in a window: devbox" <<<"$(for r in helm-not-alone helm-action helm-not-listed; do mgmt_refusal_next "main: $r — the helm change fails the auto-apply precondition — human apply"; done; mgmt_refusal_next "main: helm precondition unreadable — human apply"; mgmt_refusal_next "main: helm-not-alone and the split is not clean (2 expected, ? planned) — human apply"; mgmt_refusal_next "main: apply_split unreadable — human apply")"'
# helm-bump (a `bump: patch` row meeting a minor) and helm-shadow (a row in shadow), worded as mgmt-apply.sh
# writes them: each names its own next step — the attended runbook path, the row flip — never the generic one
bk next-helm-bump-and-shadow '[[ "$(mgmt_refusal_next "main: helm-bump — the helm change fails the auto-apply precondition — human apply")" == *"PATCH upgrades only"*"Class-6 bump: Cilium)" ]] && [[ "$(mgmt_refusal_next "main: helm-shadow — helm_release.cilium 1.20.4 → 1.20.6 passed the gate and the preflight reads; its apply_helm row is mode: shadow, so the box does not apply it — human apply, or flip the row")" == *"mode: shadow"*"flips the row to on"* ]]'
bk next-generic-unchanged '[[ "$(mgmt_refusal_next "main: 2 address(es) outside the apply allowlist — human apply")" == "human apply in a window: devbox run mgmt-tf -- plan, read it, apply <plan-id>. Node taints of a running fleet rollout clear when it ends" ]] && [[ "$(mgmt_refusal_next "main: talos-controlplane — 1 Talos config change(s) fail the auto-apply precondition — human apply")" == "human apply in a window"* ]]'
rm -rf "$B"

# ── the substrate window's classifier (ADR-180, docs/management-box.md §MB6 "What counts as a substrate
# PR"; build order 1) — the pure half: mgmt_substrate_class, mgmt_substrate_shapes, mgmt_substrate_change
# over synthetic plans through the loop's own digest. The sentinel's use of them, the live half of the
# Talos shape and the two replays are mgmt-sentinel-test.sh (the real script, end to end).
sc() {  # <name> <from> <to> <box path on|off> <want "class[ why]">
  local got; got="$(mgmt_substrate_class "$2" "$3" "$4" | tr '\t' ' ')"
  if [ "$got" = "$5" ]; then pass=$((pass+1)); echo "PASS substrate-class:$1 ($got)"
  else fail=$((fail+1)); echo "FAIL substrate-class:$1 — want '$5', got '$got'"; fi
}
# §MB6: patch = same minor, higher patch AND a proven unattended box path; attended = a minor, a major,
# a downgrade, anything unparseable, and every component without that path.
sc patch-with-path        1.14.8 1.14.9  on  "patch"
sc patch-two-digits       1.14.9 1.14.10 on  "patch"                                     # 10 > 9 as NUMBERS
sc patch-without-path     1.14.8 1.14.9  off "attended a patch, but no unattended box path"
sc minor                  1.14.8 1.15.0  on  "attended a minor"
sc major                  1.14.8 2.0.0   on  "attended a major"
sc downgrade-patch        1.14.8 1.14.1  on  "attended a downgrade"
sc downgrade-minor        1.14.8 1.13.9  on  "attended a downgrade"                       # a lower minor with a higher patch is still down
sc downgrade-major        2.0.0  1.99.99 on  "attended a downgrade"
sc pre-release            1.14.8 1.15.0-beta.1 on "attended the version it moves to is not a plain X.Y.Z"
sc unknown-to             1.14.8 '?'     on  "attended the version it moves to is not a plain X.Y.Z"
sc unknown-from           '?'    1.14.9  on  "attended the version it moves from is not a plain X.Y.Z"
# what may leave the box of a version: a short plain token, the leading v dropped — else `?`
sv() { local got; got="$(_mgmt_sub_ver "$2")"; if [ "$got" = "$3" ]; then pass=$((pass+1)); echo "PASS substrate-ver:$1"; else fail=$((fail+1)); echo "FAIL substrate-ver:$1 — want '$3', got '$got'"; fi; }
sv plain v1.14.8 1.14.8; sv no-v 1.36.1 1.36.1; sv empty "" '?'; sv markdown '1.2.3 @x' '?'; sv html '<b>' '?'; sv long "$(printf '1%.0s' {1..60})" '?'

# sub_plan <out> <talos before> <talos after> <k8s: before after | "absent"> <cilium before> <cilium after> [values: same|changed]
#   two nodes (wk-03 a worker, cp-01 a control plane) at one Talos version each side; the Cilium release;
#   the kubernetes_version output. Prints the changed lines (the digest's stdout).
sub_plan() {
  local out="$1" tb="$2" ta="$3" k="$4" cb="$5" ca="$6" vals="${7:-same}" kb ka
  kb="${k%% *}"; ka="${k##* }"
  jq -n --arg tb "$tb" --arg ta "$ta" --arg k "$k" --arg kb "$kb" --arg ka "$ka" --arg cb "$cb" --arg ca "$ca" --arg vals "$vals" '
    def nodes($v): {"wk-03": {role: "worker", version: $v, schematic: "s"}, "cp-01": {role: "controlplane", version: $v, schematic: "s"}};
    {resource_changes: (
       (if ($tb != $ta) or ($k != "absent" and $kb != $ka) then [("wk-03", "cp-01") | {address: "talos_machine_configuration_apply.node[\"\(.)\"]", type: "talos_machine_configuration_apply", index: ., mode: "managed",
            change: {actions: ["update"], before: {apply_mode: "no_reboot"}, after: {apply_mode: "no_reboot"}, after_unknown: {}}}] else [] end)
       + (if $cb == "" then [] else [{address: "helm_release.cilium", type: "helm_release", mode: "managed",
            change: {actions: (if $cb != $ca or $vals == "changed" then ["update"] else ["no-op"] end),
                     before: {name: "cilium", namespace: "kube-system", version: $cb, values: ["a"]},
                     after: {name: "cilium", namespace: "kube-system", version: $ca, values: [(if $vals == "changed" then "b" else "a" end)]}, after_unknown: {}}}] end)),
     output_changes: ({node_install_targets: {actions: (if $tb != $ta then ["update"] else ["no-op"] end), before: nodes($tb), after: nodes($ta), after_unknown: false}}
       + (if $k == "absent" then {} else {kubernetes_version: {actions: (if $kb == "-" then ["create"] elif $kb != $ka then ["update"] else ["no-op"] end),
            before: (if $kb == "-" then null else $kb end), after: $ka, after_unknown: false}} end))}' | mgmt_plan_digest "$out"
}
# sub <name> <policy> <rollout> <head: sub_plan args, "|"-separated> <master: same, or "none"> <nodes "a b"|""> <want: lines, tabs as spaces, joined by " / ">
sub() {
  local name="$1" pol="$2" roll="$3" h="$4" m="$5" nodes="$6" want="$7" ch got rc
  local -a ha ma
  IFS='|' read -r -a ha <<<"$h"
  ch="$(sub_plan "$T/sub-$name.h" "${ha[@]}")" || { fail=$((fail+1)); echo "FAIL substrate:$name — the head fixture did not digest"; return; }
  if [ "$m" != none ]; then IFS='|' read -r -a ma <<<"$m"; sub_plan "$T/sub-$name.m" "${ma[@]}" >/dev/null || { fail=$((fail+1)); echo "FAIL substrate:$name — the master fixture did not digest"; return; }; fi
  # shellcheck disable=SC2086  # the node list is word-split on purpose
  got="$(printf '%s\n' "$ch" | mgmt_substrate_change "$pol" main "$T/sub-$name.h" "$T/sub-$name.m" "$roll" $nodes)"; rc=$?
  got="rc$rc $(printf '%s' "$got" | tr '\t' ' ' | paste -sd/ - | sed 's|/| / |g')"
  if [ "$got" = "$want" ]; then pass=$((pass+1)); echo "PASS substrate:$name"
  else fail=$((fail+1)); echo "FAIL substrate:$name"; echo "     want [$want]"; echo "     got  [$got]"; fi
}
APPL='v1.14.8|v1.14.8|1.36.1 1.36.1|1.20.4|1.20.4'   # master = the applied state: nothing moves
# POL_CP: Talos config applies on control planes are the box's (the committed toggle); Cilium's row reads
# `mode: shadow` there, as committed. POL_CIL (above): the Cilium row with no `mode` = on.
# Talos patch, both nodes named by the install impact, rollout on, the box applies the plan whole → patch
sub talos-patch "$POL_CP" true 'v1.14.8|v1.14.9|1.36.1 1.36.1|1.20.4|1.20.4' "$APPL" "wk-03 cp-01" \
  "rc0 held talos 1.14.8 1.14.9 patch  2 / pr patch  talos 1.14.8→1.14.9"
# the same bump with `reconcile_rollout.enabled` off (or unreadable): Talos has no box path → attended
sub talos-patch-rollout-off "$POL_CP" false 'v1.14.8|v1.14.9|1.36.1 1.36.1|1.20.4|1.20.4' "$APPL" "wk-03 cp-01" \
  "rc0 held talos 1.14.8 1.14.9 attended a patch, but no unattended box path 2 / pr attended talos: a patch, but no unattended box path talos 1.14.8→1.14.9"
sub talos-patch-rollout-unread "$POL_CP" "" 'v1.14.8|v1.14.9|1.36.1 1.36.1|1.20.4|1.20.4' "$APPL" "wk-03 cp-01" \
  "rc0 held talos 1.14.8 1.14.9 attended a patch, but no unattended box path 2 / pr attended talos: a patch, but no unattended box path talos 1.14.8→1.14.9"
# a patch whose plan the box would REFUSE — the control-plane toggle off fails the Talos gate on cp-01 → attended
sub talos-patch-gate-refuses "$POL_NOCP" true 'v1.14.8|v1.14.9|1.36.1 1.36.1|1.20.4|1.20.4' "$APPL" "wk-03 cp-01" \
  "rc0 held talos 1.14.8 1.14.9 patch  2 / pr attended the box would not apply this plan whole after the merge (talos-controlplane) talos 1.14.8→1.14.9"
# the version moves in the DECLARATION but the install impact named no node (live already runs it, or
# a reinstall-class window): no Talos shape
sub talos-no-node-named "$POL_CP" true 'v1.14.8|v1.14.9|1.36.1 1.36.1|1.20.4|1.20.4' "$APPL" "" "rc0 "
# Cilium: attended while its row reads shadow; patch once the row is on; a minor is attended either way
sub cilium-patch-shadow "$POL_CP" true 'v1.14.8|v1.14.8|1.36.1 1.36.1|1.20.4|1.20.6' "$APPL" "" \
  "rc0 held cilium 1.20.4 1.20.6 attended a patch, but no unattended box path  / pr attended cilium: a patch, but no unattended box path cilium 1.20.4→1.20.6"
sub cilium-patch-row-on "$POL_CIL" true 'v1.14.8|v1.14.8|1.36.1 1.36.1|1.20.4|1.20.6' "$APPL" "" \
  "rc0 held cilium 1.20.4 1.20.6 patch   / pr patch  cilium 1.20.4→1.20.6"
sub cilium-minor-row-on "$POL_CIL" true 'v1.14.8|v1.14.8|1.36.1 1.36.1|1.20.4|1.21.0' "$APPL" "" \
  "rc0 held cilium 1.20.4 1.21.0 attended a minor  / pr attended cilium: a minor cilium 1.20.4→1.21.0"
# a Cilium patch that also moves the release's values: the box refuses it (helm-bump) → attended
sub cilium-patch-and-values-row-on "$POL_CIL" true 'v1.14.8|v1.14.8|1.36.1 1.36.1|1.20.4|1.20.6|changed' "$APPL" "" \
  "rc0 held cilium 1.20.4 1.20.6 patch   / pr attended the box would not apply this plan whole after the merge (helm-bump) cilium 1.20.4→1.20.6"
# NOT HELD: a values change with the chart version unchanged
sub cilium-values-only "$POL_CIL" true 'v1.14.8|v1.14.8|1.36.1 1.36.1|1.20.4|1.20.4|changed' "$APPL" "" "rc0 "
# Kubernetes: every change is attended — a patch included (no box path), and a minor
sub k8s-patch "$POL_CP" true 'v1.14.8|v1.14.8|1.36.1 1.36.8|1.20.4|1.20.4' "$APPL" "" \
  "rc0 held kubernetes 1.36.1 1.36.8 attended a patch, but no unattended box path  / pr attended kubernetes: a patch, but no unattended box path kubernetes 1.36.1→1.36.8"
sub k8s-minor "$POL_CP" true 'v1.14.8|v1.14.8|1.36.1 1.37.0|1.20.4|1.20.4' "$APPL" "" \
  "rc0 held kubernetes 1.36.1 1.37.0 attended a minor  / pr attended kubernetes: a minor kubernetes 1.36.1→1.37.0"
# MIXED: two patches of two components with BOTH box paths on — still attended, and the key is the sorted set
sub mixed-two-patches "$POL_CIL" true 'v1.14.8|v1.14.9|1.36.1 1.36.1|1.20.4|1.20.6' "$APPL" "wk-03 cp-01" \
  "rc0 held cilium 1.20.4 1.20.6 patch   / held talos 1.14.8 1.14.9 patch  2 / pr attended 2 components — one release is one component cilium 1.20.4→1.20.6 + talos 1.14.8→1.14.9"
sub mixed-three "$POL_CIL" true 'v1.14.8|v1.14.9|1.36.1 1.36.8|1.20.4|1.20.6' "$APPL" "wk-03 cp-01" \
  "rc0 held cilium 1.20.4 1.20.6 patch   / held kubernetes 1.36.1 1.36.8 attended a patch, but no unattended box path  / held talos 1.14.8 1.14.9 patch  2 / pr attended 3 components — one release is one component cilium 1.20.4→1.20.6 + kubernetes 1.36.1→1.36.8 + talos 1.14.8→1.14.9"
# MASTER-RELATIVE: the same planned value in both plans is master's own pending move, not this head's …
sub master-own-talos "$POL_CP" true 'v1.14.8|v1.14.9|1.36.1 1.36.1|1.20.4|1.20.4' 'v1.14.8|v1.14.9|1.36.1 1.36.1|1.20.4|1.20.4' "wk-03 cp-01" \
  "rc0 master talos 1.14.9"
sub master-own-k8s-and-cilium "$POL_CP" true 'v1.14.8|v1.14.8|1.36.1 1.36.8|1.20.4|1.20.6' 'v1.14.8|v1.14.8|1.36.1 1.36.8|1.20.4|1.20.6' "" \
  "rc0 master cilium 1.20.6 / master kubernetes 1.36.8"
# … a different value is this head's, and `from` is what MASTER declares (1.14.9), not the applied 1.14.8 …
sub master-pending-head-further "$POL_CP" true 'v1.14.8|v1.14.10|1.36.1 1.36.1|1.20.4|1.20.4' 'v1.14.8|v1.14.9|1.36.1 1.36.1|1.20.4|1.20.4' "wk-03 cp-01" \
  "rc0 held talos 1.14.9 1.14.10 patch  2 / pr patch  talos 1.14.9→1.14.10"
# … and one component each: master's Talos bump is pending, the head adds Kubernetes
sub master-talos-head-k8s "$POL_CP" true 'v1.14.8|v1.14.9|1.36.1 1.36.8|1.20.4|1.20.4' 'v1.14.8|v1.14.9|1.36.1 1.36.1|1.20.4|1.20.4' "wk-03 cp-01" \
  "rc0 master talos 1.14.9 / held kubernetes 1.36.1 1.36.8 attended a patch, but no unattended box path  / pr attended kubernetes: a patch, but no unattended box path kubernetes 1.36.1→1.36.8"
# the `kubernetes_version` output on its FIRST plan (no applied value yet — the commit that adds it,
# until the box applies it): master's own once master carries it; on a head alone there is no applied
# value to move from, which is unparseable → attended (fail closed, never "no change")
sub k8s-output-new-on-master "$POL_CP" true 'v1.14.8|v1.14.8|- 1.36.1|1.20.4|1.20.4' 'v1.14.8|v1.14.8|- 1.36.1|1.20.4|1.20.4' "" \
  "rc0 master kubernetes 1.36.1"
sub k8s-output-new-bumped-on-head "$POL_CP" true 'v1.14.8|v1.14.8|- 1.36.8|1.20.4|1.20.4' 'v1.14.8|v1.14.8|- 1.36.1|1.20.4|1.20.4' "" \
  "rc0 held kubernetes 1.36.1 1.36.8 attended a patch, but no unattended box path  / pr attended kubernetes: a patch, but no unattended box path kubernetes 1.36.1→1.36.8"
# UNREADABLE → rc 1, never "no change": a head plan with no kubernetes_version output; master's plan
# missing (not made) or without the output — each only matters once the head shows a shape
sub head-no-k8s-output "$POL_CP" true 'v1.14.8|v1.14.8|absent|1.20.4|1.20.4' "$APPL" "" "rc1 "
sub master-plan-missing "$POL_CP" true 'v1.14.8|v1.14.9|1.36.1 1.36.1|1.20.4|1.20.4' none "wk-03 cp-01" "rc1 "
sub master-no-k8s-output "$POL_CP" true 'v1.14.8|v1.14.9|1.36.1 1.36.1|1.20.4|1.20.4' 'v1.14.8|v1.14.8|absent|1.20.4|1.20.4' "wk-03 cp-01" "rc1 "
sub no-shape-needs-no-master "$POL_CP" true "$APPL" none "" "rc0 "

# ── mgmt_apply_holders_prom: WHAT holds the box (the runner STOP marker + the deferral's windows) ────
hp_ok() { if [ "$2" = 0 ]; then pass=$((pass+1)); echo "PASS holders:$1"; else fail=$((fail+1)); echo "FAIL holders:$1 — $3"; fi; }
HA="$T/holders"; mkdir -p "$HA"; WIN_RC=0; WIN_CM='{"data":{}}'
_mgmt_windows_get() { [ "$WIN_RC" = 0 ] || { echo "${WIN_ERR:-boom}" >&2; return 1; }; printf '%s\n' "$WIN_CM"; }
wcm() { jq -cn --arg rec "$1" '{data:{w1:$rec}}'; }   # one registry record
# no marker, no deferral → the gauge alone, 0
o="$(mgmt_apply_holders_prom "$HA" 0 "" 2>/dev/null)"
grep -qx 'mgmt_apply_runner_stopped 0' <<<"$o" && ! grep -q _info <<<"$o"; hp_ok idle $? "$o"
# a marker whose window stands → 1, the info, and a HELD row for that window even with NO deferral (the
# refused tick exits before the gate) whose next step names the log, the close, silence-close and undrain
printf 'ci-runner-01\tseat-1-2\t/var/lib/mgmt/apply/runner/X.verb.log\n' >"$HA/runner-stopped"
WIN_CM="$(wcm '{"id":"seat-1-2","by":"mgmt-apply","until":"2999-01-01T00:00:00Z"}')"
o="$(mgmt_apply_holders_prom "$HA" 0 "" 2>/dev/null)"
grep -qx 'mgmt_apply_runner_stopped 1' <<<"$o" \
  && grep -qxF 'mgmt_apply_runner_stopped_info{vm="ci-runner-01",window="seat-1-2",log="/var/lib/mgmt/apply/runner/X.verb.log"} 1' <<<"$o" \
  && grep -qE '^mgmt_apply_deferred_window_info\{id="seat-1-2",by="mgmt-apply",reason="the window the failed ci-runner-01 recreate opened",next=".*X\.verb\.log.*close --id seat-1-2.*silence-close ci-runner-01.*undrain ci-runner-01.*ends the stop on recreates"' <<<"$o" \
  && [ -s "$HA/runner-stopped" ]; hp_ok marker-standing-row-without-deferral $? "$o"
# a LAPSED window (until past, no closed_at) keeps the marker: nothing was fixed
WIN_CM="$(wcm '{"id":"seat-1-2","by":"mgmt-apply","until":"2000-01-01T00:00:00Z"}')"
o="$(mgmt_apply_holders_prom "$HA" 0 "" 2>/dev/null)"
grep -qx 'mgmt_apply_runner_stopped 1' <<<"$o" && [ -s "$HA/runner-stopped" ]; hp_ok lapse-keeps $? "$o"
# the registry unreadable → the marker stands (fail closed)
WIN_RC=1; o="$(mgmt_apply_holders_prom "$HA" 0 "" 2>/dev/null)"
grep -qx 'mgmt_apply_runner_stopped 1' <<<"$o" && [ -s "$HA/runner-stopped" ]; hp_ok registry-unreadable-keeps $? "$o"
WIN_RC=0
# the window CLOSED → cleared: 0, no info, marker removed, and the clear is said on stderr (the journal)
WIN_CM="$(wcm '{"id":"seat-1-2","by":"mgmt-apply","until":"2026-12-31T01:00:00Z","closed_at":"2026-12-31T01:00:00Z"}')"
o="$(mgmt_apply_holders_prom "$HA" 0 "" 2>"$T/hp.err")"
grep -qx 'mgmt_apply_runner_stopped 0' <<<"$o" && ! grep -q _info <<<"$o" && [ ! -e "$HA/runner-stopped" ] \
  && grep -q "runner STOP marker cleared: window seat-1-2 (ci-runner-01) is closed" "$T/hp.err"; hp_ok window-closed-clears $? "$o $(cat "$T/hp.err")"
# a record gone from the registry (or no registry at all) clears too
printf 'ci-runner-01\tseat-1-2\t/x.log\n' >"$HA/runner-stopped"; WIN_RC=1; WIN_ERR='Error from server (NotFound): configmaps "responder-window" not found'
o="$(mgmt_apply_holders_prom "$HA" 0 "" 2>/dev/null)"; WIN_RC=0; WIN_ERR=""
grep -qx 'mgmt_apply_runner_stopped 0' <<<"$o" && [ ! -e "$HA/runner-stopped" ]; hp_ok registry-gone-clears $? "$o"
# a deferral → one info per held window; quotes/backslashes dropped and a multibyte reason never split
# (a 200-char reason of em dashes stays valid ASCII)
LONG="$(printf '—%.0s' $(seq 1 200))"
H="seat-1798667598-893 (mgmt-apply): ci-runner VM replace: ci-runner-01, plan P — scripts/runner-maintenance.sh
w2 (seat): a \"quoted\" \\reason
w3 (seat): $LONG"
o="$(mgmt_apply_holders_prom "$HA" 1 "$H" 2>/dev/null)"
grep -qE '^mgmt_apply_deferred_window_info\{id="seat-1798667598-893",by="mgmt-apply",reason="ci-runner VM replace: ci-runner-01, plan P - scripts/runner-maintenance.sh",next="the box.s own window: ' <<<"$o" \
  && grep -qE '^mgmt_apply_deferred_window_info\{id="w2",by="seat",reason="a quoted reason",next="a declared window: close it .*--id w2' <<<"$o" \
  && grep -E '^mgmt_apply_deferred_window_info\{id="w3"' <<<"$o" | LC_ALL=C grep -qv '[^ -~]'; hp_ok deferral-info $? "$o"
# the stopped verb's window inside a deferral → ONE row for it, carrying the stop's next step
printf 'ci-runner-01\tseat-1798667598-893\t/x/Y.verb.log\n' >"$HA/runner-stopped"
WIN_CM="$(wcm '{"id":"seat-1798667598-893","by":"mgmt-apply","until":"2999-01-01T00:00:00Z"}')"
o="$(mgmt_apply_holders_prom "$HA" 1 "$H" 2>/dev/null)"
[ "$(grep -c 'id="seat-1798667598-893"' <<<"$o")" = 1 ] \
  && grep -qE 'id="seat-1798667598-893".*next="ci-runner-01 recreate failed after opening window seat-1798667598-893.*Y\.verb\.log.*Only a close \(or the record.s prune, 4 d on\) ends the stop on recreates"' <<<"$o"; hp_ok stopped-window-next $? "$o"
# the next step fits its cap whole with the 2026-12-30 values (its last clause survives)
nx="$(mgmt_runner_stop_next ci-runner-01 seat-1798667598-893 /var/lib/mgmt/apply/runner/20261230T215306Z-box-5e982c49-ci-runner-01.verb.log)"
[ "${#nx}" -le 1000 ] && [ "$(_mgmt_lbl "$nx" 1000)" = "$nx" ]; hp_ok next-fits-cap $? "len ${#nx}"
# a repeated held line renders ONE series (never a duplicate in the textfile)
o="$(mgmt_apply_holders_prom "$HA" 1 "w2 (seat): r
w2 (seat): r" 2>/dev/null)"
[ "$(grep -c '^mgmt_apply_deferred_window_info{id="w2"' <<<"$o")" = 1 ]; hp_ok no-duplicate-series $? "$o"
rm -f "$HA/runner-stopped"
# held lines without a deferral (a stale variable) render nothing
o="$(mgmt_apply_holders_prom "$HA" 0 "$H" 2>/dev/null)"
! grep -q deferred_window_info <<<"$o"; hp_ok no-deferral-no-info $? "$o"
# an empty window field in the marker is read as empty (the tab-collapse trap), never as the log path
printf 'ci-runner-01\t\t/x.log\n' >"$HA/runner-stopped"
o="$(mgmt_apply_holders_prom "$HA" 0 "" 2>/dev/null)"
grep -qxF 'mgmt_apply_runner_stopped_info{vm="ci-runner-01",window="",log="/x.log"} 1' <<<"$o" \
  && grep -qE 'next="ci-runner-01 recreate failed after acting, no window recorded; .*rm /var/lib/mgmt/apply/runner-stopped' <<<"$o" \
  && [ -s "$HA/runner-stopped" ]; hp_ok empty-window-field $? "$o"
rm -f "$HA/runner-stopped"

echo "mgmt-policy-test: PASS $pass/$((pass+fail))"
[ $fail = 0 ]
