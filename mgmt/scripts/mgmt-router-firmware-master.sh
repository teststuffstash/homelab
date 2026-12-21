#!/usr/bin/env bash
# shellcheck disable=SC2034,SC2154  # TEXTFILE/T0/outcome are read by the carp-lib (fwr_metrics); wid/end are set by its fwr_begin
# mgmt-router-firmware-master — router firmware along the rolling path, the MASTER LEG (ADR-152 program
# step 4; ROADMAP §Deploy paths; docs/management-box.md §MB3 "Router firmware — the MASTER leg"). Run by
# the mgmt-router-firmware unit right after the BACKUP leg (mgmt-router-firmware-backup.sh). One pass:
#
#   gate      policy `router_firmware.master.mode` (off | shadow | on — the OPERATOR flips it); its STOP
#             marker ($FDIR/master-stopped) refuses every pass, and so does the BACKUP leg's
#   target    the CARP MASTER, read LIVE (ans_carp_map: exactly one MASTER + one BACKUP, hasync off)
#   judge     mgmt_fwm_action (pure, fixture-tested): nothing offered → `current`; a MAJOR → `major`; the
#             live BACKUP must ALREADY run exactly the test VM's baseline AND the MASTER be offered exactly
#             that version → `run` (on) | `shadow`; anything else → `wait` (the BACKUP leg goes first)
#   preflight a declared window holds the pass (`held`); a lease of EITHER firmware leg, the MASTER's
#             hypervisor pool at/above `pool_max`, or a serving-rules `check` failing on EITHER node →
#             `refused`, nothing touched
#   begin     a declared window + the ⚓ lease upgrade-lease-router-firmware-master (subject
#             router-firmware/master, `cap_min`). Worst case: maintenance enter + swap ≤6 + canary (settle
#             1.5 + check ≤5) ≈7 + the BACKUP leg's own worst case ≈95 (snapshot ~15 + update ≤25 +
#             version ≤16 + carp/check ~11 + rollback ≤27) + leave (toggle ≤1 + swap back ≤5 + check ≤5) ≈11
#             ≈ 120 min, so the policy holds 150 and the fixture refuses below it
#   enter     CARP maintenance ON the MASTER over ssh (mgmt_fwm_toggle: read the demotion AND the config
#             flag first, toggle only when they agree and differ from the goal — the php verb is a TOGGLE,
#             the 2026-10-08 incident) → the map reads SWAPPED (peer MASTER, target BACKUP)
#   canary    ADR-152 (3): after a settle, on the PEER — now MASTER, on the new version: its serving-rules
#             `check` (config reads) AND the live reads (mgmt_fwm_live: DNS + HTTPS through `.1` from the box,
#             BGP Established ≥ its preflight count). Fail → leave, map == original, STOP: `canary-failed`.
#             Maintenance enter / swap failing = `maint-failed` (nothing tested); a snapshot fault = `snapshot-failed`
#   snapshot  clean shutdown → `fw-pre-master` → started (maintenance is in config.xml: it comes back BACKUP)
#   update    firmware/update (+ its reboot); confirm WHILE IN MAINTENANCE: version == target, `check` on
#             the target ok, map still swapped
#   leave     maintenance off → map == original (target MASTER again) → `check` on the target as MASTER →
#             snapshot dropped, lease deleted, window closed: `updated`
#   revert    any failure after the update → rollback to `fw-pre-master` (taken in maintenance: it boots
#             BACKUP on the old version) → version + check + map swapped → leave → map == original:
#             `reverted` + STOP marker. Not confirmed → `stopped`: lease + window KEPT and the node left IN
#             maintenance — the peer serving `.1` is the safe state (pve's WAN leg proven 2026-10-09,
#             RouterMasterWanDark guards a dark WAN); never leave maintenance on a node that failed.
#
# No FU-308 dead-man: it is a /tmp sleeper that dies with the update's reboot, and alive it would leave
# maintenance mid-update — the opposite of the safe state. The ⚓ lease (an expired one = the lease loop's
# firmware_stopped) and MgmtRouterFirmwareMasterStopped are this leg's outer timer.
#
# Usage: mgmt/scripts/mgmt-router-firmware-master.sh      one pass (the unit)
# Env: as the BACKUP leg's (OPN_FIRMWARE_API_*, OPN_API_*, PVE_SSH_KEY — also the node's root ssh key, the
# maintenance toggle's path: the box holds no root API pair), MGMT_ROUTER_DIR,
# MGMT_ROUTER_FIRMWARE_MASTER_TEXTFILE (unset = no metrics); FWM_SETTLE (s, default 90).
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=mgmt-lib.sh
. "$HERE/mgmt-lib.sh"
# shellcheck source=mgmt-ansible.sh
. "$HERE/mgmt-ansible.sh"   # ans_carp_map / _ans_node / _ak / _awin / _ans_node_check
# shellcheck source=mgmt-router-firmware-carp-lib.sh
. "$HERE/mgmt-router-firmware-carp-lib.sh"

