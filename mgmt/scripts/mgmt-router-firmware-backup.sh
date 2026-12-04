#!/usr/bin/env bash
# mgmt-router-firmware-backup — router firmware along the rolling path, the BACKUP LEG (ADR-152 program
# step 4; ROADMAP §Deploy paths; docs/management-box.md §MB3 "Router firmware — the BACKUP leg"). Run by
# the mgmt-router-firmware unit right after the test-VM leg (mgmt-router-firmware.sh). One pass:
#
#   gate      policy `router_firmware.backup.mode` (off | shadow | on — the OPERATOR flips it); a STOP
#             marker ($FDIR/backup-stopped) refuses every pass until a human reads it and removes it
#   target    the CARP BACKUP, read LIVE (mgmt-ansible.sh's ans_carp_map / ans_carp_backup: exactly one
#             MASTER + one BACKUP, hasync config sync off) — never a static name: after a failover the
#             other node is the BACKUP
#   offer     the BACKUP's OWN firmware/check, as the `firmware` user (its mirror is the box's cache)
#   judge     mgmt_fwb_action (pure, fixture-tested): nothing offered → `current`; a MAJOR → `major`
#             (attended); an update whose target is EXACTLY the test VM's baseline ($FDIR/baseline,
#             written by the test-VM leg: what master's harness judged) → `run` (on) | `shadow`; any other
#             target → `wait` (the test VM has not judged it — the next pass after its promote takes it)
#   preflight a declared window holds the pass (`held`); the BACKUP's serving-rules `check`, its
#             hypervisor's pool below `pool_max`, and no live lease — else `refused`, nothing touched
#   begin     a declared window + the ⚓ lease upgrade-lease-router-firmware-backup (subject
#             router-firmware/backup, `cap_min` — worst case snapshot ~15 + update ≤25 + version ≤16 + carp/check ~11
#             + rollback ≤27 min ≈ 95, so the policy holds 120 and the fixture refuses below it)
#   snapshot  clean shutdown → snapshot `fw-pre` → started → its API, and the pair's CARP map as before
#   update    firmware/update to the series head (+ the reboot it asks for)
#   confirm   the running version IS the target, the serving-rules `check` passes, the CARP map is
#             unchanged (the BACKUP still BACKUP, the MASTER untouched) → snapshot dropped, lease deleted,
#             window closed: `updated`
#   revert    anything else → rollback to `fw-pre` (started), then the same reads against the OLD version:
#             confirmed → `reverted` (lease deleted, window closed); not → `stopped` (lease + window KEPT).
#             Both write the STOP marker: the test VM passed what the BACKUP failed — a human reads why
#             (MgmtRouterFirmwareBackupStopped).
#
# Never the MASTER (its leg, through carp-maintenance, is not built). Never a version the test VM's
# baseline does not hold: a head that moved between the check and the update reads as a wrong version
# at the confirm and reverts.
#
# Usage: mgmt/scripts/mgmt-router-firmware-backup.sh      one pass (the unit)
# Env: mgmt-lib.sh's; OPN_FIRMWARE_API_KEY/_SECRET (the `firmware` user — check, update, reboot);
# OPN_API_KEY/_SECRET (the `automation` pair — the CARP map and the serving-rules check); PVE_SSH_KEY;
# MGMT_ROUTER_DIR; MGMT_ROUTER_FIRMWARE_BACKUP_TEXTFILE (unset = no metrics).
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=mgmt-lib.sh
. "$HERE/mgmt-lib.sh"
# shellcheck source=mgmt-ansible.sh
. "$HERE/mgmt-ansible.sh"   # ans_carp_map / ans_carp_backup / _ak / _awin / _ans_node_check — the ONE CARP resolver

# mgmt_fwb_action <mode> <status> <offered> <test-VM baseline> → off | current | major | unknown | wait | shadow | run
mgmt_fwb_action() {
  local mode="$1" st="$2" to="$3" base="$4"
  case "$mode" in shadow|on) ;; *) echo off; return ;; esac
  case "$st" in
    none) echo current; return ;;
    upgrade) echo major; return ;;
    update) [ -n "$to" ] || { echo unknown; return; } ;;
    *) echo unknown; return ;;
  esac
  [ -n "$base" ] && [ "$to" = "$base" ] || { echo wait; return; }
  [ "$mode" = on ] && echo run || echo shadow
}
# mgmt_fwb_confirm <want version> <running version> <check rc> <carp before> <carp after> → ok | why
mgmt_fwb_confirm() {
  local why=""
  [ "$2" = "$1" ] || why="running '${2:-unread}', want $1"
  [ "$3" = 0 ] || why="${why:+$why; }serving-rules check failed (rc $3)"
  [ -n "$4" ] && [ "$5" = "$4" ] || why="${why:+$why; }the CARP map moved: $(cut -f1,3 <<<"$4" | tr '\t\n' '= ')→ $(cut -f1,3 <<<"$5" | tr '\t\n' '= ')"
  echo "${why:-ok}"
}
MGMT_FWB_OUTCOMES='off current major unknown wait shadow held refused updated reverted stopped error'

