#!/usr/bin/env bash
# shellcheck shell=bash
# mgmt-tools — how the management box's loops reach a tool (FU-305; operator order 2026-10-10).
# SOURCED by mgmt-lib.sh, mgmt-probe.sh, mgmt-reconcile.sh, mgmt-state-snapshot.sh,
# mgmt-provision-secrets.sh (the talosconfig readers at the end only). Never run.
#
# THE RULE: the gate's own machinery never depends on the tree it is judging — nor on master's
# devbox toolchain, which a bad `devbox.lock` on master wedges (FU-305: a Python bump's venv prompt
# silenced the sentinel, so every PR — the fix included — sat BLOCKED; the 2026-10-10 lock drill
# found the same for the revert PR). No `devbox run` on the box: `mgmt-policy-test` greps for it.
# The split, per tool (docs/management-box.md §"Two pins, two revert paths, one git"):
#
#   box closure  — yq, kubectl, jq, curl, openssl, git, awscli2, bash/coreutils/…: the
#                  box's OWN flake (mgmt/nixos, pinned flake.lock) on each unit's `path`. Resolved
#                  from PATH by mgmt_x. A tool missing there FAILS LOUD on the box (MGMT_BOX=1,
#                  set by the units) — never a silent reach for devbox.
#   tree-locked  — tofu, talosctl, helm: the version IS part of the change the loop acts on (tofu
#                  state format; the Talos client↔cluster minor; helm 4 vs 3 apply semantics).
#                  Read from <tree>/devbox.lock as DATA — jq over the lock, the store path / nixpkgs
#                  rev validated by shape, realised through nix from the signed binary cache.
#                  devbox itself never runs: no devbox.json, no init_hook, no plugin venv. <tree> =
#                  the tree the loop ACTS from — its own clone of MASTER (the sentinel's too: a PR
#                  head's devbox.lock is never read). Providers stay the planned tree's
#                  `.terraform.lock.hcl` — the provider-pin gate plans the HEAD's, unchanged.
#
# In the JAIL (MGMT_BOX unset) everything resolves from PATH — `devbox run mgmt-policy-test`, a
# `devbox shell` — and a tool missing from PATH falls back to `devbox run` from $REPO, the old way.

# mgmt_x <tool> [args…] — run a toolchain binary. rc 127 + a line on stderr when the box lacks it.
mgmt_x() {
  if command -v "$1" >/dev/null 2>&1; then "$@"
  elif [ -n "${MGMT_BOX:-}" ]; then
    echo "mgmt-tools: '$1' is not on the box's PATH — add it to mgmt/nixos (boxTools); the box never reaches for devbox (FU-305)" >&2
    return 127
  else ( cd "${REPO:-$PWD}" && devbox run --quiet -- "$@" ); fi   # jail-only fallback (FU-305)
}

