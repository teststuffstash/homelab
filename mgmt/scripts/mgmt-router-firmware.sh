#!/usr/bin/env bash
# mgmt-router-firmware — router firmware along the rolling path, the TEST-VM LEG (ADR-152 program
# step 4; ROADMAP §Deploy paths; docs/management-box.md §MB3 "Router firmware — the test-VM leg").
# One pass, daily (mgmt-router-firmware.timer):
#
#   mirror     every CARP node's firmware.mirror = policy `router_firmware.mirror` (the box's LAN package
#              cache — docs/management-box.md §The router package mirror), as the `firmware` user; the
#              test VM gets it inside `offer`, after the rollback. Mode on sets, shadow journals.
#   offer      roll test VM 9110 back to `baseline`, run the router's OWN firmware/check (the official
#              path's authority — docs/opnsense-test-vm.md §The official update path), read the answer
#   judge      mgmt_fw_action (pure, fixture-tested): nothing offered → `current`; a MAJOR (status
#              `upgrade`) → `major` (attended until one drill along this path — ADR-152); mode shadow →
#              `shadow` (the would-be run in the journal); else `run`
#   trial      `major` in mode on: the MAJOR TRIAL on the throwaway drill VM, never on 9110 (whose baseline
#              is prod's series) — scripts/opnsense-drill.sh --major <X.Y> --ref <master>: build at the series
#              head, take the major by the official path, converge + probe + compare. Due per
#              mgmt_fw_trial_due (fixture-tested): once per offered major, a PASS fresh for 7 days, a
#              fail/error retried daily. Report-only: the verdict is a metric, the major stays attended.
#              Runs AFTER this pass lets go of 9110's lock (the trial's VM is 9199, its own drill lock).
#   candidate  the series head + the bootstrap's PLUGINS on top of `baseline`, snapshot `candidate`
#              (`baseline` untouched — the leg's revert is the snapshot it never moved)
#   harness    MASTER's scripts/opnsense-test-vm.sh --ref <master> on `candidate`, steps 1 2 4 5 all:
#              the floor converges + reruns, mutations reach the running daemons, a fresh converge is
#              idempotent, every play and every opnsense/*.py converges — master's router code on the
#              new firmware. Router code runs as the sandbox user, as for a PR verdict.
#   promote    PASS → `candidate` becomes `baseline` (its new snaptime invalidates every carried PR
#              verdict, by design — the router verdict's content key); FAIL / could-not-run → discard:
#              back on the old `baseline`, nothing moved; the next day retries.
#
# The CARP nodes' FIRMWARE is not touched here. The `mirror` step is this leg's ONE write to a CARP node,
# the MASTER included: a firmware SETTING (where packages are fetched from), as the `firmware` user, read
# back, never a reset to the default. It takes no lease: it installs nothing, changes no serving config,
# reboots nothing, and a wrong value shows as that node's MgmtRouterFirmwareUnread (it can no longer read
# an offer) — the next pass, or a policy edit, sets it again. The BACKUP leg (mgmt-router-firmware-backup.sh,
# run right after this pass by the same unit) installs only the version this leg records as the baseline
# ($FDIR/baseline); the MASTER leg (through carp-maintenance) is not built. Those legs change installed
# firmware and open the ⚓ lease. This leg's test-VM half takes none: its target is no production state,
# and its revert is structural (the baseline moves only on PASS).
# It holds the ROUTER VERDICT's flock for the whole pass — one VM; a PR verdict waits a tick.
#
# Usage: mgmt/scripts/mgmt-router-firmware.sh      one pass (the unit)
# Env: mgmt-lib.sh's (the clone's GitHub read), OPN_TESTVM_API_KEY/OPN_TESTVM_API_SECRET (the test
# VM's own pair), OPN_FIRMWARE_API_KEY/OPN_FIRMWARE_API_SECRET (the nodes' `firmware` user), OPN_TEST_PVE_KEY (the hypervisor key), MGMT_ROUTER_DIR (the verdict's dir and lock),
# MGMT_ROUTER_RUN_AS (the sandbox user), MGMT_ROUTER_FIRMWARE_TEXTFILE (unset = no metrics).
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=mgmt-lib.sh
. "$HERE/mgmt-lib.sh"