# mgmt_fwm_action <mode> <MASTER status> <MASTER offered> <BACKUP running> <test-VM baseline>
#   → off | current | major | unknown | wait | shadow | run
mgmt_fwm_action() {
  local mode="$1" st="$2" to="$3" bv="$4" base="$5"
  case "$mode" in shadow|on) ;; *) echo off; return ;; esac
  case "$st" in
    none) echo current; return ;;
    upgrade) echo major; return ;;
    update) [ -n "$to" ] || { echo unknown; return; } ;;
    *) echo unknown; return ;;
  esac
  [ -n "$base" ] && [ "$to" = "$base" ] && [ "$bv" = "$base" ] || { echo wait; return; }
  [ "$mode" = on ] && echo run || echo shadow
}
# mgmt_fwm_preferred <target advskew> <peer advskew> → ok | not-preferred | unread
#   The leg's "leave → map == original" relies on the target taking `.1` back by its LOWER advskew
#   (preempt on). A MASTER that is not the skew-preferred node means the pair is failed over (a demoted
#   peer, a link down): a human reads why — the leg never runs on it.
mgmt_fwm_preferred() {
  [[ "$1" =~ ^[0-9]+$ ]] && [[ "$2" =~ ^[0-9]+$ ]] || { echo unread; return; }
  [ "$1" -lt "$2" ] && echo ok || echo not-preferred
}
# mgmt_fwm_live <dns answer> <http code> <bgp established> <bgp baseline> → ok | why
#   The LIVE half of the canary and of the as-MASTER confirm (the serving-rules `check` reads config only):
#   the box rides `.1`, so a DNS answer through the VIP and ANY HTTP status over HTTPS through it (never a
#   rate-limited endpoint's 200: the LAN shares one NAT address) prove the node now
#   holding MASTER resolves, forwards and NATs; BGP on that node must hold at least the sessions it held
#   at preflight.
mgmt_fwm_live() {
  local why=""
  [ -n "$1" ] || why="no DNS answer through the VIP"
  [[ "$2" =~ ^[1-5][0-9][0-9]$ ]] || why="${why:+$why; }HTTPS through the VIP got no HTTP reply ('${2:-nothing}')"
  if [[ "$3" =~ ^[0-9]+$ ]] && [[ "$4" =~ ^[0-9]+$ ]]; then
    [ "$3" -ge "$4" ] || why="${why:+$why; }BGP established $3 < $4 at preflight"
  else why="${why:+$why; }BGP sessions unread ('${3:-}' vs '${4:-}')"; fi
  echo "${why:-ok}"
}
# mgmt_fwm_swap <map> → the same map with MASTER/BACKUP exchanged (what maintenance on the MASTER reads as)
mgmt_fwm_swap() { awk -F'\t' -v OFS='\t' '{ if ($3 == "MASTER") $3 = "BACKUP"; else if ($3 == "BACKUP") $3 = "MASTER"; print }' <<<"$1"; }
# mgmt_fwm_toggle <enter|leave> <demotion> <config flag count> → noop | toggle | inconsistent | unread
#   In maintenance = demotion ≥ 240. FreeBSD's other demotion factors (ifdown, senderr, pfsync bulk) are
#   240 too, so a demoted-for-another-reason node reads ≥ 240 with no flag → `inconsistent` → no toggle. The config flag
#   (virtualip_carp_maintenancemode in config.xml) is what the php toggle reads; when the two disagree
#   the toggle's direction is unknowable, so nothing is toggled.
mgmt_fwm_toggle() {
  [[ "$2" =~ ^[0-9]+$ ]] && [[ "$3" =~ ^[0-9]+$ ]] || { echo unread; return; }
  local in=0 cfg=0
  [ "$2" -ge 240 ] && in=1
  [ "$3" -gt 0 ] && cfg=1
  [ "$in" = "$cfg" ] || { echo inconsistent; return; }
  case "$1:$in" in enter:1|leave:0) echo noop ;; enter:0|leave:1) echo toggle ;; *) echo unread ;; esac
}
MGMT_FWM_OUTCOMES='off current major unknown wait shadow held refused maint-failed snapshot-failed canary-failed updated reverted stopped error'

