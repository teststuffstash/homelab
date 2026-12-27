#!/usr/bin/env bash
# mgmt-probe-test — the drift belt's REASON label (mgmt/scripts/mgmt-probe.sh, responder audit
# 2026-10-03): the ansible check's per-host verdict against captured --check output, and the
# published `mgmt_probe_check{…,reason}` series staying inside the fixed vocabulary. Sources the
# real probe (it defines and returns when sourced) — no router, no box.
#   devbox run mgmt-policy-test   (or: bash mgmt/scripts/mgmt-probe-test.sh)
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
mkdir -p "$T/text"
export MGMT_TEXTFILE_DIR="$T/text" DRY_RUN=0 MODE=belt
# shellcheck source=mgmt-probe.sh
. "$HERE/mgmt-probe.sh" 2>/dev/null || { echo "FATAL: could not source mgmt-probe.sh"; exit 1; }

fails=0 n=0
# shellcheck disable=SC2034  # read by the sourced probe (passed/failed/skipped, publish)
reset() { RESULTS=(); PASS=0 FAIL=0 SKIPPED=0; SEEDS=(); FIRMWARE=(); DISK=(); READ_FAILED=(); READ_OK=(); SUBSTRATE=(); }
check() {  # check <name> <expected "status reason"> — against the single RESULTS row
  n=$((n+1))
  local got="${RESULTS[0]#* }"
  if [ "${#RESULTS[@]}" -eq 1 ] && [ "$got" = "$2" ]; then echo "ok   $1"; else
    echo "FAIL $1: want '$2', got '${RESULTS[*]:-<none>}'"; fails=$((fails+1)); fi
}