# mgmt_fw_action <mode> <offer status> <offered version> <missing plugins (count)> → one word:
#   off | current | major | unknown | shadow | run
mgmt_fw_action() {
  local mode="$1" st="$2" to="$3" miss="${4:-0}"
  case "$mode" in off) echo off; return ;; shadow|on) ;; *) echo off; return ;; esac
  case "$st" in
    none) [ "$miss" -gt 0 ] || { echo current; return; } ;;
    upgrade) echo major; return ;;
    update) [ -n "$to" ] || { echo unknown; return; } ;;
    *) echo unknown; return ;;
  esac
  [ "$mode" = on ] && echo run || echo shadow
}
# mgmt_fw_outcome <action> <harness rc or ""> → the pass's outcome label
mgmt_fw_outcome() {
  case "$1" in
    run) case "$2" in 0) echo promoted ;; 1) echo failed ;; *) echo error ;; esac ;;
    *) echo "$1" ;;
  esac
}
# mgmt_fw_clock <mode> <action> → keep (mode on and an offer stands: run, major, unknown) | clear
mgmt_fw_clock() { [ "$1" = on ] || { echo clear; return; }; case "$2" in run|major|unknown) echo keep ;; *) echo clear ;; esac; }
MGMT_FW_OUTCOMES='off current major unknown shadow promoted failed error'
# mgmt_fw_trial_due <offered major> <now> <last trial: major result epoch | ""> → run | skip
#   another major than the last trial's (or none yet) → run; the same major: a pass younger than 7 days
#   → skip, anything else (an older pass, a fail, an error) → run — the daily timer is the retry cadence.
mgmt_fw_trial_due() {
  local want="$1" now="$2" lm="${3:-}" lr="${4:-}" lt="${5:-0}"
  [ -n "$want" ] || { echo skip; return; }
  [ "$lm" = "$want" ] || { echo run; return; }
  [ "$lr" = pass ] && [ $(( now - lt )) -lt $(( 7 * 86400 )) ] && { echo skip; return; }
  echo run
}
# mgmt_fw_mirror_action <mode> <wanted mirror> <node's mirror> → leave | ok | set | shadow
#   no mirror in the policy → leave (the leg never resets a node to the default); already it → ok
mgmt_fw_mirror_action() {
  [ -n "$2" ] || { echo leave; return; }
  [ "$3" = "$2" ] && { echo ok; return; }
  case "$1" in on) echo set ;; shadow) echo shadow ;; *) echo leave ;; esac
}
# mgmt_fw_trial_result <drill rc> → pass | fail | error   (the drill: 0 passed, 1 a stage failed, 2 refused)
mgmt_fw_trial_result() { case "$1" in 0) echo pass ;; 1) echo fail ;; *) echo error ;; esac; }
MGMT_FW_TRIAL_RESULTS='pass fail error'

[ "${MGMT_ROUTER_FIRMWARE_LIB_ONLY:-0}" = 1 ] && return 0 2>/dev/null

ORG="${ORG:-teststuffstash}"; MGMT_REPO="${MGMT_REPO:-homelab}"
REPO_URL="${MGMT_REPO_URL:-https://github.com/${ORG}/${MGMT_REPO}.git}"
RDIR="${MGMT_ROUTER_DIR:-/var/lib/mgmt-router}"
RUN_AS="${MGMT_ROUTER_RUN_AS:-mgmt-opnsense-test}"
TEXTFILE="${MGMT_ROUTER_FIRMWARE_TEXTFILE:-}"
RUN_TIMEOUT="${MGMT_ROUTER_FIRMWARE_RUN_TIMEOUT:-5400}"   # s — the harness on 5 steps is ~25–35 min
TVM_HOST=192.168.2.67; TVM_VMID=9110; TVM_PVE=192.168.2.59
PVE_KEY="${OPN_TEST_PVE_KEY:-/var/lib/mgmt/pve-ssh/id_ed25519}"
STEPS="1 2 4 5 all"
REPO="$RDIR/homelab"; export REPO
FDIR="$RDIR/firmware"
mkdir -p "$RDIR/runs" "$FDIR"; chmod 0711 "$RDIR"; chmod 0700 "$FDIR"