[ "${MGMT_ROUTER_FIRMWARE_LIB_ONLY:-0}" = 1 ] && return 0 2>/dev/null

ORG="${ORG:-teststuffstash}"; MGMT_REPO="${MGMT_REPO:-homelab}"
REPO_URL="${MGMT_REPO_URL:-https://github.com/${ORG}/${MGMT_REPO}.git}"
RDIR="${MGMT_ROUTER_DIR:-/var/lib/mgmt-router}"
FDIR="$RDIR/firmware"
TEXTFILE="${MGMT_ROUTER_FIRMWARE_MASTER_TEXTFILE:-}"
SNAPN=fw-pre-master
VIP=192.168.2.1
SETTLE="${FWM_SETTLE:-90}"
STOPF="$FDIR/master-stopped"
REPO="$RDIR/homelab"; export REPO
mkdir -p "$FDIR"; chmod 0700 "$FDIR"
exec 9>"$FDIR/.master-lock"; flock -n 9 || { log "another MASTER-leg pass holds the lock — nothing done"; exit 0; }

mode=off; outcome=""; node=""; from=""; to=""; T0=$(date +%s)
metrics() {
  fwr_metrics master MASTER "$MGMT_FWM_OUTCOMES" "$STOPF" "$FDIR/master-last-update" \
    "1 = the STOP marker stands: maintenance did not enter/swap, the snapshot failed, the canary failed, or an update reverted or did not confirm; every pass refuses until a human removes it."
}
trap metrics EXIT
stop() { # <outcome> <printf fmt> <args…> — write the STOP marker, log it
  local o="$1" f="$2"; shift 2
  # shellcheck disable=SC2059  # the format is the caller's literal
  printf "%s $f\n" "$(date -u +%FT%TZ)" "$@" >"$STOPF"
  [ "$o" = stopped ] && outcome=stopped
  log "STOP ($o): $(cat "$STOPF")"
}

if [ -s "$STOPF" ]; then
  outcome=stopped; log "STOPPED since an earlier pass: $(head -c 300 "$STOPF") — read it, then rm $STOPF"; exit 0
fi
mgmt_clone "$REPO" "$REPO_URL" || { log "PROBE-FAIL: clone/fetch of $REPO_URL failed"; outcome=error; exit 1; }
mgmt_tree_path "$REPO" || log "WARN a tree-locked tool is unresolvable from $REPO/devbox.lock"
POL="$(mgmt_policy_load "$REPO" origin/master)" || { outcome=error; exit 1; }
mode="$(mgmt_policy_get "$POL" '.router_firmware.master.mode // "off"')" || mode=off
cap="$(mgmt_policy_get "$POL" '.router_firmware.master.cap_min // 150')" || cap=150
pmax="$(mgmt_policy_get "$POL" '.router_firmware.master.pool_max // 80')" || pmax=80
rm -f "$POL"
case "$mode" in off|shadow|on) ;; *) log "policy: router_firmware.master.mode '$mode' unknown — off"; mode=off ;; esac
[ "$mode" != off ] || { outcome=off; log "router_firmware.master.mode off — nothing to do"; exit 0; }
if [ -s "$FDIR/backup-stopped" ]; then
  outcome=refused; log "the BACKUP leg is STOPPED ($(head -c 300 "$FDIR/backup-stopped")) — the MASTER is never next; nothing done"; exit 0
