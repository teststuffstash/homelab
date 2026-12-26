#!/usr/bin/env bash
# mgmt-router-firmware-test — fixture test of the firmware leg's JUDGEMENT (mgmt/scripts/mgmt-router-firmware.sh,
# docs/management-box.md §MB3 "Router firmware — the test-VM leg") and of policy/mgmt/plan-input.yaml's
# `router_firmware` row as committed HERE. No network, no VM. Part of `devbox run mgmt-policy-test`.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
export REPO="$HERE/../.."
export MGMT_ROUTER_FIRMWARE_LIB_ONLY=1
# shellcheck source=mgmt-router-firmware.sh
. "$HERE/mgmt-router-firmware.sh"
POL="$REPO/policy/mgmt/plan-input.yaml"

pass=0; fail=0
ok() { pass=$((pass+1)); echo "PASS $1"; }
no() { fail=$((fail+1)); echo "FAIL $1 — $2"; }
act() { # <mode> <status> <to> <missing> <want>
  local got; got="$(mgmt_fw_action "$1" "$2" "$3" "$4")"
  [ "$got" = "$5" ] && ok "action $1/$2/${3:--}/$4 → $5" || no "action $1/$2/${3:--}/$4" "want $5, got $got"
}
act off    update  26.7.10p1 0 off
act bogus  update  26.7.10p1 0 off
act on     none    ""        0 current
act shadow none    ""        0 current
act on     none    ""        1 run          # a plugin added to PLUGINS: candidate installs it
act shadow none    ""        1 shadow
act on     update  26.7.10p1 0 run
act shadow update  26.7.10p1 0 shadow
act on     update  ""        0 unknown      # an update with no readable target is never acted on
act on     upgrade 27.1      0 major        # majors stay attended (ADR-152)
act shadow upgrade 27.1      0 major
act on     ""      ""        0 unknown
act on     error   ""        0 unknown

out() { local got; got="$(mgmt_fw_outcome "$1" "$2")"; [ "$got" = "$3" ] && ok "outcome $1/${2:--} → $3" || no "outcome $1/${2:--}" "want $3, got $got"; }
out run 0 promoted
out run 1 failed
out run 2 error
out run 137 error
out current "" current
out shadow "" shadow

clk() { local got; got="$(mgmt_fw_clock "$1" "$2")"; [ "$got" = "$3" ] && ok "clock $1/$2 → $3" || no "clock $1/$2" "want $3, got $got"; }
clk on run keep          # a candidate built (it may fail daily): the clock runs from the first offer
clk on major keep
clk on unknown keep
clk on current clear
clk shadow run clear     # shadow never starts it — an `on` flip starts fresh
clk shadow major clear
clk off run clear

# the MAJOR TRIAL's cadence: once per offered major, a pass fresh for 7 days, fail/error retried daily
NOW=1800000000; D=86400
due() { local got; got="$(mgmt_fw_trial_due "$1" "$NOW" "$2" "$3" "$4")"; [ "$got" = "$5" ] && ok "trial-due $1 last=${2:--}/${3:--}/${4:--} → $5" || no "trial-due $1 last=${2:--}/${3:--}" "want $5, got $got"; }
due 27.1 ""   ""    ""                  run    # never trialled
due 27.1 26.1 pass  $((NOW - D))        run    # another major's record does not count
due 27.1 27.1 pass  $((NOW - D))        skip   # a fresh pass
due 27.1 27.1 pass  $((NOW - 8 * D))    run    # a pass older than 7 days re-runs
due 27.1 27.1 fail  $((NOW - 3600))     run    # a fail retries on the next daily pass
due 27.1 27.1 error $((NOW - 3600))     run
due ""   27.1 pass  $((NOW - D))        skip   # no major named → nothing to trial
res() { local got; got="$(mgmt_fw_trial_result "$1")"; [ "$got" = "$2" ] && ok "trial-result rc=$1 → $2" || no "trial-result rc=$1" "want $2, got $got"; }
res 0 pass; res 1 fail; res 2 error; res 143 error
for r in pass fail error; do
  case " $MGMT_FW_TRIAL_RESULTS " in *" $r "*) ok "trial label $r declared" ;; *) no "trial label $r" "not in MGMT_FW_TRIAL_RESULTS" ;; esac