exec 8>"$RDIR/.lock"; flock -n 8 || { log "the router verdict holds test VM 9110 — this pass does nothing (the timer retries)"; exit 0; }

mode=off; outcome=""; from=""; to=""; T0=$(date +%s)
metrics() {
  [ -n "$TEXTFILE" ] || return 0
  local tmp="$TEXTFILE.$$" o m lp=0 lpv=""
  [ -s "$FDIR/last-promote" ] && read -r lp lpv <"$FDIR/last-promote"
  {
    echo "# HELP mgmt_router_firmware_leg_last_run_timestamp_seconds End of the last firmware-leg pass (docs/management-box.md §MB3 Router firmware — the test-VM leg)."
    echo "# TYPE mgmt_router_firmware_leg_last_run_timestamp_seconds gauge"
    echo "mgmt_router_firmware_leg_last_run_timestamp_seconds{leg=\"test-vm\"} $(date +%s)"
    echo "# HELP mgmt_router_firmware_leg_mode 1 for the leg's mode in master's policy (router_firmware.mode)."
    echo "# TYPE mgmt_router_firmware_leg_mode gauge"
    for m in off shadow on; do echo "mgmt_router_firmware_leg_mode{leg=\"test-vm\",mode=\"$m\"} $([ "$m" = "$mode" ] && echo 1 || echo 0)"; done
    echo "# HELP mgmt_router_firmware_leg_outcome 1 for the last pass's outcome."
    echo "# TYPE mgmt_router_firmware_leg_outcome gauge"
    for o in $MGMT_FW_OUTCOMES; do echo "mgmt_router_firmware_leg_outcome{leg=\"test-vm\",outcome=\"$o\"} $([ "$o" = "$outcome" ] && echo 1 || echo 0)"; done
    echo "# HELP mgmt_router_firmware_leg_duration_seconds Wall time of the last pass."
    echo "# TYPE mgmt_router_firmware_leg_duration_seconds gauge"
    echo "mgmt_router_firmware_leg_duration_seconds{leg=\"test-vm\"} $(( $(date +%s) - T0 ))"
    if [ -s "$FDIR/first-offered" ]; then
      echo "# HELP mgmt_router_firmware_leg_offered_since_timestamp_seconds When the leg (mode on) first saw the update it has not promoted yet — its own clock: the live VM runs the candidate during a pass, so the probe's role=\"test\" reading cannot keep it."
      echo "# TYPE mgmt_router_firmware_leg_offered_since_timestamp_seconds gauge"
      echo "mgmt_router_firmware_leg_offered_since_timestamp_seconds{leg=\"test-vm\"} $(cat "$FDIR/first-offered")"
    fi
    echo "# HELP mgmt_router_firmware_leg_last_promote_timestamp_seconds When the leg last moved the baseline (0 = never)."
    echo "# TYPE mgmt_router_firmware_leg_last_promote_timestamp_seconds gauge"
    echo "mgmt_router_firmware_leg_last_promote_timestamp_seconds{leg=\"test-vm\",version=\"$(printf '%s' "${lpv:-}" | tr -cd 'A-Za-z0-9._-')\"} ${lp:-0}"
    if [ -s "$FDIR/major-trial" ]; then
      local tm tr tt r
      read -r tm tr tt <"$FDIR/major-trial"; tm="$(printf '%s' "$tm" | tr -cd '0-9.')"
      echo "# HELP mgmt_router_firmware_major_trial_result 1 for the last MAJOR TRIAL's result on the drill VM (docs/opnsense-test-vm.md §The major trial)."
      echo "# TYPE mgmt_router_firmware_major_trial_result gauge"
      for r in $MGMT_FW_TRIAL_RESULTS; do echo "mgmt_router_firmware_major_trial_result{leg=\"test-vm\",major=\"$tm\",result=\"$r\"} $([ "$r" = "$tr" ] && echo 1 || echo 0)"; done
      echo "# HELP mgmt_router_firmware_major_trial_timestamp_seconds When the last major trial ended."
      echo "# TYPE mgmt_router_firmware_major_trial_timestamp_seconds gauge"
      echo "mgmt_router_firmware_major_trial_timestamp_seconds{leg=\"test-vm\",major=\"$tm\"} ${tt:-0}"
    fi
  } >"$tmp" && mv -f "$tmp" "$TEXTFILE"
}
trap metrics EXIT