fi
for v in OPN_FIRMWARE_API_KEY OPN_FIRMWARE_API_SECRET OPN_API_KEY OPN_API_SECRET; do
  [ -n "${!v:-}" ] || { log "PROBE-FAIL: no $v in the unit's env (/var/lib/mgmt/env)"; outcome=error; exit 1; }
done
fwr_worktree "$RDIR/firmware-master-wt" || { log "PROBE-FAIL: worktree"; outcome=error; exit 1; }

# fwm_maint <ip> <enter|leave> — CARP maintenance over the node's root ssh (the php toggle), state read
# first, demotion verified after. rc 0 = the node is in the goal state; rc 1 + why in FWM_WHY. Called
# directly, never in $(…) — its log lines are stdout.
fwm_maint() {
  local ip="$1" goal="$2" r dem flg a i
  FWM_WHY=""
  r="$(_ans_node "$ip" 'sysctl -n net.inet.carp.demotion; grep -c "<virtualip_carp_maintenancemode" /conf/config.xml' 2>/dev/null)"
  dem="$(sed -n 1p <<<"$r")"; flg="$(sed -n 2p <<<"$r")"
  a="$(mgmt_fwm_toggle "$goal" "$dem" "$flg")"
  case "$a" in
    noop) log "$ip: already $( [ "$goal" = enter ] && echo in || echo out of) maintenance (demotion $dem) — not toggling"; return 0 ;;
    toggle) ;;
    *) FWM_WHY="maintenance state on $ip $a (demotion '${dem:-?}', config flag '${flg:-?}') — not toggling"; return 1 ;;
  esac
  _ans_node "$ip" '/usr/local/bin/php /usr/local/opnsense/scripts/interfaces/carp_set_status.php maintenance' >/dev/null 2>&1 ||
    log "WARN the maintenance toggle on $ip returned non-zero — the demotion read decides"
  for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do
    sleep 1
    r="$(_ans_node "$ip" 'sysctl -n net.inet.carp.demotion; grep -c "<virtualip_carp_maintenancemode" /conf/config.xml' 2>/dev/null)"
    dem="$(sed -n 1p <<<"$r")"; flg="$(sed -n 2p <<<"$r")"
    [ "$(mgmt_fwm_toggle "$goal" "$dem" "$flg")" = noop ] && { log "maintenance $goal on $ip: demotion $dem (after ${i}s)"; return 0; }
  done
  FWM_WHY="maintenance $goal on $ip did not settle (demotion '${dem:-?}', config flag '${flg:-?}')"; return 1
}

# fwm_bgp <ip> → the node's Established BGP session count (empty = unread)
fwm_bgp() { _ans_node "$1" 'vtysh -c "show bgp summary json" 2>/dev/null' 2>/dev/null | jq -r '[.ipv4Unicast.peers[]? | select(.state == "Established")] | length' 2>/dev/null; }
# fwm_live <node ip> <bgp baseline> → ok | why (mgmt_fwm_live on the box's own reads through `.1`)
fwm_live() {   # one retry: the read lands right after a failover
  local d h r i
  for i in 1 2; do
    d="$(dig +short +time=3 +tries=2 "@$VIP" github.com A 2>/dev/null | head -1)"
    h="$(curl -sS -o /dev/null -w '%{http_code}' -m 15 https://github.com/ 2>/dev/null)"
    r="$(mgmt_fwm_live "$d" "$h" "$(fwm_bgp "$1")" "$2")"
    [ "$r" = ok ] || [ "$i" = 2 ] && break
    sleep 15
  done
  echo "$r"
}