[ "${MGMT_ROUTER_FIRMWARE_LIB_ONLY:-0}" = 1 ] && return 0 2>/dev/null

ORG="${ORG:-teststuffstash}"; MGMT_REPO="${MGMT_REPO:-homelab}"
REPO_URL="${MGMT_REPO_URL:-https://github.com/${ORG}/${MGMT_REPO}.git}"
RDIR="${MGMT_ROUTER_DIR:-/var/lib/mgmt-router}"
FDIR="$RDIR/firmware"
TEXTFILE="${MGMT_ROUTER_FIRMWARE_BACKUP_TEXTFILE:-}"
SNAPN=fw-pre
VIP=192.168.2.1
REPO="$RDIR/homelab"; export REPO
mkdir -p "$FDIR"; chmod 0700 "$FDIR"
exec 9>"$FDIR/.backup-lock"; flock -n 9 || { log "another BACKUP-leg pass holds the lock — nothing done"; exit 0; }

mode=off; outcome=""; node=""; from=""; to=""; T0=$(date +%s)
metrics() {
  [ -n "$TEXTFILE" ] || return 0
  local tmp="$TEXTFILE.$$" o m lu=0 luv=""
  [ -s "$FDIR/backup-last-update" ] && read -r lu luv <"$FDIR/backup-last-update"
  {
    echo "# HELP mgmt_router_firmware_backup_last_run_timestamp_seconds End of the last BACKUP-leg pass (docs/management-box.md §MB3 Router firmware — the BACKUP leg)."
    echo "# TYPE mgmt_router_firmware_backup_last_run_timestamp_seconds gauge"
    echo "mgmt_router_firmware_backup_last_run_timestamp_seconds $(date +%s)"
    echo "# HELP mgmt_router_firmware_backup_mode 1 for the leg's mode in master's policy (router_firmware.backup.mode)."
    echo "# TYPE mgmt_router_firmware_backup_mode gauge"
    for m in off shadow on; do echo "mgmt_router_firmware_backup_mode{mode=\"$m\"} $([ "$m" = "$mode" ] && echo 1 || echo 0)"; done
    echo "# HELP mgmt_router_firmware_backup_outcome 1 for the last pass's outcome."
    echo "# TYPE mgmt_router_firmware_backup_outcome gauge"
    for o in $MGMT_FWB_OUTCOMES; do echo "mgmt_router_firmware_backup_outcome{outcome=\"$o\"} $([ "$o" = "$outcome" ] && echo 1 || echo 0)"; done
    echo "# HELP mgmt_router_firmware_backup_stopped 1 = the STOP marker stands: an update reverted or did not confirm; every pass refuses until a human removes it."
    echo "# TYPE mgmt_router_firmware_backup_stopped gauge"
    echo "mgmt_router_firmware_backup_stopped $([ -s "$FDIR/backup-stopped" ] && echo 1 || echo 0)"
    echo "# HELP mgmt_router_firmware_backup_duration_seconds Wall time of the last pass."
    echo "# TYPE mgmt_router_firmware_backup_duration_seconds gauge"
    echo "mgmt_router_firmware_backup_duration_seconds $(( $(date +%s) - T0 ))"
    echo "# HELP mgmt_router_firmware_backup_last_update_timestamp_seconds When the leg last confirmed an update on the BACKUP (0 = never)."
    echo "# TYPE mgmt_router_firmware_backup_last_update_timestamp_seconds gauge"
    echo "mgmt_router_firmware_backup_last_update_timestamp_seconds{version=\"$(printf '%s' "${luv:-}" | tr -cd 'A-Za-z0-9._-')\"} ${lu:-0}"
  } >"$tmp" && mv -f "$tmp" "$TEXTFILE"
}
trap metrics EXIT