# mgmt_lock_tool <tree> <name> [bin] [store-name] → the store path (a dir with bin/<bin>, default <name>)
# devbox.lock pins for package <name> (store-name: the ERE the store path's name part must match,
# default <name> — `ansible` resolves to `python3.N-ansible-core-<ver>`, mgmt-ansible.sh),
# realised locally and GC-rooted under $MGMT_TOOLROOTS. rc 1 + why on stderr: no lock, no entry,
# an entry whose shape is not the one admitted, or a path nix could not substitute/build.
# Admitted shapes (anything else is refused — the lock is input, not code):
#   "<name>@<ver>" with systems.x86_64-linux.store_path = /nix/store/<hash>-<name>-<version>
#   "github:NixOS/nixpkgs/<40-hex rev>#<name>" (resolved the same, ?query allowed) → nix build
MGMT_TOOLROOTS="${MGMT_TOOLROOTS:-/var/lib/mgmt/toolroots}"
mgmt_lock_tool() {
  local tree="$1" name="$2" bin="${3:-$2}" sname="${4:-$2}" lock="$1/devbox.lock" entry sp ref rev root out
  [ -s "$lock" ] || { echo "mgmt-tools: no devbox.lock in $tree" >&2; return 1; }
  entry="$(jq -c --arg n "$name" '[.packages | to_entries[]
             | select((.key | startswith($n + "@")) or (.key | endswith("#" + $n)))] | first // empty' "$lock" 2>/dev/null)" \
    && [ -n "$entry" ] || { echo "mgmt-tools: $name has no entry in $lock" >&2; return 1; }
  sp="$(jq -r '.value.systems["x86_64-linux"].store_path // empty' <<<"$entry")"
  if [ -n "$sp" ]; then
    [[ "$sp" =~ ^/nix/store/[0-9a-df-np-sv-z]{32}-${sname}-[0-9][0-9A-Za-z.+_-]*$ ]] \
      || { echo "mgmt-tools: $name's store_path '$sp' is not /nix/store/<hash>-$sname-<version> — refused" >&2; return 1; }
    root="$MGMT_TOOLROOTS/$name-${sp:11:12}"
    if [ ! -e "$root/bin/$bin" ]; then
      mkdir -p "$MGMT_TOOLROOTS"
      out="$(nix-store --realise --add-root "$root" "$sp" 2>&1)" \
        || { echo "mgmt-tools: could not realise $sp ($name): $(printf '%s' "$out" | tail -1)" >&2; return 1; }
    fi
  else
    ref="$(jq -r '.key' <<<"$entry")"
    [[ "$ref" =~ ^github:NixOS/nixpkgs/([0-9a-f]{40})#${name}$ ]] \
      || { echo "mgmt-tools: $name's entry '$ref' is neither a store path nor github:NixOS/nixpkgs/<rev>#$name — refused" >&2; return 1; }
    rev="${BASH_REMATCH[1]}"
    root="$MGMT_TOOLROOTS/$name-${rev:0:12}"
    if [ ! -e "$root/bin/$bin" ]; then
      mkdir -p "$MGMT_TOOLROOTS"
      out="$(NIX_CONFIG="experimental-features = nix-command flakes" \
             nix build --no-link --out-link "$root" "github:NixOS/nixpkgs/$rev#$name" 2>&1)" \
        || { echo "mgmt-tools: could not build github:NixOS/nixpkgs/$rev#$name: $(printf '%s' "$out" | tail -1)" >&2; return 1; }
    fi
  fi
  [ -x "$root/bin/$bin" ] || { echo "mgmt-tools: $root has no bin/$bin" >&2; return 1; }
  readlink -f "$root"
}

# mgmt_tree_path <tree> — on the box, PREPEND the tree-locked tools (tofu, talosctl, helm) to PATH.
# rc 1 when one could not be resolved (each why on stderr; the others still land): the caller
# logs it and carries on — the step that needs the missing tool then fails with its own verdict,
# never silently. A no-op in the jail.
mgmt_tree_path() {
  [ -n "${MGMT_BOX:-}" ] || return 0
  local tree="$1" p rc=0 t
  for t in opentofu:tofu talosctl:talosctl kubernetes-helm:helm; do
    if p="$(mgmt_lock_tool "$tree" "${t%%:*}" "${t#*:}")"; then PATH="$p/bin:$PATH"
    else rc=1; fi
  done
  export PATH
  return $rc
}

# ── the talosconfig as a DERIVED file (2026-12-09) ──────────────────────────────────────────────
# A talosconfig is two things in one file: the client key (a secret) and the `endpoints:` list
# (config — tofu/locals.tf `controlplane_ips`, i.e. git). A copy of it therefore goes stale the day
# the control-plane set changes. These three pure readers are what every guard of that copy shares:
# the box's rewrite after a main apply (mgmt-lib.sh mgmt_refresh_talosconfig), the belt's
# comparison (mgmt-probe.sh check_talosconfig) and the provisioning refusal
# (mgmt-provision-secrets.sh). Text in, addresses out — no talosctl, no live call.

# mgmt_talosconfig_endpoints <file> → every `endpoints:` address in the file (all contexts), one
# per line, sorted, deduped. Block form (what tofu and talosctl write) and `endpoints: [a, b]`.
# Nothing on stdout = no list could be read (callers decide what that means).
mgmt_talosconfig_endpoints() {
  [ -r "$1" ] || return 1
  awk '
    function emit(v) { gsub(/["\047 \t\r]/, "", v); if (v != "") print v }
    /^[ \t]*endpoints:[ \t]*\[/ { e = 0; v = $0; sub(/^[^[]*\[/, "", v); sub(/\].*$/, "", v)
                                  n = split(v, a, ","); for (i = 1; i <= n; i++) emit(a[i]); next }
    /^[ \t]*endpoints:[ \t\r]*$/ { e = 1; next }
    e && /^[ \t]*-[ \t]/         { v = $0; sub(/^[ \t]*-[ \t]+/, "", v); emit(v); next }
    e && /^[ \t\r]*$/            { next }
    { e = 0 }
  ' "$1" | sort -u
}

# mgmt_talosconfig_valid <file> → rc 0 when it has a non-empty endpoint list AND a client key —
# the two halves a consumer needs. An error message, an empty answer, half a file: rc 1.
mgmt_talosconfig_valid() {
  [ -s "$1" ] && [ -n "$(mgmt_talosconfig_endpoints "$1")" ] && grep -qE '^[ \t]*key:[ \t]*[^ \t\r]' "$1"
}

# mgmt_endpoint_diff <have> <want> (two address LISTS, newline-separated, any order) → "" when
# the sets are equal, else one line "not declared: a b; missing: c" (a half omitted when empty).
# Addresses only.
mgmt_endpoint_diff() {
  local have want extra missing out=""
  have="$(printf '%s\n' "$1" | awk 'NF' | sort -u)"; want="$(printf '%s\n' "$2" | awk 'NF' | sort -u)"
  extra="$(comm -23 <(printf '%s\n' "$have") <(printf '%s\n' "$want") | tr '\n' ' ')"
  missing="$(comm -13 <(printf '%s\n' "$have") <(printf '%s\n' "$want") | tr '\n' ' ')"
  extra="${extra% }"; missing="${missing% }"
  [ -n "$extra" ] && out="not declared: $extra"
  [ -n "$missing" ] && out="${out:+$out; }missing: $missing"
  printf '%s' "$out"
}

# mgmt_git_controlplane_ips <checkout> → the control planes GIT declares, one IP per line, sorted.
# The jail-side twin of tofu/locals.tf `controlplane_ips`, for the one caller that has no state
# (mgmt-provision-secrets.sh), reading each half from the field tofu itself reads:
#   VMs    the `var.nodes` default rows in tofu/variables.tf with role "controlplane", their IP
#          from the SAME row's `ip_cidr` (`local.node_ip` — never machines.yaml `.ip`, which
#          nothing holds equal to it; scripts/node-maintenance.sh vm_facts reads it the same way)
#   metal  machines/machines.yaml entries with `talos_metal_node: true` + `controlplane: true`,
#          their `.ip` (`local.metal_nodes[*].ip`)
# ⚠ The VM half is a line read, not an HCL parse: it matches `<name> = { role = "controlplane", …
# ip_cidr = "<ip>/<mask>" … }` on ONE line with `role` first — the shape every row has. A role
# written later on the row, or a row wrapped across lines, is NOT matched; that control plane is
# then missing from this list and the caller's comparison FAILS CLOSED (a refusal naming the
# address as "not declared"), never a false match. An operator tfvars overriding `nodes` is not
# seen either. rc 1 = unreadable or empty — never "no control planes".
mgmt_git_controlplane_ips() {
  local co="$1" vms metal out
  [ -r "$co/machines/machines.yaml" ] && [ -r "$co/tofu/variables.tf" ] || return 1
  vms="$(sed -nE 's/^[ \t]*[A-Za-z0-9_-]+[ \t]*=[ \t]*\{[ \t]*role[ \t]*=[ \t]*"controlplane".*[ \t,{]ip_cidr[ \t]*=[ \t]*"([^"\/]+)\/[0-9]+".*/\1/p' "$co/tofu/variables.tf")"
  # ABSOLUTE path, no cd: mgmt_x's jail fallback runs devbox from $REPO, where a relative path
  # would read $REPO's inventory instead of <checkout>'s.
  metal="$(mgmt_x yq -r '.machines[] | select(.talos_metal_node == true and .controlplane == true) | .ip' "$co/machines/machines.yaml" 2>/dev/null)" || return 1
  out="$(printf '%s\n%s\n' "$vms" "$metal" | awk 'NF && $0 != "null"' | sort -u)"
  [ -n "$out" ] || return 1
  printf '%s\n' "$out"
}

# mgmt_talosconfig_vs_git <talosconfig> <checkout> → rc 0 when the file's endpoints are exactly
# the control planes git declares; rc 1 + the mgmt_endpoint_diff line on stdout when they differ;
# rc 2 + why on stdout when either side could not be read (a check that could not look).
mgmt_talosconfig_vs_git() {
  local have want diff
  have="$(mgmt_talosconfig_endpoints "$1")" && [ -n "$have" ] || { printf 'no endpoints: list could be read from %s' "$1"; return 2; }
  want="$(mgmt_git_controlplane_ips "$2")" || { printf 'the declared control planes could not be read from %s (machines/machines.yaml + tofu/variables.tf)' "$2"; return 2; }
  diff="$(mgmt_endpoint_diff "$have" "$want")"
  [ -z "$diff" ] && return 0
  printf '%s' "$diff"; return 1
}