# The live capture (2026-10-03, the jail running the belt's own command): opnsense-pve stopped by its
# kill switch, opnsense-nx02 answering. Trimmed to the lines the verdict reads; the two failure
# messages are verbatim (one timeout, one ENETUNREACH — the same host, two loop items).
LIVE_HEAD='PLAY [OPNsense Unbound static host overrides] **********************************
TASK [opnsense-unbound : Unbound host override per entry] **********************
ok: [opnsense-nx02] => (item=opnsense.teststuff.net -> 192.168.2.1)
[ERROR]: Task failed: Module failed: Got timeout calling '"'"'GET => https://192.168.2.71/api/unbound/settings/get'"'"' (timed out)
failed: [opnsense-pve] (item=opnsense.teststuff.net -> 192.168.2.1) => {"ansible_loop_var": "item", "changed": false, "msg": "Got timeout calling '"'"'GET => https://192.168.2.71/api/unbound/settings/get'"'"' (timed out)"}
failed: [opnsense-pve] (item=npm-cache.teststuff.net -> 192.168.40.35) => {"ansible_loop_var": "item", "changed": false, "msg": "Unable to connect '"'"'GET => https://192.168.2.71/api/unbound/settings/get'"'"' ([Errno 113] No route to host)"}
PLAY RECAP *********************************************************************'
R_NX_OK='opnsense-nx02              : ok=5    changed=0    unreachable=0    failed=0    skipped=3    rescued=0    ignored=0'
R_NX_CH='opnsense-nx02              : ok=5    changed=2    unreachable=0    failed=0    skipped=3    rescued=0    ignored=0'
R_PVE_F='opnsense-pve               : ok=0    changed=0    unreachable=0    failed=1    skipped=0    rescued=0    ignored=0'
R_PVE_OK='opnsense-pve               : ok=5    changed=0    unreachable=0    failed=0    skipped=3    rescued=0    ignored=0'

# 1. the 2026-10-02 condition: one node down (connect errors only), the other clean → unreachable,
#    not the old opaque "--check run failed" (the contract: a dead node is not a plumbing failure).
reset; ansible_verdict 2 "$LIVE_HEAD
$R_NX_OK
$R_PVE_F
Error: error running script \"ansible-playbook\" in Devbox: exit status 2" >/dev/null 2>&1
check "one node down by connect errors → fail unreachable" "fail unreachable"

# 2. drift on the answering node while the other is down → drift wins (precedence failed > drift > unreachable)
reset; ansible_verdict 2 "$LIVE_HEAD
$R_NX_CH
$R_PVE_F" >/dev/null 2>&1
check "drift beside a down node → fail drift" "fail drift"

# 3. a node that answered with a NON-connect error (an API 401) → failed, even beside a down one
reset; ansible_verdict 2 "PLAY RECAP ***
fatal: [opnsense-nx02]: FAILED! => {\"changed\": false, \"msg\": \"Got HTTP 401 calling GET => https://192.168.2.70/api/unbound/settings/get\"}
failed: [opnsense-pve] (item=x) => {\"msg\": \"Unable to connect 'GET => https://192.168.2.71/' ([Errno 113] No route to host)\"}
PLAY RECAP ***
opnsense-nx02              : ok=0    changed=0    unreachable=0    failed=1    skipped=0
$R_PVE_F" >/dev/null 2>&1
check "a non-connect task error → fail failed" "fail failed"

# 4. ansible's own unreachable= counter (an ssh-connected host) → unreachable
reset; ansible_verdict 4 "PLAY RECAP ***
opnsense-nx02              : ok=0    changed=0    unreachable=1    failed=0    skipped=0
$R_PVE_OK" >/dev/null 2>&1
check "recap unreachable=1 → fail unreachable" "fail unreachable"

# 5. clean recap, rc 0 → pass (reason ok); rc 0 + changed → drift (the --check exit-0 trap)
reset; ansible_verdict 0 "PLAY RECAP ***
$R_NX_OK
$R_PVE_OK" >/dev/null 2>&1
check "both nodes clean → pass ok" "pass ok"
reset; ansible_verdict 0 "PLAY RECAP ***
$R_NX_CH
$R_PVE_OK" >/dev/null 2>&1
check "rc 0 with changed=2 → fail drift" "fail drift"

# 5b. the router recap + the apply_ansible groups' recaps in ONE output (check_ansible concatenates
#     them, ADR-152 step 2): a Matchbox play with changed=2 is drift on its own host, the router stays clean
reset; ansible_verdict 0 "PLAY RECAP ***
$R_NX_OK
$R_PVE_OK

PLAY [Matchbox proxy-DHCP boot server] ***
PLAY RECAP ***
matchbox-lxc               : ok=5    changed=2    unreachable=0    failed=0    skipped=1" >"$T/mb.out" 2>&1
check "router clean + matchbox changed=2 → fail drift" "fail drift"
n=$((n+1)); if grep -q 'DRIFT — matchbox-lxc=changed:2$' "$T/mb.out"; then echo "ok   the drift names the matchbox host"; else echo "FAIL drift line: $(cat "$T/mb.out")"; fails=$((fails+1)); fi

# 5c. the LOOP itself (check_ansible over the apply_ansible plays), not only the verdict: a stub
#     ansible-playbook on PATH (jail) and as a resolved store path (box, MGMT_BOX=1) must both be RUN —
#     `timeout 900 mgmt_x …` handed `timeout` a shell function and every play exited 127 (2026-10-26)
SB="$T/stub"; mkdir -p "$SB/bin" "$T/home"; : >"$T/key"
printf '%s\n' '#!/bin/sh' 'echo "stub $*" >>"$STUB_CALLS"' 'printf "PLAY RECAP ***\nmatchbox-lxc : ok=4 changed=0 unreachable=0 failed=0 skipped=1\n"' >"$SB/bin/ansible-playbook"
chmod +x "$SB/bin/ansible-playbook"; export STUB_CALLS="$T/stub.calls"
: >"$STUB_CALLS"; reset
( export HOME="$T/home" PVE_SSH_KEY="$T/key" PATH="$SB/bin:$PATH"; unset MGMT_BOX OPN_API_KEY
  check_ansible >/dev/null 2>&1; printf '%s\n' "${RESULTS[@]}" >"$T/loop.res" )
n=$((n+1)); if [ "$(cat "$T/loop.res")" = "ansible pass ok" ] && [ "$(grep -c '^stub ansible/matchbox' "$STUB_CALLS")" -ge 4 ]; then
  echo "ok   check_ansible runs every apply_ansible play through the stub (jail PATH)"; else
  echo "FAIL check_ansible loop (jail): $(cat "$T/loop.res") calls=$(cat "$STUB_CALLS")"; fails=$((fails+1)); fi
: >"$STUB_CALLS"; reset
( export HOME="$T/home" PVE_SSH_KEY="$T/key" MGMT_BOX=1; unset OPN_API_KEY
  mgmt_lock_tool() { echo "$SB"; }
  check_ansible >/dev/null 2>&1; printf '%s\n' "${RESULTS[@]}" >"$T/loop.res" )
n=$((n+1)); if [ "$(cat "$T/loop.res")" = "ansible pass ok" ] && [ "$(grep -c '^stub ansible/matchbox' "$STUB_CALLS")" -ge 4 ]; then
  echo "ok   check_ansible runs every apply_ansible play through the resolved store path (box)"; else
  echo "FAIL check_ansible loop (box): $(cat "$T/loop.res") calls=$(cat "$STUB_CALLS")"; fails=$((fails+1)); fi

# 5d. the ROUTER leg on the box (FU-305): opnsense-playbook.sh gets the lock-resolved ansible-core as
#     OPN_ANSIBLE_BIN and must never run devbox — a POISONED devbox (the python-bump venv prompt, exit 1)
#     first on PATH, a stub `nix` for the controller-env build, the pair pre-set as the unit's env does.
PB="$T/poison"; mkdir -p "$PB/bin" "$T/py/bin"; export DEVBOX_CALLS="$T/devbox.calls"; : >"$DEVBOX_CALLS"
printf '%s\n' '#!/bin/sh' 'echo "devbox $*" >>"$DEVBOX_CALLS"' 'echo "Virtual environment … doesn'"'"'t use Devbox Python. Do you want to overwrite it? (y/n)" >&2' 'exit 1' >"$PB/bin/devbox"
printf '%s\n' '#!/bin/sh' "echo $T/py" >"$PB/bin/nix"
printf '%s\n' '#!/bin/sh' 'echo "galaxy $*" >>"$STUB_CALLS"' >"$SB/bin/ansible-galaxy"
chmod +x "$PB/bin/devbox" "$PB/bin/nix" "$SB/bin/ansible-galaxy"
: >"$STUB_CALLS"; reset
( export HOME="$T/home" PVE_SSH_KEY="$T/no-key" MGMT_BOX=1 OPN_API_KEY=k OPN_API_SECRET=s PATH="$PB/bin:$PATH"
  mgmt_lock_tool() { echo "$SB"; }
  check_ansible >/dev/null 2>&1; printf '%s\n' "${RESULTS[@]}" >"$T/loop.res" )
n=$((n+1)); if [ "$(cat "$T/loop.res")" = "ansible pass ok" ] \
   && grep -qx "stub ansible/opnsense-unbound.yml --check -e ansible_python_interpreter=$T/py/bin/python3" "$STUB_CALLS" \
   && grep -q '^galaxy collection install' "$STUB_CALLS" && [ ! -s "$DEVBOX_CALLS" ]; then
  echo "ok   check_ansible's router leg on the box runs the lock-resolved ansible-playbook, devbox never"; else
  echo "FAIL router leg (box): $(cat "$T/loop.res") calls=$(cat "$STUB_CALLS") devbox=$(cat "$DEVBOX_CALLS")"; fails=$((fails+1)); fi
# …and the jail keeps its devbox path (OPN_ANSIBLE_BIN unset → `devbox run -- ansible-playbook`)
: >"$DEVBOX_CALLS"; reset
( export HOME="$T/home" PVE_SSH_KEY="$T/no-key" OPN_API_KEY=k OPN_API_SECRET=s PATH="$PB/bin:$PATH"; unset MGMT_BOX
  check_ansible >/dev/null 2>&1 )
n=$((n+1)); if grep -q '^devbox run -- ansible-playbook ansible/opnsense-unbound.yml --check' "$DEVBOX_CALLS"; then
  echo "ok   the jail's router leg still runs through devbox"; else
  echo "FAIL router leg (jail): devbox=$(cat "$DEVBOX_CALLS")"; fails=$((fails+1)); fi

# 5e. rc≠0 under a clean recap names the play that exited non-zero
reset; ansible_verdict 2 "PLAY RECAP ***
$R_NX_OK" "ansible/opnsense-unbound.yml=2" >"$T/rc.out" 2>&1
check "rc 2 with a clean recap → fail failed" "fail failed"
n=$((n+1)); if grep -q 'clean recap (rc≠0: ansible/opnsense-unbound.yml=2)' "$T/rc.out"; then echo "ok   the clean-recap failure names the play"; else
  echo "FAIL clean-recap line: $(cat "$T/rc.out")"; fails=$((fails+1)); fi

# 7. the CRD-owner belt (ADR-151, G16): kps_crds_verdict over captured `get crd` JSON + the image.
CRDS='{"items":[{"metadata":{"name":"prometheuses.monitoring.coreos.com","annotations":{"operator.prometheus.io/version":"0.91.0"}},"spec":{"group":"monitoring.coreos.com"}},{"metadata":{"name":"servicemonitors.monitoring.coreos.com","annotations":{"operator.prometheus.io/version":"0.91.0"}},"spec":{"group":"monitoring.coreos.com"}},{"metadata":{"name":"workflows.argoproj.io"},"spec":{"group":"argoproj.io"}}]}'
reset; kps_crds_verdict "$CRDS" "quay.io/prometheus-operator/prometheus-operator:v0.91.0" >/dev/null 2>&1
check "CRDs equal the operator image → pass ok" "pass ok"
reset; kps_crds_verdict "$CRDS" "quay.io/prometheus-operator/prometheus-operator:v0.94.1" >/dev/null 2>&1
check "operator a minor ahead of the CRDs → fail skew" "fail skew"
reset; kps_crds_verdict "$(printf '%s' "$CRDS" | jq -c '.items[0].metadata.annotations = {}')" "quay.io/prometheus-operator/prometheus-operator:v0.91.0" >/dev/null 2>&1
check "one CRD without the version annotation → fail skew" "fail skew"
reset; kps_crds_verdict "$CRDS" "quay.io/prometheus-operator/prometheus-operator@sha256:abc" >/dev/null 2>&1
check "digest-only image ref → fail unparseable" "fail unparseable"
reset; kps_crds_verdict '{"items":[]}' "quay.io/prometheus-operator/prometheus-operator:v0.91.0" >/dev/null 2>&1
check "no monitoring.coreos.com CRD → fail missing" "fail missing"

# 6. no recap: the play never ran (rc≠0) → failed; rc 0 without a recap → unparseable
reset; ansible_verdict 1 "ERROR! couldn't resolve module/action 'oxlorg.opnsense.unbound_host'" >/dev/null 2>&1
check "no recap, rc 1 → fail failed" "fail failed"
reset; ansible_verdict 0 "nothing here" >/dev/null 2>&1
check "no recap, rc 0 → fail unparseable" "fail unparseable"

# 7. the label is bounded: a word outside the vocabulary publishes as `other`, never as itself
reset; failed ansible "some free text reason" "x" >/dev/null 2>&1
check "an out-of-vocabulary reason → other" "fail other"

# 8. publish() writes the reason as a label on every series, and only vocabulary words
reset
passed talos "fine" >/dev/null 2>&1
failed ansible unreachable "x" >/dev/null 2>&1
skipped creds no-input "x" >/dev/null 2>&1
publish >/dev/null 2>&1
prom="$T/text/mgmt_probe_belt.prom"
n=$((n+1))
want='mgmt_probe_check{mode="belt",check="talos",status="pass",reason="ok"} 1
mgmt_probe_check{mode="belt",check="ansible",status="fail",reason="unreachable"} 1
mgmt_probe_check{mode="belt",check="creds",status="skip",reason="no-input"} 1'
got="$(grep '^mgmt_probe_check{' "$prom" 2>/dev/null)"
if [ "$got" = "$want" ]; then echo "ok   publish() carries reason on every mgmt_probe_check series"; else
  echo "FAIL publish(): want
$want
got
$got"; fails=$((fails+1)); fi

# 9. every reason word the probe's call sites pass is IN the vocabulary (a typo would publish
#    `other` forever). Reads the call sites from the source — the vocabulary itself is $REASONS.
n=$((n+1))
bad=""
while read -r w; do
  case "$REASONS" in *" $w "*) ;; *) bad="$bad $w" ;; esac
done < <(grep -oE '\b(failed|skipped) "?[a-z0-9:$_{}]+"? [a-z-]+ "' "$HERE/mgmt-probe.sh" | awk '{print $(NF-1)}' | sort -u)
used="$(grep -cE '\b(failed|skipped) "?[a-z0-9:$_{}]+"? [a-z-]+ "' "$HERE/mgmt-probe.sh")"
if [ -z "$bad" ] && [ "$used" -ge 30 ]; then echo "ok   all $used call sites use vocabulary words"; else
  echo "FAIL call sites outside the vocabulary:${bad:- none} (matched $used call sites, expected ≥30)"; fails=$((fails+1)); fi

# 10. check_seeds — the runner seed the main STATE declares (the lost-trigger detector's declared half).
#     A state in tofu's v4 shape: two runner VMs, each referencing its own snippet by id; a non-runner
#     VM with a snippet (out of the `ci_runner*` glob → no series); a runner VM whose file id matches
#     no file (→ no series). Expected shas are sha256 of the content's exact bytes — the same bytes
#     Proxmox hands the VM as user-data.txt — computed here from the inputs, not by the probe.
S1=$'#cloud-config\nhostname: ci-runner-01\n'
S2=$'#cloud-config\nhostname: ci-runner-02\nruncmd:\n  - echo "tab\there" \\\n'
jq -n --arg s1 "$S1" --arg s2 "$S2" '{version: 4, resources: [
  {mode: "managed", type: "proxmox_virtual_environment_file", name: "ci_runner_cloud_init",
   instances: [{index_key: 0, attributes: {id: "local:snippets/ci-runner-cloud-init.yaml", source_raw: [{file_name: "ci-runner-cloud-init.yaml", data: $s1}]}}]},
  {mode: "managed", type: "proxmox_virtual_environment_file", name: "ci_runner_02_cloud_init",
   instances: [{index_key: 0, attributes: {id: "local:snippets/ci-runner-02-cloud-init.yaml", source_raw: [{file_name: "ci-runner-02-cloud-init.yaml", data: $s2}]}}]},
  {mode: "managed", type: "proxmox_virtual_environment_file", name: "other_cloud_init",
   instances: [{attributes: {id: "local:snippets/other.yaml", source_raw: [{data: "x"}]}}]},
  {mode: "managed", type: "proxmox_virtual_environment_vm", name: "ci_runner",
   instances: [{index_key: 0, attributes: {name: "ci-runner-01", initialization: [{user_data_file_id: "local:snippets/ci-runner-cloud-init.yaml"}]}}]},
  {mode: "managed", type: "proxmox_virtual_environment_vm", name: "ci_runner_02",
   instances: [{index_key: 0, attributes: {name: "ci-runner-02", initialization: [{user_data_file_id: "local:snippets/ci-runner-02-cloud-init.yaml"}]}}]},
  {mode: "managed", type: "proxmox_virtual_environment_vm", name: "ci_runner_03",
   instances: [{index_key: 0, attributes: {name: "ci-runner-03", initialization: [{user_data_file_id: "local:snippets/gone.yaml"}]}}]},
  {mode: "managed", type: "proxmox_virtual_environment_vm", name: "other_vm",
   instances: [{attributes: {name: "other", initialization: [{user_data_file_id: "local:snippets/other.yaml"}]}}]}
]}' >"$T/main.tfstate"
H1="$(printf '%s' "$S1" | sha256sum | cut -d' ' -f1)"
H2="$(printf '%s' "$S2" | sha256sum | cut -d' ' -f1)"
seeds_published() { grep '^mgmt_runner_seed_declared_info{' "$prom" 2>/dev/null | sort; }