if [ -s "$FDIR/backup-stopped" ]; then
  outcome=stopped; log "STOPPED since an earlier pass: $(head -c 300 "$FDIR/backup-stopped") — read it, then rm $FDIR/backup-stopped"; exit 0
fi
mgmt_clone "$REPO" "$REPO_URL" || { log "PROBE-FAIL: clone/fetch of $REPO_URL failed"; outcome=error; exit 1; }
mgmt_tree_path "$REPO" || log "WARN a tree-locked tool is unresolvable from $REPO/devbox.lock"
POL="$(mgmt_policy_load "$REPO" origin/master)" || { outcome=error; exit 1; }
mode="$(mgmt_policy_get "$POL" '.router_firmware.backup.mode // "off"')" || mode=off
cap="$(mgmt_policy_get "$POL" '.router_firmware.backup.cap_min // 60')" || cap=60
pmax="$(mgmt_policy_get "$POL" '.router_firmware.backup.pool_max // 80')" || pmax=80
rm -f "$POL"
case "$mode" in off|shadow|on) ;; *) log "policy: router_firmware.backup.mode '$mode' unknown — off"; mode=off ;; esac
[ "$mode" != off ] || { outcome=off; log "router_firmware.backup.mode off — nothing to do"; exit 0; }
for v in OPN_FIRMWARE_API_KEY OPN_FIRMWARE_API_SECRET OPN_API_KEY OPN_API_SECRET; do
  [ -n "${!v:-}" ] || { log "PROBE-FAIL: no $v in the unit's env (/var/lib/mgmt/env)"; outcome=error; exit 1; }
done

# master's scripts, from a detached worktree (never the head of anything) — REPO points at it, so the
# mgmt-ansible.sh seams (_ans_node_check, ans_carp_map's inventory) read master
WT="$RDIR/firmware-backup-wt"
git -C "$REPO" worktree remove --force "$WT" >/dev/null 2>&1 || rm -rf "$WT"
git -C "$REPO" worktree prune
git -C "$REPO" worktree add --quiet --detach "$WT" origin/master || { log "PROBE-FAIL: worktree"; outcome=error; exit 1; }
CLONE="$REPO"; REPO="$WT"
trap 'git -C "$CLONE" worktree remove --force "$WT" >/dev/null 2>&1; metrics' EXIT

fwapi() { # <host> GET <path> | <host> POST <path> [json] — the `firmware` pair on stdin, never argv
  local h="$1" m="$2" p="$3" d="${4:-}"
  [ -n "$d" ] || d='{}'
  if [ "$m" = POST ]; then
    printf 'user = "%s:%s"\n' "$OPN_FIRMWARE_API_KEY" "$OPN_FIRMWARE_API_SECRET" |
      curl -sfk -m 30 -K - -X POST -H 'Content-Type: application/json' -d "$d" "https://$h/api/$p"
  else
    printf 'user = "%s:%s"\n' "$OPN_FIRMWARE_API_KEY" "$OPN_FIRMWARE_API_SECRET" | curl -sfk -m 30 -K - "https://$h/api/$p"
  fi
}
rnode() { ( cd "$REPO" && OPN_TEST_PVE_KEY="${PVE_SSH_KEY:-/var/lib/mgmt/pve-ssh/id_ed25519}" timeout "${RNODE_TIMEOUT:-600}" bash "$REPO/scripts/opnsense-router-node.sh" "$@" ); }
# fwjob <host> <deadline-s> [<want version>] — wait out a firmware job; a `reboot` ask is honoured. INFORMATIONAL:
# the job's status is never the verdict (upgradestatus reported `error` for an update that landed, 2026-09-29 —
# opnsense-test-vm-bootstrap.sh wait_firmware_job); the confirm judges by outcome. An unreadable status (the
# node rebooting by itself) keeps waiting; <want> running ends the wait only while the status cannot speak
# (unreadable or `error`) — never ahead of a `done`/`reboot` the job still owes.
fwjob() {
  local h="$1" end=$(( $(date +%s) + $2 )) want="${3:-}" st
  sleep 10
  while [ "$(date +%s)" -lt "$end" ]; do
    st="$(fwapi "$h" GET core/firmware/upgradestatus 2>/dev/null | tr -d '\000-\037' | jq -r '.status // empty' 2>/dev/null)" || st=""
    case "$st" in
      done) return 0 ;;
      reboot) log "firmware job on $h asks for a reboot"; fwapi "$h" POST core/firmware/reboot >/dev/null || true; return 0 ;;
      ''|error)   # the status cannot speak (rebooting, or the 2026-09-29 false `error`): the version may
        if [ -n "$want" ] && [ "$(version "$h")" = "$want" ]; then log "firmware job status '${st:-unreadable}', $h runs $want — waited out"; return 0; fi
        [ "$st" = error ] || { sleep 15; continue; }
        log "firmware job on $h: error — $(fwapi "$h" GET core/firmware/upgradestatus 2>/dev/null | tr -d '\000-\011\013-\037' | jq -r '.log // empty' 2>/dev/null | tail -3 | tr '\n' ' ')"; return 1 ;;
    esac
    sleep 15
  done
  log "firmware job on $h did not finish in $2 s"; return 1
}
version() { fwapi "$1" GET core/firmware/info 2>/dev/null | jq -r '.product.product_version // empty' 2>/dev/null; }
wait_version() { # <host> <want> <deadline-s> — until the API answers with <want> (or the deadline: prints what it read)
  local end=$(( $(date +%s) + $3 )) v=""
  while [ "$(date +%s)" -lt "$end" ]; do
    v="$(version "$1")"; [ "$v" = "$2" ] && { echo "$v"; return 0; }
    sleep 15
  done
  echo "$v"; return 1
}
wait_carp() { # <want map> <deadline-s> — until the pair's CARP map reads <want> again; prints the last read
  local end=$(( $(date +%s) + $2 )) m=""
  while [ "$(date +%s)" -lt "$end" ]; do
    m="$(ans_carp_map "$VIP" 2>/dev/null)" && [ "$m" = "$1" ] && { printf '%s' "$m"; return 0; }
    sleep 10
  done
  printf '%s' "$m"; return 1
}