# ── target + offer ───────────────────────────────────────────────────────────────────────────────
if ! carp0="$(ans_carp_map "$VIP")" || ! b="$(ans_carp_backup "$carp0")"; then
  outcome=refused; log "the pair is not one MASTER + one BACKUP — ${b:-$carp0}"; exit 0
fi
bnode="${b%%$'\t'*}"; bip="${b#*$'\t'}"
node="$(awk -F'\t' '$3 == "MASTER" {print $1}' <<<"$carp0")"; ip="$(awk -F'\t' '$3 == "MASTER" {print $2}' <<<"$carp0")"
vnode="${node#opnsense-}"; vbnode="${bnode#opnsense-}"
carp1="$(mgmt_fwm_swap "$carp0")"
log "target = the CARP MASTER $node ($ip); the peer $bnode ($bip) serves while it is in maintenance"
running="$(fwapi "$ip" GET core/firmware/running 2>/dev/null | tr -d '\000-\037' | jq -r '.status // empty')"
[ "$running" = ready ] || { outcome=refused; log "$node: a firmware job is busy or unreadable (running: ${running:-no answer}) — nothing done"; exit 0; }
fwapi "$ip" POST core/firmware/check >/dev/null || { outcome=error; log "PROBE-FAIL: $node refused firmware/check"; exit 1; }
fwjob "$ip" 600 || { outcome=error; log "PROBE-FAIL: $node firmware/check job"; exit 1; }
stj="$(fwapi "$ip" GET core/firmware/status | tr -d '\000-\037')" || { outcome=error; log "PROBE-FAIL: $node firmware/status unreadable"; exit 1; }
st="$(jq -r '.status // "" | tostring' <<<"$stj")"; from="$(jq -r '.product_version // ""' <<<"$stj")"
to="$(jq -r '[.upgrade_packages[]? | select(.name == "opnsense") | .new_version][0] // ""' <<<"$stj")"
base="$(cat "$FDIR/baseline" 2>/dev/null)"
bv="$(version "$bip")"
act="$(mgmt_fwm_action "$mode" "$st" "$to" "$bv" "$base")"
log "offer on $node: status ${st:-?}, $from → ${to:-none}; BACKUP $bnode runs ${bv:-unread}; the test VM's baseline ${base:-unrecorded} → $act"
case "$act" in
  current) outcome=current; log "$node runs the series head ($from) — nothing to do"; exit 0 ;;
  major)   outcome=major; log "$node is offered a MAJOR ($(jq -r '.upgrade_major_version // "?"' <<<"$stj")) — attended (ADR-152); untouched"; exit 0 ;;
  unknown) outcome=unknown; log "$node: firmware/status '$st' with target '${to:-none}' — not a state the official path names; nothing done"; exit 0 ;;
  wait)    outcome="wait"; log "$node is offered ${to:-?}; the BACKUP runs ${bv:-unread}, the baseline is ${base:-unrecorded} — the BACKUP leg takes the judged version first"; exit 0 ;;
esac

# ── preflight (read-only, in shadow too) ─────────────────────────────────────────────────────────
held="$(mgmt_apply_window_gate)"; rc=$?
case "$rc" in
  0) ;;
  2) outcome=held; log "held by a declared window: $held"; exit 0 ;;
  *) outcome=held; log "the window registry is unreadable — deferring (\"could not look\" is not \"nothing is open\")"; exit 0 ;;
esac
lease=upgrade-lease-router-firmware-master
for l in "$lease" upgrade-lease-router-firmware-backup; do
  li="$(fwr_lease_state "$l")"; case $? in
    0) ;;
    1) outcome=refused; log "lease $l exists ($li) — a firmware pass in flight or one that died; nothing done"; exit 0 ;;
    *) outcome=error; log "PROBE-FAIL: lease $l unreadable"; exit 1 ;;
  esac