done

# the mirror step: never resets a node to the default, never writes outside mode on
mir() { local got; got="$(mgmt_fw_mirror_action "$1" "$2" "$3")"; [ "$got" = "$4" ] && ok "mirror $1/${2:--}/${3:--} → $4" || no "mirror $1/${2:--}/${3:--}" "want $4, got $got"; }
M=http://192.168.2.53
mir on     "" ""                      leave    # no mirror in the policy: leave every node alone
mir on     "" https://pkg.opnsense.org leave
mir on     $M $M                      ok
mir on     $M ""                      set
mir on     $M https://pkg.opnsense.org set
mir shadow $M ""                      shadow
mir off    $M ""                      leave
mir bogus  $M ""                      leave

# every outcome the script can write is in the label list the metric pre-initialises
for o in off current major unknown shadow promoted failed error; do
  case " $MGMT_FW_OUTCOMES " in *" $o "*) ok "label $o declared" ;; *) no "label $o" "not in MGMT_FW_OUTCOMES" ;; esac
done

# ── the BACKUP leg (mgmt-router-firmware-backup.sh): only the version the test VM's baseline holds ──
# shellcheck source=mgmt-router-firmware-backup.sh
. "$HERE/mgmt-router-firmware-backup.sh"
bact() { local got; got="$(mgmt_fwb_action "$1" "$2" "$3" "$4")"; [ "$got" = "$5" ] && ok "backup action $1/$2/${3:--}/${4:--} → $5" || no "backup action $1/$2/${3:--}/${4:--}" "want $5, got $got"; }
bact off    update  26.7.10p2 26.7.10p2 off
bact bogus  update  26.7.10p2 26.7.10p2 off
bact on     none    ""        26.7.10p2 current
bact on     upgrade ""        26.7.10p2 major     # majors stay attended
bact on     update  26.7.10p2 26.7.10p2 run
bact shadow update  26.7.10p2 26.7.10p2 shadow
bact on     update  26.7.10p2 26.7.10p1 wait      # the test VM has not judged p2 yet
bact on     update  26.7.10p2 ""        wait      # no baseline recorded → never run
bact on     update  ""        26.7.10p2 unknown
bact on     error   26.7.10p2 26.7.10p2 unknown
bact on     ""      ""        ""        unknown
C0=$'opnsense-nx02\t192.168.2.70\tMASTER\nopnsense-pve\t192.168.2.71\tBACKUP'
C1=$'opnsense-nx02\t192.168.2.70\tBACKUP\nopnsense-pve\t192.168.2.71\tMASTER'
bcf() { local got; got="$(mgmt_fwb_confirm "$1" "$2" "$3" "$4" "$5")"; case "$got" in "${6%\*}"*) ok "backup confirm $7 → ${got:0:60}" ;; *) no "backup confirm $7" "want $6, got $got" ;; esac; }
bcf 26.7.10p2 26.7.10p2 0 "$C0" "$C0" ok                       "all good"
bcf 26.7.10p2 26.7.10p3 0 "$C0" "$C0" "running '26.7.10p3'*"  "a head newer than judged"
bcf 26.7.10p2 ""        0 "$C0" "$C0" "running 'unread'*"     "API never came back"
bcf 26.7.10p2 26.7.10p2 1 "$C0" "$C0" "serving-rules check*"  "check failed"
bcf 26.7.10p2 26.7.10p2 0 "$C0" "$C1" "the CARP map moved*"   "the pair failed over"
bcf 26.7.10p2 26.7.10p2 0 "$C0" ""    "the CARP map moved*"   "the map unreadable"
bcf 26.7.10p2 26.7.10p2 0 ""    ""    "the CARP map moved*"   "no before-map is never ok"
for o in off current major unknown wait shadow held refused updated reverted stopped error; do
  case " $MGMT_FWB_OUTCOMES " in *" $o "*) ok "backup label $o declared" ;; *) no "backup label $o" "not in MGMT_FWB_OUTCOMES" ;; esac