mgmt_clone "$REPO" "$REPO_URL" || { log "PROBE-FAIL: clone/fetch of $REPO_URL failed"; outcome=error; exit 1; }
mgmt_tree_path "$REPO" || log "WARN a tree-locked tool is unresolvable from $REPO/devbox.lock"
POL="$(mgmt_policy_load "$REPO" origin/master)" || { outcome=error; exit 1; }
mode="$(mgmt_policy_get "$POL" '.router_firmware.mode // "off"')" || mode=off
mirror="$(mgmt_policy_get "$POL" '.router_firmware.mirror // ""')" || mirror=""
rm -f "$POL"
case "$mode" in off|shadow|on) ;; *) log "policy: router_firmware.mode '$mode' unknown — off"; mode=off ;; esac
[ "$mode" != off ] || { outcome=off; log "router_firmware.mode off — nothing to do"; exit 0; }

# master's scripts, from a detached worktree (never the head of anything)
WT="$RDIR/firmware-wt"
git -C "$REPO" worktree remove --force "$WT" >/dev/null 2>&1 || rm -rf "$WT"
git -C "$REPO" worktree prune
git -C "$REPO" worktree add --quiet --detach "$WT" origin/master || { log "PROBE-FAIL: worktree"; outcome=error; exit 1; }
BSHA="$(git -C "$REPO" rev-parse origin/master)"
trap 'git -C "$REPO" worktree remove --force "$WT" >/dev/null 2>&1; metrics' EXIT

boot() { # bootstrap verbs with the test VM's own pair (the wallet is never on the box)
  local m=""; [ "$mode" = on ] && m="$mirror"   # offer sets it after the rollback; shadow journals only
  env OPN_TEST_API_KEY="${OPN_TESTVM_API_KEY:-}" OPN_TEST_API_SECRET="${OPN_TESTVM_API_SECRET:-}" OPN_FW_MIRROR="$m" \
      OPN_TEST_PVE_KEY="$PVE_KEY" OPN_TEST_HOST="$TVM_HOST" OPN_TEST_VMID="$TVM_VMID" OPN_TEST_PVE="$TVM_PVE" \
      bash "$WT/scripts/opnsense-test-vm-bootstrap.sh" "$@"
}
[ -n "${OPN_TESTVM_API_KEY:-}" ] && [ -n "${OPN_TESTVM_API_SECRET:-}" ] || { log "PROBE-FAIL: no OPN_TESTVM_API_* pair"; outcome=error; exit 1; }

# node_mirrors — every CARP node's firmware.mirror = the policy's `mirror` (mode on; shadow journals).
# The `firmware` user's pair (the only ACL that reaches firmware settings — the belt's identity), never
# `automation`. Never fails the pass: a node that cannot fetch is the belt's MgmtRouterFirmwareUnread.
fw_api() { # <host> GET <path> | <host> POST <path> <json> — the pair on stdin as a curl config, never argv
  local h="$1" m="$2" p="$3"
  if [ "$m" = POST ]; then
    printf 'user = "%s:%s"\n' "$OPN_FIRMWARE_API_KEY" "$OPN_FIRMWARE_API_SECRET" |
      curl -sfk -m 30 -K - -X POST -H 'Content-Type: application/json' -d "$4" "https://$h/api/$p"
  else
    printf 'user = "%s:%s"\n' "$OPN_FIRMWARE_API_KEY" "$OPN_FIRMWARE_API_SECRET" | curl -sfk -m 30 -K - "https://$h/api/$p"
  fi
}
node_mirrors() {
  local inv="$WT/ansible/router-nodes/inventory.yml" name host cur have a
  [ -n "$mirror" ] || return 0
  [ -n "${OPN_FIRMWARE_API_KEY:-}" ] && [ -n "${OPN_FIRMWARE_API_SECRET:-}" ] ||
    { log "WARN mirror: no OPN_FIRMWARE_API_* pair — node mirrors not read"; return 0; }
  while read -r name host; do
    [ -n "$host" ] || continue
    cur="$(fw_api "$host" GET core/firmware/get)" && have="$(jq -er '.firmware.mirror' <<<"$cur")" ||
      { log "WARN mirror: $name firmware/get unreadable"; continue; }
    a="$(mgmt_fw_mirror_action "$mode" "$mirror" "$have")"
    case "$a" in
      ok) log "mirror: $name already on $mirror" ;;
      shadow) log "[shadow] mirror: would set $name ${have:-(default)} → $mirror" ;;
      set)
        if fw_api "$host" POST core/firmware/set "$(jq -c --arg m "$mirror" '.firmware.mirror = $m' <<<"$cur")" >/dev/null &&
           [ "$(fw_api "$host" GET core/firmware/get | jq -r '.firmware.mirror')" = "$mirror" ]; then
          log "mirror: $name ${have:-(default)} → $mirror"
        else log "WARN mirror: $name set to $mirror failed or did not read back"; fi ;;
    esac
  done < <(_yq -r '.all.children.opnsense.hosts | to_entries[] | "\(.key) \(.value.ansible_host)"' "$inv" 2>/dev/null)
}
node_mirrors