done
pool="$(rnode vm-pool "$vnode" 2>&1 | tail -1)"
awk -v p="$pool" -v m="$pmax" 'BEGIN { exit !(p ~ /^[0-9.]+$/ && p + 0 < m + 0) }' ||
  { outcome=refused; log "$node's hypervisor pool at '${pool}'% (max ${pmax}%) — no snapshot written; nothing done"; exit 0; }
for n in "$vnode" "$vbnode"; do
  chk="$(_ans_node_check "$n" 2>&1)"; crc=$?
  [ "$crc" = 0 ] || { outcome=refused; log "opnsense-$n fails the serving-rules check BEFORE any change — nothing done:"; sed 's/^/    /' <<<"$chk"; exit 0; }
done
skew() { _ans_node "$1" 'ifconfig' 2>/dev/null | sed -n 's/.*carp: [A-Z]* vhid [0-9]* advbase [0-9]* advskew \([0-9]*\).*/\1/p' | head -1; }
ts="$(skew "$ip")"; ps="$(skew "$bip")"
pf="$(mgmt_fwm_preferred "$ts" "$ps")"
[ "$pf" = ok ] || { outcome=refused; log "$node is not the skew-preferred MASTER ($pf: advskew '${ts:-?}' vs the peer's '${ps:-?}') — the pair is failed over; a human reads why, nothing done"; exit 0; }
bgp_t="$(fwm_bgp "$ip")"; bgp_p="$(fwm_bgp "$bip")"
lv="BGP unread on $node ('${bgp_t:-}')"
[[ "$bgp_t" =~ ^[0-9]+$ ]] && lv="$(fwm_live "$ip" "$bgp_t")"
[ "$lv" = ok ] && [[ "$bgp_p" =~ ^[0-9]+$ ]] || { outcome=refused; log "the live reads fail BEFORE any change (${lv}; peer BGP '${bgp_p:-unread}') — nothing done"; exit 0; }
log "preflight: no window, no firmware lease, pool ${pool}% < ${pmax}%, check ok on both nodes, $node preferred by advskew ($ts < $ps), live ok (BGP $node $bgp_t, $bnode $bgp_p)"
if [ "$act" = shadow ]; then
  outcome=shadow
  log "[shadow] would update $node $from → $to: window + lease $lease (${cap}m), maintenance enter → canary check on $bnode as MASTER → snapshot $SNAPN → update → confirm in maintenance → leave → check as MASTER | rollback"
  exit 0
fi

# ── begin: window + lease ────────────────────────────────────────────────────────────────────────
fwr_begin "$lease" router-firmware/master \
  "box router firmware, MASTER leg: $node $from → $to through CARP maintenance — mgmt/scripts/mgmt-router-firmware-master.sh (ADR-152 step 4)" \
  "$bnode serves .1 while $node is in maintenance; a bad confirm rolls $node back to snapshot $SNAPN; a revert that does not confirm STOPS with $node left in maintenance (lease + window kept)" \
  "box router firmware MASTER leg under window @WID@ — its revert is the snapshot rollback; an expired lease here is a STOP (the node may be left in CARP maintenance), never a revert PR" || exit 1
log "begun — window $wid, lease $ANS_LEASE_NS/$lease (expected-end $end)"
finish() { fwr_finish "$lease" "$1"; }

# back_out <what happened> <outcome> — the target runs its OLD version, in maintenance: leave, map ==
# original → STOP marker + finish <outcome>; a map that does not come back → `stopped` (re-entered).
back_out() {
  local why="$1" o="$2" c
  fwm_maint "$ip" leave || log "$FWM_WHY"
  c="$(wait_carp "$carp0" 300)"
  if [ "$c" = "$carp0" ]; then
    stop "$o" '%s %s → %s %s: %s; out of maintenance, MASTER again on %s — read the journal (journalctl -u mgmt-router-firmware), then rm this file' \
      "$node" "$from" "$to" "$o" "$why" "$from"
    finish "$o"; return
  fi
  fwm_maint "$ip" enter || log "$FWM_WHY"
  stop stopped '%s %s: %s, and leaving maintenance did not restore the map (%s) — re-entered maintenance; window %s, lease %s kept; a human now' \
    "$node" "$from" "$why" "$(cut -f1,3 <<<"$c" | tr '\t\n' '= ')" "$wid" "$lease"
}

