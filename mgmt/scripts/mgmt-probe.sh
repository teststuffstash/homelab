#!/usr/bin/env bash
# mgmt-probe — the management box's contract probe (ADR-129, docs/management-box.md §MB2).
#
# ONE mechanism, TWO jobs: `tofu plan` returning "No changes" asserts the toolchain, the state's
# readability, the encryption passphrase, the credentials and the network path in a single
# read-only call — so FU-097's drift belt and this box's own health check are the same probe.
#
# TWO MODES, and keeping them apart is the whole point (review finding, 2026-09-12):
#
#   MODE=belt  (default) — the DRIFT BELT. Asserts the fleet: tofu plan, talosctl skew, the
#              OPNsense --check, credentials. Its verdict is REPORTING. A failure here usually
#              means something OUT THERE broke (Garage unreachable, a node down, real drift), and
#              a box that reboots itself over that is a box that power-cycles precisely when the
#              cluster is having a bad day — the inverse of ADR-129's premise.
#   MODE=gate  — the post-update DEADMAN. Asserts only BOX-LOCAL, unrecoverable-if-lost
#              properties, and NOTHING here may skip: sshd still listening with my keys, the
#              network still up, systemd not degraded, the store still writable. Its failure is
#              the signal to reboot (back into the untouched boot default, because
#              `nixos-rebuild test` never promoted anything).
#
# Exit 0 = pass. Exit 1 = at least one check failed. In `gate` mode a SKIP is also a failure: on
# the box every gate input exists by construction, so a skip means the probe could not look.
# Read-only by construction in both modes: plan/--check/version only, never an apply.
#
# Usage:
#   mgmt/scripts/mgmt-probe.sh                  # belt: every applicable check, metrics to the textfile dir
#   MODE=gate mgmt/scripts/mgmt-probe.sh        # the box-local gate (what mgmt-confirm.service runs)
#   DRY_RUN=1 mgmt/scripts/mgmt-probe.sh        # never publish (the textfile dir is absent in the jail anyway)
#   ROOTS="provisioning" mgmt/scripts/mgmt-probe.sh
#
# Env:
#   ROOTS         space-separated tofu roots to plan. Default = the roots whose plan is CONE-CLEAN,
#                 which is not the same set as "the roots on remote state":
#                   provisioning  Matchbox LXC on Proxmox
#                   github        org/repos/rulesets — read-only PAT (GITHUB_TOKEN) + the App keys via
#                                 mgmt/scripts/mgmt-root-env/github.sh; plan-only, applies stay on the host (FU-238)
#                 ⛔ `cloudflare` is NOT cone-clean, contrary to the 2026-09-12 reading: half of it
#                 is in-cluster (the cloudflared Deployment via the kubernetes provider) — the
#                 SENTINEL plans it per PR head (policy root, read-only token, FU-238), the belt
#                 does not — so its
#                 plan reads the API server and fails with the cluster down — found 2026-09-13 on
#                 the box ("dial tcp [::1]:80: connection refused" = no kubeconfig, but WITH one it
#                 asserts the cluster). Same class as `infisical`, whose provider auth comes from
#                 the LIVE in-cluster Infisical via a port-forward (tofu/infisical/apply.sh). Both
#                 would cry wolf exactly when the cluster is down — the opposite of this box's job.
#   TOFU_VAR_DIR  directory holding optional per-root var files named <root>.tfvars (the box:
#                 /var/lib/mgmt, placed by mgmt/scripts/mgmt-provision-secrets.sh — a gitignored
#                 terraform.tfvars in the jail's checkout is invisible to a fresh clone)
#                 ⛔ `main` is LOCAL state until FU-012's out-of-cone copy lands here; planning it
#                 from the box is a phase-A deliverable, not a probe.
#   MGMT_TEXTFILE_DIR  node_exporter textfile dir (default /var/lib/node-exporter-textfile); absent
#                 means "do not publish" — the jail-safe default, as the dir exists only on the box
#   TALOS_NODE    a node IP for the client/server skew check (default: the first control plane)
#   TALOSCONFIG / KUBECONFIG   where the file-shaped creds are (box: /var/lib/mgmt/*, set by the env
#                 file mgmt/scripts/mgmt-provision-secrets.sh writes; jail default: tofu/{talos,kube}config)
#   SKIP          space-separated check names to skip: tofu talos nodes talosconfig seeds ansible creds substrate kps-crds firmware
#   GITHUB_TOKEN  the read-only PAT the env file already carries for tofu/github — also used to
#                 authenticate the substrate check's upstream release reads (5000/hr vs 60/hr);
#                 absent or insufficient falls back to anonymous
#   MGMT_CACHE_DIR     where the substrate check caches the upstream release answer (default
#                 /var/lib/mgmt/cache; falls back to $TMPDIR when that is not writable)
#   MAIN_STATE    main root's state file (default /var/lib/mgmt/state/main/terraform.tfstate) — the
#                 node diff's declaration, the runner seed check's (check_seeds) input and the
#                 talosconfig check's declared control planes (check_talosconfig)
#   NODE_TARGETS_JSON  pre-fetched `node_install_targets` JSON — runs the node diff off the box
#   NODE_K8S_JSON      pre-fetched `node_declared_k8s` JSON — the same for the registered/labels/
#                      taints axes. With NODE_TARGETS_JSON set and this unset, those axes are NOT
#                      checked: the two halves of a declaration must come from the same source (the
#                      sentinel passes a PR head's node_install_targets alone)
#   NODE_DRIFT_OUT     write the node diff's (node, axis) verdicts here, one "<node> <axis>\t<drift|ok>"
#                      per line — how the management sentinel reuses THIS diff for its install-impact
#                      line (NODE_TARGETS_JSON = the PR head's declaration; ADR-132 §MB4 layer 2)
set -uo pipefail

REPO="$(cd "$(dirname "$0")/../.." && pwd)" || exit 1
# `-e`, not `-d`: in a git WORKTREE .git is a file pointing at the real gitdir, and the jail's PR
# lane runs entirely out of worktrees (a branch is never checked out in the shared tree), so the
# `-d` form made this script the one thing that could not be exercised before it shipped.
[ -n "$REPO" ] && [ -e "$REPO/.git" ] || { echo "FATAL not a checkout: '$REPO'" >&2; exit 1; }
cd "$REPO" || exit 1

# ⚠ systemd does not set $HOME for a system unit without User= (systemd.exec(5)), and BOTH devbox
# and the wallet lookups need it — without this the whole probe died on `HOME: unbound variable`
# under `set -u`, i.e. the deadman would have fired every single run (review finding, 2026-09-12).
export HOME="${HOME:-/root}"

ROOTS="${ROOTS:-provisioning github}"   # github: read-only PAT + Garage state since 2026-09-13 (FU-238)
TOFU_VAR_DIR="${TOFU_VAR_DIR:-}"
TALOS_NODE="${TALOS_NODE:-192.168.2.51}"
SKIP="${SKIP:-}"
DRY_RUN="${DRY_RUN:-0}"
MODE="${MODE:-belt}"

PASS=0 FAIL=0 SKIPPED=0
declare -a RESULTS=()
# The node diff publishes per-node gauges rather than one pass/fail, so it accumulates its own
# (node, axis) pairs: DRIFT = declared and live disagree, DRIFT_OK = they match.
declare -a DRIFT=() DRIFT_OK=()
# (node, axis) pairs of the per-node reads BEHIND an axis that publishes nothing when its read
# fails (schematic, ephemeral_disk): READ_FAILED = the read failed this run, READ_OK = it was read.
# Published as mgmt_node_read_failed 1/0 — "unreadable is never drift" must not mean "unseen".
declare -a READ_FAILED=() READ_OK=()
# The substrate-currency check (FU-254) accumulates one "<component> <behind> <supported> <fetched>
# <newer> <newer-close> <patches> <patch> <patch-close>" row per component it could actually
# compare; a component it could not fetch contributes none. `-` = none, or unknown.
#   <newer>        the first-release unix time of the OLDEST upstream minor newer than the declared one
#   <newer-close>  when the first substrate window that could have taken that minor CLOSED (ADR-180)
#   <patches>      upstream patch releases of the DECLARED minor newer than the declared version
#   <patch>        the release time of the oldest of them; <patch-close> as <newer-close>
declare -a SUBSTRATE=()

log()  { printf '%s %s\n' "$(date -u +%H:%M:%SZ)" "$*"; }

# ── the REASON vocabulary (responder audit 2026-10-03) ──────────────────────────────────────────
# Every fail/skip carries ONE word from this fixed list as the `reason` label of mgmt_probe_check,
# so a cluster-side reader can say WHY without ssh — the box ships no logs, and the free-text
# verdict line stays in journald. Never free text on a label (cardinality): a word outside this
# list is published as `other` and logged, so a typo cannot mint a series. To add a word, add it
# HERE and to MgmtBeltCheckFailing's description (argocd/resources/mgmt-metrics/prometheusrule.yaml).
#   ok              pass
#   drift           declared and live disagree (a non-empty plan, a router recap with changed>0)
#   skew            client/server version skew (talosctl a minor off the cluster)
#   unreachable     a target did not answer (connect error / timeout) — the probe could not look
#   toolchain       the pinned tool could not start (tofu init: providers, backend creds, egress)
#   failed          the check's command errored for any other reason (read the journal line)
#   unparseable     the command answered in a shape the check does not recognise
#   missing         a declared input is gone (a renamed variable/output, no key, no route)
#   requested       skip: SKIP= asked for it
#   no-input        skip: a credential/file/state this check needs is not present here
#   not-applicable  skip: the target is out of this check's scope (not cone-clean, no remote state)
REASONS=" ok drift skew unreachable toolchain failed unparseable missing requested no-input not-applicable "
reason_of() {
  case "$REASONS" in *" $1 "*) printf '%s' "$1" ;; *) log "WARN reason '$1' is not in the vocabulary — published as 'other'" >&2; printf other ;; esac
}
skipped() { local r; r="$(reason_of "$2")"; RESULTS+=("$1 skip $r"); SKIPPED=$((SKIPPED+1)); log "SKIP $1 [$r] — $3"; }
passed()  { RESULTS+=("$1 pass ok"); PASS=$((PASS+1));                     log "PASS $1${2:+ — $2}"; }
failed()  { local r; r="$(reason_of "$2")"; RESULTS+=("$1 fail $r"); FAIL=$((FAIL+1));       log "FAIL $1 [$r] — $3" >&2; }

skip_requested() { case " $SKIP " in *" $1 "*) return 0 ;; *) return 1 ;; esac; }
have() { command -v "$1" >/dev/null 2>&1; }

# Where a tool comes from (FU-305, mgmt-tools.sh): the box's own closure on PATH (yq, kubectl, jq,
# curl), tofu/talosctl as this checkout's devbox.lock pins them (read as data, mgmt_tree_path below);
# the jail's devbox shell. The belt runs no devbox at all: check_ansible hands opnsense-playbook.sh the
# lock-resolved ansible-core (OPN_ANSIBLE_BIN, FU-305) — the wrapper's devbox path is the jail's.
# shellcheck source=mgmt-tools.sh
. "$REPO/mgmt/scripts/mgmt-tools.sh"
tool() { mgmt_x "$@" 2>&1; }
# the box library, for the substrate window's calendar only (check_substrate) — sourced there in a
# subshell, never here: this probe keeps its own log() and its own names
PROBE_LIB="$REPO/mgmt/scripts/mgmt-lib.sh"

# ── check: tofu plan is empty on every root that has remote state ────────────────────────────────
# A non-empty diff means "merged but not applied" or "live drifted from state" — the two things
# FU-097 says nothing detects today. A non-zero exit means the toolchain, the passphrase, the S3
# credential or the network path broke, which is the toolchain canary after a devbox.lock bump.
check_tofu() {
  skip_requested tofu && { skipped tofu requested "SKIP requested"; return; }
  if [ ! -f "$REPO/scripts/tofu-state-env.sh" ]; then
    skipped tofu no-input "no tofu-state-env.sh in this checkout"; return
  fi
  for root in $ROOTS; do
    if [ ! -f "$REPO/tofu/$root/backend.tf" ]; then
      skipped "tofu:$root" not-applicable "no backend.tf — root is not on remote state"; continue
    fi
    if [ -f "$REPO/tofu/$root/apply.sh" ]; then
      # A root with its own wrapper derives provider auth from something live (the infisical
      # shape). Skip rather than fail: its plan measures that dependency, not this box.
      skipped "tofu:$root" not-applicable "root has apply.sh — provider auth is live-derived, not cone-clean"; continue
    fi
    # ⚠ BOTH env scripts, in a SUBSHELL per root: tofu-state-env.sh is per-ROOT (it resolves the
    # S3 credential + TF_ENCRYPTION for one root at a time — docs/tofu-state.md "encryption is per
    # ROOT, not per shell"), and keepass-env.sh supplies the TF_VAR_* the providers want. Sourcing
    # only keepass-env.sh is the documented trap: every command dies with "No valid credential
    # sources found" (the 2026-09-07 stale-doc hit in the onboard-metal-node skill).
    local out rc
    out="$(
      set +u
      . "$REPO/scripts/keepass-env.sh" >/dev/null 2>&1 || true
      TOFU_STATE_ROOT_DIR="$REPO/tofu/$root" . "$REPO/scripts/tofu-state-env.sh" >/dev/null 2>&1 || exit 90
      [ -f "$REPO/mgmt/scripts/mgmt-root-env/$root.sh" ] && . "$REPO/mgmt/scripts/mgmt-root-env/$root.sh"   # per-root env (github: the App keys)
      cd "$REPO" || exit 1
      # Init EVERY run, lockfile read-only, with the backend creds already in the env — a no-op
      # while the cached providers match the lock, and the only thing that heals them when a
      # provider bump lands on master (Renovate moved integrations/github to 6.13.0 and every
      # tick from 13:17Z 2026-09-27 failed "Required plugins are not installed"; the old
      # `[ ! -d .terraform ]` guard skipped init forever after the first clone — the #2043 class).
      mgmt_x tofu -chdir="tofu/$root" init -input=false -lockfile=readonly -lock=false >/dev/null 2>&1 || exit 91
      varfile=""
      [ -n "$TOFU_VAR_DIR" ] && [ -f "$TOFU_VAR_DIR/$root.tfvars" ] && varfile="-var-file=$TOFU_VAR_DIR/$root.tfvars"
      # the policy's plan_exclude_types for this root (github: repo settings a read-only token cannot
      # see — policy/mgmt/plan-input.yaml explains); the sentinel applies the same knob via mgmt-lib
      excl=""
      for t in $(mgmt_x yq -r ".roots.\"$root\".plan_exclude_types[]?" "$REPO/policy/mgmt/plan-input.yaml" 2>/dev/null); do
        excl="$excl $(mgmt_x tofu -chdir="tofu/$root" state list 2>/dev/null | grep "^$t\." | sed 's/^/-exclude=/' | tr '\n' ' ')"
      done
      # shellcheck disable=SC2086
      mgmt_x tofu -chdir="tofu/$root" plan -detailed-exitcode -input=false -lock=false $varfile $excl 2>&1
    )"
    rc=$?
    case $rc in
      0)  passed "tofu:$root" "No changes" ;;
      2)  failed "tofu:$root" drift "DRIFT — plan is non-empty" ;;
      90) skipped "tofu:$root" no-input "no state credential reachable (wallet absent?)" ;;
      91) failed "tofu:$root" toolchain "tofu init failed (backend creds, provider download, or egress)" ;;
      *)  failed "tofu:$root" failed "plan errored (rc=$rc): $(printf '%s' "$out" | tail -3 | tr '\n' ' ')" ;;
    esac
  done
}