# major_trial <X.Y> — the MAJOR TRIAL on the drill VM (report-only; see the header's `trial`). Never fails
# the pass: the leg's outcome stays `major`, the verdict is the trial's own record + metric.
major_trial() {
  local m="$1" lm='' lr='' lt=0 due rc res
  grep -Eq '^[0-9]+\.[0-9]+$' <<< "$m" || { log "major trial: offered major '$m' is not a series — skipped"; return 0; }
  [ -s "$FDIR/major-trial" ] && read -r lm lr lt <"$FDIR/major-trial"
  due="$(mgmt_fw_trial_due "$m" "$(date +%s)" "$lm" "$lr" "$lt")"
  [ "$due" = run ] || { log "major trial: $m passed $(( ($(date +%s) - lt) / 86400 )) d ago — fresh, not re-run"; return 0; }
  exec 8>&-   # 9110's lock: the trial runs on the drill VM, a PR verdict may take 9110 meanwhile
  log "major trial: $m on the drill VM — scripts/opnsense-drill.sh --major $m --ref master@${BSHA:0:8}"
  local work; work="$RDIR/runs/major-$(date -u +%Y%m%dT%H%M%S)"; mkdir -p "$work"
  env -u OPN_TESTVM_API_KEY -u OPN_TESTVM_API_SECRET OPN_DRILL_WORKDIR="$work/drill" \
    bash "$WT/scripts/opnsense-drill.sh" --major "$m" --ref "$BSHA" >"$work.log" 2>&1
  rc=$?
  res="$(mgmt_fw_trial_result "$rc")"
  sed 's/^/    | /' "$work.log"
  echo "$m $res $(date +%s)" >"$FDIR/major-trial"
  log "major trial: $m → $res (drill rc=$rc) — the major stays attended (ADR-152); report above"
  find "$RDIR/runs" -mindepth 1 -maxdepth 1 -name 'major-*' -mtime +30 -exec rm -rf {} + 2>/dev/null
  return 0
}

offer="$(boot offer | tail -1)" || { log "PROBE-FAIL: offer failed"; outcome=error; boot discard >/dev/null 2>&1; exit 1; }
st="$(jq -r '.status' <<<"$offer" 2>/dev/null)"; from="$(jq -r '.from' <<<"$offer" 2>/dev/null)"
to="$(jq -r '.to' <<<"$offer" 2>/dev/null)"; miss="$(jq -r '.missing | length' <<<"$offer" 2>/dev/null || echo 0)"
act="$(mgmt_fw_action "$mode" "$st" "$to" "$miss")"
log "offer on baseline: $offer → $act"
# the version the test VM's baseline holds — what master's harness has judged. The BACKUP leg
# (mgmt-router-firmware-backup.sh) installs exactly this on the CARP BACKUP, never anything newer.
[ -n "$from" ] && [ "$from" != null ] && printf '%s\n' "$from" >"$FDIR/baseline"
# the leg's OWN offered clock (the belt's): kept from the first standing offer across failed/error/major
# passes in mode on, cleared when the baseline is current, by a promote, and in shadow (an `on` flip
# starts it fresh). mgmt_fw_clock <mode> <action> → keep | clear (fixture-tested).
case "$(mgmt_fw_clock "$mode" "$act")" in
  keep)  [ -s "$FDIR/first-offered" ] || date +%s >"$FDIR/first-offered" ;;
  clear) rm -f "$FDIR/first-offered" ;;
