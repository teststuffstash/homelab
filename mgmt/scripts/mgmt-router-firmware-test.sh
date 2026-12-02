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

# every outcome the script can write is in the label list the metric pre-initialises
for o in off current major unknown shadow promoted failed error; do
  case " $MGMT_FW_OUTCOMES " in *" $o "*) ok "label $o declared" ;; *) no "label $o" "not in MGMT_FW_OUTCOMES" ;; esac
done

m="$(mgmt_policy_get "$POL" '.router_firmware.mode // ""')"
case "$m" in off|shadow|on) ok "policy router_firmware.mode = $m" ;; *) no "policy router_firmware.mode" "'$m' is not off|shadow|on" ;; esac

echo "mgmt-router-firmware-test: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