# ── target + offer ───────────────────────────────────────────────────────────────────────────────
if ! carp0="$(ans_carp_map "$VIP")" || ! b="$(ans_carp_backup "$carp0")"; then
  outcome=refused; log "no BACKUP to update — ${b:-$carp0}"; exit 0
fi
node="${b%%$'\t'*}"; ip="${b#*$'\t'}"; vnode="${node#opnsense-}"
log "target = the CARP BACKUP $node ($ip); MASTER $(awk -F'\t' '$3 == "MASTER" {print $1}' <<<"$carp0") untouched"
running="$(fwapi "$ip" GET core/firmware/running 2>/dev/null | tr -d '\000-\037' | jq -r '.status // empty')"
[ "$running" = ready ] || { outcome=refused; log "$node: a firmware job is busy or unreadable (running: ${running:-no answer}) — nothing done"; exit 0; }
fwapi "$ip" POST core/firmware/check >/dev/null || { outcome=error; log "PROBE-FAIL: $node refused firmware/check"; exit 1; }
fwjob "$ip" 600 || { outcome=error; log "PROBE-FAIL: $node firmware/check job"; exit 1; }
stj="$(fwapi "$ip" GET core/firmware/status | tr -d '\000-\037')" || { outcome=error; log "PROBE-FAIL: $node firmware/status unreadable"; exit 1; }
st="$(jq -r '.status // "" | tostring' <<<"$stj")"; from="$(jq -r '.product_version // ""' <<<"$stj")"
to="$(jq -r '[.upgrade_packages[]? | select(.name == "opnsense") | .new_version][0] // ""' <<<"$stj")"
base="$(cat "$FDIR/baseline" 2>/dev/null)"
act="$(mgmt_fwb_action "$mode" "$st" "$to" "$base")"
log "offer on $node: status ${st:-?}, $from → ${to:-none}; the test VM's baseline ${base:-unrecorded} → $act"
case "$act" in
  current) outcome=current; log "$node runs the series head ($from) — nothing to do"; exit 0 ;;
  major)   outcome=major; log "$node is offered a MAJOR ($(jq -r '.upgrade_major_version // "?"' <<<"$stj")) — attended (ADR-152); untouched"; exit 0 ;;
  unknown) outcome=unknown; log "$node: firmware/status '$st' with target '${to:-none}' — not a state the official path names; nothing done"; exit 0 ;;
  wait)    outcome="wait"; log "$node is offered $to, the test VM's baseline is ${base:-unrecorded} — not judged yet; the pass after its promote takes it"; exit 0 ;;
esac

