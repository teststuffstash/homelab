#!/usr/bin/env bash
# mgmt-tf — run the MAIN tofu root through the management box (ADR-129/ADR-131, FU-012).
#
# Since 2026-09-13 main's state lives ON the box (/var/lib/mgmt/state/main/terraform.tfstate,
# local backend via -state=) beside the dangerous credentials — the box is the applier, the jail
# holds neither. A human plan/apply of main therefore runs THERE, from a COMMITTED ref (the box
# checks out what git says; the working tree of the jail is not a thing it can see). Push your
# branch, then:
#
#   devbox run mgmt-tf -- plan                          # origin/master; prints a PLAN ID
#   MGMT_REF=origin/fix/foo devbox run mgmt-tf -- plan  # a pushed branch
#   devbox run mgmt-tf -- apply <plan-id>               # applies THAT plan, nothing else
#   devbox run mgmt-tf -- state list                    # any tofu subcommand; -state/-var-file are
#                                                       # added for the ones that take them
#   devbox run mgmt-tf -- summary <plan-id>             # READ-ONLY: one `MGMT_SUMMARY {json}` line —
#                                                       # the plan's .meta + every changed address
#                                                       # (address, type, actions; `name` for VMs only)
#
# ⚠ **APPLY TAKES A PLAN ID, NEVER FLAGS** (FU-248, 2026-09-21). Every `plan` writes a saved plan
# on the box (/var/lib/mgmt/plan/<id>.bin, + .txt human copy, + .meta) and prints its id; `apply`
# accepts exactly that id and executes the recorded diff. An ad-hoc `apply -target=…` is refused.
# This is the 2026-09-16 incident's fix: a `-target` apply was typed WITHOUT planning that exact
# command, `-target` dragged in the whole VM resource, and three worker VMs were replaced
# (docs/incidents/2026-09-16-targeted-apply-replaced-three-vms.md). A scoped run is still
# expressible — plan it scoped, read it, apply the id — so nothing is lost but the guessing.
# Saved plans go stale by design: tofu refuses one whose state serial has moved, which is exactly
# the "the world changed since you read this" check a human cannot perform reliably.
#
# Serialized with the box's own loops (flock /var/lib/mgmt/sentinel/.lock — the sentinel and the
# apply loop hold it while they plan/apply). The env file on the box supplies every TF_VAR_*.
#
# A FULL `apply` of origin/master (no -target/-exclude/-replace/-destroy) that succeeds also
# STAMPS the apply loop's baseline (/var/lib/mgmt/apply/applied-rev = that sha, refused-rev
# cleared): the loop refuses any master diff since its last stamp that hits stage 1 or leaves the
# apply allowlist, and "waiting for a human apply" only ends when the human apply advances the
# baseline — otherwise every later master carried the same hit forever (found on the #1718 class,
# 2026-09-16; FU-237 (e)). A targeted apply does not stamp: finish with a full one.
# The same FULL apply (of any ref) also rewrites the box's own /var/lib/mgmt/talosconfig from the
# state it just wrote (mgmt-lib.sh mgmt_refresh_talosconfig): the file's endpoint list is the
# declared control planes, so the box's copy follows the declaration instead of provisioning day.
# The jail's tofu/talosconfig is refreshed with `devbox run talosconfig` (scripts/client-configs.sh).
set -euo pipefail
HOST="${MGMT_HOST:-192.168.2.53}"
REF="${MGMT_REF:-origin/master}"
CRED=""
for d in "${CLAUDE_CRED_DIR:-}" "$HOME/.claude" "$HOME/Projects/.claude-data"; do
  [ -n "$d" ] && [ -d "$d/homelab-pve-ssh" ] && CRED="$d" && break