reset; MAIN_STATE="$T/main.tfstate" check_seeds >/dev/null 2>&1
check "two runner seeds in state → pass ok" "pass ok"
publish >/dev/null 2>&1
n=$((n+1))
want="$(printf 'mgmt_runner_seed_declared_info{vm="ci-runner-01",sha256="%s"} 1\nmgmt_runner_seed_declared_info{vm="ci-runner-02",sha256="%s"} 1' "$H1" "$H2" | sort)"
got="$(seeds_published)"
if [ "$got" = "$want" ]; then echo "ok   two runner VMs → two declared series, names + shas from the state"; else
  echo "FAIL declared series: want
$want
got
$got"; fails=$((fails+1)); fi

# unreadable state → fail unparseable, and the rewritten file carries NO declared series
printf 'not json{' >"$T/bad.tfstate"
reset; MAIN_STATE="$T/bad.tfstate" check_seeds >/dev/null 2>&1
check "unreadable main state → fail unparseable" "fail unparseable"
publish >/dev/null 2>&1
n=$((n+1)); if [ -z "$(seeds_published)" ]; then echo "ok   an unreadable state publishes no declared series"; else
  echo "FAIL unreadable state published: $(seeds_published)"; fails=$((fails+1)); fi

# no state file (the jail) → skip no-input, no series
reset; MAIN_STATE="$T/absent.tfstate" check_seeds >/dev/null 2>&1
check "no main state → skip no-input" "skip no-input"
publish >/dev/null 2>&1
n=$((n+1)); if [ -z "$(seeds_published)" ]; then echo "ok   an absent state publishes no declared series"; else
  echo "FAIL absent state published: $(seeds_published)"; fails=$((fails+1)); fi

# the VM side's metric line, rendered from the real template: the runcmd hashes user-data.txt and
# names the VM by the template's ${name}. Rendering through tofu is the sentinel's job; here the
# guard is that the line exists and survives tftpl escaping (a `${` would be a template var).
n=$((n+1))
TPL="$HERE/../../tofu/templates/ci-runner-cloud-init.yaml.tftpl"
if grep -qF 'ci_runner_seed_info{vm="${name}",sha256="%s"} 1' "$TPL" \
   && grep -qF 'sha256sum /var/lib/cloud/instance/user-data.txt' "$TPL"; then
  echo "ok   the runner template publishes ci_runner_seed_info{vm,sha256}"; else
  echo "FAIL the runner template no longer writes ci_runner_seed_info — MgmtRunnerSeedDrift's live side"; fails=$((fails+1)); fi