# ── preflight (read-only, in shadow too) ─────────────────────────────────────────────────────────
held="$(mgmt_apply_window_gate)"; rc=$?
case "$rc" in
  0) ;;
  2) outcome=held; log "held by a declared window: $held"; exit 0 ;;
  *) outcome=held; log "the window registry is unreadable — deferring (\"could not look\" is not \"nothing is open\")"; exit 0 ;;
esac
lease=upgrade-lease-router-firmware-backup
lj="$(_ak -n "$ANS_LEASE_NS" get cm "$lease" -o json 2>&1)"
if [ $? = 0 ]; then outcome=refused; log "lease $lease already exists ($(jq -r '.data.by // "?"' <<<"$lj"), expected-end $(jq -r '.data["expected-end"] // "?"' <<<"$lj")) — a pass in flight or one that died; nothing done"; exit 0
elif ! grep -q NotFound <<<"$lj"; then outcome=error; log "PROBE-FAIL: lease $lease unreadable"; exit 1; fi
pool="$(rnode vm-pool "$vnode" 2>&1 | tail -1)"
awk -v p="$pool" -v m="$pmax" 'BEGIN { exit !(p ~ /^[0-9.]+$/ && p + 0 < m + 0) }' ||
  { outcome=refused; log "$node's hypervisor pool at '${pool}'% (max ${pmax}%) — no snapshot written; nothing done"; exit 0; }
chk="$(_ans_node_check "$vnode" 2>&1)"; crc=$?
[ "$crc" = 0 ] || { outcome=refused; log "$node fails the serving-rules check BEFORE any change — nothing done:"; sed 's/^/    /' <<<"$chk"; exit 0; }
log "preflight: no window, no lease, pool ${pool}% < ${pmax}%, check ok"
if [ "$act" = shadow ]; then
  outcome=shadow
  log "[shadow] would update $node $from → $to: window + lease $lease (${cap}m), clean shutdown → snapshot $SNAPN → update → confirm (version, check, CARP map) | rollback"
  exit 0
fi

# ── begin: window + lease ────────────────────────────────────────────────────────────────────────
wo="$(_awin open --reason "box router firmware, BACKUP leg: $node $from → $to — mgmt/scripts/mgmt-router-firmware-backup.sh (ADR-152 step 4)" \
      --alerts none --minutes "$(( cap + 30 ))" \
      --note "a bad confirm rolls the BACKUP back to snapshot $SNAPN; a revert that does not confirm STOPS (lease + window kept)" 2>&1)" ||
  { outcome=error; log "PROBE-FAIL: window did not open ($(tail -1 <<<"$wo"))"; exit 1; }
wid="$(sed -n 's/^✓ window \([^ ]*\) open .*/\1/p' <<<"$wo" | head -1)"
[ -n "$wid" ] || { outcome=error; log "PROBE-FAIL: window id unreadable"; exit 1; }
end="$(_ans_date "+${cap} minutes")"
jq -n --arg n "$lease" --arg ns "$ANS_LEASE_NS" --arg l "$ANS_LEASE_LABEL" --arg from "$from" --arg to "$to" \
      --arg end "$end" --arg w "$wid" --arg node "$node" --arg sha "$(git -C "$CLONE" rev-parse origin/master)" \
  '{apiVersion:"v1", kind:"ConfigMap", metadata:{name:$n, namespace:$ns, labels:{($l):"true"}},
    data:{subject:"router-firmware/backup", chart:$node, sha:$sha, from:$from, to:$to, "expected-end":$end, "max-end":$end,
          by:"mgmt-router-firmware", reason:("box router firmware BACKUP leg under window " + $w + " — its revert is the snapshot rollback; an expired lease here is a STOP, never a revert PR")}}' |
  _ak create -f - >/dev/null 2>&1 ||
  { outcome=error; log "PROBE-FAIL: lease not created — closing the window, nothing done"; _awin close --id "$wid" --tail-min 0 >/dev/null 2>&1; exit 1; }
log "begun — window $wid, lease $ANS_LEASE_NS/$lease (expected-end $end)"
finish() { # <outcome> — lease + window ended (updated / reverted); `stopped` keeps both
  _ak -n "$ANS_LEASE_NS" delete cm "$lease" >/dev/null 2>&1 || log "WARN lease $lease not deleted — the lease loop reads it at expiry"
  _awin close --id "$wid" >/dev/null 2>&1 || log "WARN window $wid not closed — it lapses at its until"
  outcome="$1"
}