done
[ -n "$CRED" ] || { echo "mgmt-tf: cred dir not found (homelab-pve-ssh/ — the key the box trusts)" >&2; exit 1; }
# The box's host key is PINNED from the wallet cache (mgmt-ssh-host, via scripts/wallet-files.sh),
# never trusted on first use — the rule mgmt-state-pull.sh and mgmt-provision-secrets.sh follow.
HOSTPUB="$CRED/homelab-mgmt/extra-files/etc/ssh/ssh_host_ed25519_key.pub"
[ -f "$HOSTPUB" ] || { echo "mgmt-tf: no pinned host key at $HOSTPUB — run scripts/wallet-files.sh" >&2; exit 1; }
KH="$(mktemp)"; trap 'rm -f "$KH"' EXIT
echo "$HOST $(cut -d' ' -f1,2 "$HOSTPUB")" > "$KH"
[ $# -ge 1 ] || { echo "usage: $0 <tofu subcommand> [args…]  (MGMT_REF=<ref> to pick the ref; default origin/master)" >&2; exit 2; }
# -state / -var-file only on the subcommands that accept them (init, providers, validate do not).
# ⚠ `tofu state` takes its flags AFTER the sub-subcommand: `state rm -state=X <addr>` is valid,
# `state -state=X rm <addr>` is a usage error. The flat `$1 + extra + rest` form below therefore
# builds `state` wrong, which is why `mgmt-tf -- state list` — advertised in this very header —
# had never once worked (found 2026-09-21 needing `state rm` during the wk-metal-02 recovery).
# Hence ARGS is assembled per-case instead of one shared `extra`.
STATEF=/var/lib/mgmt/state/main/terraform.tfstate
extra=()
MODE=passthrough
PLAN_ID=""
case "$1" in
  plan)
    # Always saved. The scoping flags travel INTO the plan file, so `apply <id>` needs none of
    # them and cannot acquire a scope the human never read.
    MODE=plan
    extra=(-state="$STATEF" -var-file=/var/lib/mgmt/main.tfvars)
    ARGS=("$1" "${extra[@]}" "${@:2}") ;;
  apply)
    MODE=apply
    [ $# -eq 2 ] || { cat >&2 <<'USAGE'
mgmt-tf: apply takes exactly one argument — a plan id from a previous `mgmt-tf -- plan`.

    devbox run mgmt-tf -- plan                 # prints: plan id <id>
    devbox run mgmt-tf -- apply <id>           # applies that plan, and only that plan

Want a scoped run? Plan it scoped and apply the id it prints:
    devbox run mgmt-tf -- plan -replace=talos_cluster_kubeconfig.this -target=talos_cluster_kubeconfig.this
An ad-hoc `apply -target=…` is what replaced three worker VMs on 2026-09-16 (FU-248).
USAGE
      exit 2; }
    case "$2" in -*) echo "mgmt-tf: apply takes a plan id, not a flag ($2) — plan it first, then apply the id (FU-248)" >&2; exit 2 ;; esac
    case "$2" in *[!A-Za-z0-9._-]*) echo "mgmt-tf: '$2' is not a plan id" >&2; exit 2 ;; esac
    PLAN_ID="$2"
    ARGS=(apply -state="$STATEF") ;;  # the plan path is appended on the box
  summary)
    # A saved plan's SHAPE for a caller that must judge its scope (scripts/runner-maintenance.sh
    # refuses a plan that replaces any VM but the one it drained). The plan JSON holds every value
    # in clear — the runner cloud-init snippet carries the App private key — so it is filtered ON
    # the box and only addresses/types/actions (+ a VM's `name`) cross the hop; never the .txt.
    MODE=summary
    [ $# -eq 2 ] || { echo "mgmt-tf: summary takes exactly one plan id" >&2; exit 2; }
    case "$2" in -*|*[!A-Za-z0-9._-]*) echo "mgmt-tf: '$2' is not a plan id" >&2; exit 2 ;; esac
    PLAN_ID="$2"
    ARGS=(show -json) ;;
  destroy)
    echo "mgmt-tf: no direct destroy — 'plan -destroy' writes a plan id, then 'apply <id>' (FU-248)" >&2; exit 2 ;;
  refresh|import|console|output|taint|untaint)
    extra=(-state="$STATEF" -var-file=/var/lib/mgmt/main.tfvars)
    ARGS=("$1" "${extra[@]}" "${@:2}") ;;
  state)
    [ $# -ge 2 ] || { echo "mgmt-tf: 'state' needs a subcommand (list, rm, mv, show, pull…)" >&2; exit 2; }
    ARGS=("$1" "$2" -state="$STATEF" "${@:3}") ;;
  *)
    ARGS=("$@") ;;