# ── check: talosctl client/server skew ──────────────────────────────────────────────────────────
# A devbox.lock bump can move talosctl past the cluster's Talos version; the client refuses or
# misbehaves, and every recovery path through the Talos API goes with it.
check_talos() {
  skip_requested talos && { skipped talos requested "SKIP requested"; return; }
  # On the box the file is /var/lib/mgmt/talosconfig (TALOSCONFIG from the env file); in the jail
  # it is the tofu-generated one in the checkout.
  local tc="${TALOSCONFIG:-$REPO/tofu/talosconfig}"
  [ -f "$tc" ] || { skipped talos no-input "no talosconfig at $tc"; return; }
  local out
  out="$(tool talosctl --talosconfig "$tc" -e "$TALOS_NODE" -n "$TALOS_NODE" version --short)" || {
    failed talos failed "talosctl version failed: $(printf '%s' "$out" | tail -2 | tr '\n' ' ')"; return; }
  # `version --short` prints "Talos vX.Y.Z" under Client: and a "Tag: vX.Y.Z" line under Server:.
  # Unanchored + ANSI/CR-stripped: under the systemd unit the first run's captured output carried
  # devbox install chatter around these lines and the anchored match found nothing (2026-09-13).
  local client server clean
  clean="$(printf '%s' "$out" | sed -e 's/\x1b\[[0-9;]*m//g' -e 's/\r//g')"
  client="$(printf '%s' "$clean" | awk '!f && /Talos v[0-9]/{for(i=1;i<=NF && !f;i++) if($i ~ /^v[0-9]/){print $i; f=1}}')"
  server="$(printf '%s' "$clean" | awk '!f && /Tag:/{for(i=1;i<=NF && !f;i++) if($i ~ /^v[0-9]/){print $i; f=1}}')"
  [ -n "$client" ] && [ -n "$server" ] || { failed talos unparseable "unparseable version output"; return; }
  # PATCH skew is fine and normal (the devbox pin moves ahead of the cluster — 2026-09-12: client
  # v1.13.8 vs server v1.13.2, which is FU-155's pin). MINOR skew is the one that breaks the API,
  # so only that fails: an equality check here would cry wolf on every toolchain bump.
  local cmin smin
  cmin="$(printf '%s' "$client" | cut -d. -f1,2)"
  smin="$(printf '%s' "$server" | cut -d. -f1,2)"
  if [ "$cmin" = "$smin" ]; then
    passed talos "client $client / server $server (same minor)"
  else
    failed talos skew "MINOR skew: client=$client server=$server"
  fi
}

# ── check: declared node state vs live (FU-235, ADR-132 §MB4 layer 1) ───────────────────────────
# `talos_machine_configuration_apply` records DELIVERY, not installation: Talos honours the
# install-time fields (schematic, install disk, EPHEMERAL VolumeConfig) only on the next install,
# so state is truthful, `plan` is clean, and the node still runs the wrong image. nx-01 after
# #1717 is the worked example — `nodeLabels` took, the schematic did not. This check is the diff
# that sees it: DECLARED (`tofu output node_install_targets`, the same expression the upgrade verb
# passes as `--image`) vs LIVE (`talosctl version` + the `schematic` extension), one line and one
# gauge per node per axis.
#
# ⚠ It reports, it never FAILS the probe. A declared-vs-live version gap is the normal state of a
# rollout in progress ("the progress bar, not drift" — tofu/variables.tf), and a belt that reds the
# box every time a node is mid-upgrade teaches everyone to ignore it. The judgement of "too long"
# belongs to the alerts with a `for:` that read mgmt_node_drift (argocd/resources/mgmt-metrics/;
# the version axis stays with the fleet-split rule in argocd/resources/talos-substrate/).
#
# ⚠ Every Talos read here is endpointed AT THE NODE IT READS (`-e <ip> -n <ip>`), never left to the
# talosconfig's `endpoints:` list. Each node's apid answers for itself (a worker refuses only to
# FORWARD), so a per-node read needs no control plane and no third machine. The box's talosconfig
# is a provision-time copy; when wk-metal-02 left the control plane (2026-12-09) its list kept a
# worker in it, a third of these reads failed at random, and the reconciler re-synced healthy
# nodes for 12.5 h on the resulting false drift. The file now supplies the client cert only.
#
# ⚠ UNREADABLE IS NEVER DRIFT. Each per-node read after `version` has three answers, not two: the
# read FAILED (talosctl exited non-zero, or — for `get extensions` — no resource table came back)
# → NO row for that axis, neither drift nor ok, and a log line; the read SUCCEEDED and the fact is
# absent or different → drift; it matches → ok. That same incident is why: a failed `get
# extensions` used to fall into the "no schematic row" branch and was published as schematic
# drift. A consumer (the reconciler) reads an absent axis as "not read this tick — no action".
# The `version` read itself stays the `reachable` axis: a node that does not answer at all IS that
# axis's finding (MgmtNodeMissing judges how long), and the reconciler acts on nothing without it.
# A failed read is still SEEN: every read behind the schematic and ephemeral_disk axes publishes
# mgmt_node_read_failed{node,axis} — 1 failed this run, 0 read — and MgmtNodeReadFailing judges how
# long (an axis nobody can read is an axis whose drift nobody judges).
check_nodes() {
  skip_requested nodes && { skipped nodes requested "SKIP requested"; return; }
  local statef="${MAIN_STATE:-/var/lib/mgmt/state/main/terraform.tfstate}"
  local tc="${TALOSCONFIG:-$REPO/tofu/talosconfig}"
  [ -f "$tc" ] || { skipped nodes no-input "no talosconfig at $tc"; return; }
  local declared
  if [ -n "${NODE_TARGETS_JSON:-}" ]; then
    # The declared half, pre-fetched. Exists so the diff can be exercised from the jail (where the
    # main state deliberately is not) against the live fleet — `devbox run mgmt-tf -- output -json
    # node_install_targets > /tmp/d.json` then NODE_TARGETS_JSON=/tmp/d.json.
    declared="$(cat "$NODE_TARGETS_JSON")" || { failed nodes missing "cannot read $NODE_TARGETS_JSON"; return; }
  else
    [ -f "$statef" ] || { skipped nodes no-input "no main state at $statef — this check runs on the box"; return; }
    # ⚠ The box's OWN checkout has never had the main root initialised — only the apply clone
    # (/var/lib/mgmt/apply/homelab) is, because that is where mgmt-tf and mgmt-apply run. The
    # first real run of this check on the box therefore died with "Required plugins are not
    # installed" (2026-09-21, found by starting mgmt-belt by hand right after #1828 merged).
    # Init EVERY run (lockfile read-only: a no-op while the cached providers match the lock),
    # because a provider bump on master leaves an initialised checkout in the same state
    # (2026-09-27, integrations/github 6.13.0 — the #2043 class). Init is the one step allowed
    # to skip rather than fail — a tool problem, not a finding (the sentinel's 2026-08-19
    # discrimination; review #1831): the `output` below is never retried, so a renamed or
    # removed `node_install_targets` stays a loud FAIL.
    if ! tool tofu -chdir=tofu init -input=false -lockfile=readonly >/dev/null; then
      # Visible on its own terms as mgmt_probe_check{check="nodes",status="skip"}.
      skipped nodes toolchain "cannot initialise the main root in this checkout — declaration unreadable"; return
    fi
    declared="$(tool tofu -chdir=tofu output -state="$statef" -json node_install_targets)" || {
      failed nodes failed "tofu output node_install_targets failed: $(printf '%s' "$declared" | tail -2 | tr '\n' ' ')"; return; }
  fi
  # The output is a map node => {ip, class, installer, schematic, version}; anything else means the
  # output moved and this check is reading a shape that no longer exists.
  # EPHEMERAL placement's declared half rides node_install_targets (`.ephemeral.disk_selector`,
  # #1858). "?" = the field is absent (a state written before that output grew it) → not checked,
  # never read as "no selector", which would false-drift nx-01.
  local nk sk
  while IFS=$'\t' read -r nk sk; do [ -n "$nk" ] && DK_SEL[$nk]="$sk"; done \
    <<< "$(printf '%s' "$declared" | tool jq -r 'to_entries[] | [.key, (if (.value | has("ephemeral")) then (.value.ephemeral.disk_selector // "-") else "?" end)] | @tsv' 2>/dev/null)"
  # The Kubernetes-facing half (registered/labels/taints) is its own output, so a missing one
  # degrades those axes to "not checked" without touching the others.
  local dk="" k8s_note=""
  if [ -n "${NODE_TARGETS_JSON:-}" ] && [ -z "${NODE_K8S_JSON:-}" ]; then
    k8s_note=" (registered/labels/taints not checked: no NODE_K8S_JSON beside NODE_TARGETS_JSON)"
  else
    dk="$(node_declared_k8s "$statef")"
    [ -n "$dk" ] || k8s_note=" (registered/labels/taints not checked)"
  fi
  local rows
  rows="$(printf '%s' "$declared" | tool jq -r 'to_entries[] | [.key, .value.ip, .value.version, .value.schematic] | @tsv' 2>/dev/null)" || true
  [ -n "$rows" ] || { failed nodes unparseable "node_install_targets did not parse as the expected map"; return; }
  local n=0 drift=0 node ip dver dsch live_v live_s clean ext ext_rc
  while IFS=$'\t' read -r node ip dver dsch; do
    [ -n "$node" ] || continue
    n=$((n+1))
    clean="$(tool talosctl --talosconfig "$tc" -e "$ip" -n "$ip" version --short | sed -e 's/\x1b\[[0-9;]*m//g' -e 's/\r//g')"
    live_v="$(printf '%s' "$clean" | awk '!f && /Tag:/{for(i=1;i<=NF && !f;i++) if($i ~ /^v[0-9]/){print $i; f=1}}')"
    if [ -z "$live_v" ]; then
      # A declared node that does not answer at all is the EXTREME case of this diff, and the one
      # that went unseen for ~12 h on 2026-09-21 (wk-metal-02 declared, no Node object, nothing
      # fired). It is reported as its own axis, not folded into "version".
      DRIFT+=("$node reachable"); drift=$((drift+1)); continue
    fi
    DRIFT_OK+=("$node reachable")
    [ "$live_v" = "$dver" ] && DRIFT_OK+=("$node version") || { DRIFT+=("$node version"); drift=$((drift+1)); }
    ext_rc=0; ext="$(tool talosctl --talosconfig "$tc" -e "$ip" -n "$ip" get extensions)" || ext_rc=$?
    if [ "$ext_rc" != 0 ] || ! printf '%s\n' "$ext" | awk '$1 == "NODE" && $2 == "NAMESPACE" {f=1} END {exit !f}'; then
      # The read failed: no row for the axis (the rule above). Not counted as a gap either.
      log "nodes: $node extensions unreadable (talosctl exit $ext_rc, $([ -n "$ext" ] && echo "no resource table" || echo "no output")) — schematic not checked: $(printf '%s' "$ext" | tail -1 | cut -c1-160)"
      READ_FAILED+=("$node schematic")
    else
      READ_OK+=("$node schematic")
      live_s="$(printf '%s\n' "$ext" | awk '!f && NF >= 2 && $(NF-1) == "schematic" {print $NF; f=1}')"
      if [ "$live_s" = "$dsch" ]; then
        DRIFT_OK+=("$node schematic")
      else
        # A table with no `schematic` row (an install that did not come from the declared image
        # factory schematic), or another id: both are the node not running what git says.
        log "nodes: $node schematic live=${live_s:-none} declared=$dsch"
        DRIFT+=("$node schematic"); drift=$((drift+1))
      fi
    fi
    # EPHEMERAL placement (install-time, nx-01 2026-09-16).
    case "${DK_SEL[$node]-?}" in
      "?") log "nodes: $node declares no .ephemeral (pre-#1858 state) — ephemeral_disk not checked" ;;
      -)   node_ephemeral_disk "$node" "$ip" "" && drift=$((drift+EPH_GAP)) ;;
      *)   node_ephemeral_disk "$node" "$ip" "${DK_SEL[$node]}" && drift=$((drift+EPH_GAP)) ;;
    esac
  done <<< "$rows"
  [ -n "$dk" ] && { node_k8s_axes "$dk"; drift=$((drift+K8S_GAPS)); }
  local detail=""
  [ "$drift" -gt 0 ] && detail=" — $(printf '%s, ' "${DRIFT[@]}" | sed 's/, $//')"
  passed nodes "$n declared, $drift axis-level gap(s)${k8s_note}$detail"
}

# ── node diff, the Kubernetes-facing axes (FU-235's second step) ───────────────────────────────
# DECLARED = `tofu output node_declared_k8s` (tofu/outputs.tf — the labels/taints tofu itself
# declares) and node_install_targets' `.ephemeral.disk_selector`; LIVE = the Node objects (kubectl) and the Talos
# `volumestatus` / `systemdisk` / `disks` resources. Axes, one gauge each per node:
#   registered      a Node object exists — the wk-metal-02 case (2026-09-21): the machine
#                   answered talosctl, the cluster had no Node for ~12 h
#   labels / taints compared over the UNION of the keys any node declares, so a declared key
#                   missing live and an undeclared one present live (an imperative
#                   `kubectl label`) are both drift; keys nobody declares are not looked at
#   ephemeral_disk  EPHEMERAL sits where the VolumeConfig says: no selector = the system disk;
#                   a selector = OFF the system disk AND, for the `disk.<field> == "<value>"` form
#                   (the only one in machines.yaml), that disk's field matching
# A read failure (kubectl, a talosctl get) emits NO series for that axis rather than a 1: the
# probe did not see the fleet, and a false drift is worse than an absent one (the stale-belt
# alert watches the probe itself).
declare -A DK_SEL=()
EPH_GAP=0 K8S_GAPS=0

