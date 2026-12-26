# mgmt-router-firmware-carp-lib — the helpers the two CARP-node firmware legs share (ADR-152 program
# step 4): mgmt-router-firmware-backup.sh (the BACKUP leg) and mgmt-router-firmware-master.sh (the MASTER
# leg). Definitions only — sourcing it runs nothing. The caller has sourced mgmt-lib.sh + mgmt-ansible.sh
# and sets VIP, REPO (the detached worktree), CLONE, ANS_LEASE_NS, and for the bracket: cap, from, to, node.
# shellcheck shell=bash
# shellcheck disable=SC2154  # cap/from/to/node/mode/outcome/T0/TEXTFILE/VIP are the sourcing leg's globals (header)

# mgmt_fwr_confirm <want version> <running version> <check rc> <want map> <map now> → ok | why
mgmt_fwr_confirm() {
  local why=""
  [ "$2" = "$1" ] || why="running '${2:-unread}', want $1"
  [ "$3" = 0 ] || why="${why:+$why; }serving-rules check failed (rc $3)"
  [ -n "$4" ] && [ "$5" = "$4" ] || why="${why:+$why; }the CARP map moved: $(cut -f1,3 <<<"$4" | tr '\t\n' '= ')→ $(cut -f1,3 <<<"$5" | tr '\t\n' '= ')"
  echo "${why:-ok}"
}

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
wait_carp() { ans_wait_carp "$VIP" "$@"; }   # <want map> <deadline-s> — mgmt-ansible.sh's, one home

# fwr_worktree <dir> — master's scripts from a detached worktree (never the head of anything); REPO points
# at it, so the mgmt-ansible.sh seams (_ans_node_check, ans_carp_map's inventory) read master. Sets CLONE +
# REPO and the EXIT trap (worktree removed, then the caller's `metrics`).
fwr_worktree() {
  WT="$1"
  git -C "$REPO" worktree remove --force "$WT" >/dev/null 2>&1 || rm -rf "$WT"
  git -C "$REPO" worktree prune
  git -C "$REPO" worktree add --quiet --detach "$WT" origin/master || return 1
  CLONE="$REPO"; REPO="$WT"
  trap 'git -C "$CLONE" worktree remove --force "$WT" >/dev/null 2>&1; metrics' EXIT
}
# fwr_begin <lease> <subject> <window reason> <window note> <lease reason> — a declared window + the ⚓ lease
# (cap_min = $cap); `@WID@` in <lease reason> becomes the window id. Sets wid + end. rc 1 + outcome=error on any failure (a lease that does not create closes
# the window again); rc 1 + outcome=refused when the router config converge started meanwhile. The caller logs "begun".
fwr_begin() {
  local lease="$1" subj="$2" wo
  wo="$(_awin open --reason "$3" --alerts none --minutes "$(( cap + 30 ))" --note "$4" 2>&1)" ||
    { outcome=error; log "PROBE-FAIL: window did not open ($(tail -1 <<<"$wo"))"; return 1; }
  wid="$(sed -n 's/^✓ window \([^ ]*\) open .*/\1/p' <<<"$wo" | head -1)"
  [ -n "$wid" ] || { outcome=error; log "PROBE-FAIL: window id unreadable"; return 1; }
  end="$(_ans_date "+${cap} minutes")"
  jq -n --arg n "$lease" --arg ns "$ANS_LEASE_NS" --arg l "$ANS_LEASE_LABEL" --arg from "$from" --arg to "$to" \
        --arg end "$end" --arg node "$node" --arg sha "$(git -C "$CLONE" rev-parse origin/master)" \
        --arg subj "$subj" --arg reason "${5//@WID@/$wid}" \
    '{apiVersion:"v1", kind:"ConfigMap", metadata:{name:$n, namespace:$ns, labels:{($l):"true"}},
      data:{subject:$subj, chart:$node, sha:$sha, from:$from, to:$to, "expected-end":$end, "max-end":$end,
            by:"mgmt-router-firmware", reason:$reason}}' |
    _ak create -f - >/dev/null 2>&1 ||
    { outcome=error; log "PROBE-FAIL: lease not created — closing the window, nothing done"; _awin close --id "$wid" --tail-min 0 >/dev/null 2>&1; return 1; }
  # the router config converge, read AGAIN now that our lease stands (mgmt-ansible.sh reads ours the same
  # way): two passes that start together cannot both miss each other
  local cg crc
  cg="$(ans_router_cfg_gate)"; crc=$?
  if [ "$crc" != 0 ]; then
    if [ "$crc" = 2 ]; then outcome=error; log "PROBE-FAIL: $cg — lease deleted, window closed, nothing done"
    else outcome=refused; log "$cg — appeared while this pass read; lease deleted, window closed, nothing done"; fi
    _ak -n "$ANS_LEASE_NS" delete cm "$lease" >/dev/null 2>&1 || true
    _awin close --id "$wid" --tail-min 0 >/dev/null 2>&1 || true; return 1
  fi
}
# fwr_finish <lease> <outcome> — lease + window ended (updated / reverted / …); `stopped` keeps both
fwr_finish() {
  _ak -n "$ANS_LEASE_NS" delete cm "$1" >/dev/null 2>&1 || log "WARN lease $1 not deleted — the lease loop reads it at expiry"
  _awin close --id "$wid" >/dev/null 2>&1 || log "WARN window $wid not closed — it lapses at its until"
  outcome="$2"
}

