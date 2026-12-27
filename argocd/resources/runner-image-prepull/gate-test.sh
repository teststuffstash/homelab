#!/bin/bash
# gate-test — the pre-pull pool gate must HOLD when it must (homelab#5581).
#
# Runs the gate.sh that daemonset.yaml deploys (read out of the manifest ArgoCD applies, no second
# copy) once per gated zone, with that zone's DaemonSet env, against a stand-in for Prometheus: a
# `wget` shell function answering from fixture series. `sleep` is replaced too, so the first hold ends
# the run instead of waiting 60 s. No network, no cluster. Expected values come from the issue's
# acceptance list, never from a run of the script. Also checks the zone split of the DaemonSets.
#
# Usage: bash argocd/resources/runner-image-prepull/gate-test.sh   (exit 0 = all pass; needs yq)
# Optional: BUSYBOX=/path/to/busybox runs the gate under that busybox's sh and applets (the init
# container's image).
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
MANIFEST="$HERE/daemonset.yaml"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
PASS=0; FAIL=0
ok()  { PASS=$((PASS + 1)); echo "  ok   $*"; }
bad() { FAIL=$((FAIL + 1)); echo "  FAIL $*"; }
is()  { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1  [got: $2 | want: $3]"; fi; }

# zone:meter host:DaemonSet — a new hypervisor adds a row here
ZONES="proxmox:pve:runner-image-prepull-pve nx-02:nx-02:runner-image-prepull-nx-02"

yq 'select(.kind == "ConfigMap" and .metadata.name == "runner-image-prepull-gate") | .data["gate.sh"]' "$MANIFEST" > "$WORK/gate.sh"
grep -q pve_lvm_thin_pool_data_percent "$WORK/gate.sh" || { echo "gate-test: no gate.sh in $MANIFEST"; exit 1; }

GATE_PATH="$PATH"; SH=(/bin/sh)
if [ -n "${BUSYBOX:-}" ]; then
  mkdir -p "$WORK/bb"; for a in sh tr sed awk cat; do ln -s "$BUSYBOX" "$WORK/bb/$a"; done
  GATE_PATH="$WORK/bb:$PATH"; SH=("$WORK/bb/sh")
fi

# The stand-in. $SERIES holds "host vg value" lines, answered in file order. A selector with a host
# matcher gets that host's series, the bare metric gets all of them, any other query gets an error.
cat > "$WORK/prom.sh" <<'STUB'
wget() {
  for url; do :; done
  [ -n "${UNREACHABLE:-}" ] && return 4
  q="${url#*query=}"
  case "$q" in
    pve_lvm_thin_pool_data_percent) want="" ;;
    'pve_lvm_thin_pool_data_percent%7Bhost%3D%22'*'%22%7D') want="${q#*%22}"; want="${want%%\%22*}" ;;
    *) printf '{"status":"error","errorType":"bad_data"}'; return 1 ;;
  esac
  printf '{"status":"success","data":{"resultType":"vector","result":['
  sep=""
  while read -r host vg value; do
    [ -n "$host" ] || continue
    [ -z "$want" ] || [ "$want" = "$host" ] || continue
    printf '%s{"metric":{"__name__":"pve_lvm_thin_pool_data_percent","host":"%s","lv":"data","vg":"%s"},"value":[1798330000.123,"%s"]}' "$sep" "$host" "$vg" "$value"
    sep=","
  done < "$SERIES"
  printf ']}}'
}
sleep() { exit 42; }
STUB

ds() { yq "select(.kind == \"DaemonSet\" and .metadata.name == \"$1\") | $2" "$MANIFEST"; }
env_of() { ds "$1" ".spec.template.spec.initContainers[] | select(.name == \"pool-gate\") | .env[] | select(.name == \"$2\") | .value"; }