done
bm="$(mgmt_policy_get "$POL" '.router_firmware.backup.mode // ""')"
case "$bm" in off|shadow|on) ok "policy router_firmware.backup.mode = $bm" ;; *) no "policy router_firmware.backup.mode" "'$bm' is not off|shadow|on" ;; esac
bc="$(mgmt_policy_get "$POL" '.router_firmware.backup.cap_min // ""')"; bp="$(mgmt_policy_get "$POL" '.router_firmware.backup.pool_max // ""')"
[ "${bc:-0}" -ge 120 ] 2>/dev/null && ok "policy backup.cap_min $bc ≥ 120" || no "policy backup.cap_min" "'$bc' < 120 — the worst-case pass (snapshot + update + reboot + rollback, the leg header) does not fit"
[ "${bp:-0}" -gt 0 ] 2>/dev/null && [ "$bp" -lt 95 ] && ok "policy backup.pool_max $bp" || no "policy backup.pool_max" "'$bp' not in 1..94"

# ── the MASTER leg (mgmt-router-firmware-master.sh): only after the BACKUP runs the judged version ──
# shellcheck source=mgmt-router-firmware-master.sh
. "$HERE/mgmt-router-firmware-master.sh"
(
  d="$(mktemp -d)" || exit 1
  trap 'rm -rf "$d"' EXIT
  timeout() { echo "$timer"; }
  timer=active
  if fwm_attended "$d" "$d/arm"; then exit 1; fi
  timer=inactive
  if fwm_attended "$d" "$d/arm"; then exit 1; fi
  mkdir "$d/arm" || exit 1
  fwm_attended "$d" "$d/arm" || exit 1
  if fwm_attended "$d" "$d/arm"; then exit 1; fi
  timer=active
  if fwm_attended "$d" "$d/arm"; then exit 1; fi
  echo '123 26.7.11p3' >"$d/master-last-update"
  fwm_attended "$d" "$d/arm"
) && ok "MASTER timer needs first confirmation" || no "MASTER timer" "attendance gate"
# Simulate a reboot with an extra pfsync demotion. Never touch a real node.
(
  d="$(mktemp -d)" || exit 1
  trap 'rm -rf "$d"' EXIT
  _ans_node() {
    [ "${ANS_SSH_TIMEOUT:-0}" -gt 0 ] || return 1
    case "$2" in
      *carp_set_status*) echo "$demotion" >>"$d/toggle"; return 124 ;;
      *sysctl*)
        if [ -s "$d/toggle" ] && [ "$scenario" != lost ]; then printf '0\n0\n'; return; fi
        [ -n "$demotion" ] || return 255
        printf '%s\n1\n' "$demotion" ;;
      *) return 1 ;;
    esac
  }
  _ans_sleep() { SECONDS=$((SECONDS + $1)); [[ "$scenario" != settle* ]] || demotion=240; }
  for scenario in settle settle-blip stuck unread unexpected; do
    demotion=480; : >"$d/toggle"
    case "$scenario" in unread|settle-blip) demotion="" ;; unexpected) demotion=100 ;; esac
    if fwm_leave fixture >/dev/null; then
      [[ "$scenario" = settle* && "$(cat "$d/toggle")" = 240 ]] || exit 1
    else
      [[ "$scenario" != settle* && ! -s "$d/toggle" ]] || exit 1
    fi
  done
  scenario=lost; demotion=240; : >"$d/toggle"
  stop() { echo "$1" >"$d/result"; }
  export wid=fixture lease=fixture
  ( fwm_leave fixture; echo continued >"$d/result" ) >/dev/null
  [ "$(cat "$d/result")" = stopped ] && [ "$(cat "$d/toggle")" = 240 ]
) && ok "MASTER waits for pfsync before handback" || no "MASTER pfsync" "unexpected handback"
mact() { local got; got="$(mgmt_fwm_action "$1" "$2" "$3" "$4" "$5")"; [ "$got" = "$6" ] && ok "master action $1/$2/${3:--}/bk=${4:--}/${5:--} → $6" || no "master action $1/$2/${3:--}/bk=${4:--}/${5:--}" "want $6, got $got"; }
B=26.7.11p3
mact off    update  $B        $B        $B        off
mact bogus  update  $B        $B        $B        off
mact on     none    ""        $B        $B        current
mact on     upgrade ""        $B        $B        major     # majors stay attended
mact on     update  $B        $B        $B        run
mact shadow update  $B        $B        $B        shadow
mact on     update  $B        26.7.5    $B        wait      # the BACKUP has not taken the judged version yet
mact on     update  $B        ""        $B        wait      # the BACKUP's version unreadable → never run
mact on     update  26.7.11p4 $B        $B        wait      # the MASTER is offered a head nobody judged
mact on     update  $B        $B        26.7.11p2 wait      # the baseline moved on past the BACKUP
mact on     update  $B        $B        ""        wait      # no baseline recorded
mact on     update  ""        $B        $B        unknown
mact on     error   $B        $B        $B        unknown
mact on     ""      ""        ""        ""        unknown
# the live half of the canary / the as-MASTER confirm
# shellcheck disable=SC2254  # $5 is a glob on purpose (the why carries the value read)
lvt() { local got; got="$(ans_live_judge "$1" "$2" "$3" "$4")"; case "$got" in $5) ok "live dns='$1' http=$2 bgp=$3/$4 → $5" ;; *) no "live dns='$1' http=$2 bgp=$3/$4" "want $5, got $got" ;; esac; }
lvt 140.82.121.3 200 11 11 ok
lvt 140.82.121.3 200 12 11 ok
lvt "" 200 11 11 "no DNS answer*"
lvt 140.82.121.3 000 11 11 "HTTPS through the VIP got no HTTP reply ('000')"
lvt 140.82.121.3 429 11 11 ok
lvt 140.82.121.3 403 11 11 ok
lvt 140.82.121.3 "" 11 11 "HTTPS through the VIP got no HTTP reply*"
lvt 140.82.121.3 200 10 11 "BGP established 10 < 11*"
lvt 140.82.121.3 200 "" 11 "BGP sessions unread*"
lvt "" "" "" "" "no DNS answer*BGP sessions unread*"
# the CARP maintenance helpers (swap / toggle / skew guard) are mgmt-ansible.sh's: fixtures in mgmt-ansible-test.sh
for o in off current major unknown wait shadow held refused maint-failed snapshot-failed canary-failed updated reverted stopped error; do
  case " $MGMT_FWM_OUTCOMES " in *" $o "*) ok "master label $o declared" ;; *) no "master label $o" "not in MGMT_FWM_OUTCOMES" ;; esac
