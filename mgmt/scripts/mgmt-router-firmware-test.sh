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

m="$(mgmt_policy_get "$POL" '.router_firmware.mode // ""')"
case "$m" in off|shadow|on) ok "policy router_firmware.mode = $m" ;; *) no "policy router_firmware.mode" "'$m' is not off|shadow|on" ;; esac
u="$(mgmt_policy_get "$POL" '.router_firmware.mirror // ""')"
case "$u" in ''|http://*|https://*) ok "policy router_firmware.mirror = ${u:-(none)}" ;; *) no "policy router_firmware.mirror" "'$u' is not an http(s) URL" ;; esac
case "$u" in */) no "policy router_firmware.mirror" "trailing slash — the router appends /<ABI>/…" ;; esac

echo "mgmt-router-firmware-test: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