# run_gate <DaemonSet> — first pass of the gate; OUT = its lines, RC = 0 pass / 42 hold
run_gate() {
  OUT="$(env PATH="$GATE_PATH" SERIES="$WORK/series" UNREACHABLE="${UNREACHABLE:-}" NODE_NAME=wk-test \
    PROMETHEUS_URL="$(env_of "$1" PROMETHEUS_URL)" POOL_MAX_PERCENT="$(env_of "$1" POOL_MAX_PERCENT)" \
    POOL_HOST="$(env_of "$1" POOL_HOST)" \
    "${SH[@]}" -c '. "$1"; . "$2"' gate "$WORK/prom.sh" "$WORK/gate.sh" 2>&1)"; RC=$?
}

# expect <case> <zone> pass|hold <reading> — reading: the value the line must name, or "none"
expect() {
  local row zone host name line
  for row in $ZONES; do
    IFS=: read -r zone host name <<< "$row"
    [ "$zone" = "$2" ] || continue
    run_gate "$name"
    case "$3" in
      pass) line="pool-gate: host $host: fullest thin pool at $4% < 75% — pulling on wk-test"
            is "$1: $zone passes" "$RC|$OUT" "0|$line" ;;
      hold) if [ "$4" = none ]; then
              line="pool-gate: host $host: no pve_lvm_thin_pool_data_percent sample from $(env_of "$name" PROMETHEUS_URL) (meter down or stale) — holding the pull on wk-test, fail closed"
            else
              line="pool-gate: host $host: fullest thin pool at $4% >= 75% — holding the pull on wk-test"
            fi
            is "$1: $zone holds" "$RC|$OUT" "42|$line" ;;
    esac
  done
}
series() { printf '%s\n' "$@" > "$WORK/series"; }

echo "1. readings of 2026-12-27T00:18Z"
series "nx-02 nvme-thin 77.9" "nx-02 pve 2.2" "pve pve 58.8"
expect 00:18Z proxmox pass 58.8
expect 00:18Z nx-02 hold 77.9

echo "2. pve at 76, nx-02 below 75"
series "nx-02 nvme-thin 70.1" "nx-02 pve 2.2" "pve pve 76"
expect pve-full proxmox hold 76
expect pve-full nx-02 pass 70.1

echo "3. two nx-02 series, either order"
series "nx-02 nvme-thin 77.9" "nx-02 pve 2.2"
expect full-first nx-02 hold 77.9
series "nx-02 pve 2.2" "nx-02 nvme-thin 77.9"
expect full-last nx-02 hold 77.9

echo "4. the threshold"
series "nx-02 nvme-thin 75" "pve pve 75"
expect exactly-75 proxmox hold 75
expect exactly-75 nx-02 hold 75
series "nx-02 nvme-thin 74.9" "pve pve 74.9"
expect 74.9 proxmox pass 74.9
expect 74.9 nx-02 pass 74.9

echo "5. no sample for the node's own host, the other host has samples"
series "nx-02 nvme-thin 10" "nx-02 pve 2.2"
expect own-absent proxmox hold none
series "pve pve 10"
expect own-absent nx-02 hold none

echo "6. empty answer, unreachable Prometheus"
: > "$WORK/series"
expect empty proxmox hold none
expect empty nx-02 hold none
series "nx-02 nvme-thin 10" "pve pve 10"
UNREACHABLE=1
expect unreachable proxmox hold none
expect unreachable nx-02 hold none
UNREACHABLE=

echo "7. a value that is not a number beside a low one"
series "nx-02 nvme-thin +Inf" "nx-02 pve 2.2"
expect not-a-number nx-02 hold none

echo "8. the zone split"
zones_of() { ds "$1" ".spec.template.spec.affinity.nodeAffinity.requiredDuringSchedulingIgnoredDuringExecution.nodeSelectorTerms[].matchExpressions[] | select(.key == \"topology.kubernetes.io/zone\") | .operator + \" \" + (.values | sort | join(\",\"))"; }
all=""
for row in $ZONES; do
  IFS=: read -r zone host name <<< "$row"
  all="$all$zone"$'\n'
  is "$name selects zone $zone" "$(zones_of "$name")" "In $zone"
  is "$name reads host $host" "$(env_of "$name" POOL_HOST)" "$host"
done
is "the metal set excludes exactly the gated zones" "$(zones_of runner-image-prepull)" "NotIn $(printf '%s' "$all" | sort | paste -sd,)"

echo
echo "gate-test: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