# Read the declaration once. Prints the JSON, or nothing (with a log line) when it is unreadable.
node_declared_k8s() {
  local statef="$1" out
  if [ -n "${NODE_K8S_JSON:-}" ]; then
    cat "$NODE_K8S_JSON" 2>/dev/null || log "nodes: cannot read NODE_K8S_JSON=$NODE_K8S_JSON"
    return
  fi
  [ -f "$statef" ] || return 0
  out="$(tool tofu -chdir=tofu output -state="$statef" -json node_declared_k8s)" || {
    # Transitional, and named: the output exists in git before the apply loop has written it
    # into the state (it applies output-only plans on its next tick, mgmt-apply.sh).
    log "nodes: node_declared_k8s unreadable — registered/labels/taints axes not checked: $(printf '%s' "$out" | tail -1)"
    return 0; }
  printf '%s' "$out" | tool jq -e 'type == "object"' >/dev/null 2>&1 || {
    log "nodes: node_declared_k8s is not a map — registered/labels/taints axes not checked"; return 0; }
  printf '%s' "$out"
}

node_ephemeral_disk() {
  local node="$1" ip="$2" sel="$3" tc="${TALOSCONFIG:-$REPO/tofu/talosconfig}" parent sysd field want got prc=0 src=0 grc=0
  EPH_GAP=0
  # A failed read is judged by talosctl's EXIT, not by what its (stderr-merged) output happens to
  # hold: unreadable → no row (check_nodes' rule), never a comparison against an error message.
  parent="$(tool talosctl --talosconfig "$tc" -e "$ip" -n "$ip" get volumestatus EPHEMERAL -o jsonpath='{.spec.parentLocation}')" || prc=$?
  sysd="$(tool talosctl --talosconfig "$tc" -e "$ip" -n "$ip" get systemdisk -o jsonpath='{.spec.devPath}')" || src=$?
  parent="$(printf '%s\n' "$parent" | grep -o '/dev/[A-Za-z0-9._/-]*' | tail -1)"
  sysd="$(printf '%s\n' "$sysd" | grep -o '/dev/[A-Za-z0-9._/-]*' | tail -1)"
  if [ "$prc" != 0 ] || [ "$src" != 0 ] || [ -z "$parent" ] || [ -z "$sysd" ]; then
    log "nodes: $node EPHEMERAL/system disk unreadable (talosctl exit $prc/$src) — ephemeral_disk not checked"
    READ_FAILED+=("$node ephemeral_disk"); return 1
  fi
  # Every path below that needs no further read records the pair as READ; the selector form has one
  # more read and records its own outcome.
  if [ -z "$sel" ]; then
    READ_OK+=("$node ephemeral_disk")
    [ "$parent" = "$sysd" ] && { DRIFT_OK+=("$node ephemeral_disk"); return 0; }
    log "nodes: $node EPHEMERAL on $parent, declared on the system disk ($sysd)"
    DRIFT+=("$node ephemeral_disk"); EPH_GAP=1; return 0
  fi
  if [ "$parent" = "$sysd" ]; then
    log "nodes: $node EPHEMERAL on the system disk $sysd, declared off it ($sel)"
    READ_OK+=("$node ephemeral_disk")
    DRIFT+=("$node ephemeral_disk"); EPH_GAP=1; return 0
  fi
  if [[ "$sel" =~ ^[[:space:]]*disk\.([a-z_]+)[[:space:]]*==[[:space:]]*\"([^\"]*)\"[[:space:]]*$ ]]; then
    field="${BASH_REMATCH[1]}"; want="${BASH_REMATCH[2]}"
    got="$(tool talosctl --talosconfig "$tc" -e "$ip" -n "$ip" get disks "${parent#/dev/}" -o jsonpath="{.spec.$field}")" || grc=$?
    if [ "$grc" != 0 ]; then
      log "nodes: $node disk ${parent#/dev/} unreadable (talosctl exit $grc) — ephemeral_disk not checked"
      READ_FAILED+=("$node ephemeral_disk"); return 1
    fi
    READ_OK+=("$node ephemeral_disk")
    got="$(printf '%s\n' "$got" | tail -1 | tr -d '\r')"
    if [ "$got" = "$want" ]; then DRIFT_OK+=("$node ephemeral_disk")
    else log "nodes: $node EPHEMERAL on $parent ($field=$got), declared $sel"; DRIFT+=("$node ephemeral_disk"); EPH_GAP=1; fi
  else
    # A selector this parser does not model: the off-system-disk half above is all it asserts.
    log "nodes: $node selector '$sel' not modelled — asserted only that EPHEMERAL is off the system disk"
    READ_OK+=("$node ephemeral_disk")
    DRIFT_OK+=("$node ephemeral_disk")
  fi
  return 0
}

node_k8s_axes() {
  local dk="$1" live rows node reg ldiff tdiff
  K8S_GAPS=0
  # A FILE, not --argjson: the Node list (status.images included) is past the kernel's 128 KiB
  # single-argument limit. stderr dropped, not merged (tool() merges it): a kubectl warning would
  # corrupt the JSON.
  # --kubeconfig EXPLICIT, like --talosconfig everywhere above: devbox.json's env block sets
  # KUBECONFIG=$PWD/tofu/kubeconfig inside `devbox run`, overriding the box's /var/lib/mgmt one —
  # the first box run hit localhost:8080 (2026-09-21; the jail has tofu/kubeconfig, so it passed).
  live="$(mktemp)" || return 0
  mgmt_x kubectl --kubeconfig "${KUBECONFIG:-$REPO/tofu/kubeconfig}" get nodes -o json >"$live" 2>/dev/null
  tool jq -e '.items | type == "array"' "$live" >/dev/null 2>&1 || {
    rm -f "$live"; log "nodes: kubectl get nodes failed — registered/labels/taints axes not checked"; return 0; }
  # One row per declared node: name, present|absent, label diff, taint diff ("-" = none — bash
  # `read` collapses empty tab-separated fields).
  # The program goes in a FILE too: `devbox run` re-parses its arguments through a shell, which
  # expanded every jq `$var` to nothing and joined the lines (found running this from the jail).
  local prog; prog="$(mktemp)" || { rm -f "$live"; return 0; }
  cat >"$prog" <<'JQ'
. as $d
| ([$d[].labels | keys[]] | unique) as $lk
| ([$d[].taints[] | sub("=.*"; "")] | unique) as $tk
| ($live[0].items | map({key: .metadata.name, value: .}) | from_entries) as $L
| $d | to_entries[] | .key as $n | .value as $v
| if $L[$n] == null then [$n, "absent", "-", "-"]
  else
    ($L[$n].metadata.labels // {}) as $ll
    | ([$lk[] | select(($ll[.] // null) != ($v.labels[.] // null))
        | "\(.) declared=\($v.labels[.] // "none") live=\($ll[.] // "none")"] | join("; ")) as $ld
    | ([$L[$n].spec.taints[]? | "\(.key)=\(.value // ""):\(.effect)"
        | select(sub("=.*"; "") as $k | any($tk[]; . == $k))] | sort) as $lt
    | ($v.taints | sort) as $dt
    | [$n, "present", (if $ld == "" then "-" else $ld end),
       (if $lt == $dt then "-" else "declared=\($dt | join(",")) live=\($lt | join(","))" end)]
  end
| @tsv
JQ
  rows="$(printf '%s' "$dk" | tool jq -r --slurpfile live "$live" -f "$prog")" || {
    rm -f "$live" "$prog"; log "nodes: the k8s diff did not evaluate — registered/labels/taints axes not checked"; return 0; }
  rm -f "$live" "$prog"
  while IFS=$'\t' read -r node reg ldiff tdiff; do
    [ -n "$node" ] || continue
    if [ "$reg" = absent ]; then
      DRIFT+=("$node registered"); K8S_GAPS=$((K8S_GAPS+1)); continue
    fi
    DRIFT_OK+=("$node registered")
    if [ "$ldiff" = "-" ]; then DRIFT_OK+=("$node labels")
    else DRIFT+=("$node labels"); K8S_GAPS=$((K8S_GAPS+1)); log "nodes: $node labels: $ldiff"; fi
    if [ "$tdiff" = "-" ]; then DRIFT_OK+=("$node taints")
    else DRIFT+=("$node taints"); K8S_GAPS=$((K8S_GAPS+1)); log "nodes: $node taints: $tdiff"; fi
  done <<< "$rows"
}

# ── check: the box's talosconfig names the DECLARED control planes (2026-12-09) ─────────────────
# The file is a copy of a derived artifact: its `endpoints:` list is tofu/locals.tf
# `controlplane_ips`, rendered into the main root's `talosconfig` output. A copy can outlive its
# declaration — on 2026-12-09 wk-metal-02 left the control plane and this file (placed once, at
# provisioning) kept it as an endpoint for 12.5 h with nothing comparing the two. The box now
# rewrites the file after every main apply (mgmt-lib.sh mgmt_refresh_talosconfig); THIS is the
# comparison that says so when that did not happen — a hand-copied file, a refresh that kept the
# old one, a control-plane change applied by some path that is not the box.
#
# DECLARED = the `node_install_targets` output AS THE STATE HOLDS IT (rows with role
# "controlplane", their `.ip`) — read straight from the state file with jq, check_seeds' way: no
# tofu, no init, and deliberately NOT NODE_TARGETS_JSON, which the sentinel sets to a PR head's
# declaration and the reconciler to its auto-node subset; neither is the fleet's control plane.
# HAVE = the file's endpoint list (mgmt-tools.sh mgmt_talosconfig_endpoints). Text against text:
# no Talos call, so a dead endpoint cannot make this check itself unreachable.
# A declaration that cannot be read is a SKIP (no-input), never a drift: this check must not cry
# stale because the state was mid-write or predates the `.role` field.
check_talosconfig() {
  skip_requested talosconfig && { skipped talosconfig requested "SKIP requested"; return; }
  local tc="${TALOSCONFIG:-$REPO/tofu/talosconfig}"
  local statef="${MAIN_STATE:-/var/lib/mgmt/state/main/terraform.tfstate}"
  [ -f "$tc" ] || { skipped talosconfig no-input "no talosconfig at $tc"; return; }
  [ -f "$statef" ] || { skipped talosconfig no-input "no main state at $statef — this check runs on the box"; return; }
  local want have diff
  want="$(mgmt_x jq -r '.outputs.node_install_targets.value | to_entries[] | select(.value.role == "controlplane") | .value.ip' "$statef" 2>/dev/null)" || {
    skipped talosconfig no-input "the declared control planes could not be read from $statef (node_install_targets)"; return; }
  want="$(printf '%s\n' "$want" | awk 'NF && $0 != "null"' | sort -u)"
  [ -n "$want" ] || { skipped talosconfig no-input "the state at $statef declares no control plane (node_install_targets without .role?)"; return; }
  have="$(mgmt_talosconfig_endpoints "$tc")"
  [ -n "$have" ] || { failed talosconfig unparseable "no endpoints: list could be read from $tc"; return; }
  diff="$(mgmt_endpoint_diff "$have" "$want")"
  if [ -z "$diff" ]; then
    passed talosconfig "endpoints = the declared control planes ($(printf '%s' "$want" | tr '\n' ' '))"
  else
    failed talosconfig drift "the endpoints in $tc are not the declared control planes — $diff (rewrite it: a full \`mgmt-tf\` apply of main, or \`devbox run talosconfig\` in the jail; docs/management-box.md §Credentials)"
  fi
}

# ── check: the ci-runner seed the main STATE holds, per runner VM (the lost-trigger detector) ────
# Both runner VMs ignore `initialization[0].user_data_file_id` (tofu/ci-runner.tf), so a template
# edit re-creates only the snippet file. The box's runner verb recreates the VM on that pending
# snippet (docs/management-box.md §Non-Talos VMs), but a human apply that re-creates the snippet
# WITHOUT the recreate consumes the trigger, and the VM keeps its old seed with nothing pending.
# This check publishes the DECLARED half: sha256 of the snippet content
# (`source_raw[0].data`) each runner VM references, read from the main root's STATE rather than
# a plan (after that human apply the state holds the new content while the VM booted the old).
# The LIVE half is the VM's own `ci_runner_seed_info{vm,sha256}` (the runner cloud-init hashes
# /var/lib/cloud/instance/user-data.txt at boot); MgmtRunnerSeedDrift
# (argocd/resources/mgmt-metrics/) joins the two.
# The VM name and the file come from the state: every managed `proxmox_virtual_environment_vm`
# whose resource name matches `ci_runner*` (the apply policy's runner glob), joined to the
# `proxmox_virtual_environment_file` whose `id` its `user_data_file_id` holds — no runner list here.
# A state that cannot be read publishes NO series (never a false sha): the check_nodes rule.
declare -a SEEDS=()   # "<vm> <sha256>"
RUNNER_SEED_JQ='
  [.resources[]? | select(.mode == "managed")] as $r
  | [$r[] | select(.type == "proxmox_virtual_environment_file") | .instances[]?.attributes
     | select((.source_raw[0].data? // null) != null) | {id, data: .source_raw[0].data}] as $files
  | $r[] | select(.type == "proxmox_virtual_environment_vm" and (.name | startswith("ci_runner")))
  | .instances[]?.attributes
  | (.initialization[0].user_data_file_id? // null) as $fid
  | select($fid != null)
  | {vm: .name, data: ([$files[] | select(.id == $fid) | .data][0] // null)}
  | select(.data != null)
  | @json'
check_seeds() {
  skip_requested seeds && { skipped seeds requested "SKIP requested"; return; }
  local statef="${MAIN_STATE:-/var/lib/mgmt/state/main/terraform.tfstate}"
  [ -f "$statef" ] || { skipped seeds no-input "no main state at $statef — this check runs on the box"; return; }
  local rows row vm sha seen=()
  rows="$(mgmt_x jq -r "$RUNNER_SEED_JQ" "$statef" 2>/dev/null)" || {
    failed seeds unparseable "the main state at $statef did not parse as tofu state JSON"; return; }
  while IFS= read -r row; do
    [ -n "$row" ] || continue
    vm="$(printf '%s' "$row" | mgmt_x jq -r '.vm' 2>/dev/null)"
    # -j: the content's exact bytes, no trailing newline added — what Proxmox hands the VM as user-data.
    sha="$(printf '%s' "$row" | mgmt_x jq -j '.data' 2>/dev/null | sha256sum | cut -d' ' -f1)"
    [[ -n "$vm" && "$sha" =~ ^[0-9a-f]{64}$ ]] || { failed seeds unparseable "a runner VM row did not parse: '$vm'"; return; }
    seen+=("$vm $sha")
  done <<< "$rows"
  # Assigned only once every row parsed: a partial read publishes nothing, not a partial set.
  SEEDS=("${seen[@]}")
  [ "${#SEEDS[@]}" -gt 0 ] || { passed seeds "no runner VM with a seed file in the main state"; return; }
  passed seeds "$(printf '%s, ' "${SEEDS[@]}" | sed 's/, $//')"
}

# ── check: is the declared substrate still current, and still in support? (FU-254) ───────────────
# The belt's other checks ask "does live match git". This one asks the question NOTHING asked
# before: **does git still match the world.** Talos 1.13 left community support at the 1.14.0
# release (2026-09-03) and the fleet learned it from a conversation. Renovate cannot fill the gap —
# class 6 in docs/dependency-upgrades.md is deliberately "must not auto-deploy", and Renovate opens
# no homelab PRs at all.
#
# DECLARED = the `default` of the tofu variables in tofu/variables.tf, read straight out of the
# CHECKOUT. Deliberately NOT a `tofu output`: no output carries kubernetes_version or
# cilium_version, and node_install_targets needs the main state + an initialised root (the box's
# own checkout has neither — check_nodes carries that scar). Git is the declaration here, so a
# plain HCL read of the four defaults is both sufficient and credential-free.
#
# UPSTREAM = the GitHub releases of each project, filtered to real releases (draft/prerelease
# dropped, and again by an `X.Y.Z`-only tag match so an `-rc`/`-beta` tag mislabelled upstream
# cannot sneak in). Cached on disk with a TTL — see SUBSTRATE_CACHE_TTL below.
#
# WHEN the next minor shipped is published beside the count
# (mgmt_substrate_newer_minor_released_timestamp_seconds): the alert's clock is that minor's age
# against our own floor for cluster substrate (ADR-166), not upstream's end-of-support date — a
# minor we would not take yet is not a reason to page. A component that is behind with NO time
# published is treated as old by the rule (unknown fails toward alerting).
#
# THE WINDOW (ADR-180, docs/management-box.md §MB6 "Detection"): an update can be taken only in a
# substrate window, and windows lie 14 or 21 days apart — so beside each release time the probe
# publishes when the first window that COULD have taken it closed: the first window that opens at
# least SUBSTRATE_FLOOR_DAYS after the release (…_window_close_timestamp_seconds; the calendar is
# mgmt_window_* in mgmt-lib.sh, from `substrate_window` in this checkout's policy). The alert is
# held back until then. No calendar (no block, a zone tzdata does not know) → no such series, and
# the alert falls back to the release clock alone — unknown fails toward alerting.
#
# THE PATCH AXIS (the same section): mgmt_substrate_patches_behind{component} counts the upstream
# patch releases of the DECLARED minor that are newer than the declared version, with the oldest
# one's release time and window close beside it. Renovate proposes those (class 6), so a patch a
# window could have taken and did not is a proposer or a hold that is stuck — the same rule, on
# its own series. No series when the declared version is not a plain X.Y.Z or the patch list is
# not cached yet.
#
# ⚠ It REPORTS, it never FAILS the probe — the check_nodes rule. "A minor behind" is the normal
# state of a fleet between windows, and a belt that reds the box for it teaches everyone to ignore
# it. The judgement of "too long" belongs to MgmtSubstrateBehind's expr and `for:`
# (argocd/resources/mgmt-metrics/).
SUBSTRATE_FLOOR_DAYS=7   # ADR-166 as amended: the floor for cluster substrate — Renovate's cooldown, and MgmtSubstrateBehind's own 7 * 86400
# substrate_window_close <mgmt_window_spec's line or ""> <release unix time or -> → the unix time the
# first window that opens at least SUBSTRATE_FLOOR_DAYS after that release closes (its settle end),
# or `-`: no calendar, no time, or no window computed.
substrate_window_close() {
  local spec="$1" t="${2:-}" c
  case "$t" in ''|*[!0-9]*) echo -; return 0 ;; esac
  [ -n "$spec" ] || { echo -; return 0; }
  # shellcheck source=mgmt-lib.sh
  c="$( . "$PROBE_LIB" >/dev/null 2>&1 || exit 1
        mgmt_window_next "$spec" $((t + SUBSTRATE_FLOOR_DAYS * 86400 - 1)) 2>/dev/null | cut -f4 )" || c=""
  case "$c" in ''|*[!0-9]*) echo - ;; *) echo "$c" ;; esac
}
check_substrate() {
  skip_requested substrate && { skipped substrate requested "SKIP requested"; return; }

  # ══ OPERATOR-VISIBLE CONSTANTS — the upstream support policies, encoded by hand ═══════════════
  # Nothing here discovers a policy; each number is a SUPPORTED MINOR COUNT (the current minor
  # included), so "EOL" means `minors_behind >= count`. **If an upstream changes its policy, this
  # table is the one place to correct it** — a wrong number here makes the EOL gauge lie quietly.
  #   siderolabs/talos    1 — ONLY the current minor has community support: the support matrix
  #                           gives 1.13's "End of Community Support" as the 1.14.0 RELEASE DATE
  #                           (and 1.12's as 1.13.0's). One minor behind is already EOL — which is
  #                           precisely the 2026-09-03 case this check exists for, so a `2` here
  #                           would miss it by a whole release cycle (review finding, #1949).
  #                           Consequence: for Talos `supported` drops to 0 the day the next
  #                           minor ships. That is what the policy says, and it is a GAUGE only —
  #                           no alert reads it; MgmtSubstrateBehind's clock is the newer minor's
  #                           age (below), the same for every component.
  #   kubernetes/kubernetes 3 — the three most recent minors receive patch releases (EOL at n-3).
  #   cilium/cilium       3 — the three most recent minors receive fixes (EOL at n-3).
  # Columns: component label | GitHub repo | tofu variable | supported minors.
  local components=(
    "talos-controlplane|siderolabs/talos|talos_version_controlplane|1"
    "talos-worker|siderolabs/talos|talos_version_worker|1"
    "kubernetes|kubernetes/kubernetes|kubernetes_version|3"
    "cilium|cilium/cilium|cilium_version|3"
  )

  [ -f "$REPO/tofu/variables.tf" ] || { skipped substrate no-input "no tofu/variables.tf in this checkout"; return; }

  local row comp repo var window declared ours upstream minors fetched behind supported newer
  local n=0 nbehind=0 neol=0 unread=() detail="" wspec="" pf dv pbehind pnewer npatch=0
  # The cache directory is settled HERE, once: substrate_upstream_minors falls back to a directory
  # under TMPDIR when this one cannot be made, but it runs in a `$(…)`, so its choice never reaches
  # the patch list's reader below — which then looked in the directory that does not exist.
  mkdir -p "$SUBSTRATE_CACHE_DIR" 2>/dev/null || SUBSTRATE_CACHE_DIR="${TMPDIR:-/tmp}/mgmt-substrate-cache"
  # the substrate window's calendar, once (a subshell: the library's names stay out of this probe)
  # shellcheck source=mgmt-lib.sh
  wspec="$( . "$PROBE_LIB" >/dev/null 2>&1 || exit 1; mgmt_window_spec "$REPO/policy/mgmt/plan-input.yaml" 2>/dev/null )" || wspec=""
  [ -n "$wspec" ] || log "substrate: no substrate_window calendar from this checkout's policy — no window-close series (the alert falls back to the release clock)"
  for row in "${components[@]}"; do
    IFS='|' read -r comp repo var window <<< "$row"
    declared="$(substrate_declared "$var")"
    if [ -z "$declared" ]; then
      # A RENAMED OR DELETED variable must be loud, not silently "not checked" (the #1831
      # discrimination): the declaration this belt exists to compare has moved.
      failed substrate missing "tofu/variables.tf has no readable default for var.$var"
      return
    fi
    ours="$(printf '%s' "$declared" | sed 's/^v//' | cut -d. -f1,2)"
    # ⚠ The answer comes back as ONE string, timestamp first — NOT through a global: this runs in
    # a command substitution, i.e. a SUBSHELL, so a variable the callee sets never reaches here
    # (the first fixture run published a fetched-timestamp of 0 for every component).
    if ! upstream="$(substrate_upstream_minors "$repo")"; then
      # The probe could not look at upstream and has no cached answer. NO series for this
      # component — an absent gauge, never a false "current" (the mgmt_node_drift rule).
      unread+=("$comp"); continue
    fi
    fetched="$(head -1 <<< "$upstream")"
    minors="$(printf '%s\n' "$upstream" | tail -n +2)"
    [ -n "$minors" ] && [ -n "$fetched" ] || { unread+=("$comp"); continue; }
    # How many distinct upstream minors are strictly newer than ours. ⚠ Bounded by the release
    # page (100 entries): if our minor predates the whole page this is a LOWER bound — which only
    # under-reports when we are already many minors past EOL, where the EOL gauge is 0 regardless.
    # Each line is "X.Y [<first-release unix time>|-]" (the time is absent on an old-format cache
    # served after a failed refresh). `newer` = the time of the OLDEST minor newer than ours — the
    # one we should have taken first — or `-` when there is none or its time is not a number:
    # unknown publishes no series, never a 0 or a guess.
    read -r behind newer < <(printf '%s\n' "$minors" | awk -v om="$ours" '
      BEGIN { split(om, o, "."); t = "-" }
      {
        if (split($1, m, ".") != 2) next
        if (!((m[1] + 0) > (o[1] + 0) || ((m[1] + 0) == (o[1] + 0) && (m[2] + 0) > (o[2] + 0)))) next
        c++
        if (!have || (m[1] + 0) < bx || ((m[1] + 0) == bx && (m[2] + 0) < by)) {
          have = 1; bx = m[1] + 0; by = m[2] + 0
          t = ($2 ~ /^[0-9]+$/) ? $2 : "-"
        }
      }
      END { print c + 0, t }')
    supported=1
    [ "$behind" -ge "$window" ] && supported=0
    # The PATCH axis: releases of OUR minor with a higher patch number, and the time of the oldest
    # of them (the one we should have taken first). From the patch list substrate_upstream_minors
    # caches beside the minors; `-` when the declared version is not X.Y.Z or there is no list.
    pbehind="-"; pnewer="-"
    pf="$SUBSTRATE_CACHE_DIR/$(printf '%s' "$repo" | tr '/' '_').patches"
    dv="${declared#v}"
    if [[ "$dv" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] && [ -s "$pf" ]; then
      read -r pbehind pnewer < <(awk -v d="$dv" '
        BEGIN { split(d, o, "."); t = "-" }
        {
          if (split($1, v, ".") != 3) next
          if ((v[1] + 0) != (o[1] + 0) || (v[2] + 0) != (o[2] + 0) || (v[3] + 0) <= (o[3] + 0)) next
          c++
          if (!have || (v[3] + 0) < bz) { have = 1; bz = v[3] + 0; t = ($2 ~ /^[0-9]+$/) ? $2 : "-" }
        }
        END { print c + 0, t }' "$pf")
      case "$pbehind" in ''|*[!0-9]*) pbehind="-"; pnewer="-" ;; esac
    fi
    SUBSTRATE+=("$comp $behind $supported $fetched $newer $(substrate_window_close "$wspec" "$newer") $pbehind $pnewer $(substrate_window_close "$wspec" "$pnewer")")
    n=$((n + 1))
    [ "$behind" -gt 0 ] && { nbehind=$((nbehind + 1)); detail="$detail, $comp $declared is $behind minor(s) behind"; }
    case "$pbehind" in -|0) ;; *) npatch=$((npatch + 1)); detail="$detail, $comp $declared is $pbehind patch(es) behind" ;; esac
    [ "$supported" -eq 0 ] && { neol=$((neol + 1)); log "substrate: $comp $declared is EOL — $behind minor(s) behind, upstream supports $window"; }
  done

  if [ "$n" -eq 0 ]; then
    skipped substrate unreachable "upstream release lists unreachable and nothing cached (${unread[*]:-all})"
    return
  fi
  [ ${#unread[@]} -gt 0 ] && detail="$detail, not checked: ${unread[*]}"
  passed substrate "$n component(s) compared, $nbehind behind, $npatch a patch behind, $neol out of support${detail}"
}

# The declared half: the `default` of one variable in tofu/variables.tf. An HCL read, not `tofu
# output` (see check_substrate's header for why). Prints nothing when the variable or its default
# is absent — which the caller treats as a FAIL, not as "not checked".
substrate_declared() {
  local name="$1"
  awk -v v="$name" '
    $0 ~ ("^variable[[:space:]]+\"" v "\"[[:space:]]*\\{") { inb = 1; next }
    inb && /^}/ { exit }
    inb && /^[[:space:]]*default[[:space:]]*=/ {
      sub(/^[^=]*=[[:space:]]*/, "")
      sub(/[[:space:]]*#.*$/, "")
      gsub(/"/, "")
      sub(/[[:space:]]+$/, "")
      print; exit
    }
  ' "$REPO/tofu/variables.tf"
}

# ⚠ CACHE, and it is not an optimisation. The belt runs every 15 minutes (mgmt/nixos/hosts/mgmt:
# mgmt-belt.timer, OnCalendar=*:0/15) = 96 runs a day; three upstream repos fetched every tick is
# ~288 GitHub API calls a day for an answer that changes a few times a YEAR, and unauthenticated
# the per-IP budget is 60/hour for the whole box. **6 h** (below): 3 repos × 4 refreshes = 12 calls
# a day, and a new upstream minor is at most 6 h old before the belt sees it — two orders of
# magnitude finer than MgmtSubstrateBehind's 7-day floor and 7-day `for:`, so the TTL is never the
# limiting term.
SUBSTRATE_CACHE_TTL="${SUBSTRATE_CACHE_TTL:-21600}"   # 6 h, in seconds
SUBSTRATE_CACHE_DIR="${SUBSTRATE_CACHE_DIR:-${MGMT_CACHE_DIR:-/var/lib/mgmt/cache}}"

# <owner/repo> → the unix time the answer was fetched on the FIRST line, then the distinct
# released MINORs, one per line as "X.Y <t>": <t> = the unix time of that minor's FIRST release
# (the earliest `published_at` among its X.Y.Z releases on the fetched page), or `-` when no
# release of it carries a readable time. One stream, because the caller reads it through a command
# substitution and a subshell cannot hand a variable back. Non-zero exit = no answer at all (no
# network AND no cache), which the caller turns into "no series", never a value.
#
# ⚠ The first-release time is bounded by the release page like the minor count: a minor whose
# X.Y.0 has scrolled off the 100 entries reads LATER than it truly shipped. That errs toward
# silence, and only for a minor already many releases old.
#
# The cache file carries the same "X.Y <t>" lines. A file from before the time column ("X.Y"
# alone) is treated as STALE whatever its age, so the first run after the change refetches; if
# that refetch fails the old lines are served as they are — minors without times, for which the
# caller publishes the count and no time series.
#
# A refresh that FAILS while a cached answer exists serves the cache: the answer is at most one
# TTL stale, and its true age is published as mgmt_substrate_upstream_fetched_timestamp_seconds —
# so a GitHub blip degrades the freshness series, not the verdict.
substrate_upstream_minors() {
  local repo="$1" cache now age raw rels=""
  mkdir -p "$SUBSTRATE_CACHE_DIR" 2>/dev/null || SUBSTRATE_CACHE_DIR="${TMPDIR:-/tmp}/mgmt-substrate-cache"
  mkdir -p "$SUBSTRATE_CACHE_DIR" 2>/dev/null || return 1
  cache="$SUBSTRATE_CACHE_DIR/$(printf '%s' "$repo" | tr '/' '_').minors"
  now="$(date -u +%s)"
  if [ -s "$cache" ]; then
    age=$((now - $(stat -c %Y "$cache" 2>/dev/null || echo 0)))
    # …and stale by shape without its patch list beside it (written since the patch axis exists)
    if [ "$age" -lt "$SUBSTRATE_CACHE_TTL" ] && ! grep -qvE '^[0-9]+\.[0-9]+ ([0-9]+|-)$' "$cache" && [ -s "${cache%.minors}.patches" ]; then
      stat -c %Y "$cache" 2>/dev/null || echo 0
      cat "$cache"; return 0
    fi
  fi
  # AUTHENTICATED when the box has a token (GITHUB_TOKEN — the read-only `github-mgmt-readonly-pat`
  # the env file already carries for tofu/github, docs/management-box.md §Credentials): 5000/hour
  # instead of 60. It is a FINE-GRAINED PAT owned by teststuffstash, so its reach over another
  # org's public repo is not guaranteed — an authenticated attempt that comes back empty retries
  # anonymously rather than reporting upstream as unreachable.
  local url="https://api.github.com/repos/$repo/releases?per_page=100"
  raw=""
  if [ -n "${GITHUB_TOKEN:-}" ]; then
    raw="$(_substrate_curl -H "Authorization: Bearer $GITHUB_TOKEN" "$url")" || raw=""
  fi
  [ -n "$raw" ] || raw="$(_substrate_curl "$url")" || raw=""
  local parsed=""
  if [ -n "$raw" ]; then
    # Real releases only: not draft, not prerelease, AND an exact X.Y.Z tag — belt and braces,
    # because an upstream that forgets the prerelease flag on an `-rc` tag would otherwise read as
    # a new minor and page the fleet over a release candidate.
    rels="$(printf '%s' "$raw" | _substrate_jq -r '
        .[]? | select((.draft // false) == false and (.prerelease // false) == false)
        | "\(.tag_name) \((.published_at | fromdateiso8601?) // "-")"' 2>/dev/null \
      | sed 's/^v//' | grep -E '^[0-9]+\.[0-9]+\.[0-9]+ ([0-9]+|-)$')"
    parsed="$(printf '%s\n' "$rels" | grep . \
      | awk '{ split($1, v, "."); k = v[1] "." v[2]
               if (!(k in t)) t[k] = "-"
               if ($2 != "-" && (t[k] == "-" || ($2 + 0) < (t[k] + 0))) t[k] = $2 }
             END { for (k in t) print k, t[k] }' \
      | sort -t. -k1,1n -k2,2n)"
  fi
  if [ -n "$parsed" ]; then
    printf '%s\n' "$parsed" >"$cache" 2>/dev/null || true
    # the same page's releases one by one, "X.Y.Z <t>" — the patch axis reads them (check_substrate)
    printf '%s\n' "$rels" | sort -t. -k1,1n -k2,2n -k3,3n >"${cache%.minors}.patches" 2>/dev/null || true
    printf '%s\n' "$now"
    printf '%s\n' "$parsed"; return 0
  fi
  if [ -s "$cache" ]; then
    # ⚠ >&2 on every log in THIS function: it prints its answer on stdout inside the caller's
    # command substitution, so an unredirected log line would become the answer's first line.
    log "substrate: $repo refresh failed — serving the cached answer from $(date -u -d "@$(stat -c %Y "$cache")" +%FT%TZ 2>/dev/null || echo unknown)" >&2
    stat -c %Y "$cache" 2>/dev/null || echo 0
    cat "$cache"; return 0
  fi
  log "substrate: $repo release list unreachable and nothing cached — no series for it" >&2
  return 1
}

# mgmt_x, NOT tool(): tool() merges stderr into stdout and would corrupt the JSON.
_substrate_curl() {
  mgmt_x curl -fsS --max-time 30 -H "Accept: application/vnd.github+json" \
    -H "X-GitHub-Api-Version: 2022-11-28" "$@" 2>/dev/null
}
_substrate_jq() { mgmt_x jq "$@"; }

# ── check: the box-applied ansible surfaces still parse, connect and match git (--check, no writes) ──
# Class 9 in docs/dependency-upgrades.md is the sharpest FU-097 gap and it is the ROUTER: a merged
# group_vars change sits until a human remembers. Running it in check mode makes this probe the
# router's drift belt too — and it catches the collection/httpx/API-credential regressions this
# repo has already been bitten by. Since ADR-152 step 2 (2026-10-26) the same check also runs every
# play of every `apply_ansible` group in policy/mgmt/plan-input.yaml (Matchbox first — one home for the
# play list, the applier's): the apply loop only looks when a span touches a group's paths, so a hand
# edit on the LXC or a shadowed change shows HERE, as `drift` on the group's host. One verdict over
# every recap (ansible_verdict, unchanged): a node/LXC that does not answer reads `unreachable`.
check_ansible() {
  skip_requested ansible && { skipped ansible requested "SKIP requested"; return; }
  local out="" rc=0 o r p ran=0 plays="" router=0 rcplays=""
  if [ -f "$REPO/scripts/opnsense-playbook.sh" ] && { [ -n "${OPN_API_KEY:-}" ] || [ -f "$HOME/.claude/homelab-keepass/homelab.kdbx" ]; }; then
    router=1
  fi
  # the apply_ansible groups' plays — over the play's own ssh key (PVE_SSH_KEY on the box, the jail's cache else)
  if [ -r "${PVE_SSH_KEY:-$HOME/.claude/homelab-pve-ssh/id_ed25519}" ]; then
    # ssh-connected groups only: a `runner:` row (the router) needs its interpreter + target and is the
    # opnsense-unbound check below plus the applier's own preflight
    plays="$(mgmt_x yq -r '.apply_ansible // {} | to_entries[] | select(.value.runner == null) | .value.plays[]' policy/mgmt/plan-input.yaml 2>/dev/null)" || plays=""
  fi
  # ansible-core as this checkout's devbox.lock pins it, read as data on the box (mgmt_lock_tool — the
  # applier's resolution, mgmt-ansible.sh) — for BOTH legs: the router's opnsense-playbook.sh takes the
  # resolved bin dir as OPN_ANSIBLE_BIN and never runs devbox (FU-305: a python bump's venv prompt red
  # this leg on every tick). The jail's devbox shell has it on PATH; the wrapper's devbox path stays its own.
  local apb=ansible-playbook abin=""
  if [ -n "${MGMT_BOX:-}" ] && { [ -n "$plays" ] || [ "$router" = 1 ]; }; then
    if abin="$(mgmt_lock_tool "$REPO" ansible ansible-playbook 'python3\.[0-9]+-ansible-core' 2>&1)"; then
      apb="$abin/bin/ansible-playbook"
    else
      out+="ERROR! ansible-core unresolvable from devbox.lock: $abin"$'\n'; rc=1; plays=""; router=0; ran=$((ran + 1))
    fi
  fi
  if [ "$router" = 1 ]; then
    o="$(if [ -n "$abin" ]; then export OPN_ANSIBLE_BIN="$abin/bin"; fi
         bash scripts/opnsense-playbook.sh ansible/opnsense-unbound.yml --check 2>&1)"; r=$?
    out+="$o"$'\n'; [ "$rc" = 0 ] && rc=$r; [ "$r" = 0 ] || rcplays+=" ansible/opnsense-unbound.yml=$r"; ran=$((ran + 1))
  fi
  while IFS= read -r p; do
    [ -n "$p" ] && [ -f "$REPO/$p" ] || continue
    # `timeout` execs a BINARY: mgmt_x (a shell function) goes FIRST and resolves `timeout` + the play
    # runner — `timeout 900 mgmt_x …` exited 127 on every play and red the belt (2026-10-26 22:02Z on)
    o="$(cd "$REPO" && ANSIBLE_CONFIG="$REPO/ansible/ansible.cfg" ANSIBLE_NOCOLOR=1 mgmt_x timeout 900 "$apb" "$p" --check 2>&1)"; r=$?
    out+="$o"$'\n'; [ "$rc" = 0 ] && rc=$r; [ "$r" = 0 ] || rcplays+=" $p=$r"; ran=$((ran + 1))
  done <<<"$plays"
  [ "$ran" -gt 0 ] || { skipped ansible no-input "no OPNsense credential and no ansible SSH key reachable"; return; }
  ansible_verdict "$rc" "$out" "${rcplays# }"
}

# The --check run's verdict, PER HOST from the recap — split out so mgmt-probe-test.sh can drive it
# with captured output. Since window 1 the `opnsense` group is the CARP pair's NODES, so one node
# being down must not read as "the router plumbing broke" (2026-10-02: opnsense-pve stopped, every
# tick FAILed `--check run failed` with no word on which host or why).
#   ⚠ `ansible-playbook --check` exits 0 even when tasks report `changed` — only a task ERROR is
#   non-zero. So the exit code alone says "the collection, the httpx interpreter and the API
#   credential work", NOT "the router matches git". The recap is where drift shows.
#   ⚠ AND the recap under-reports: `oxlorg.opnsense.raw` tasks with action:post (the Unbound
#   advanced-settings task and the reconfigure handler) return changed=False in check mode BY
#   CONSTRUCTION, so advanced-settings drift is invisible to --check no matter how it is parsed.
#   This check therefore covers the plumbing + the module-shaped tasks, not the whole router.
# A host counts as UNREACHABLE when the recap says so, or when every failure line it has is a
# connect error (the modules run `connection: local` and POST to the API, so a dead node is a
# task failure — "Got timeout calling …" / "Unable to connect …" — not ansible's unreachable=).
# Precedence when hosts disagree: failed (a node that answered and errored) > drift > unreachable.
# ⚠ An unreachable node FAILS the check — the box has no clean signal for "down by intent" (a
# tripped kill switch latches onboot 0 against tofu's on_boot = true, i.e. it is itself drift);
# that is an open design question in the PR that added this, not something to infer here.
ANSIBLE_CONNECT_RE='Got timeout calling|Unable to connect|Connection refused|No route to host|timed out|Name or service not known'
ansible_verdict() {
  local rc="$1" rcplays="${3:-}" clean recap host line counts ch un fl
  local unreach=() errored=() drifted=() answered=0
  clean="$(printf '%s' "$2" | sed -e 's/\x1b\[[0-9;]*m//g' -e 's/\r//g')"
  recap="$(printf '%s\n' "$clean" | awk '/PLAY RECAP/{f=1; next} f && / : ok=/')"
  if [ -z "$recap" ]; then
    # No recap = the play never ran (collection, interpreter, inventory, credential lookup).
    if [ "$rc" -ne 0 ]; then
      failed ansible failed "--check run failed before any host ran: $(printf '%s' "$clean" | tail -3 | tr '\n' ' ')"
    else
      failed ansible unparseable "--check exited 0 with no PLAY RECAP"
    fi
    return
  fi
  while IFS= read -r line; do
    host="$(printf '%s' "$line" | awk '{print $1}')"
    counts="$(printf '%s' "$line" | sed 's/^[^:]*://')"
    ch="$(printf '%s' "$counts" | sed -n 's/.*changed=\([0-9]*\).*/\1/p')"
    un="$(printf '%s' "$counts" | sed -n 's/.*unreachable=\([0-9]*\).*/\1/p')"
    fl="$(printf '%s' "$counts" | sed -n 's/.*failed=\([0-9]*\).*/\1/p')"
    if [ "${un:-0}" -gt 0 ]; then
      unreach+=("$host")
    elif [ "${fl:-0}" -gt 0 ]; then
      # the host's own failure lines: `failed: [host] …` (loop items) / `fatal: [host]: …`
      local mine
      mine="$(printf '%s\n' "$clean" | grep -E "^(failed|fatal): \[$host\]" || true)"
      if [ -n "$mine" ] && ! grep -vqE "$ANSIBLE_CONNECT_RE" <<< "$mine"; then
        unreach+=("$host")
      else
        errored+=("$host")
      fi
    else
      answered=$((answered + 1))
    fi
    [ "${ch:-0}" -gt 0 ] && drifted+=("$host=changed:$ch")
  done <<< "$recap"
  local tail=""
  [ ${#unreach[@]} -gt 0 ] && tail="; did not answer: ${unreach[*]}"
  if [ ${#errored[@]} -gt 0 ]; then
    failed ansible failed "task error on ${errored[*]}${tail}"
  elif [ ${#drifted[@]} -gt 0 ]; then
    failed ansible drift "DRIFT — ${drifted[*]}${tail}"
  elif [ ${#unreach[@]} -gt 0 ]; then
    failed ansible unreachable "${unreach[*]} did not answer (connect error/timeout); $answered host(s) checked clean"
  elif [ "$rc" -ne 0 ]; then
    failed ansible failed "--check exited $rc with a clean recap${rcplays:+ (rc≠0: $rcplays)}: $(printf '%s' "$clean" | tail -2 | tr '\n' ' ')"
  else
    passed ansible "--check: plumbing ok on $answered host(s), recap changed=0"
  fi
}

# ── check: the prometheus-operator CRDs match the running operator (ADR-151, gap G16) ───────────
# The ten `monitoring.coreos.com` CRDs are owned by `argocd/platform/prometheus-operator-crds.yaml`
# and the operator by the kube-prometheus-stack chart; Renovate moves the pair in one grouped PR,
# but nothing else asserts they AGREE — a CRD sync that failed, a chart major merged outside the
# group, or a revert of the stack pin alone (a lease revert never downgrades CRDs, ADR-150) all
# leave the operator running against a schema it did not ship. kube-state-metrics exports no CRD
# annotations, so this is a kubectl read: every CRD's `operator.prometheus.io/version` must equal
# the operator image tag (minus the `v`). Skew is a FAIL even when it "works" (additive schemas
# tolerate it for a while): the point is that the drift is named before the next crossing widens it.
check_kps_crds() {
  skip_requested kps-crds && { skipped kps-crds requested "SKIP requested"; return; }
  local kc="${KUBECONFIG:-$REPO/tofu/kubeconfig}"
  [ -f "$kc" ] || { skipped kps-crds no-input "no kubeconfig at $kc"; return; }
  local crds img
  crds="$(mgmt_x kubectl --kubeconfig "$kc" get crd -o json 2>&1)" || {
    failed kps-crds unreachable "kubectl get crd failed: $(printf '%s' "$crds" | tail -1 | cut -c1-160)"; return; }
  img="$(mgmt_x kubectl --kubeconfig "$kc" -n monitoring get deploy kube-prometheus-stack-operator \
          -o jsonpath='{.spec.template.spec.containers[0].image}' 2>&1)" || {
    failed kps-crds unreachable "operator Deployment unreadable: $(printf '%s' "$img" | tail -1 | cut -c1-160)"; return; }
  kps_crds_verdict "$crds" "$img"
}

# The verdict, split out so mgmt-probe-test.sh can drive it with captured JSON + an image ref.
#   $1 = `kubectl get crd -o json`   $2 = the operator container image (`…/prometheus-operator:v0.91.0`)
kps_crds_verdict() {
  local crds="$1" img="$2" want rows n skewed
  want="${img##*:}"; want="${want#v}"
  case "$want" in [0-9]*.[0-9]*.[0-9]*) ;; *) failed kps-crds unparseable "operator image tag unparseable: $img"; return ;; esac
  # one "<name> <version>" per monitoring.coreos.com CRD; a CRD without the annotation reads "-"
  rows="$(printf '%s' "$crds" | jq -r '.items[] | select(.spec.group == "monitoring.coreos.com")
           | "\(.metadata.name) \(.metadata.annotations["operator.prometheus.io/version"] // "-")"' 2>/dev/null)" || {
    failed kps-crds unparseable "CRD list is not the JSON shape expected"; return; }
  n="$(printf '%s\n' "$rows" | grep -c .)"
  [ "$n" -gt 0 ] || { failed kps-crds missing "no monitoring.coreos.com CRD on the cluster"; return; }
  skewed="$(printf '%s\n' "$rows" | awk -v w="$want" '$2 != w {printf "%s=%s ", $1, $2}')"
  if [ -z "$skewed" ]; then
    passed kps-crds "$n CRDs at operator $want (image $img)"
  else
    failed kps-crds skew "operator $want vs CRDs: ${skewed% }"
  fi
}

# ── check: router firmware currency (class 14, ADR-152 program step 1's belt) ────────────────────
# Each CARP node (ansible/router-nodes/inventory.yml) and the test VM (role `test`): is an update
# OFFERED, and since when? The router's own `firmware/check` is the authority (the official update
# path, docs/opnsense-test-vm.md) — and `GET core/firmware/status` is only that check's CACHED
# answer: a node nobody checked answers `status: none` + "requires to check for update first" (read
# 2026-11-17 on opnsense-pve), and the MASTER's answer was five weeks old. So THIS belt runs the
# check: `POST core/firmware/check` when the node's own `last_check` is older than FW_CHECK_INTERVAL
# (24 h) — config-neutral (no revision written) and ~3 s per the doc's table — at most once per
# FW_CHECK_RETRY per node (a failing mirror is not hammered every 15-min tick), and never while
# `GET core/firmware/running` says a firmware job is busy (an update in flight is not interrupted).
# FW_CHECK=0 = read-only (GETs only). It never calls update/upgrade — that is program step 4.
#
# Identity: the dedicated `firmware` API user (OPN_FIRMWARE_API_* in /var/lib/mgmt/env — the box
# holds the only copy; the jail falls back to the wallet's opnsense-firmware-api-*), never
# `automation`: OPNsense has ONE ACL for the whole firmware API (`page-system-firmware-manualupdate`,
# installs included), so the identity every play runs as stays unable to install packages (the
# ruling beside opnsense_api_users in ansible/group_vars/opnsense.yml). The test VM reads with its
# own OPN_TESTVM_API_* pair. Curl reads a pair from a 0600 config file, never argv.
#
# ⚠ It REPORTS, it never FAILS the probe (the check_substrate rule): an update offered is a normal
# state between windows; "too long" is MgmtRouterFirmwareBehind's, "no reading" is
# MgmtRouterFirmwareUnread's (argocd/resources/mgmt-metrics/router-firmware.yaml). An unreadable node
# publishes read_ok 0 and NO currency series — never a false "current".
#
# The same loop reads each router's ROOT FILESYSTEM (2026-11-21, docs/incidents/2026-11-20-nx-02-boot-
# disk.md: opnsense-nx02's 8 GB disk filled with 30 days of logs, Unbound could not start after a cold
# boot, and nothing alerted): `GET diagnostics/system/system_disk` (the dashboard Disk widget's
# endpoint — df's `/` row in bytes), as the same identity: its ACL is `page-system-login-logout`
# ("Lobby: Dashboard", read-only widgets), granted to the `firmware` user beside its one firmware
# privilege. → mgmt_router_disk_{read_ok,size_bytes,avail_bytes}; MgmtRouterDiskLow /
# MgmtRouterDiskUnread in argocd/resources/mgmt-metrics/router-disk.yaml. Reports, never fails.
declare -a FIRMWARE=()   # "<node> <role> <read_ok> <available|-> <reboot|-> <last_check|-> <offered_since|-> <version|-> <offered|->"
declare -a DISK=()       # "<node> <role> <read_ok> <size_bytes|-> <avail_bytes|->"
FW_CHECK="${FW_CHECK:-1}"
FW_CHECK_INTERVAL="${FW_CHECK_INTERVAL:-86400}"   # 24 h: an update is days-scale, the alert 7 d
FW_CHECK_RETRY="${FW_CHECK_RETRY:-3600}"          # one attempt per node per hour at most
FW_TEST_HOST="${FW_TEST_HOST:-192.168.2.67}"
# Poll bounds: mgmt-belt is a oneshot with TimeoutStartSec=30m (mgmt/nixos/hosts/mgmt) shared with
# tofu plans + ansible --check; each curl is capped at 30 s, so a bound overruns by one call at most.
FW_CHECK_NODE_SECS="${FW_CHECK_NODE_SECS:-90}"     # one node's check poll
FW_CHECK_TOTAL_SECS="${FW_CHECK_TOTAL_SECS:-180}"  # every check this tick, all nodes together      # test VM 9110 (mgmt-router-verdict.sh's OPN_TEST_HOST)
check_firmware() {
  skip_requested firmware && { skipped firmware requested "SKIP requested"; return; }
  local inv="$REPO/ansible/router-nodes/inventory.yml" nodes
  [ -f "$inv" ] || { failed firmware missing "no $inv"; return; }
  nodes="$(mgmt_x yq -r '.all.children.opnsense.hosts | to_entries[] | "\(.key) \(.value.ansible_host)"' "$inv" 2>/dev/null)" || nodes=""
  [ -n "$nodes" ] || { failed firmware missing "no router node in $inv"; return; }

  local cdir; cdir="$(fw_cache_dir)" || cdir=""
  local cfg_prod cfg_test
  cfg_prod="$(fw_curl_config OPN_FIRMWARE_API_KEY OPN_FIRMWARE_API_SECRET opnsense-firmware-api)"
  cfg_test="$(fw_curl_config OPN_TESTVM_API_KEY OPN_TESTVM_API_SECRET opnsense-test-api)"
  if [ ! -s "$cfg_prod" ]; then
    rm -f "$cfg_prod" "$cfg_test"
    skipped firmware no-input "no OPNsense firmware pair (OPN_FIRMWARE_API_* or the wallet's opnsense-firmware-api-*)"; return
  fi

  local name host n=0 ok=0 behind=0 detail=""
  FW_CHECK_T0="$SECONDS"
  while read -r name host; do
    [ -n "$name" ] && [ -n "$host" ] || continue
    fw_node "$name" node "$host" "$cfg_prod" "$cdir"; n=$((n + 1))
  done <<< "$nodes"
  if [ -s "$cfg_test" ]; then fw_node opnsense-test test "$FW_TEST_HOST" "$cfg_test" "$cdir"; n=$((n + 1)); fi
  rm -f "$cfg_prod" "$cfg_test"
  local row f
  for row in "${FIRMWARE[@]}"; do
    read -r -a f <<< "$row"
    if [ "${f[2]}" = 1 ]; then ok=$((ok + 1)); [ "${f[3]}" = 1 ] && { behind=$((behind + 1)); detail="$detail, ${f[0]} ${f[7]} → ${f[8]}"; }
    else detail="$detail, ${f[0]} unread"; fi
  done
  if [ "$ok" -eq 0 ]; then
    skipped firmware unreachable "no router answered a firmware reading ($n tried${detail})"
    return
  fi
  local dok=0
  for row in "${DISK[@]}"; do
    read -r -a f <<< "$row"
    if [ "${f[2]}" = 1 ]; then dok=$((dok + 1)); detail="$detail, ${f[0]} disk $(( (f[3] - f[4]) * 100 / f[3] ))% used"
    else detail="$detail, ${f[0]} disk unread"; fi
  done
  passed firmware "$ok/$n read, $behind with an update offered, $dok/$n disks read${detail}"
}

# fw_node <name> <role> <host> <curl-config> <cache-dir> — read one router, check if stale, append a row.
fw_node() {
  local name="$1" role="$2" host="$3" cfg="$4" cdir="$5" body now lc attempt="" st seed=""
  now="${FW_NOW:-$(date -u +%s)}"
  body="$(_fw_curl "$cfg" GET "https://$host/api/core/firmware/status")" || body=""
  lc="$(fw_last_check "$body")"
  # The PRE-check reading's own proof of age: an offer it already carried at its last_check is at
  # least that old — kept before the check below replaces the reading with a fresh last_check.
  case "$(fw_json_status "$body")" in update|upgrade) seed="$lc" ;; esac
  if [ "$FW_CHECK" = 1 ] && [ -n "$body" ] && { [ -z "$lc" ] || [ $((now - lc)) -ge "$FW_CHECK_INTERVAL" ]; }; then
    [ -n "$cdir" ] && attempt="$cdir/firmware-check.$name"
    if [ -n "$attempt" ] && [ -f "$attempt" ] && [ $((now - $(cat "$attempt" 2>/dev/null || echo 0))) -lt "$FW_CHECK_RETRY" ]; then
      log "firmware: $name reading is stale but a check was attempted < ${FW_CHECK_RETRY}s ago — not retrying yet"
    elif [ $((SECONDS - ${FW_CHECK_T0:-$SECONDS})) -ge "$FW_CHECK_TOTAL_SECS" ]; then
      log "firmware: $name reading is stale but this tick's check budget (${FW_CHECK_TOTAL_SECS}s) is spent — next tick"
    elif st="$(_fw_curl "$cfg" GET "https://$host/api/core/firmware/running")" && fw_json_status "$st" | grep -qx ready; then
      [ -n "$attempt" ] && printf '%s\n' "$now" >"$attempt" 2>/dev/null
      log "firmware: $name last_check ${lc:-never} — POST core/firmware/check"
      if _fw_curl "$cfg" POST "https://$host/api/core/firmware/check" >/dev/null; then
        local i=0 t0="$SECONDS"
        # bounded per node AND per tick (FW_CHECK_NODE_SECS / FW_CHECK_TOTAL_SECS): a slow mirror
        # must not push the belt toward mgmt-belt's TimeoutStartSec
        while [ "$i" -lt "${FW_CHECK_POLLS:-30}" ] && [ $((SECONDS - t0)) -lt "$FW_CHECK_NODE_SECS" ] \
              && [ $((SECONDS - ${FW_CHECK_T0:-$SECONDS})) -lt "$FW_CHECK_TOTAL_SECS" ]; do
          sleep "${FW_CHECK_POLL_SLEEP:-3}"
          st="$(_fw_curl "$cfg" GET "https://$host/api/core/firmware/upgradestatus")" || st=""
          [ "$(fw_json_status "$st")" = running ] || break
          i=$((i + 1))
        done
        body="$(_fw_curl "$cfg" GET "https://$host/api/core/firmware/status")" || body=""
        lc="$(fw_last_check "$body")"
      else
        log "firmware: $name refused or failed the check POST — keeping the cached reading"
      fi
    else
      log "firmware: $name firmware job busy or unreadable (running: $(fw_json_status "${st:-}")) — no check this tick"
    fi
  fi
  fw_row "$name" "$role" "$body" "$lc" "$cdir" "$now" "$seed"
  disk_row "$name" "$role" "$(_fw_curl "$cfg" GET "https://$host/api/diagnostics/system/system_disk")"
}

# disk_row <name> <role> <system_disk-json> — the root filesystem's row. The body is df's
# (`{"devices":[{"mountpoint":"/","total_bytes":…,"available_bytes":…},…]}`, OPNsense
# scripts/system/disk_info.py); available_bytes is what is left OUTSIDE UFS's minfree reserve, so it
# goes NEGATIVE on a filesystem past 100 % (opnsense-nx02, 108 %, 2026-11-21) — kept signed. Anything
# else (no answer, a 403 body, no `/` row, a non-integer) is read_ok 0 with no size/avail series.
disk_row() {
  local name="$1" role="$2" body="$3" size="" avail=""
  read -r size avail < <(printf '%s' "$body" | _substrate_jq -r \
      '[.devices[]? | select(.mountpoint == "/")][0] // {} | "\(.total_bytes // "-") \(.available_bytes // "-")"' 2>/dev/null) || true
  case "${size:-}" in ''|*[!0-9]*) size="" ;; esac
  case "${avail#-}" in ''|*[!0-9]*) avail="" ;; esac
  if [ -z "$size" ] || [ "$size" -le 0 ] || [ -z "$avail" ]; then
    DISK+=("$name $role 0 - -")
    log "disk: $name no usable reading (system_disk: $( [ -n "$body" ] && printf '%s' "${body:0:200}" || printf 'no answer or an HTTP error — 403 = the identity lacks page-system-login-logout'))"
    return
  fi
  DISK+=("$name $role 1 $size $avail")
}

# fw_row <name> <role> <status-json> <last_check-epoch|""> <cache-dir> <now> [<pre-check offer epoch>] — the verdict for one
# reading, split out so mgmt-probe-test.sh drives it with captured JSON. A reading COUNTS only with a
# parseable last_check and a status the official path names (none/update/upgrade) — anything else
# (no answer, 401/403 JSON, "requires to check first", a check that ended in error) is read_ok 0.
# offered_since = when this belt first saw the offer, kept box-side and seeded with the router's own
# last_check (a reading that already said "update" at its check proves the offer that old).
fw_row() {
  local name="$1" role="$2" body="$3" lc="$4" cdir="$5" now="$6" seed="${7:-}" st ver offered reboot avail since="-" sf=""
  st="$(fw_json_status "$body")"
  [ -n "$cdir" ] && sf="$cdir/firmware-offered.$name"
  if [ -z "$lc" ] || ! case "$st" in none|update|upgrade) true ;; *) false ;; esac; then
    FIRMWARE+=("$name $role 0 - - - - - -")
    log "firmware: $name no usable reading (status '${st:-no answer or an HTTP error — 403 = not the firmware user key, or that user lacks page-system-firmware-manualupdate}')"
    return
  fi
  ver="$(printf '%s' "$body" | _substrate_jq -r '.product.product_version // .product_version // "-"' 2>/dev/null | fw_label)"
  offered="$(printf '%s' "$body" | _substrate_jq -r '
      if .status == "upgrade" then (.upgrade_major_version // "-")
      else ([.upgrade_packages[]? | select(.name == "opnsense") | .new_version][0] // "-") end' 2>/dev/null | fw_label)"
  reboot="$(printf '%s' "$body" | _substrate_jq -r '(if .status == "upgrade" then .upgrade_needs_reboot else .needs_reboot end) // "0" | tostring' 2>/dev/null)"
  case "$reboot" in 1) ;; *) reboot=0 ;; esac
  avail=0
  case "$st" in update|upgrade) avail=1 ;; esac
  if [ "$avail" = 1 ]; then
    since="$lc"
    case "$seed" in ''|*[!0-9]*) ;; *) [ "$seed" -lt "$since" ] && since="$seed" ;; esac
    if [ -n "$sf" ] && [ -s "$sf" ]; then
      local prev; prev="$(cat "$sf" 2>/dev/null)"
      case "$prev" in ''|*[!0-9]*) ;; *) [ "$prev" -lt "$since" ] && since="$prev" ;; esac
    fi
    [ -n "$sf" ] && printf '%s\n' "$since" >"$sf" 2>/dev/null
  else
    reboot=0; offered="-"
    [ -n "$sf" ] && rm -f "$sf"
  fi
  FIRMWARE+=("$name $role 1 $avail $reboot $lc $since ${ver:--} ${offered:--}")
}

# The router's `last_check` ("Sun Oct 11 20:41:27 EEST 2026") as epoch seconds; nothing when absent.
fw_last_check() {
  local s
  s="$(printf '%s' "$1" | _substrate_jq -r '.last_check // .product.product_check.last_check // empty' 2>/dev/null)" || s=""
  [ -n "$s" ] && [ "$s" != null ] || return 0
  date -u -d "$s" +%s 2>/dev/null || true
}
fw_json_status() { printf '%s' "$1" | tr -d '\000-\037' | _substrate_jq -r '.status // empty | tostring' 2>/dev/null || true; }
fw_label() { tr -cd 'A-Za-z0-9._-' | cut -c1-40; }

fw_cache_dir() {
  local d="${MGMT_CACHE_DIR:-/var/lib/mgmt/cache}"
  mkdir -p "$d" 2>/dev/null && [ -w "$d" ] && { printf '%s' "$d"; return 0; }
  d="${TMPDIR:-/tmp}/mgmt-firmware-cache"
  mkdir -p "$d" 2>/dev/null && { printf '%s' "$d"; return 0; }
  return 1
}

# fw_curl_config <KEY-var> <SECRET-var> <wallet-entry-stem> → a 0600 curl config path (empty file =
# no pair). The env wins (the box's /var/lib/mgmt/env); the jail falls back to the wallet, as
# scripts/opnsense-playbook.sh does. The secret never reaches argv.
fw_curl_config() {
  local f k="${!1:-}" s="${!2:-}" db="$HOME/.claude/homelab-keepass/homelab.kdbx"
  f="$(umask 077; mktemp "${TMPDIR:-/tmp}/mgmt-fw.XXXXXX")" || return 0
  if [ -z "$k" ] || [ -z "$s" ]; then
    if [ -z "${MGMT_BOX:-}" ] && [ -f "$db" ]; then
      k="$(fw_wallet "$3-key")"; s="$(fw_wallet "$3-secret")"
    fi
  fi
  [ -n "$k" ] && [ -n "$s" ] && printf 'user = "%s:%s"\n' "$k" "$s" >"$f"
  printf '%s' "$f"
}
fw_wallet() { mgmt_x keepassxc-cli show -q --no-password -k "$HOME/.claude/homelab-keepass/homelab.keyx" -a Password "$HOME/.claude/homelab-keepass/homelab.kdbx" "$1" 2>/dev/null; }

# _fw_curl <config> <GET|POST> <url> — the one network seam (the test stubs it). Self-signed router
# certs (the LAN API, as opnsense-playbook.sh's plays use it); a non-2xx is a failure, not a body.
_fw_curl() {
  local post_args=()
  [ "$2" = POST ] && post_args=(-X POST -H 'Content-Type: application/json' -d '{}')
  mgmt_x curl -fsSk --max-time 30 -K "$1" "${post_args[@]}" "$3" 2>/dev/null
}

# ── check: every credential the box holds is readable ────────────────────────────────────────────
# A rotation that half-landed locks the box out of its own job. Read, never print.
check_creds() {
  skip_requested creds && { skipped creds requested "SKIP requested"; return; }
  local missing=() f
  for f in "${KUBECONFIG:-$REPO/tofu/kubeconfig}" "${TALOSCONFIG:-$REPO/tofu/talosconfig}"; do
    [ -s "$f" ] || missing+=("$f")
  done
  if [ ${#missing[@]} -eq 0 ]; then
    passed creds "kubeconfig + talosconfig readable"
  else
    skipped creds no-input "not provisioned yet: ${missing[*]}"
  fi
}

# ══ MODE=gate — box-local, unskippable, the only checks a reboot may be based on ═══════════════
# Each of these tests something whose loss cannot be recovered without carrying a USB stick to the
# box. None may skip: on the box every input exists.

gate_sshd() {
  local out
  out="$(ss -ltnH 2>/dev/null || true)"
  if printf '%s' "$out" | awk '{print $4}' | grep -cE '(^|:)22$' >/dev/null; then
    passed gate:sshd "listening on 22"
  else
    failed gate:sshd failed "nothing listening on 22 — an update that breaks sshd is unrecoverable here"
  fi
}

gate_keys() {
  # NixOS writes declared keys to /etc/ssh/authorized_keys.d/<user>, NOT ~/.ssh/authorized_keys
  # (found by the first live gate run, 2026-09-13: "locked out" on a box with two working keys).
  # Both locations count; sshd reads both.
  local n=0 f
  for f in /etc/ssh/authorized_keys.d/root /root/.ssh/authorized_keys; do
    [ -s "$f" ] || continue
    n=$((n + $(ssh-keygen -lf "$f" 2>/dev/null | grep -c . || true)))
  done
  if [ "$n" -ge 1 ]; then
    passed gate:keys "$n authorized key(s) parse"
  else
    failed gate:keys missing "no parseable authorized key — locked out"
  fi
}

gate_network() {
  local gw
  gw="$(ip route show default 2>/dev/null | awk '/default/{print $3; exit}')"
  if [ -z "$gw" ]; then
    failed gate:network missing "no default route"
  elif ping -c1 -W2 "$gw" >/dev/null 2>&1; then
    passed gate:network "gateway $gw reachable"
  else
    failed gate:network unreachable "gateway $gw unreachable"
  fi
}

gate_systemd() {
  local st
  st="$(systemctl is-system-running 2>/dev/null || true)"
  case "$st" in
    running|starting) passed gate:systemd "$st" ;;
    *)                failed gate:systemd failed "system state '$st'" ;;
  esac
}

gate_store() {
  # "Can a future update or repair still land?" — NOT `[ -w /nix/store ]`: on NixOS the store is a
  # read-only bind mount by design (the daemon writes through its own remount), so that test fails
  # on every healthy box (first live gate run, 2026-09-13). The real properties: the daemon answers,
  # and the store's filesystem has headroom (default.nix sets nix.settings.min-free = 5 GiB).
  if [ ! -d /nix/store ]; then
    passed gate:store "no store (jail)"; return
  fi
  if ! nix --extra-experimental-features nix-command store info >/dev/null 2>&1; then
    failed gate:store failed "nix daemon does not answer"; return
  fi
  local free_kb
  free_kb="$(df -Pk /nix/store 2>/dev/null | awk 'NR==2{print $4}')"
  if [ -n "$free_kb" ] && [ "$free_kb" -lt $((5 * 1024 * 1024)) ]; then
    failed gate:store failed "only $((free_kb / 1024)) MiB free on the store — below min-free, no update can build"
  else
    passed gate:store "daemon answers, $((${free_kb:-0} / 1024 / 1024)) GiB free"
  fi
}

# NODE_DRIFT_OUT: the diff's verdicts as data, for a caller that is not Prometheus (mgmt-sentinel.sh)
dump_drift() {
  [ -n "${NODE_DRIFT_OUT:-}" ] || return 0
  local d
  { for d in "${DRIFT[@]:-}";    do [ -n "$d" ] && printf '%s\tdrift\n' "$d"; done
    for d in "${DRIFT_OK[@]:-}"; do [ -n "$d" ] && printf '%s\tok\n' "$d"; done; } >"$NODE_DRIFT_OUT" || true
}

# ── publish ─────────────────────────────────────────────────────────────────────────────────────
# Same shape as the Garage write probe: the verdict AND a last-run timestamp, so a staleness alert
# catches "the box is wedged" and not only "the box says no". TRANSPORT (FU-252, ruled 2026-09-21):
# node_exporter's textfile collector on the box, scraped by the cluster Prometheus as the static
# job `mgmt-node` (argocd/resources/mgmt-metrics/) — the same one mgmt-apply.sh writes through.
# One file PER MODE with a `mode` label, so the gate and the belt never overwrite each other.
TEXTDIR="${MGMT_TEXTFILE_DIR:-/var/lib/node-exporter-textfile}"
publish() {
  local ts; ts="$(date -u +%s)"
  if [ "$DRY_RUN" = "1" ] || [ ! -d "$TEXTDIR" ]; then
    log "not publishing (DRY_RUN=$DRY_RUN, textfile dir $TEXTDIR $([ -d "$TEXTDIR" ] && echo present || echo absent))"
    return 0
  fi
  local m="mode=\"$MODE\"" body=""
  body+="# HELP mgmt_probe_last_run_timestamp Unix time the probe last finished (any verdict)."$'\n'
  body+="# TYPE mgmt_probe_last_run_timestamp gauge"$'\n'
  body+="mgmt_probe_last_run_timestamp{$m} $ts"$'\n'
  body+="# HELP mgmt_probe_checks Checks by result in the last run."$'\n'
  body+="# TYPE mgmt_probe_checks gauge"$'\n'
  body+="mgmt_probe_checks{$m,result=\"pass\"} $PASS"$'\n'
  body+="mgmt_probe_checks{$m,result=\"fail\"} $FAIL"$'\n'
  body+="mgmt_probe_checks{$m,result=\"skip\"} $SKIPPED"$'\n'
  body+="# HELP mgmt_probe_check 1 per check of the last run, labelled with its status and a bounded reason word."$'\n'
  body+="# TYPE mgmt_probe_check gauge"$'\n'
  local r name status reason
  for r in "${RESULTS[@]}"; do
    read -r name status reason <<< "$r"
    body+="mgmt_probe_check{$m,check=\"$name\",status=\"$status\",reason=\"$reason\"} 1"$'\n'
  done
  # One series per (node, axis), both states present: a 0 is a positive statement that the node
  # was checked and matched, which "no series" cannot make.
  if [ ${#DRIFT[@]} -gt 0 ] || [ ${#DRIFT_OK[@]} -gt 0 ]; then
    body+="# HELP mgmt_node_drift 1 = declared and live disagree on this axis, 0 = checked and matched (FU-235)."$'\n'
    body+="# TYPE mgmt_node_drift gauge"$'\n'
    local d
    for d in "${DRIFT[@]:-}";    do [ -n "$d" ] && body+="mgmt_node_drift{node=\"${d% *}\",axis=\"${d##* }\"} 1"$'\n'; done
    for d in "${DRIFT_OK[@]:-}"; do [ -n "$d" ] && body+="mgmt_node_drift{node=\"${d% *}\",axis=\"${d##* }\"} 0"$'\n'; done
  fi
  # The reads behind the axes that publish nothing when their read fails. Both states present, as
  # above: 0 says the read worked, so MgmtNodeReadFailing never reads "no series" as healthy.
  if [ ${#READ_FAILED[@]} -gt 0 ] || [ ${#READ_OK[@]} -gt 0 ]; then
    body+="# HELP mgmt_node_read_failed 1 = the box's per-node Talos read behind this axis failed this run (the axis publishes no mgmt_node_drift then), 0 = it was read."$'\n'
    body+="# TYPE mgmt_node_read_failed gauge"$'\n'
    local rf
    for rf in "${READ_FAILED[@]:-}"; do [ -n "$rf" ] && body+="mgmt_node_read_failed{node=\"${rf% *}\",axis=\"${rf##* }\"} 1"$'\n'; done
    for rf in "${READ_OK[@]:-}";     do [ -n "$rf" ] && body+="mgmt_node_read_failed{node=\"${rf% *}\",axis=\"${rf##* }\"} 0"$'\n'; done
  fi
  # The runner seed the main state declares, one series per runner VM (check_seeds). No series
  # when the state was unreadable — MgmtRunnerSeedDrift then has no declared side and stays silent.
  if [ ${#SEEDS[@]} -gt 0 ]; then
    body+="# HELP mgmt_runner_seed_declared_info 1 per runner VM: sha256 of the cloud-init snippet the main tofu state holds for it."$'\n'
    body+="# TYPE mgmt_runner_seed_declared_info gauge"$'\n'
    local srow svm ssha
    for srow in "${SEEDS[@]}"; do
      read -r svm ssha <<< "$srow"
      body+="mgmt_runner_seed_declared_info{vm=\"$svm\",sha256=\"$ssha\"} 1"$'\n'
    done
  fi
  # FU-254 — the substrate-currency gauges. Same rule as mgmt_node_drift: a 0 is a POSITIVE
  # statement ("compared, and current" / "compared, and supported"), which "no series" cannot make,
  # so every component that was actually compared publishes the first three; a component whose
  # upstream answer could not be obtained publishes none. The fourth
  # (mgmt_substrate_newer_minor_released_timestamp_seconds) exists ONLY for a component that is
  # behind AND whose next minor's first-release time is known — absent, never 0, otherwise.
  if [ ${#SUBSTRATE[@]} -gt 0 ]; then
    body+="# HELP mgmt_substrate_minors_behind Upstream MINOR releases newer than the declared version (0 = current)."$'\n'
    body+="# TYPE mgmt_substrate_minors_behind gauge"$'\n'
    local srow scomp sbehind ssup sfetched snewer snclose spb spn spclose _srest snewer_head=0 shead
    for srow in "${SUBSTRATE[@]}"; do
      read -r scomp sbehind ssup sfetched snewer _srest <<< "$srow"
      body+="mgmt_substrate_minors_behind{component=\"$scomp\"} $sbehind"$'\n'
    done
    body+="# HELP mgmt_substrate_supported 1 = the declared minor is inside the project's support window, 0 = EOL."$'\n'
    body+="# TYPE mgmt_substrate_supported gauge"$'\n'
    for srow in "${SUBSTRATE[@]}"; do
      read -r scomp sbehind ssup sfetched snewer _srest <<< "$srow"
      body+="mgmt_substrate_supported{component=\"$scomp\"} $ssup"$'\n'
    done
    body+="# HELP mgmt_substrate_upstream_fetched_timestamp_seconds Unix time the cached upstream release list was fetched."$'\n'
    body+="# TYPE mgmt_substrate_upstream_fetched_timestamp_seconds gauge"$'\n'
    for srow in "${SUBSTRATE[@]}"; do
      read -r scomp sbehind ssup sfetched snewer _srest <<< "$srow"
      body+="mgmt_substrate_upstream_fetched_timestamp_seconds{component=\"$scomp\"} $sfetched"$'\n'
    done
    for srow in "${SUBSTRATE[@]}"; do
      read -r scomp sbehind ssup sfetched snewer _srest <<< "$srow"
      case "${snewer:-}" in ""|*[!0-9]*) continue ;; esac
      if [ "$snewer_head" -eq 0 ]; then
        snewer_head=1
        body+="# HELP mgmt_substrate_newer_minor_released_timestamp_seconds Unix time of the first release of the oldest upstream minor newer than the declared one (absent = current, or unknown)."$'\n'
        body+="# TYPE mgmt_substrate_newer_minor_released_timestamp_seconds gauge"$'\n'
      fi
      body+="mgmt_substrate_newer_minor_released_timestamp_seconds{component=\"$scomp\"} $snewer"$'\n'
    done
    # ADR-180 — the window clock and the patch axis (check_substrate's header). Each exists only for
    # a component where it is KNOWN: absent, never 0, otherwise — except the patch count, where 0 is
    # the positive statement "compared, and no newer patch of our minor".
    shead=0
    for srow in "${SUBSTRATE[@]}"; do
      read -r scomp sbehind ssup sfetched snewer snclose spb spn spclose _srest <<< "$srow"
      case "${snclose:-}" in ""|*[!0-9]*) continue ;; esac
      [ "$shead" = 1 ] || { shead=1
        body+="# HELP mgmt_substrate_newer_minor_window_close_timestamp_seconds Unix time the first substrate window that could have taken the newer minor closed: the first one opening at least 7 days after its release (absent = current, or unknown)."$'\n'
        body+="# TYPE mgmt_substrate_newer_minor_window_close_timestamp_seconds gauge"$'\n'; }
      body+="mgmt_substrate_newer_minor_window_close_timestamp_seconds{component=\"$scomp\"} $snclose"$'\n'
    done
    shead=0
    for srow in "${SUBSTRATE[@]}"; do
      read -r scomp sbehind ssup sfetched snewer snclose spb spn spclose _srest <<< "$srow"
      case "${spb:-}" in ""|*[!0-9]*) continue ;; esac
      [ "$shead" = 1 ] || { shead=1
        body+="# HELP mgmt_substrate_patches_behind Upstream PATCH releases of the declared minor newer than the declared version (0 = on its newest patch; absent = not compared)."$'\n'
        body+="# TYPE mgmt_substrate_patches_behind gauge"$'\n'; }
      body+="mgmt_substrate_patches_behind{component=\"$scomp\"} $spb"$'\n'
    done
    shead=0
    for srow in "${SUBSTRATE[@]}"; do
      read -r scomp sbehind ssup sfetched snewer snclose spb spn spclose _srest <<< "$srow"
      case "${spn:-}" in ""|*[!0-9]*) continue ;; esac
      [ "$shead" = 1 ] || { shead=1
        body+="# HELP mgmt_substrate_newer_patch_released_timestamp_seconds Unix time of the release of the oldest upstream patch of the declared minor newer than the declared version (absent = none, or unknown)."$'\n'
        body+="# TYPE mgmt_substrate_newer_patch_released_timestamp_seconds gauge"$'\n'; }
      body+="mgmt_substrate_newer_patch_released_timestamp_seconds{component=\"$scomp\"} $spn"$'\n'
    done
    shead=0
    for srow in "${SUBSTRATE[@]}"; do
      read -r scomp sbehind ssup sfetched snewer snclose spb spn spclose _srest <<< "$srow"
      case "${spclose:-}" in ""|*[!0-9]*) continue ;; esac
      [ "$shead" = 1 ] || { shead=1
        body+="# HELP mgmt_substrate_newer_patch_window_close_timestamp_seconds Unix time the first substrate window that could have taken that patch closed (absent = none, or unknown)."$'\n'
        body+="# TYPE mgmt_substrate_newer_patch_window_close_timestamp_seconds gauge"$'\n'; }
      body+="mgmt_substrate_newer_patch_window_close_timestamp_seconds{component=\"$scomp\"} $spclose"$'\n'
    done
  fi
  # Class 14 — the router firmware currency gauges (check_firmware). read_ok is published for every
  # router tried (0 = no usable reading, the MgmtRouterFirmwareUnread input); the currency series
  # only for a reading that counts — an unread node is its own state, never "current".
  if [ ${#FIRMWARE[@]} -gt 0 ]; then
    local frow fw fl freadable=0
    for frow in "${FIRMWARE[@]}"; do read -r -a fw <<< "$frow"; [ "${fw[2]}" = 1 ] && freadable=1; done
    body+="# HELP mgmt_router_firmware_read_ok 1 = the router answered firmware/status with a check result the official path names, 0 = no usable reading."$'\n'
    body+="# TYPE mgmt_router_firmware_read_ok gauge"$'\n'
    for frow in "${FIRMWARE[@]}"; do read -r -a fw <<< "$frow"; body+="mgmt_router_firmware_read_ok{node=\"${fw[0]}\",role=\"${fw[1]}\"} ${fw[2]}"$'\n'; done
    if [ "$freadable" = 1 ]; then
    body+="# HELP mgmt_router_firmware_info 1 per readable router: the running product version and the opnsense build its last check offered (- = none)."$'\n'
    body+="# TYPE mgmt_router_firmware_info gauge"$'\n'
    for frow in "${FIRMWARE[@]}"; do read -r -a fw <<< "$frow"; [ "${fw[2]}" = 1 ] || continue
      body+="mgmt_router_firmware_info{node=\"${fw[0]}\",role=\"${fw[1]}\",version=\"${fw[7]}\",offered=\"${fw[8]}\"} 1"$'\n'; done
    body+="# HELP mgmt_router_firmware_update_available 1 = the router's last firmware/check offers an update or upgrade, 0 = checked and current."$'\n'
    body+="# TYPE mgmt_router_firmware_update_available gauge"$'\n'
    for frow in "${FIRMWARE[@]}"; do read -r -a fw <<< "$frow"; [ "${fw[2]}" = 1 ] || continue
      body+="mgmt_router_firmware_update_available{node=\"${fw[0]}\",role=\"${fw[1]}\"} ${fw[3]}"$'\n'; done
    body+="# HELP mgmt_router_firmware_update_needs_reboot 1 = the offered update requires a reboot (OPNsense needs_reboot), 0 = it does not or none is offered."$'\n'
    body+="# TYPE mgmt_router_firmware_update_needs_reboot gauge"$'\n'
    for frow in "${FIRMWARE[@]}"; do read -r -a fw <<< "$frow"; [ "${fw[2]}" = 1 ] || continue
      body+="mgmt_router_firmware_update_needs_reboot{node=\"${fw[0]}\",role=\"${fw[1]}\"} ${fw[4]}"$'\n'; done
    body+="# HELP mgmt_router_firmware_last_check_timestamp_seconds Unix time of the router's own last successful firmware/check."$'\n'
    body+="# TYPE mgmt_router_firmware_last_check_timestamp_seconds gauge"$'\n'
    for frow in "${FIRMWARE[@]}"; do read -r -a fw <<< "$frow"; [ "${fw[2]}" = 1 ] || continue
      body+="mgmt_router_firmware_last_check_timestamp_seconds{node=\"${fw[0]}\",role=\"${fw[1]}\"} ${fw[5]}"$'\n'; done
    fi
    fl=""
    for frow in "${FIRMWARE[@]}"; do read -r -a fw <<< "$frow"; [ "${fw[2]}" = 1 ] && [ "${fw[3]}" = 1 ] || continue
      fl+="mgmt_router_firmware_update_offered_since_timestamp_seconds{node=\"${fw[0]}\",role=\"${fw[1]}\"} ${fw[6]}"$'\n'; done
    if [ -n "$fl" ]; then
      body+="# HELP mgmt_router_firmware_update_offered_since_timestamp_seconds Unix time the offered update was first seen (box-kept, seeded by the router's last_check)."$'\n'
      body+="# TYPE mgmt_router_firmware_update_offered_since_timestamp_seconds gauge"$'\n'
      body+="$fl"
    fi
  fi
  # The router root-filesystem gauges (check_firmware's disk_row): read_ok for every router tried;
  # size/avail only for a reading that counts — an unread node is its own state, never "has room".
  if [ ${#DISK[@]} -gt 0 ]; then
    local drow dk
    body+="# HELP mgmt_router_disk_read_ok 1 = the router answered diagnostics/system/system_disk with a / row, 0 = no usable reading."$'\n'
    body+="# TYPE mgmt_router_disk_read_ok gauge"$'\n'
    for drow in "${DISK[@]}"; do read -r -a dk <<< "$drow"; body+="mgmt_router_disk_read_ok{node=\"${dk[0]}\",role=\"${dk[1]}\"} ${dk[2]}"$'\n'; done
    body+="# HELP mgmt_router_disk_size_bytes The router's root filesystem size (df total)."$'\n'
    body+="# TYPE mgmt_router_disk_size_bytes gauge"$'\n'
    for drow in "${DISK[@]}"; do read -r -a dk <<< "$drow"; [ "${dk[2]}" = 1 ] || continue
      body+="mgmt_router_disk_size_bytes{node=\"${dk[0]}\",role=\"${dk[1]}\"} ${dk[3]}"$'\n'; done
    body+="# HELP mgmt_router_disk_avail_bytes The router's root filesystem space available outside the UFS reserve (df avail; negative past 100 %)."$'\n'
    body+="# TYPE mgmt_router_disk_avail_bytes gauge"$'\n'
    for drow in "${DISK[@]}"; do read -r -a dk <<< "$drow"; [ "${dk[2]}" = 1 ] || continue
      body+="mgmt_router_disk_avail_bytes{node=\"${dk[0]}\",role=\"${dk[1]}\"} ${dk[4]}"$'\n'; done
  fi
  # Atomic (tmp + rename in the same dir — the collector must never read a half file). Never fail
  # the probe on a reporting failure: the deadman's verdict is about the BOX, and Prometheus is
  # in-cluster — exactly the thing that may be down. (The staleness alert notices, from the other side.)
  local tmp
  if tmp="$(mktemp "$TEXTDIR/.mgmt_probe_$MODE.XXXXXX" 2>/dev/null)" \
      && printf '%s' "$body" >"$tmp" && chmod 0644 "$tmp" && mv -f "$tmp" "$TEXTDIR/mgmt_probe_$MODE.prom"; then
    log "published $TEXTDIR/mgmt_probe_$MODE.prom"
  else
    [ -n "${tmp:-}" ] && rm -f "$tmp"
    log "WARN could not write metrics (reporting only, verdict unaffected)"
  fi
}

# Sourced (mgmt-probe-test.sh drives the verdict functions and publish()): define, do not run.
[[ "${BASH_SOURCE[0]}" != "$0" ]] && return 0

case "$MODE" in
  gate)
    # No devbox needed: every gate check is box-local on purpose.
    gate_sshd
    gate_keys
    gate_network
    gate_systemd
    gate_store
    publish
    log "gate: $PASS pass, $FAIL fail, $SKIPPED skip"
    # A skip is a failure here: on the box every input exists, so a skip means we could not look.
    [ "$FAIL" -eq 0 ] && [ "$SKIPPED" -eq 0 ]
    ;;
  belt)
    mgmt_tree_path "$REPO" || log "WARN a tree-locked tool is unresolvable from $REPO/devbox.lock (why above) — its checks fail with that reason"
    check_tofu
    check_talos
    check_nodes
    dump_drift
    check_talosconfig
    check_seeds
    check_ansible
    check_creds
    check_substrate
    check_kps_crds
    check_firmware
    # devbox on the box (nixpkgs' 0.17.2) rewrote devbox.lock's plugin_version fields when the belt
    # still ran it (2026-09-13; gone since FU-305's OPN_ANSIBLE_BIN) — kept as a cheap guard so the
    # tree stays "what git says" whatever an operator's shell did to it.
    git -C "$REPO" checkout -q -- devbox.lock 2>/dev/null || true
    publish
    log "belt: $PASS pass, $FAIL fail, $SKIPPED skip"
    [ "$FAIL" -eq 0 ]
    ;;
  *)
    log "FATAL unknown MODE='$MODE' (belt|gate)"; exit 1
    ;;
esac