# fwr_metrics <leg> <LEG> <outcomes> <stopped-file> <last-update-file> <stopped help> — the leg's textfile
# (TEXTFILE; unset = none): mgmt_router_firmware_<leg>_{last_run,mode,outcome,stopped,duration,last_update}.
# Reads mode, outcome, T0.
fwr_metrics() {
  [ -n "$TEXTFILE" ] || return 0
  local leg="$1" LEG="$2" outs="$3" tmp="$TEXTFILE.$$" o m lu=0 luv="" p="mgmt_router_firmware_$1"
  [ -s "$5" ] && read -r lu luv <"$5"
  {
    echo "# HELP ${p}_last_run_timestamp_seconds End of the last ${LEG}-leg pass (docs/management-box.md §MB3 Router firmware — the ${LEG} leg)."
    echo "# TYPE ${p}_last_run_timestamp_seconds gauge"
    echo "${p}_last_run_timestamp_seconds $(date +%s)"
    echo "# HELP ${p}_mode 1 for the leg's mode in master's policy (router_firmware.${leg}.mode)."
    echo "# TYPE ${p}_mode gauge"
    for m in off shadow on; do echo "${p}_mode{mode=\"$m\"} $([ "$m" = "$mode" ] && echo 1 || echo 0)"; done
    echo "# HELP ${p}_outcome 1 for the last pass's outcome."
    echo "# TYPE ${p}_outcome gauge"
    for o in $outs; do echo "${p}_outcome{outcome=\"$o\"} $([ "$o" = "$outcome" ] && echo 1 || echo 0)"; done
    echo "# HELP ${p}_stopped $6"
    echo "# TYPE ${p}_stopped gauge"
    echo "${p}_stopped $([ -s "$4" ] && echo 1 || echo 0)"
    echo "# HELP ${p}_duration_seconds Wall time of the last pass."
    echo "# TYPE ${p}_duration_seconds gauge"
    echo "${p}_duration_seconds $(( $(date +%s) - T0 ))"
    echo "# HELP ${p}_last_update_timestamp_seconds When the leg last confirmed an update on the ${LEG} (0 = never)."
    echo "# TYPE ${p}_last_update_timestamp_seconds gauge"
    echo "${p}_last_update_timestamp_seconds{version=\"$(printf '%s' "${luv:-}" | tr -cd 'A-Za-z0-9._-')\"} ${lu:-0}"
  } >"$tmp" && mv -f "$tmp" "$TEXTFILE"
}
