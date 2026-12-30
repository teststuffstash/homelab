#!/bin/bash
# gate-test — the pre-pull pool gate must HOLD when it must (homelab#5581, stale meter: #5636).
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

# The stand-in. $SERIES holds "host vg value" lines (pool levels), $AGES "host seconds" lines (age of
# that host's pve.prom), both answered in file order. A selector with a host matcher gets that host's
# series, the bare pool metric gets all of them, any other query gets an error.
cat > "$WORK/prom.sh" <<'STUB'
wget() {
  for url; do :; done
  [ -n "${UNREACHABLE:-}" ] && return 4
  q="${url#*query=}"
  case "$q" in
    'time%28%29%20-%20node_textfile_mtime_seconds%7Bjob%3D%22pve-node%22%2Chost%3D%22'*'%22%2Cfile%3D~%22.%2A%2Fpve.prom%22%7D')
      want="${q#*host%3D%22}"; want="${want%%\%22*}"
      printf '{"status":"success","data":{"resultType":"vector","result":['
      sep=""
      while read -r host value; do
        [ "$host" = "$want" ] || continue
        printf '%s{"metric":{"file":"/var/lib/prometheus/node-exporter/pve.prom","host":"%s","job":"pve-node"},"value":[1798330000.123,"%s"]}' "$sep" "$host" "$value"
        sep=","
      done < "$AGES"
      printf ']}}'
      return 0 ;;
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
  OUT="$(env PATH="$GATE_PATH" SERIES="$WORK/series" AGES="$WORK/ages" UNREACHABLE="${UNREACHABLE:-}" NODE_NAME=wk-test \
    PROMETHEUS_URL="$(env_of "$1" PROMETHEUS_URL)" POOL_MAX_PERCENT="$(env_of "$1" POOL_MAX_PERCENT)" \
    POOL_HOST="$(env_of "$1" POOL_HOST)" \
    "${SH[@]}" -c '. "$1"; . "$2"' gate "$WORK/prom.sh" "$WORK/gate.sh" 2>&1)"; RC=$?
}

# expect <case> <zone> pass|hold|stale|nofresh <reading> — reading: the value (pass, hold) or the age
# in seconds (stale) the line must name; "none" (hold) = the no-sample line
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
      stale) line="pool-gate: host $host: meter stale — pve.prom last written $4 s ago (limit 600 s) — holding the pull on wk-test, fail closed"
             is "$1: $zone holds, stale" "$RC|$OUT" "42|$line" ;;
      nofresh) line="pool-gate: host $host: no node_textfile_mtime_seconds sample for pve.prom from $(env_of "$name" PROMETHEUS_URL) (cannot tell whether the meter is fresh) — holding the pull on wk-test, fail closed"
               is "$1: $zone holds, no freshness" "$RC|$OUT" "42|$line" ;;
    esac
  done
}
series() { printf '%s\n' "$@" > "$WORK/series"; }
ages() { printf '%s\n' "$@" > "$WORK/ages"; }
fresh() { ages "pve 60" "nx-02 60"; }
fresh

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

echo "8. replay of 2026-12-28T13:30Z: nx-02's pve.prom frozen"
series "nx-02 nvme-thin 75.75" "nx-02 pve 2.28" "pve pve 62.4"
ages "nx-02 1930" "pve 60"
expect replay nx-02 stale 1930
expect replay proxmox pass 62.4
series "nx-02 nvme-thin 74.05" "nx-02 pve 2.28" "pve pve 62.4"
expect replay-below-75 nx-02 stale 1930
ages "nx-02 1930.4" "pve 60"
expect fraction nx-02 stale 1930

echo "9. the age limit"
series "nx-02 nvme-thin 74.9" "pve pve 74.9"
for a in 600 600.9; do
  ages "pve $a" "nx-02 $a"
  expect "age-$a" proxmox pass 74.9
  expect "age-$a" nx-02 pass 74.9
done
ages "pve 601" "nx-02 601"
expect age-601 proxmox stale 601
expect age-601 nx-02 stale 601

echo "10. two age samples for the own host, the oldest decides"
ages "pve 60" "pve 1930" "nx-02 60" "nx-02 1930"
expect old-last proxmox stale 1930
expect old-last nx-02 stale 1930
ages "pve 1930" "pve 60" "nx-02 1930" "nx-02 60"
expect old-first proxmox stale 1930
expect old-first nx-02 stale 1930

echo "11. a stale file and no usable pool sample: the pool read decides first"
ages "pve 1930" "nx-02 1930"
series "nx-02 nvme-thin +Inf" "nx-02 pve 2.2" "pve pve +Inf" "pve other 2.2"
expect stale-not-a-number proxmox hold none
expect stale-not-a-number nx-02 hold none
series "pve pve 10"
expect stale-own-absent nx-02 hold none
series "nx-02 nvme-thin 10"
expect stale-own-absent proxmox hold none

echo "12. pool samples, no usable age for the own host"
series "nx-02 nvme-thin 10" "pve pve 10"
ages "nx-02 60"
expect age-absent proxmox nofresh -
ages "pve 60"
expect age-absent nx-02 nofresh -
: > "$WORK/ages"
expect age-empty proxmox nofresh -
expect age-empty nx-02 nofresh -
ages "pve NaN" "nx-02 NaN"
expect age-not-a-number proxmox nofresh -
expect age-not-a-number nx-02 nofresh -
ages "pve 60" "pve +Inf" "nx-02 +Inf" "nx-02 60"
expect age-one-not-a-number proxmox nofresh -
expect age-one-not-a-number nx-02 nofresh -

echo "13. only the own host's file is read"
ages "pve 60" "nx-02 1930"
expect other-stale proxmox pass 10
expect own-stale nx-02 stale 1930
ages "pve 1930" "nx-02 60"
expect other-stale nx-02 pass 10
expect own-stale proxmox stale 1930
fresh

echo "14. the zone split"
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