done
mm="$(mgmt_policy_get "$POL" '.router_firmware.master.mode // ""')"
case "$mm" in off|shadow|on) ok "policy router_firmware.master.mode = $mm" ;; *) no "policy router_firmware.master.mode" "'$mm' is not off|shadow|on" ;; esac
mc="$(mgmt_policy_get "$POL" '.router_firmware.master.cap_min // ""')"; mp="$(mgmt_policy_get "$POL" '.router_firmware.master.pool_max // ""')"
[ "${mc:-0}" -ge 150 ] 2>/dev/null && ok "policy master.cap_min $mc ≥ 150" || no "policy master.cap_min" "'$mc' < 150 — the worst-case pass (maintenance + canary + the BACKUP leg's worst case + leave, the leg header) does not fit"
[ "${mp:-0}" -gt 0 ] 2>/dev/null && [ "$mp" -lt 95 ] && ok "policy master.pool_max $mp" || no "policy master.pool_max" "'$mp' not in 1..94"

m="$(mgmt_policy_get "$POL" '.router_firmware.mode // ""')"
case "$m" in off|shadow|on) ok "policy router_firmware.mode = $m" ;; *) no "policy router_firmware.mode" "'$m' is not off|shadow|on" ;; esac
u="$(mgmt_policy_get "$POL" '.router_firmware.mirror // ""')"
case "$u" in ''|http://*|https://*) ok "policy router_firmware.mirror = ${u:-(none)}" ;; *) no "policy router_firmware.mirror" "'$u' is not an http(s) URL" ;; esac
case "$u" in */) no "policy router_firmware.mirror" "trailing slash — the router appends /<ABI>/…" ;; esac

echo "mgmt-router-firmware-test: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