esac
case "$act" in
  current) outcome=current; log "baseline $from is the series head — nothing to do"; exit 0 ;;
  major)   outcome=major; major="$(jq -r .major <<<"$offer")"
           log "a MAJOR is offered ($major) — attended until one drill along this path (ADR-152); 9110 untouched"
           if [ "$mode" = on ]; then major_trial "$major"
           else log "[shadow] would run the major trial for $major on the drill VM (scripts/opnsense-drill.sh --major $major)"; fi
           exit 0 ;;
  unknown) outcome=unknown; log "firmware/status answered '$st' — not a state the official path names; nothing done"; exit 0 ;;
  shadow)  outcome=shadow; log "[shadow] would build candidate $from → ${to:-plugins}, run master@${BSHA:0:8}'s harness (steps $STEPS) on it, promote on PASS"; exit 0 ;;
esac

# run: candidate → harness → promote | discard
log "candidate: $from → ${to:-(plugins only)} on top of baseline"
if ! boot candidate; then
  log "candidate build failed — discarding (baseline untouched)"; boot discard || true; outcome=error; exit 1
fi
work="$RDIR/runs/firmware-$(date -u +%Y%m%dT%H%M%S)"; rm -rf "$work"; mkdir -p "$work"
t0=$(date +%s)
setsid env -i PATH="$PATH" HOME="${HOME:-/root}" LANG=C.UTF-8 MGMT_BOX=1 \
  OPN_TEST_HOST="$TVM_HOST" OPN_TEST_VMID="$TVM_VMID" OPN_TEST_PVE="$TVM_PVE" OPN_TEST_SNAPSHOT=candidate OPN_TEST_PVE_KEY="$PVE_KEY" \
  OPN_TEST_API_KEY="$OPN_TESTVM_API_KEY" OPN_TEST_API_SECRET="$OPN_TESTVM_API_SECRET" \
  OPN_TEST_RUN_AS="$RUN_AS" OPN_TEST_WORKDIR="$work" \
  bash "$WT/scripts/opnsense-test-vm.sh" --ref "$BSHA" --steps "$STEPS" >"$work.log" 2>&1 &
hp=$!
while kill -0 "$hp" 2>/dev/null; do
  sleep 30
  if [ $(( $(date +%s) - t0 )) -gt "$RUN_TIMEOUT" ]; then
    log "harness over ${RUN_TIMEOUT}s — stopping it"; kill -TERM -- "-$hp" 2>/dev/null; sleep 20; kill -KILL -- "-$hp" 2>/dev/null; break
  fi
done
wait "$hp"; rc=$?
sed 's/^/    /' "$work.log"
[ -f "$work/report.md" ] && { log "report:"; sed 's/^/    | /' "$work/report.md"; }
outcome="$(mgmt_fw_outcome run "$rc")"
case "$outcome" in
  promoted)
    if boot promote; then
      echo "$(date +%s) ${to:-$from}" >"$FDIR/last-promote"; rm -f "$FDIR/first-offered"
      printf '%s\n' "${to:-$from}" >"$FDIR/baseline"
      log "PASS in $(( ($(date +%s) - t0) / 60 )) min — baseline moved $from → ${to:-$from} (master@${BSHA:0:8})"
    else
      log "PASS but promote failed — VM state needs a look (bootstrap status)"; outcome=error; exit 1
    fi ;;
  *)
    log "harness rc=$rc ($outcome) on candidate ${to:-?} — discarding; baseline stays $from"
    boot discard || log "WARN discard failed — the next pass's offer rolls back to baseline anyway" ;;
esac
find "$RDIR/runs" -mindepth 1 -maxdepth 1 -name 'firmware-*' -mtime +30 -exec rm -rf {} + 2>/dev/null
# a FAIL is a verdict, not a unit failure (the belt reads the outcome); only could-not-run fails the unit
[ "$outcome" != error ]