# ── enter maintenance → canary on the peer ───────────────────────────────────────────────────────
if ! fwm_maint "$ip" enter; then log "$FWM_WHY"; back_out "no update run — maintenance enter failed ($FWM_WHY)" maint-failed; exit 1; fi
c="$(wait_carp "$carp1" 300)"
[ "$c" = "$carp1" ] || { back_out "no update run — the pair did not swap in maintenance (read $(cut -f1,3 <<<"$c" | tr '\t\n' '= '))" maint-failed; exit 1; }
log "$node in maintenance, $bnode MASTER — canary settle ${SETTLE}s"
sleep "$SETTLE"
chk="$(_ans_node_check "$vbnode" 2>&1)"; crc=$?
if [ "$crc" != 0 ]; then
  log "CANARY FAILED: $bnode as MASTER on ${bv} fails the serving-rules check:"; sed 's/^/    /' <<<"$chk"
  back_out "no update run — the canary $bnode (on $bv) failed its serving-rules check as MASTER (rc $crc)" canary-failed; exit 1
fi
lv="$(fwm_live "$bip" "$bgp_p")"
if [ "$lv" != ok ]; then
  log "CANARY FAILED: $bnode as MASTER on ${bv} — live: $lv"
  back_out "no update run — the canary $bnode (on $bv) failed live as MASTER ($lv)" canary-failed; exit 1
fi
log "canary ok: $bnode as MASTER on $bv — check ok, DNS + HTTPS through .1, BGP $bgp_p established"

# ── snapshot (in maintenance: it comes back BACKUP) ─────────────────────────────────────────────
if ! so="$(rnode vm-snapshot "$vnode" "$SNAPN" 2>&1)"; then
  sed 's/^/    /' <<<"$so"
  v="$(wait_version "$ip" "$from" 600)"; c="$(wait_carp "$carp1" 300)"
  if [ "$v" = "$from" ] && [ "$c" = "$carp1" ]; then
    fwm_maint "$ip" leave || log "$FWM_WHY"
    c="$(wait_carp "$carp0" 300)"
    if [ "$c" = "$carp0" ]; then
      stop snapshot-failed '%s: snapshot %s failed; MASTER again on %s, nothing changed — a qm/storage fault would repeat the failover daily: read the journal, then rm this file' "$node" "$SNAPN" "$from"
      finish snapshot-failed; exit 1
    fi
    fwm_maint "$ip" enter || log "$FWM_WHY"
  fi
  stop stopped '%s: snapshot failed and the pair did not come back as before (version %s, carp %s) — no update run; window %s, lease %s kept' \
    "$node" "${v:-unread}" "$(cut -f1,3 <<<"$c" | tr '\t\n' '= ')" "$wid" "$lease"
  exit 1
fi
log "snapshot $SNAPN taken"
v="$(wait_version "$ip" "$from" 600)"; c="$(wait_carp "$carp1" 300)"
if [ "$v" != "$from" ] || [ "$c" != "$carp1" ]; then
  stop stopped '%s did not come back as before after the snapshot shutdown (version %s, carp %s) — no update run, left in maintenance; window %s, lease %s kept' \
    "$node" "${v:-unread}" "$(cut -f1,3 <<<"$c" | tr '\t\n' '= ')" "$wid" "$lease"
  exit 1
fi