# 11. check_firmware — the router firmware currency belt (class 14, ADR-152 program step 1).
#     Captured readings (2026-11-17, root's GET core/firmware/status; trimmed to the fields read):
#     FW_NX = opnsense-nx02, its cached check from 2026-10-11 offering 26.7.5 → 26.7.6_3 (the event
#     this belt exists for); FW_PVE = opnsense-pve, never checked (status none + "requires to check").
FW_NX='{"status":"update","status_msg":"There are 40 updates available, total download size is 196.2MiB. This update requires a reboot.","last_check":"Sun Oct 11 20:41:27 EEST 2026","needs_reboot":"1","upgrade_needs_reboot":"0","upgrade_major_version":"","product_version":"26.7.5","connection":"ok","repository":"ok","upgrade_packages":[{"name":"opnsense","repository":"OPNsense","current_version":"26.7.5","new_version":"26.7.6_3"},{"name":"kernel","size":"33526828","repository":"OPNsense","current_version":"26.7.4","new_version":"26.7.6"}],"product":{"product_version":"26.7.5","product_latest":"26.7.8"}}'
FW_PVE='{"status":"none","status_msg":"Firmware status requires to check for update first to provide more information.","product":{"product_version":"26.7.5","product_latest":"26.7.5","product_check":null}}'
# a checked-and-current reading (a following check after an update: status none, a last_check, no packages)
FW_CUR='{"status":"none","status_msg":"There are no updates available on the selected mirror.","last_check":"Tue Nov 17 20:00:00 EET 2026","needs_reboot":"0","product_version":"26.7.8","upgrade_packages":[],"product":{"product_version":"26.7.8"}}'
# EEST = UTC+3 (Europe/Tallinn summer time): 20:41:27 EEST = 17:41:27Z; EET = UTC+2
LC_NX="$(date -u -d '2026-10-11T17:41:27Z' +%s)"
LC_CUR="$(date -u -d '2026-11-17T18:00:00Z' +%s)"
FWC="$T/fwcache"; mkdir -p "$FWC"
fwrow() {  # fwrow <name> <expected row> — against the single FIRMWARE row
  n=$((n+1))
  if [ "${#FIRMWARE[@]}" -eq 1 ] && [ "${FIRMWARE[0]}" = "$2" ]; then echo "ok   $1"; else
    echo "FAIL $1: want '$2', got '${FIRMWARE[*]:-<none>}'"; fails=$((fails+1)); fi
}
reset; rm -f "$FWC"/*
fw_row opnsense-nx02 node "$FW_NX" "$(fw_last_check "$FW_NX")" "$FWC" "$LC_CUR" >/dev/null 2>&1
fwrow "today's MASTER: update offered since its 10-11 check, reboot, 26.7.5 → 26.7.6_3" \
  "opnsense-nx02 node 1 1 1 $LC_NX $LC_NX 26.7.5 26.7.6_3"
# the box keeps the EARLIER first-seen across later checks (a fresh check moves last_check, not the offer)
reset
fw_row opnsense-nx02 node "$FW_NX" "$LC_CUR" "$FWC" "$LC_CUR" >/dev/null 2>&1
fwrow "a later check keeps the first-seen offer time" "opnsense-nx02 node 1 1 1 $LC_CUR $LC_NX 26.7.5 26.7.6_3"
# checked and current: available 0, nothing offered, and the box forgets the offer
reset
fw_row opnsense-nx02 node "$FW_CUR" "$(fw_last_check "$FW_CUR")" "$FWC" "$LC_CUR" >/dev/null 2>&1
fwrow "checked and current → available 0" "opnsense-nx02 node 1 0 0 $LC_CUR - 26.7.8 -"
n=$((n+1)); if [ ! -e "$FWC/firmware-offered.opnsense-nx02" ]; then echo "ok   a current reading clears the box-side offer"; else
  echo "FAIL the offer file survived a current reading"; fails=$((fails+1)); fi
# never checked / 403 / no answer / a check that ended in error → read_ok 0, no currency fields
reset; fw_row opnsense-pve node "$FW_PVE" "$(fw_last_check "$FW_PVE")" "$FWC" "$LC_CUR" >/dev/null 2>&1
fwrow "a node never checked (status none, no last_check) → unread" "opnsense-pve node 0 - - - - - -"
reset; fw_row opnsense-pve node '{"status":403,"message":"Forbidden"}' "" "$FWC" "$LC_CUR" >/dev/null 2>&1
fwrow "a 403 body → unread" "opnsense-pve node 0 - - - - - -"
reset; fw_row opnsense-pve node "" "" "$FWC" "$LC_CUR" >/dev/null 2>&1
fwrow "no answer → unread" "opnsense-pve node 0 - - - - - -"
reset; fw_row opnsense-pve node '{"status":"error","last_check":"Tue Nov 17 20:00:00 EET 2026","connection":"error"}' "$LC_CUR" "$FWC" "$LC_CUR" >/dev/null 2>&1
fwrow "a check that ended in error → unread" "opnsense-pve node 0 - - - - - -"

# disk_row: the root filesystem reading (2026-11-21, docs/incidents/2026-11-20-nx-02-boot-disk.md).
# DK_NX = opnsense-nx02 at 108 % (df: 8 GB, avail NEGATIVE past the UFS reserve), DK_PVE = opnsense-pve
# at 44 %; the shape is OPNsense's scripts/system/disk_info.py (a tmpfs row beside `/`).
DK_NX='{"devices":[{"device":"/dev/ufs/OPNsense_Nano","type":"ufs","total_bytes":7944835072,"used_bytes":7944835072,"available_bytes":-635586560,"used_pct":108,"mountpoint":"/"},{"device":"devfs","type":"tmpfs","total_bytes":1024,"used_bytes":0,"available_bytes":1024,"used_pct":0,"mountpoint":"/var/run"}]}'
DK_PVE='{"devices":[{"device":"tmpfs","type":"tmpfs","total_bytes":1024,"available_bytes":1024,"mountpoint":"/tmp"},{"device":"/dev/ufs/OPNsense_Nano","type":"ufs","total_bytes":7944835072,"used_bytes":3495727431,"available_bytes":3813520834,"used_pct":44,"mountpoint":"/"}]}'
dkrow() {  # dkrow <name> <expected row> — against the single DISK row
  n=$((n+1))
  if [ "${#DISK[@]}" -eq 1 ] && [ "${DISK[0]}" = "$2" ]; then echo "ok   $1"; else
    echo "FAIL $1: want '$2', got '${DISK[*]:-<none>}'"; fails=$((fails+1)); fi
}
reset; disk_row opnsense-nx02 node "$DK_NX" >/dev/null 2>&1
dkrow "a full root (108 %) reads with a NEGATIVE avail, the / row picked over tmpfs" "opnsense-nx02 node 1 7944835072 -635586560"
reset; disk_row opnsense-pve node "$DK_PVE" >/dev/null 2>&1
dkrow "the / row wherever it sits in devices[]" "opnsense-pve node 1 7944835072 3813520834"
reset; disk_row opnsense-pve node '{"status":403,"message":"Forbidden"}' >/dev/null 2>&1
dkrow "a 403 body (no page-system-login-logout) → unread" "opnsense-pve node 0 - -"
reset; disk_row opnsense-pve node "" >/dev/null 2>&1
dkrow "no answer → unread" "opnsense-pve node 0 - -"
reset; disk_row opnsense-pve node '{"devices":[{"mountpoint":"/var/run","total_bytes":1024,"available_bytes":1024}]}' >/dev/null 2>&1
dkrow "no / row → unread" "opnsense-pve node 0 - -"
reset; disk_row opnsense-pve node '{"devices":[{"mountpoint":"/","total_bytes":0,"available_bytes":0}]}' >/dev/null 2>&1
dkrow "a zero size → unread (no ratio from nothing)" "opnsense-pve node 0 - -"

# fw_node: WHEN the belt runs the check. A stub router: per-host status bodies in files, every call logged.
FWS="$T/fwstub"; mkdir -p "$FWS"; export FWS
_fw_curl() {
  local host="${3#https://}"; host="${host%%/*}"; local ep="${3##*/}"
  echo "$2 $host $ep" >>"$FWS/calls"
  case "$2 $ep" in
    "GET status")        cat "$FWS/$host.status" 2>/dev/null || return 22 ;;
    "GET running")       cat "$FWS/$host.running" 2>/dev/null || echo '{"status":"ready"}' ;;
    "POST check")        cp "$FWS/$host.after" "$FWS/$host.status" 2>/dev/null; echo '{"status":"ok"}' ;;
    "GET upgradestatus") if [ -e "$FWS/$host.stuck" ]; then echo '{"status":"running"}'; else echo '{"status":"done","log":"***DONE***"}'; fi ;;
    "GET system_disk")   cat "$FWS/$host.disk" 2>/dev/null || return 22 ;;
    *) return 22 ;;
  esac
}
export FW_CHECK_POLL_SLEEP=0
fwcalls() { grep -c "^POST $1 check$" "$FWS/calls" 2>/dev/null; }
# stale (10-11, a month before LC_CUR) → POST check, re-read: the row carries the NEW check's answer
reset; rm -f "$FWC"/* "$FWS"/*; printf '%s' "$FW_NX" >"$FWS/h1.status"; printf '%s' "$FW_CUR" >"$FWS/h1.after"
FW_NOW="$LC_CUR" fw_node opnsense-nx02 node h1 cfg "$FWC" >/dev/null 2>&1
fwrow "a stale reading → POST check, the re-read wins" "opnsense-nx02 node 1 0 0 $LC_CUR - 26.7.8 -"
n=$((n+1)); [ "$(fwcalls h1)" = 1 ] && echo "ok   exactly one check POST" || { echo "FAIL check POSTs: $(cat "$FWS/calls")"; fails=$((fails+1)); }
# …and the next tick within FW_CHECK_RETRY does not POST again even though the reading is still stale
reset; : >"$FWS/calls"; printf '%s' "$FW_NX" >"$FWS/h1.status"; printf '%s' "$FW_NX" >"$FWS/h1.after"
FW_NOW="$((LC_CUR + 900))" fw_node opnsense-nx02 node h1 cfg "$FWC" >/dev/null 2>&1
n=$((n+1)); [ "$(fwcalls h1)" = 0 ] && echo "ok   no second check inside FW_CHECK_RETRY" || { echo "FAIL retried within the hour: $(cat "$FWS/calls")"; fails=$((fails+1)); }
# a fresh reading (last_check 1 h old) → GET only
reset; rm -f "$FWC"/*; : >"$FWS/calls"; printf '%s' "$FW_CUR" >"$FWS/h1.status"
FW_NOW="$((LC_CUR + 3600))" fw_node opnsense-nx02 node h1 cfg "$FWC" >/dev/null 2>&1
n=$((n+1)); [ "$(fwcalls h1)" = 0 ] && echo "ok   a fresh reading → no check" || { echo "FAIL checked a fresh reading: $(cat "$FWS/calls")"; fails=$((fails+1)); }
# a firmware job running (an update in flight) → no check, the cached reading stands
reset; rm -f "$FWC"/*; : >"$FWS/calls"; printf '%s' "$FW_NX" >"$FWS/h1.status"; echo '{"status":"busy"}' >"$FWS/h1.running"
FW_NOW="$LC_CUR" fw_node opnsense-nx02 node h1 cfg "$FWC" >/dev/null 2>&1
n=$((n+1)); [ "$(fwcalls h1)" = 0 ] && echo "ok   busy firmware job → no check" || { echo "FAIL checked while busy: $(cat "$FWS/calls")"; fails=$((fails+1)); }
rm -f "$FWS/h1.running"
# FW_CHECK=0 → read-only, whatever the age
reset; rm -f "$FWC"/*; : >"$FWS/calls"
FW_CHECK=0 FW_NOW="$LC_CUR" fw_node opnsense-nx02 node h1 cfg "$FWC" >/dev/null 2>&1
n=$((n+1)); [ "$(fwcalls h1)" = 0 ] && echo "ok   FW_CHECK=0 → GETs only" || { echo "FAIL FW_CHECK=0 posted: $(cat "$FWS/calls")"; fails=$((fails+1)); }

# the poll is BOUNDED (mgmt-belt's TimeoutStartSec=30m): a check that never finishes stops polling
# after FW_CHECK_NODE_SECS (2 s at 1 s sleeps → ≤ 3 polls, never the 30 the count alone allows) …
reset; rm -f "$FWC"/*; : >"$FWS/calls"; printf '%s' "$FW_NX" >"$FWS/h1.status"; printf '%s' "$FW_NX" >"$FWS/h1.after"; : >"$FWS/h1.stuck"
FW_CHECK_POLL_SLEEP=1 FW_CHECK_NODE_SECS=2 FW_NOW="$LC_CUR" fw_node opnsense-nx02 node h1 cfg "$FWC" >/dev/null 2>&1
polls="$(grep -c '^GET h1 upgradestatus$' "$FWS/calls")"
n=$((n+1)); [ "$polls" -ge 1 ] && [ "$polls" -le 3 ] && echo "ok   a stuck check stops polling at FW_CHECK_NODE_SECS ($polls polls)" || { echo "FAIL per-node poll bound: $polls polls"; fails=$((fails+1)); }
rm -f "$FWS/h1.stuck"
# … and a spent per-tick budget (FW_CHECK_TOTAL_SECS) starts no further check at all
reset; rm -f "$FWC"/*; : >"$FWS/calls"
FW_CHECK_T0="$SECONDS" FW_CHECK_TOTAL_SECS=0 FW_NOW="$LC_CUR" fw_node opnsense-nx02 node h1 cfg "$FWC" >/dev/null 2>&1
n=$((n+1)); [ "$(fwcalls h1)" = 0 ] && echo "ok   a spent tick budget → no check POST" || { echo "FAIL posted past the tick budget: $(cat "$FWS/calls")"; fails=$((fails+1)); }

# check_firmware end to end: the REAL inventory's nodes (yq over ansible/router-nodes/inventory.yml)
# + the test VM, the env pair → one row per router, and publish() writes no currency series for the
# unread node (the never-checked BACKUP, with its check POST refused).
reset; rm -f "$FWC"/* "$FWS"/*
# the post-check body a real router returns: the SAME offer, a FRESH last_check (LC_CUR) — the offer
# must still date from the pre-check reading's 10-11 check (reviewer finding on #3525)
FW_NX_FRESH="$(printf '%s' "$FW_NX" | jq -c '.last_check = "Tue Nov 17 20:00:00 EET 2026"')"
printf '%s' "$FW_NX"  >"$FWS/192.168.2.70.status"; printf '%s' "$FW_NX_FRESH" >"$FWS/192.168.2.70.after"
printf '%s' "$FW_PVE" >"$FWS/192.168.2.71.status"
printf '%s' "$FW_CUR" >"$FWS/192.168.2.67.status"
printf '%s' "$DK_NX" >"$FWS/192.168.2.70.disk"; printf '%s' "$DK_PVE" >"$FWS/192.168.2.71.disk"   # the test VM: no disk answer
( export MGMT_CACHE_DIR="$FWC" OPN_FIRMWARE_API_KEY=k OPN_FIRMWARE_API_SECRET=s OPN_TESTVM_API_KEY=k OPN_TESTVM_API_SECRET=s FW_NOW="$((LC_CUR + 60))" HOME="$T/home"
  unset OPN_API_KEY OPN_API_SECRET
  check_firmware >/dev/null 2>&1; publish >/dev/null 2>&1; printf '%s\n' "${RESULTS[@]}" >"$T/fw.res" )
n=$((n+1)); if [ "$(cat "$T/fw.res")" = "firmware pass ok" ]; then echo "ok   check_firmware reports (pass) with a node behind and one unread"; else
  echo "FAIL check_firmware verdict: $(cat "$T/fw.res")"; fails=$((fails+1)); fi
n=$((n+1))
want="mgmt_router_firmware_read_ok{node=\"opnsense-nx02\",role=\"node\"} 1
mgmt_router_firmware_read_ok{node=\"opnsense-pve\",role=\"node\"} 0
mgmt_router_firmware_read_ok{node=\"opnsense-test\",role=\"test\"} 1
mgmt_router_firmware_update_available{node=\"opnsense-nx02\",role=\"node\"} 1
mgmt_router_firmware_update_available{node=\"opnsense-test\",role=\"test\"} 0
mgmt_router_firmware_update_offered_since_timestamp_seconds{node=\"opnsense-nx02\",role=\"node\"} $LC_NX"
got="$(grep -E '^mgmt_router_firmware_(read_ok|update_available|update_offered_since_timestamp_seconds)\{' "$prom" 2>/dev/null)"
if [ "$got" = "$want" ]; then echo "ok   publish(): read_ok for all three, currency only for the read ones"; else
  echo "FAIL firmware series: want
$want
got
$got"; fails=$((fails+1)); fi
n=$((n+1))
want="mgmt_router_disk_read_ok{node=\"opnsense-nx02\",role=\"node\"} 1
mgmt_router_disk_read_ok{node=\"opnsense-pve\",role=\"node\"} 1
mgmt_router_disk_read_ok{node=\"opnsense-test\",role=\"test\"} 0
mgmt_router_disk_size_bytes{node=\"opnsense-nx02\",role=\"node\"} 7944835072
mgmt_router_disk_size_bytes{node=\"opnsense-pve\",role=\"node\"} 7944835072
mgmt_router_disk_avail_bytes{node=\"opnsense-nx02\",role=\"node\"} -635586560
mgmt_router_disk_avail_bytes{node=\"opnsense-pve\",role=\"node\"} 3813520834"
got="$(grep -E '^mgmt_router_disk_' "$prom" 2>/dev/null)"
if [ "$got" = "$want" ]; then echo "ok   publish(): disk read_ok for all three, size/avail only for the read ones (same loop, same identity)"; else
  echo "FAIL disk series: want
$want
got
$got"; fails=$((fails+1)); fi
# the prod pair is the dedicated `firmware` user's ONLY (operator ruling on #3525): with just the
# `automation` pair present (the box before provision-secrets carries OPN_FIRMWARE_API_*) the check
# skips no-input, reads nothing, and publishes no firmware series — MgmtRouterFirmwareUnread's
# "no series at all" arm (router-firmware.promtool-test) is what sees that box.
reset; rm -f "$FWC"/*; : >"$FWS/calls"
( export MGMT_CACHE_DIR="$FWC" OPN_API_KEY=k OPN_API_SECRET=s HOME="$T/home"
  unset OPN_FIRMWARE_API_KEY OPN_FIRMWARE_API_SECRET OPN_TESTVM_API_KEY OPN_TESTVM_API_SECRET
  check_firmware >/dev/null 2>&1; publish >/dev/null 2>&1; printf '%s\n' "${RESULTS[@]}" >"$T/fw.res" )
n=$((n+1)); if [ "$(cat "$T/fw.res")" = "firmware skip no-input" ] && [ ! -s "$FWS/calls" ] \
   && ! grep -q '^mgmt_router_firmware_\|^mgmt_router_disk_' "$prom"; then echo "ok   automation pair only → skip no-input, no router call, no firmware series"; else
  echo "FAIL automation-only: $(cat "$T/fw.res") calls=$(cat "$FWS/calls") series=$(grep -c '^mgmt_router_firmware_' "$prom")"; fails=$((fails+1)); fi
unset -f _fw_curl

# ── check_nodes: the Talos reads do not depend on the talosconfig's `endpoints:` list ───────────
# The 2026-12-09 condition: the box's provision-time talosconfig lists an endpoint that no longer
# proxies (a control plane that became a worker). The fake models talosctl's endpoint choice: no
# `-e` → the file's first endpoint; an endpoint in FAKE_TALOS_NOPROXY answers only for ITSELF
# ("no request forwarding" otherwise — apid's real refusal, read live from a worker); any other
# endpoint that is not the node itself is a control plane and proxies. Expected rows follow from
# the declaration below: both nodes answer v1.14.1 + their declared schematic, wk-a declares
# EPHEMERAL on the system disk and the fake reports parent == system disk; wk-b declares no
# `.ephemeral` (not checked). So: no DRIFT row, and DRIFT_OK = 3 axes per node + wk-a's disk.
NB="$T/nodes-bin"; mkdir -p "$NB"
cat >"$NB/talosctl" <<'EOF'
#!/usr/bin/env bash
tc="" e="" node="" rest=()
while [ $# -gt 0 ]; do case "$1" in
  --talosconfig) tc="$2"; shift 2 ;; -e) e="$2"; shift 2 ;; -n) node="$2"; shift 2 ;;
  *) rest+=("$1"); shift ;; esac; done
[ -n "$e" ] || e="$(awk '$1=="-"{print $2; exit}' "$tc")"
echo "$e $node ${rest[*]}" >>"$FAKE_TALOS_CALLS"
if [ "$e" != "$node" ]; then case " $FAKE_TALOS_NOPROXY " in *" $e "*)
  echo "error: rpc error: code = PermissionDenied desc = no request forwarding" >&2; exit 1 ;; esac; fi
case "${rest[*]}" in
  "version --short") printf 'Client:\n\tTalos v1.14.1\nServer:\n\tNODE:        %s\n\tTag:         v1.14.1\n' "$node" ;;
  "get extensions")
    # FAKE_TALOS_EXT: "<ip>=<mode> …" — fail (the call errors), empty (exit 0, nothing printed),
    # none (a table with no schematic row), other (a schematic row with another id); default = declared.
    mode=""; for kv in ${FAKE_TALOS_EXT:-}; do [ "${kv%%=*}" = "$node" ] && mode="${kv#*=}"; done
    case "$mode" in
      fail)  echo "error: rpc error: code = Unavailable desc = connection error" >&2; exit 1 ;;
      empty) : ;;
      none)  printf 'NODE NAMESPACE TYPE ID VERSION NAME VERSION\n%s runtime ExtensionStatus 0 1 iscsi-tools v0.2.0\n' "$node" ;;
      other) printf 'NODE NAMESPACE TYPE ID VERSION NAME VERSION\n%s runtime ExtensionStatus 0 1 schematic sch-somebody-else\n' "$node" ;;
      *)     printf 'NODE NAMESPACE TYPE ID VERSION NAME VERSION\n%s runtime ExtensionStatus 0 1 schematic sch-%s\n' "$node" "$node" ;;
    esac ;;
  "get volumestatus EPHEMERAL"*)
    case " ${FAKE_TALOS_NVME:-} " in *" $node "*) echo /dev/nvme0n1 ;; *) echo /dev/sda ;; esac ;;
  "get systemdisk"*) echo /dev/sda ;;
  "get disks nvme0n1"*)
    # FAKE_TALOS_DISK: "<ip>=<mode> …" — fail (the call errors, and its message even names the wanted
    # value), sata (another transport); default = nvme.
    mode=""; for kv in ${FAKE_TALOS_DISK:-}; do [ "${kv%%=*}" = "$node" ] && mode="${kv#*=}"; done
    case "$mode" in
      fail) echo "error: rpc error: code = Unavailable desc = nvme" >&2; exit 1 ;;
      sata) echo sata ;;
      *)    echo nvme ;;
    esac ;;
  *) echo "fake talosctl: unexpected '${rest[*]}'" >&2; exit 99 ;;
esac
EOF
chmod +x "$NB/talosctl"
printf 'context: t\ncontexts:\n  t:\n    endpoints:\n      - 10.9.0.183\n' >"$T/talosconfig.stale"
echo '{"wk-a":{"ip":"10.9.0.61","version":"v1.14.1","schematic":"sch-10.9.0.61","ephemeral":{"disk_selector":null}},
       "wk-b":{"ip":"10.9.0.62","version":"v1.14.1","schematic":"sch-10.9.0.62"}}' >"$T/targets.json"
reset; DRIFT=(); DRIFT_OK=()
export FAKE_TALOS_CALLS="$T/talos.calls" FAKE_TALOS_NOPROXY="10.9.0.183 10.9.0.61 10.9.0.62"; : >"$FAKE_TALOS_CALLS"
_p="$PATH"; PATH="$NB:$PATH"
TALOSCONFIG="$T/talosconfig.stale" NODE_TARGETS_JSON="$T/targets.json" SKIP="" check_nodes >"$T/nodes.log" 2>&1
PATH="$_p"
n=$((n+1)); want="wk-a reachable|wk-a version|wk-a schematic|wk-a ephemeral_disk|wk-b reachable|wk-b version|wk-b schematic|"
got="$(printf '%s|' "${DRIFT_OK[@]}")"
if [ "${#DRIFT[@]}" -eq 0 ] && [ "$got" = "$want" ] && [ "${RESULTS[0]:-}" = "nodes pass ok" ]; then
  echo "ok   check_nodes: a talosconfig whose only endpoint no longer proxies still reads every node"; else
  echo "FAIL check_nodes under a stale endpoint list: DRIFT='${DRIFT[*]:-}' DRIFT_OK='$got' RESULTS='${RESULTS[*]:-}'
$(cat "$T/nodes.log")"; fails=$((fails+1)); fi
# every read was endpointed at the node it read — none rode the file's list (6 reads: version +
# extensions per node, volumestatus + systemdisk for wk-a)
n=$((n+1)); if [ "$(wc -l <"$FAKE_TALOS_CALLS")" -eq 6 ] && ! awk '$1 != $2 {f=1} END {exit !f}' "$FAKE_TALOS_CALLS"; then
  echo "ok   check_nodes: all 6 Talos reads endpointed at their own node"; else
  echo "FAIL check_nodes endpoints: $(cat "$FAKE_TALOS_CALLS")"; fails=$((fails+1)); fi

# ── check_nodes: unreadable is never drift (the 2026-12-09 hole) ────────────────────────────────
# Six nodes, every one answering `version` at the declared tag, so reachable + version are ok for
# all. What differs is the SECOND read. Expected rows, from the rule in check_nodes' header
# (failed read → no row; succeeded and absent/different → drift; matches → ok):
#   wk-a  extensions call errors (exit 1)             → NO schematic row
#   wk-b  extensions exit 0, nothing printed          → NO schematic row (no resource table)
#   wk-c  a table with no `schematic` row             → schematic DRIFT (genuine absence)
#   wk-d  a schematic row with another id             → schematic DRIFT
#   wk-e  declared schematic; declares disk.transport == "nvme", EPHEMERAL on nvme0n1, the
#         `get disks` call errors                     → schematic ok, NO ephemeral_disk row
#   wk-f  the same, the disk answers sata             → schematic ok, ephemeral_disk DRIFT
nodes_decl() { local i=0 n out="{"; for n in a b c d e f; do i=$((i+1))
    out+="\"wk-$n\":{\"ip\":\"10.9.1.$i\",\"version\":\"v1.14.1\",\"schematic\":\"sch-10.9.1.$i\"},"; done; printf '%s' "${out%,}}"; }
nodes_decl | jq -c '.["wk-e"].ephemeral = {disk_selector: "disk.transport == \"nvme\""} | .["wk-f"].ephemeral = .["wk-e"].ephemeral' >"$T/targets-r1.json"
reset; DRIFT=(); DRIFT_OK=(); : >"$FAKE_TALOS_CALLS"
PATH="$NB:$PATH"
FAKE_TALOS_EXT="10.9.1.1=fail 10.9.1.2=empty 10.9.1.3=none 10.9.1.4=other" FAKE_TALOS_NVME="10.9.1.5 10.9.1.6" \
  FAKE_TALOS_DISK="10.9.1.5=fail 10.9.1.6=sata" FAKE_TALOS_NOPROXY="" \
  TALOSCONFIG="$T/talosconfig.stale" NODE_TARGETS_JSON="$T/targets-r1.json" SKIP="" check_nodes >"$T/nodes.log" 2>&1
PATH="$_p"
rows() { printf '%s\n' "$@" | sort | tr '\n' '|'; }
n=$((n+1)); want_drift="wk-c schematic|wk-d schematic|wk-f ephemeral_disk|"
if [ "$(rows "${DRIFT[@]}")" = "$want_drift" ]; then
  echo "ok   check_nodes: drift is only what a SUCCESSFUL read showed (no schematic row, another id, another transport)"; else
  echo "FAIL check_nodes R1 drift rows: got '$(rows "${DRIFT[@]}")' want '$want_drift'
$(cat "$T/nodes.log")"; fails=$((fails+1)); fi
n=$((n+1)); bad=""
for ax in "wk-a schematic" "wk-b schematic" "wk-e ephemeral_disk"; do
  grep -qxF "$ax" <<<"$(printf '%s\n' "${DRIFT[@]}" "${DRIFT_OK[@]}")" && bad+=" [$ax]"; done
if [ -z "$bad" ]; then
  echo "ok   check_nodes: a failed read (extensions error, extensions empty, disks error) publishes NO row — neither drift nor ok"; else
  echo "FAIL check_nodes R1: a failed read published a row:$bad
$(cat "$T/nodes.log")"; fails=$((fails+1)); fi
n=$((n+1)); ok_rows="$(rows "${DRIFT_OK[@]}")"
if [ "$(printf '%s\n' "${DRIFT_OK[@]}" | grep -c ' reachable$')" = 6 ] && [ "$(printf '%s\n' "${DRIFT_OK[@]}" | grep -c ' version$')" = 6 ] \
   && [[ "$ok_rows" == *"wk-e schematic|"* ]] && [[ "$ok_rows" == *"wk-f schematic|"* ]]; then
  echo "ok   check_nodes: the axes that WERE read still publish (reachable + version on all six, schematic where it matched)"; else
  echo "FAIL check_nodes R1 ok rows: '$ok_rows'"; fails=$((fails+1)); fi
n=$((n+1)); if grep -q "wk-a extensions unreadable (talosctl exit 1" "$T/nodes.log" && grep -q "wk-b extensions unreadable (talosctl exit 0, no output)" "$T/nodes.log" \
   && grep -q "wk-e disk nvme0n1 unreadable (talosctl exit 1)" "$T/nodes.log" && [ "${RESULTS[0]:-}" = "nodes pass ok" ]; then
  echo "ok   check_nodes: each unreadable axis is logged with talosctl's exit; the check still passes (it reports, never fails)"; else
  echo "FAIL check_nodes R1 log lines / verdict: RESULTS='${RESULTS[*]:-}'
$(cat "$T/nodes.log")"; fails=$((fails+1)); fi
# the gap count in the verdict line counts DRIFT rows only: 3, not 6
n=$((n+1)); if grep -q "6 declared, 3 axis-level gap(s)" "$T/nodes.log"; then
  echo "ok   check_nodes: the verdict counts 3 gaps — an unreadable axis is not a gap"; else
  echo "FAIL check_nodes R1 gap count: $(grep 'declared,' "$T/nodes.log")"; fails=$((fails+1)); fi
# The failed reads are SEEN: one (node, axis) pair per read behind a silent axis, failed or read —
# from the table above: failed = wk-a + wk-b schematic, wk-e ephemeral_disk; read = the four other
# schematic reads and wk-f's disk (wk-a..d declare no `.ephemeral`: no disk read, no pair).
n=$((n+1)); want_f="wk-a schematic|wk-b schematic|wk-e ephemeral_disk|"; want_o="wk-c schematic|wk-d schematic|wk-e schematic|wk-f ephemeral_disk|wk-f schematic|"
if [ "$(rows "${READ_FAILED[@]}")" = "$want_f" ] && [ "$(rows "${READ_OK[@]}")" = "$want_o" ]; then
  echo "ok   check_nodes: every read behind a silent axis is recorded — failed (3) or read (5), never both, never neither"; else
  echo "FAIL check_nodes read record: failed='$(rows "${READ_FAILED[@]}")' ok='$(rows "${READ_OK[@]}")'"; fails=$((fails+1)); fi
# …and published: mgmt_node_read_failed 1 / 0 in the belt's textfile, beside mgmt_node_drift.
publish >/dev/null 2>&1
rf="$(grep '^mgmt_node_read_failed{' "$prom" | sort | tr '\n' '|')"
n=$((n+1)); want_rf='mgmt_node_read_failed{node="wk-a",axis="schematic"} 1|mgmt_node_read_failed{node="wk-b",axis="schematic"} 1|mgmt_node_read_failed{node="wk-c",axis="schematic"} 0|mgmt_node_read_failed{node="wk-d",axis="schematic"} 0|mgmt_node_read_failed{node="wk-e",axis="ephemeral_disk"} 1|mgmt_node_read_failed{node="wk-e",axis="schematic"} 0|mgmt_node_read_failed{node="wk-f",axis="ephemeral_disk"} 0|mgmt_node_read_failed{node="wk-f",axis="schematic"} 0|'
if [ "$rf" = "$want_rf" ] && ! grep -q '^mgmt_node_drift{node="wk-a",axis="schematic"}' "$prom" && grep -q '^mgmt_node_drift{node="wk-c",axis="schematic"} 1$' "$prom"; then
  echo "ok   publish: mgmt_node_read_failed{node,axis} = 1 per failed read, 0 per read that worked; still no drift series for a failed axis"; else
  echo "FAIL publish mgmt_node_read_failed: got '$rf'"; fails=$((fails+1)); fi
unset FAKE_TALOS_CALLS FAKE_TALOS_NOPROXY

# ── check_talosconfig: the box's copy names the DECLARED control planes ─────────────────────────
# DECLARED is read from the state file's `node_install_targets` output (rows with role
# controlplane): below cp-a/cp-b/cp-c = 10.9.0.51/.65/.57, and two workers that must not count —
# one of them 10.9.0.183, the address the stale file still lists (the 2026-12-09 shape: a control
# plane that became a worker stays in the declaration, as a worker). The fake talosctl ($NB, above)
# stays on PATH with a call log: this check must never make a Talos call.
TS="$T/tcs"; mkdir -p "$TS"
echo '{"version":4,"outputs":{"node_install_targets":{"value":{
  "cp-a":{"ip":"10.9.0.51","role":"controlplane"},"cp-b":{"ip":"10.9.0.65","role":"controlplane"},
  "cp-c":{"ip":"10.9.0.57","role":"controlplane"},
  "wk-a":{"ip":"10.9.0.61","role":"worker"},"wk-m":{"ip":"10.9.0.183","role":"worker"}}}}}' >"$TS/state"
tcf() { local f="$1" e; shift; { printf 'context: h\ncontexts:\n    h:\n        endpoints:\n'; for e in "$@"; do printf '            - %s\n' "$e"; done; printf '        key: K\n'; } >"$f"; }
export FAKE_TALOS_CALLS="$TS/talos.calls"; : >"$FAKE_TALOS_CALLS"
tcc() { reset; PATH="$NB:$PATH" TALOSCONFIG="$1" MAIN_STATE="$2" SKIP="${3:-}" check_talosconfig >"$TS/log" 2>&1; }

tcf "$TS/ok" 10.9.0.65 10.9.0.57 10.9.0.51
tcc "$TS/ok" "$TS/state"
check "talosconfig: endpoints = declared control planes (any order) → pass" "pass ok"

tcf "$TS/stale" 10.9.0.51 10.9.0.65 10.9.0.183
tcc "$TS/stale" "$TS/state"
check "talosconfig: a stale endpoint → fail drift" "fail drift"
n=$((n+1)); if grep -q 'FAIL talosconfig \[drift\].*not declared: 10.9.0.183; missing: 10.9.0.57' "$TS/log"; then
  echo "ok   talosconfig: the drift line names the extra and the missing address"; else
  echo "FAIL talosconfig drift line: $(cat "$TS/log")"; fails=$((fails+1)); fi

# NODE_TARGETS_JSON is somebody else's declaration (the reconciler's auto subset, a PR head): with
# it naming ONE node, the check still reads the state's three and still passes.
echo '{"cp-a":{"ip":"10.9.0.51","role":"controlplane"}}' >"$TS/subset.json"
reset; NODE_TARGETS_JSON="$TS/subset.json" TALOSCONFIG="$TS/ok" MAIN_STATE="$TS/state" SKIP="" check_talosconfig >"$TS/log" 2>&1
check "talosconfig: NODE_TARGETS_JSON (a subset) does not become the declaration → pass" "pass ok"

tcc "$TS/absent" "$TS/state"
check "talosconfig: no talosconfig → skip no-input" "skip no-input"
tcc "$TS/stale" "$TS/absent-state"
check "talosconfig: no main state → skip no-input (never a drift)" "skip no-input"
echo '{"version":4,"outputs":{}}' >"$TS/state.noout"
tcc "$TS/stale" "$TS/state.noout"
check "talosconfig: state without node_install_targets → skip no-input (never a drift)" "skip no-input"
echo '{"version":4,"outputs":{"node_install_targets":{"value":{"cp-a":{"ip":"10.9.0.51"}}}}}' >"$TS/state.norole"
tcc "$TS/stale" "$TS/state.norole"
check "talosconfig: a declaration without .role → skip no-input (never a drift)" "skip no-input"
echo 'not json' >"$TS/state.bad"
tcc "$TS/stale" "$TS/state.bad"
check "talosconfig: unparseable state → skip no-input (never a drift)" "skip no-input"
echo 'key: K' >"$TS/noep"
tcc "$TS/noep" "$TS/state"
check "talosconfig: a file with no endpoint list → fail unparseable" "fail unparseable"
tcc "$TS/stale" "$TS/state" "tofu talosconfig"
check "talosconfig: SKIP=talosconfig → skip requested" "skip requested"
n=$((n+1)); if [ ! -s "$FAKE_TALOS_CALLS" ]; then echo "ok   talosconfig: no Talos call in any case"; else
  echo "FAIL talosconfig made Talos calls: $(cat "$FAKE_TALOS_CALLS")"; fails=$((fails+1)); fi
unset FAKE_TALOS_CALLS

# the verdict is published like any other check's — what MgmtBeltCheckFailing reads
tcc "$TS/stale" "$TS/state"; publish >/dev/null 2>&1
n=$((n+1)); if grep -qx 'mgmt_probe_check{mode="belt",check="talosconfig",status="fail",reason="drift"} 1' "$T/text/mgmt_probe_belt.prom"; then
  echo "ok   talosconfig: published as mgmt_probe_check{check=\"talosconfig\",status=\"fail\",reason=\"drift\"}"; else
  echo "FAIL talosconfig publish: $(grep talosconfig "$T/text/mgmt_probe_belt.prom")"; fails=$((fails+1)); fi

# ── check_substrate: WHEN the next minor shipped (FU-254; the alert's adoption clock) ────────────
# The contract (check_substrate's header + substrate_upstream_minors'): besides the count, publish
# mgmt_substrate_newer_minor_released_timestamp_seconds{component} = the FIRST release time of the
# OLDEST upstream minor newer than the declared one; no series when current, none when the time is
# unknown. Canned release pages in the GitHub API's shape, trimmed to the four fields read; the
# declaration is a fixture variables.tf (talos v1.14.1, kubernetes v1.36.1, cilium 1.20.4).
#   talos:      1.15.1 is listed BEFORE 1.15.0 and is later → the minor's time is 1.15.0's (the
#               EARLIEST of the minor, not the first row). v1.16.0-rc.0 is a prerelease upstream
#               forgot to flag, v1.16.0-alpha.1 a flagged one, v1.16.0 a draft → none is a minor.
#   kubernetes: nothing newer than 1.36 → current.
#   cilium:     1.21 AND 1.22 are newer → the time is 1.21's (the OLDEST newer minor, not the newest).
SB="$T/substrate"; mkdir -p "$SB/repo/tofu" "$SB/up" "$SB/cache"
cat >"$SB/repo/tofu/variables.tf" <<'TF'
variable "talos_version_controlplane" {
  default     = "v1.14.1"
}
variable "talos_version_worker" {
  default     = "v1.14.1"
}
variable "kubernetes_version" {
  default     = "v1.36.1"
}
variable "cilium_version" {
  default     = "1.20.4"
}
TF
cat >"$SB/up/siderolabs_talos" <<'JSON'
[{"tag_name":"v1.16.0","draft":true,"prerelease":false,"published_at":"2026-12-27T09:00:00Z"},
 {"tag_name":"v1.16.0-rc.0","draft":false,"prerelease":false,"published_at":"2026-12-26T09:00:00Z"},
 {"tag_name":"v1.16.0-alpha.1","draft":false,"prerelease":true,"published_at":"2026-12-25T09:00:00Z"},
 {"tag_name":"v1.15.1","draft":false,"prerelease":false,"published_at":"2026-12-26T12:00:00Z"},
 {"tag_name":"v1.15.0","draft":false,"prerelease":false,"published_at":"2026-12-23T10:00:00Z"},
 {"tag_name":"v1.14.1","draft":false,"prerelease":false,"published_at":"2026-09-20T10:00:00Z"},
 {"tag_name":"v1.14.0","draft":false,"prerelease":false,"published_at":"2026-09-03T10:00:00Z"}]
JSON
cat >"$SB/up/kubernetes_kubernetes" <<'JSON'
[{"tag_name":"v1.37.0-alpha.2","draft":false,"prerelease":true,"published_at":"2026-12-10T10:00:00Z"},
 {"tag_name":"v1.36.1","draft":false,"prerelease":false,"published_at":"2026-05-20T10:00:00Z"},
 {"tag_name":"v1.36.0","draft":false,"prerelease":false,"published_at":"2026-04-22T10:00:00Z"},
 {"tag_name":"v1.35.4","draft":false,"prerelease":false,"published_at":"2026-05-19T10:00:00Z"}]
JSON
cat >"$SB/up/cilium_cilium" <<'JSON'
[{"tag_name":"v1.22.0","draft":false,"prerelease":false,"published_at":"2026-11-30T10:00:00Z"},
 {"tag_name":"v1.21.2","draft":false,"prerelease":false,"published_at":"2026-10-15T10:00:00Z"},
 {"tag_name":"v1.21.0","draft":false,"prerelease":false,"published_at":"2026-08-11T10:00:00Z"},
 {"tag_name":"v1.20.4","draft":false,"prerelease":false,"published_at":"2026-07-01T10:00:00Z"}]
JSON
SB_TALOS="$(date -u -d '2026-12-23T10:00:00Z' +%s)"    # v1.15.0, the earliest 1.15 release
SB_CILIUM="$(date -u -d '2026-08-11T10:00:00Z' +%s)"   # v1.21.0, the oldest minor newer than 1.20
# The network seam: the last argument is the releases URL; an absent page = the fetch failed.
_substrate_curl() {
  local u="${*: -1}" r
  r="${u#https://api.github.com/repos/}"; r="${r%%/releases*}"
  echo "$r" >>"$SB/calls"
  cat "$SB/up/${r//\//_}" 2>/dev/null
}
# shellcheck disable=SC2034  # read by the sourced probe (check_substrate, substrate_upstream_minors, publish)
sb_run() {  # check_substrate + publish against the fixture declaration; result row → $SB/res
  : >"$SB/calls"
  ( REPO="$SB/repo"; SUBSTRATE_CACHE_DIR="${SB_CACHE:-$SB/cache}"; SUBSTRATE_CACHE_TTL=21600; unset GITHUB_TOKEN
    RESULTS=(); PASS=0 FAIL=0 SKIPPED=0; SUBSTRATE=()
    check_substrate >/dev/null 2>&1; echo "rc=$?" >"$SB/rc"
    publish >/dev/null 2>&1; printf '%s\n' "${RESULTS[@]}" >"$SB/res" )
}
sb_series() { grep -E "^mgmt_substrate_$1\{" "$prom" 2>/dev/null; }
sb_is() {  # sb_is <name> <metric suffix> <expected series text>
  n=$((n+1)); local got; got="$(sb_series "$2")"
  if [ "$got" = "$3" ] && [ "$(cat "$SB/res")" = "substrate pass ok" ]; then echo "ok   $1"; else
    echo "FAIL $1: want
$3
got ($(cat "$SB/res" 2>/dev/null); $(cat "$SB/rc" 2>/dev/null))
$got"; fails=$((fails+1)); fi
}
SB_TIMES="mgmt_substrate_newer_minor_released_timestamp_seconds{component=\"talos-controlplane\"} $SB_TALOS
mgmt_substrate_newer_minor_released_timestamp_seconds{component=\"talos-worker\"} $SB_TALOS
mgmt_substrate_newer_minor_released_timestamp_seconds{component=\"cilium\"} $SB_CILIUM"
SB_BEHIND='mgmt_substrate_minors_behind{component="talos-controlplane"} 1
mgmt_substrate_minors_behind{component="talos-worker"} 1
mgmt_substrate_minors_behind{component="kubernetes"} 0
mgmt_substrate_minors_behind{component="cilium"} 2'

# S1. a fresh fetch: a newer minor with a time → the series; the current component → none; the
#     mislabelled rc, the flagged alpha and the draft are not minors (talos stays ONE behind).
sb_run
sb_is "substrate: newer minor → its first-release time; current (kubernetes) → no time series" newer_minor_released_timestamp_seconds "$SB_TIMES"
sb_is "substrate: the count is unchanged — an rc without the prerelease flag, an alpha and a draft are no minor" minors_behind "$SB_BEHIND"
sb_is "substrate: supported is unchanged (talos window 1 → 0 at one behind; cilium window 3 → 1 at two)" supported 'mgmt_substrate_supported{component="talos-controlplane"} 0
mgmt_substrate_supported{component="talos-worker"} 0
mgmt_substrate_supported{component="kubernetes"} 1
mgmt_substrate_supported{component="cilium"} 1'
n=$((n+1)); if [ "$(cat "$SB/cache/siderolabs_talos.minors")" = "1.14 $(date -u -d '2026-09-03T10:00:00Z' +%s)
1.15 $SB_TALOS" ]; then echo "ok   substrate: the cache carries each minor's first-release time"; else
  echo "FAIL substrate cache: $(cat "$SB/cache/siderolabs_talos.minors")"; fails=$((fails+1)); fi

# S2. a fresh new-format cache is served: no upstream call at all, the same answer.
sb_run
n=$((n+1)); if [ ! -s "$SB/calls" ]; then echo "ok   substrate: a fresh cache with times → no upstream call"; else
  echo "FAIL substrate: fetched despite a fresh cache: $(tr '\n' ' ' <"$SB/calls")"; fails=$((fails+1)); fi
sb_is "substrate: …and the cached answer publishes the same time series" newer_minor_released_timestamp_seconds "$SB_TIMES"

# S3. an OLD-FORMAT cache (minors only, written before the time column), still inside its TTL, is
#     stale by shape: refetched, and the times appear.
printf '1.14\n1.15\n' >"$SB/cache/siderolabs_talos.minors"
sb_run
n=$((n+1)); if [ "$(cat "$SB/calls")" = "siderolabs/talos" ]; then echo "ok   substrate: an old-format cache is refetched (once, that repo only)"; else
  echo "FAIL substrate: old-format cache calls: $(tr '\n' ' ' <"$SB/calls")"; fails=$((fails+1)); fi
sb_is "substrate: …and the refetch brings the time series back" newer_minor_released_timestamp_seconds "$SB_TIMES"

# S4. an old-format cache AND upstream unreachable: no crash — the minors are served without
#     times, so talos keeps its count and publishes NO time series (never 0); cilium, whose cache
#     has times, keeps its own.
printf '1.14\n1.15\n' >"$SB/cache/siderolabs_talos.minors"
mv "$SB/up/siderolabs_talos" "$SB/up/siderolabs_talos.off"
sb_run
sb_is "substrate: old-format cache + failed refetch → no time series for talos, cilium's stays" newer_minor_released_timestamp_seconds \
  "mgmt_substrate_newer_minor_released_timestamp_seconds{component=\"cilium\"} $SB_CILIUM"
sb_is "substrate: …while the count is still published for every component" minors_behind "$SB_BEHIND"
mv "$SB/up/siderolabs_talos.off" "$SB/up/siderolabs_talos"

# S5. a newer minor whose releases carry no readable published_at: the count, and no time series.
rm -f "$SB/cache"/*
jq -c 'map(if (.tag_name | startswith("v1.21.")) then .published_at = null else . end)' "$SB/up/cilium_cilium" >"$SB/up/cilium.tmp" \
  && mv "$SB/up/cilium.tmp" "$SB/up/cilium_cilium"
sb_run
sb_is "substrate: the oldest newer minor has no release time → no series for it (not 1.22's, not 0)" newer_minor_released_timestamp_seconds \
  "mgmt_substrate_newer_minor_released_timestamp_seconds{component=\"talos-controlplane\"} $SB_TALOS
mgmt_substrate_newer_minor_released_timestamp_seconds{component=\"talos-worker\"} $SB_TALOS"
sb_is "substrate: …and cilium is still counted two behind" minors_behind "$SB_BEHIND"

# ── check_substrate: the PATCH axis and the WINDOW clock (ADR-180, docs/management-box.md §MB6 "Detection") ──
# The contract (check_substrate's header): mgmt_substrate_patches_behind{component} = the upstream
# patch releases of the DECLARED minor newer than the declared version, with the OLDEST one's release
# time beside it; and for each release time the close of the first substrate window that opens at
# least 7 days after it (…_window_close_timestamp_seconds), from `substrate_window` in the checkout's
# policy. Until here the fixture checkout had no policy and upstream no newer patch of a declared minor:
sb_is "substrate: no newer patch of a declared minor → 0 for every component (a positive statement)" patches_behind 'mgmt_substrate_patches_behind{component="talos-controlplane"} 0
mgmt_substrate_patches_behind{component="talos-worker"} 0
mgmt_substrate_patches_behind{component="kubernetes"} 0
mgmt_substrate_patches_behind{component="cilium"} 0'
sb_is "substrate: … and no patch time" newer_patch_released_timestamp_seconds ""
sb_is "substrate: a checkout with no substrate_window policy publishes no window-close series (minor)" newer_minor_window_close_timestamp_seconds ""
sb_is "substrate: … (patch)" newer_patch_window_close_timestamp_seconds ""

# S6. the committed policy in the checkout, and two newer Talos patches of the declared minor 1.14
#     (declared v1.14.1): v1.14.3 listed BEFORE v1.14.2 — the time is 1.14.2's, the OLDEST newer
#     patch (the one we should have taken first), not the newest and not the first row.
#   patch 1.14.2, released 2026-10-05 10:00Z → +7 d = Oct 12 10:00Z. October 2026 begins on a Thursday:
#     Saturdays 3, 10, 17 — the 1st window opened Oct 3 (before), the 3rd Saturday is Oct 17, its
#     window opens Sun Oct 18 00:00 Tallinn (summer, UTC+3) = Oct 17 21:00Z and closes 8 h later,
#     Oct 18 05:00Z (the settle end).
#   minor 1.15.0, released 2026-12-23 10:00Z → +7 d = Dec 30. The next window is January's 1st
#     Saturday (Jan 2 2027): opens Jan 2 22:00Z (winter, UTC+2), closes Jan 3 06:00Z.
#   cilium's newer minor 1.21 has no readable time since S5 → no window series for it.
mkdir -p "$SB/repo/policy/mgmt"; cp "$HERE/../../policy/mgmt/plan-input.yaml" "$SB/repo/policy/mgmt/plan-input.yaml"
jq -c '[{"tag_name":"v1.14.3","draft":false,"prerelease":false,"published_at":"2026-10-20T10:00:00Z"},
        {"tag_name":"v1.14.2","draft":false,"prerelease":false,"published_at":"2026-10-05T10:00:00Z"},
        {"tag_name":"v1.14.4-rc.0","draft":false,"prerelease":false,"published_at":"2026-10-25T10:00:00Z"}] + .' "$SB/up/siderolabs_talos" >"$SB/up/talos.tmp" \
  && mv "$SB/up/talos.tmp" "$SB/up/siderolabs_talos"
rm -f "$SB/cache"/*
sb_run
SB_PATCH="$(date -u -d '2026-10-05T10:00:00Z' +%s)"; SB_PCLOSE="$(date -u -d '2026-10-18T05:00:00Z' +%s)"; SB_MCLOSE="$(date -u -d '2027-01-03T06:00:00Z' +%s)"
sb_is "substrate: two newer patches of the declared minor (an rc is none); the other components on their newest" patches_behind 'mgmt_substrate_patches_behind{component="talos-controlplane"} 2
mgmt_substrate_patches_behind{component="talos-worker"} 2
mgmt_substrate_patches_behind{component="kubernetes"} 0
mgmt_substrate_patches_behind{component="cilium"} 0'
sb_is "substrate: the patch time is the OLDEST newer patch's" newer_patch_released_timestamp_seconds "mgmt_substrate_newer_patch_released_timestamp_seconds{component=\"talos-controlplane\"} $SB_PATCH
mgmt_substrate_newer_patch_released_timestamp_seconds{component=\"talos-worker\"} $SB_PATCH"
sb_is "substrate: the patch's window — the first one opening 7 d after the release — closed Oct 18 05:00Z" newer_patch_window_close_timestamp_seconds "mgmt_substrate_newer_patch_window_close_timestamp_seconds{component=\"talos-controlplane\"} $SB_PCLOSE
mgmt_substrate_newer_patch_window_close_timestamp_seconds{component=\"talos-worker\"} $SB_PCLOSE"
sb_is "substrate: the minor's window closes Jan 3 06:00Z; a minor with no release time has no window series" newer_minor_window_close_timestamp_seconds "mgmt_substrate_newer_minor_window_close_timestamp_seconds{component=\"talos-controlplane\"} $SB_MCLOSE
mgmt_substrate_newer_minor_window_close_timestamp_seconds{component=\"talos-worker\"} $SB_MCLOSE"
sb_is "substrate: the minor axis is what it was (the patches change nothing there)" minors_behind "$SB_BEHIND"
n=$((n+1)); if [ "$(cat "$SB/cache/siderolabs_talos.patches")" = "1.14.0 $(date -u -d '2026-09-03T10:00:00Z' +%s)
1.14.1 $(date -u -d '2026-09-20T10:00:00Z' +%s)
1.14.2 $SB_PATCH
1.14.3 $(date -u -d '2026-10-20T10:00:00Z' +%s)
1.15.0 $SB_TALOS
1.15.1 $(date -u -d '2026-12-26T12:00:00Z' +%s)" ]; then echo "ok   substrate: the cache carries every release of the page beside the minors"; else
  echo "FAIL substrate patch cache: $(cat "$SB/cache/siderolabs_talos.patches")"; fails=$((fails+1)); fi

# S7. a fresh minors cache WITHOUT its patch list (written before the patch axis) is stale by shape:
#     refetched once, that repo only.
rm -f "$SB/cache/siderolabs_talos.patches"
sb_run
n=$((n+1)); if [ "$(cat "$SB/calls")" = "siderolabs/talos" ] && [ -s "$SB/cache/siderolabs_talos.patches" ]; then echo "ok   substrate: a minors cache without its patch list is refetched (once, that repo only)"; else
  echo "FAIL substrate: patch-less cache calls: $(tr '\n' ' ' <"$SB/calls")"; fails=$((fails+1)); fi

# S8. a policy whose zone tzdata does not know: no calendar, so no window series — the counts and
#     the release times stay (the alert falls back to the release clock; unknown fails toward alerting).
sed -i 's|tz: Europe/Tallinn|tz: Europe/Nowhere|' "$SB/repo/policy/mgmt/plan-input.yaml"
n=$((n+1)); if grep -q 'tz: Europe/Nowhere' "$SB/repo/policy/mgmt/plan-input.yaml"; then echo "ok   (control) the fixture policy's zone was replaced"; else echo "FAIL (control) the zone edit did not apply"; fails=$((fails+1)); fi
sb_run
sb_is "substrate: an unreadable calendar → no window series (minor)" newer_minor_window_close_timestamp_seconds ""
sb_is "substrate: … (patch)" newer_patch_window_close_timestamp_seconds ""
sb_is "substrate: … while the patch time is still published" newer_patch_released_timestamp_seconds "mgmt_substrate_newer_patch_released_timestamp_seconds{component=\"talos-controlplane\"} $SB_PATCH
mgmt_substrate_newer_patch_released_timestamp_seconds{component=\"talos-worker\"} $SB_PATCH"

# S9. a declared version that is not a plain X.Y.Z has no patch axis: no series, never a 0.
sed -i 's|default     = "1.20.4"|default     = "1.20"|' "$SB/repo/tofu/variables.tf"
sb_run
sb_is "substrate: a declared version without a patch number → no patch series for it" patches_behind 'mgmt_substrate_patches_behind{component="talos-controlplane"} 2
mgmt_substrate_patches_behind{component="talos-worker"} 2
mgmt_substrate_patches_behind{component="kubernetes"} 0'

# S10. the cache directory cannot be made (its parent is a FILE), so the fetch falls back to a
#      directory under TMPDIR. The patch list is read from THAT directory: the patch axis is still
#      published (it was read from the directory that does not exist, and vanished — #5596's review).
: >"$SB/not-a-dir"; mkdir -p "$SB/tmp"
SB_CACHE="$SB/not-a-dir/cache" TMPDIR="$SB/tmp" sb_run
n=$((n+1)); if [ -s "$SB/tmp/mgmt-substrate-cache/siderolabs_talos.patches" ] && [ ! -e "$SB/not-a-dir/cache" ]; then echo "ok   (control) the fetch fell back to the directory under TMPDIR"; else
  echo "FAIL (control) no fallback cache: $(ls "$SB/tmp" 2>&1)"; fails=$((fails+1)); fi
sb_is "substrate: with the cache under TMPDIR the patch axis is still published" patches_behind 'mgmt_substrate_patches_behind{component="talos-controlplane"} 2
mgmt_substrate_patches_behind{component="talos-worker"} 2
mgmt_substrate_patches_behind{component="kubernetes"} 0'

echo "mgmt-probe-test: $((n-fails))/$n passed"
[ "$fails" -eq 0 ]