# ── snapshot ─────────────────────────────────────────────────────────────────────────────────────
if ! so="$(rnode vm-snapshot "$vnode" "$SNAPN" 2>&1)"; then
  sed 's/^/    /' <<<"$so"
  v="$(wait_version "$ip" "$from" 600)"; c="$(wait_carp "$carp0" 300)"
  if [ "$v" = "$from" ] && [ "$c" = "$carp0" ]; then finish refused; log "snapshot failed; $node is back as BACKUP on $from — nothing changed"; exit 0; fi
  outcome=stopped; printf '%s snapshot of %s failed and the node did not come back as before (version %s, carp %s) — window %s, lease kept\n' \
    "$(date -u +%FT%TZ)" "$node" "${v:-unread}" "$(cut -f1,3 <<<"$c" | tr '\t\n' '= ')" "$wid" >"$FDIR/backup-stopped"
  log "STOPPED: $(cat "$FDIR/backup-stopped")"; exit 1
fi
log "snapshot $SNAPN taken"
v="$(wait_version "$ip" "$from" 600)"; c="$(wait_carp "$carp0" 300)"
if [ "$v" != "$from" ] || [ "$c" != "$carp0" ]; then
  outcome=stopped; printf '%s %s did not come back as before after the snapshot shutdown (version %s, carp %s) — no update run; window %s, lease kept\n' \
    "$(date -u +%FT%TZ)" "$node" "${v:-unread}" "$(cut -f1,3 <<<"$c" | tr '\t\n' '= ')" "$wid" >"$FDIR/backup-stopped"
  log "STOPPED: $(cat "$FDIR/backup-stopped")"; exit 1
fi

# ── update → confirm | rollback ──────────────────────────────────────────────────────────────────
log "update $node $from → $to (firmware/update, the official path)"
fwapi "$ip" POST core/firmware/update >/dev/null || log "WARN firmware/update POST refused — the confirm decides"
fwjob "$ip" 1500 "$to" || log "WARN the firmware job did not report done — judged by outcome below"
sleep 60
v="$(wait_version "$ip" "$to" 900)"
sleep 60   # settle: services restart after the boot
c="$(wait_carp "$carp0" 300)"
chk="$(_ans_node_check "$vnode" 2>&1)"; crc=$?
why="$(mgmt_fwb_confirm "$to" "$v" "$crc" "$carp0" "$c")"   # by OUTCOME only — never the job's status
if [ "$why" = ok ]; then
  rnode vm-delsnapshot "$vnode" "$SNAPN" >/dev/null 2>&1 || log "WARN snapshot $SNAPN not dropped — the next pass replaces it"
  echo "$(date +%s) $to" >"$FDIR/backup-last-update"
  finish updated; log "CONFIRMED: $node $from → $to — check ok, CARP map unchanged; snapshot dropped, lease deleted, window closed"
  exit 0
fi
log "confirm FAILED on $node: $why"; sed 's/^/    /' <<<"$chk"
log "rolling $node back to $SNAPN"
rok=1; rnode vm-rollback "$vnode" "$SNAPN" >/dev/null 2>&1 || rok=0
v="$(wait_version "$ip" "$from" 900)"
sleep 60
c="$(wait_carp "$carp0" 300)"
chk="$(_ans_node_check "$vnode" 2>&1)"; crc=$?
rwhy="$(mgmt_fwb_confirm "$from" "$v" "$crc" "$carp0" "$c")"
[ "$rok" = 1 ] || rwhy="the rollback command failed; $rwhy"
if [ "$rwhy" = ok ]; then
  printf '%s %s %s → %s REVERTED (%s); back on %s, confirmed — the test VM passed what the BACKUP failed: read the journal (journalctl -u mgmt-router-firmware), then rm this file\n' \
    "$(date -u +%FT%TZ)" "$node" "$from" "$to" "$why" "$from" >"$FDIR/backup-stopped"
  finish reverted; log "REVERTED: $node back on $from (check ok, CARP map unchanged); STOP marker written"; exit 1
fi
outcome=stopped
printf '%s %s %s → %s failed (%s) AND the rollback to %s did not confirm (%s) — window %s, lease %s kept; a human now\n' \
  "$(date -u +%FT%TZ)" "$node" "$from" "$to" "$why" "$SNAPN" "$rwhy" "$wid" "$lease" >"$FDIR/backup-stopped"
sed 's/^/    /' <<<"$chk"
log "STOPPED: $(cat "$FDIR/backup-stopped")"; exit 1