esac
# The baseline stamp moved to the box: only an apply whose PLAN was unscoped, taken from
# origin/master, still at origin/master when it lands, may advance it. It used to be decided here
# from the apply's own flags — which a plan-file apply no longer carries, so the scope now travels
# in the plan's .meta instead.
STAMP=0
[ "$MODE" = apply ] && [ "$REF" = origin/master ] && STAMP=1
# the remote script: env file → checkout the ref in the box's apply clone → flock → tofu.
# ssh joins its arguments into ONE command line for the remote shell, so the positionals must
# travel inside an explicit `bash -c <script> _ <args…>` (found 2026-09-14: the bare form left
# `$1` unbound on the first real plan). `printf %q` keeps every arg intact across the hop.
# shellcheck disable=SC2016
remote='set -euo pipefail; set -a; . /var/lib/mgmt/env; set +a
   REF="$1"; STAMP="$2"; MODE="$3"; PLAN_ID="$4"; YES="$5"; shift 5
   R=/var/lib/mgmt/apply/homelab
   P=/var/lib/mgmt/plan
   # summary: show the plan with the tofu that WROTE it — a plan file is refused by any other
   # tofu version (the devbox.lock pin moves under a stale plan), so check out the plan own sha.
   if [ "$MODE" = summary ]; then
     [ -f "$P/$PLAN_ID.bin" ] && [ -f "$P/$PLAN_ID.meta" ] || { echo "mgmt-tf: no such plan id: $PLAN_ID (ls $P)" >&2; exit 2; }
     . "$P/$PLAN_ID.meta"; REF="$PLAN_SHA"
   fi
   [ -d "$R/.git" ] || git clone -q https://github.com/teststuffstash/homelab.git "$R"
   git -C "$R" fetch -q origin; git -C "$R" reset -q --hard "$REF"
   cd "$R"
   mkdir -p "$P"; chmod 700 "$P"
   # tofu = the one THIS ref devbox.lock pins, read as data by the box master copy of mgmt-tools.sh
   # (FU-305): devbox never runs here, so a bad devbox.lock on master cannot take this verb down too.
   export MGMT_BOX=1; . /var/lib/homelab/mgmt/scripts/mgmt-tools.sh
   mgmt_tree_path "$R" || { command -v tofu >/dev/null || { echo "mgmt-tf: tofu unresolvable from $R/devbox.lock (above)" >&2; exit 1; }; }
   # init EVERY run, lockfile read-only: a no-op while the cached providers match the lock, and the
   # only thing that heals them when a provider bump lands on master (Renovate moved bpg/proxmox to
   # 0.113.1 and the next human plan died with "Required plugins are not installed", 2026-09-27 —
   # the old `[ -d .terraform ] ||` guard skipped init forever after the first clone).
   tofu -chdir=tofu init -input=false -lockfile=readonly >/dev/null 2>&1 \
     || tofu -chdir=tofu init -input=false -lockfile=readonly >&2
   SHA=$(git rev-parse --short HEAD)
   # A plan id is unique per (when, ref-sha) and names its own artifacts. Nothing but this script
   # writes into $P, and a saved plan holds state values — root-only, 600.
   if [ "$MODE" = plan ]; then
     PLAN_ID="$(date -u +%Y%m%dT%H%M%SZ)-$SHA"
     set -- "$@" -out="$P/$PLAN_ID.bin"
     SCOPED=0
     for a in "$@"; do case "$a" in -target*|-exclude*|-replace*|-destroy|-refresh-only) SCOPED=1 ;; esac; done
   elif [ "$MODE" = apply ]; then
     [ -f "$P/$PLAN_ID.bin" ] || { echo "mgmt-tf: no such plan id: $PLAN_ID (ls $P)" >&2; exit 2; }
     . "$P/$PLAN_ID.meta"
     set -- "$@" "$P/$PLAN_ID.bin"
     # A saved-plan apply does NOT prompt (the approval is the plan file), so the prompt is here
     # instead — showing what the plan actually was, since the whole point is that the apply can
     # no longer be typed differently from what was read. MGMT_YES=1 for a non-interactive caller
     # (passed as a positional, not an env var — ssh carries no environment across the hop).
     echo "mgmt-tf: plan $PLAN_ID — ref $PLAN_REF @ ${PLAN_SHA:0:8}, scoped=$SCOPED, planned $PLANNED_AT" >&2
     grep -E "^(Plan:|No changes|OpenTofu will perform)" "$P/$PLAN_ID.txt" 2>/dev/null | head -3 >&2 || true
     if [ "$YES" != 1 ]; then
       printf "mgmt-tf: apply this plan? [y/N] " >&2; read -r ans || ans=""
       case "$ans" in y|Y|yes|YES) ;; *) echo "mgmt-tf: aborted" >&2; exit 1 ;; esac
     fi
   fi
   if [ "$MODE" = summary ]; then
     # No lock: `show` of a saved plan reads the plan file, never the state. The box own jq. One
     # marker line, so a caller can pick it out of whatever else the session interleaves.
     export PLAN_ID PLAN_REF PLAN_SHA SCOPED PLANNED_AT
     J="$(tofu -chdir=tofu show -json "$P/$PLAN_ID.bin" | jq -c \
       "{plan_id:env.PLAN_ID, plan_ref:env.PLAN_REF, plan_sha:env.PLAN_SHA, scoped:(env.SCOPED == \"1\"),
         planned_at:env.PLANNED_AT,
         changes:[.resource_changes[]? | select(.change.actions != [\"no-op\"] and .change.actions != [\"read\"])
           | {address, type, actions:.change.actions}
             + (if .type == \"proxmox_virtual_environment_vm\"
                then {name:((.change.before // {}).name // (.change.after // {}).name)} else {} end)]}")" \
       || { echo "mgmt-tf: could not read plan $PLAN_ID" >&2; exit 1; }
     [ -n "$J" ] || { echo "mgmt-tf: plan $PLAN_ID read empty" >&2; exit 1; }
     echo "MGMT_SUMMARY $J"; exit 0
   fi
   echo "mgmt-tf: $SHA on $(hostname) — tofu $*" >&2
   # ONE lock span for tofu AND the stamp: mgmt-apply reads/writes applied-rev under this same
   # lock (a long-lived fd), so the stamp must not land after the command-form flock released
   # (review finding on PR#1721)
   exec 9>/var/lib/mgmt/sentinel/.lock; flock -w 600 9 || { echo "mgmt-tf: lock busy for 10 min" >&2; exit 1; }
   rc=0; tofu -chdir=tofu "$@" || rc=$?
   # State snapshots (docs/tofu-state.md section Snapshots): any subcommand that can WRITE main
   # state gets one, inside THIS lock span, hence --lock-held. The script is taken from the box
   # own master checkout, so a run from a PR-branch REF that predates it still snapshots. It is
   # idempotent by serial, so a read-only `state list` costs nothing. It never changes rc.
   if [ $rc = 0 ]; then case "${1:-}" in apply|state|import|taint|untaint|refresh)
     S=/var/lib/homelab/mgmt/scripts/mgmt-state-snapshot.sh
     if [ -x "$S" ]; then "$S" --lock-held main >&2 || echo "mgmt-tf: WARN snapshot failed - the tofu command itself succeeded" >&2; fi
   ;; esac; fi
   # The box own talosconfig follows the state this apply wrote (its endpoint list is config: the
   # declared control planes). mgmt-lib.sh mgmt_refresh_talosconfig, from the box own master
   # checkout like the snapshot above; a FULL apply only, the same line the stamp draws. It keeps
   # the old file on any doubt and never changes rc.
   if [ "$MODE" = apply ] && [ $rc = 0 ] && [ "${SCOPED:-1}" = 0 ]; then
     L=/var/lib/homelab/mgmt/scripts/mgmt-lib.sh
     ( . "$L" && mgmt_refresh_talosconfig "$R/tofu" /var/lib/mgmt/state/main/terraform.tfstate ) >&2 \
       || echo "mgmt-tf: WARN the talosconfig refresh did not run ($L unreadable or older than the function) - the apply itself succeeded" >&2
   fi
   if [ "$MODE" = plan ] && [ $rc -le 2 ] && [ -f "$P/$PLAN_ID.bin" ]; then
     chmod 600 "$P/$PLAN_ID.bin"
     tofu -chdir=tofu show -no-color "$P/$PLAN_ID.bin" > "$P/$PLAN_ID.txt" 2>/dev/null || true
     chmod 600 "$P/$PLAN_ID.txt" 2>/dev/null || true
     { echo "PLAN_REF=$REF"; echo "PLAN_SHA=$(git rev-parse HEAD)"; echo "SCOPED=$SCOPED";
       echo "PLANNED_AT=$(date -u +%FT%TZ)"; } > "$P/$PLAN_ID.meta"
     # keep the 30 newest plans; a saved plan is a credential-adjacent artifact, not an archive
     ls -1t "$P"/*.bin 2>/dev/null | tail -n +31 | while read -r old; do rm -f "$old" "${old%.bin}.txt" "${old%.bin}.meta"; done
     echo "mgmt-tf: plan id $PLAN_ID   (scoped=$SCOPED)   apply it with: devbox run mgmt-tf -- apply $PLAN_ID" >&2
   fi
   # The stamp needs THREE things true, and the first two now come from the plan, not the apply:
   # the plan was unscoped, it was taken from origin/master, and THAT COMMIT is still the tip.
   # ⚠ The last one compares the PLAN sha, not HEAD: HEAD was just reset to $REF a few lines up,
   # so `HEAD = origin/master` is trivially true and would stamp a commit whose diff was never
   # applied — master moving from A to B between plan and apply (a config-only B, so tofu own
   # state-serial staleness check never trips) would mark B reconciled and the apply loop would
   # never revisit it: the FU-237/#1718 ratchet bug this stamp exists to prevent (review, #1827).
   if [ "$MODE" = apply ] && [ "$STAMP" = 1 ] && [ $rc = 0 ] && [ "${SCOPED:-1}" = 0 ] \
      && [ "${PLAN_REF:-}" = origin/master ] && [ -n "${PLAN_SHA:-}" ] \
      && [ "$PLAN_SHA" = "$(git rev-parse origin/master)" ]; then
     mkdir -p /var/lib/mgmt/apply; echo "$PLAN_SHA" >/var/lib/mgmt/apply/applied-rev; rm -f /var/lib/mgmt/apply/refused-rev /var/lib/mgmt/apply/refused-desc
     # the stamp made OBSERVABLE: the apply loop posts the `baseline:` success on this commit at its next
     # tick (mgmt-lib.sh mgmt_post_human_stamp — it holds the App credential, this shell does not)
     printf "%s\t%s\n" "$PLAN_SHA" "$PLAN_ID" >/var/lib/mgmt/apply/human-stamp
     echo "mgmt-tf: apply loop baseline stamped at ${PLAN_SHA:0:8} (refused-rev cleared; the box posts the stamp on its next tick)" >&2
   elif [ "$MODE" = apply ] && [ "$STAMP" = 1 ] && [ $rc = 0 ] && [ "${SCOPED:-1}" = 0 ] \
      && [ "${PLAN_REF:-}" = origin/master ]; then
     echo "mgmt-tf: NOT stamping — this plan is ${PLAN_SHA:0:8}, master is now $(git rev-parse --short origin/master). Re-plan and apply that to advance the baseline." >&2
   fi
   exit $rc'
rc=0
TTY=-t; [ "$MODE" = summary ] && TTY=-T   # a captured read: no pty folding stderr into stdout
ssh "$TTY" -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$KH" -i "$CRED/homelab-pve-ssh/id_ed25519" "root@$HOST" \
  "bash -c $(printf '%q' "$remote") _ $(printf '%q ' "$REF" "$STAMP" "$MODE" "$PLAN_ID" "${MGMT_YES:-0}" "${ARGS[@]}")" || rc=$?
# The second failure domain (docs/tofu-state.md §Snapshots): an apply that wrote main's state just
# produced a snapshot on the box — bring it into the wallet cache now, while the session that made
# the change is still here to see a verification failure. Best-effort by design: a pull that
# cannot run must never turn a successful apply into a failed command.
if [ "$MODE" = apply ] && [ "$rc" = 0 ]; then
  bash "$(dirname "$0")/mgmt-state-pull.sh" || echo "mgmt-tf: WARN the snapshot pull failed — run \`devbox run mgmt-state-pull\` (the apply itself succeeded)" >&2
fi
exit "$rc"