# ── update → confirm in maintenance → leave → confirm as MASTER | rollback ──────────────────────
log "update $node $from → $to (firmware/update, the official path), in maintenance"
fwapi "$ip" POST core/firmware/update >/dev/null || log "WARN firmware/update POST refused — the confirm decides"
fwjob "$ip" 1500 "$to" || log "WARN the firmware job did not report done — judged by outcome below"
sleep 60
v="$(wait_version "$ip" "$to" 900)"
sleep 60   # settle: services restart after the boot
c="$(wait_carp "$carp1" 300)"
chk="$(_ans_node_check "$vnode" 2>&1)"; crc=$?
why="$(mgmt_fwr_confirm "$to" "$v" "$crc" "$carp1" "$c")"   # by OUTCOME only — never the job's status
if [ "$why" = ok ]; then
  log "confirmed in maintenance: $node runs $to, check ok, still BACKUP — leaving maintenance"
  if fwm_maint "$ip" leave; then
    c="$(wait_carp "$carp0" 300)"
    sleep 60
    chk="$(_ans_node_check "$vnode" 2>&1)"; crc=$?
    why="$(mgmt_fwr_confirm "$to" "$(version "$ip")" "$crc" "$carp0" "$c")"
    [ "$why" = ok ] && { lv="$(fwm_live "$ip" "$bgp_t")"; [ "$lv" = ok ] || why="live: $lv"; }
    [ "$why" = ok ] || why="as MASTER again: $why"
  else
    why="maintenance leave failed: $FWM_WHY"
  fi
  if [ "$why" = ok ]; then
    rnode vm-delsnapshot "$vnode" "$SNAPN" >/dev/null 2>&1 || log "WARN snapshot $SNAPN not dropped — the next pass replaces it"
    echo "$(date +%s) $to" >"$FDIR/master-last-update"
    finish updated; log "CONFIRMED: $node $from → $to — MASTER again, check ok; snapshot dropped, lease deleted, window closed"
    exit 0
  fi
fi
log "confirm FAILED on $node: $why"; sed 's/^/    /' <<<"$chk"
# never roll back the node holding `.1`: key on the LIVE map, not on how we got here (a reboot that lost
# the demotion, a leave that toggled but did not settle) — anything but the swapped map hands over first
c="$(ans_carp_map "$VIP" 2>/dev/null)"
if [ "$c" != "$carp1" ]; then
  fwm_maint "$ip" enter || log "$FWM_WHY"
  c="$(wait_carp "$carp1" 300)"
  if [ "$c" != "$carp1" ]; then
    stop stopped '%s %s → %s failed as MASTER (%s), and re-entering maintenance did not hand .1 over (carp %s) — NO rollback of the serving node; window %s, lease %s kept; a human now' \
      "$node" "$from" "$to" "$why" "$(cut -f1,3 <<<"$c" | tr '\t\n' '= ')" "$wid" "$lease"
    exit 1
  fi
    log "$node back in maintenance, $bnode MASTER — safe to roll back"
fi
log "rolling $node back to $SNAPN (taken in maintenance: it boots BACKUP on $from)"
rok=1; rnode vm-rollback "$vnode" "$SNAPN" >/dev/null 2>&1 || rok=0
v="$(wait_version "$ip" "$from" 900)"
sleep 60
c="$(wait_carp "$carp1" 300)"
chk="$(_ans_node_check "$vnode" 2>&1)"; crc=$?
rwhy="$(mgmt_fwr_confirm "$from" "$v" "$crc" "$carp1" "$c")"
[ "$rok" = 1 ] || rwhy="the rollback command failed; $rwhy"
if [ "$rwhy" = ok ]; then
  back_out "failed ($why); rolled back to $SNAPN and confirmed on $from — the test VM and the BACKUP passed what the MASTER failed" reverted
  [ "$outcome" = reverted ] && log "REVERTED: $node back on $from, MASTER again; STOP marker written"
  exit 1
fi
fwm_maint "$ip" enter || log "$FWM_WHY"   # a rollback that did not confirm may have booted out of maintenance
stop stopped '%s %s → %s failed (%s) AND the rollback to %s did not confirm (%s) — left in maintenance, %s serves; window %s, lease %s kept; a human now' \
  "$node" "$from" "$to" "$why" "$SNAPN" "$rwhy" "$bnode" "$wid" "$lease"
sed 's/^/    /' <<<"$chk"
exit 1
