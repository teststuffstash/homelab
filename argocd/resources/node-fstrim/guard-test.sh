#!/bin/bash
# guard-test — the reactive fstrim guard must TRIM when it cannot trust the pool level (homelab#5636).
#
# Runs the reactive-trim.sh that fstrim.yaml deploys (read out of the manifest ArgoCD applies, no
# second copy) once per guard CronJob, with that CronJob's env, against stubbed `wget` and `fstrim`
# shell functions. No network, no cluster, no privilege. Expected values come from the issue and the
# arbitration ruling on its PR, never from a run of the script.
#
# Usage: bash argocd/resources/node-fstrim/guard-test.sh   (exit 0 = all pass; needs yq)
# Optional: BUSYBOX=/path/to/busybox runs the script under that busybox's sh and applets.
# Optional: MANIFEST=/path/to/fstrim.yaml runs another revision of the manifest.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
MANIFEST="${MANIFEST:-$HERE/fstrim.yaml}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
PASS=0; FAIL=0
ok()  { PASS=$((PASS + 1)); echo "  ok   $*"; }
bad() { FAIL=$((FAIL + 1)); echo "  FAIL $*"; }
is()  { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1  [got: $2 | want: $3]"; fi; }

# node:meter host — every guard CronJob; a new guard adds a row here
GUARDS="cp-01:pve wk-01:pve wk-02:pve wk-03:pve wk-04:nx-02"

yq 'select(.kind == "ConfigMap" and .metadata.name == "node-fstrim") | .data["reactive-trim.sh"]' "$MANIFEST" > "$WORK/guard.sh"
grep -q pve_lvm_thin_pool_data_percent "$WORK/guard.sh" || { echo "guard-test: no reactive-trim.sh in $MANIFEST"; exit 1; }

GUARD_PATH="$PATH"; SH=(/bin/sh)
if [ -n "${BUSYBOX:-}" ]; then
  mkdir -p "$WORK/bb"; for a in sh tr sed awk head date; do ln -s "$BUSYBOX" "$WORK/bb/$a"; done
  GUARD_PATH="$WORK/bb:$PATH"; SH=("$WORK/bb/sh")
fi

# The stand-ins. $LEVELS holds "host value" lines (pool level), $AGES "host seconds" lines (age of
# that host's pve.prom). Each query is answered for the host its selector names; every host asked
# about is logged to $ASKED. Pushes (--post-data) succeed silently.
cat > "$WORK/stub.sh" <<'STUB'
wget() {
  for url; do
    case "$url" in --post-data=*) return 0 ;; esac
  done
  [ -n "${UNREACHABLE:-}" ] && return 4
  q="${url#*query=}"
  want="${q#*host%3D%22}"; want="${want%%\%22*}"
  case "$q" in
    'time%28%29%20-%20node_textfile_mtime_seconds%7Bjob%3D%22pve-node%22%2Chost%3D%22'*'%22%2Cfile%3D~%22.%2A%2Fpve.prom%22%7D')
      kind=age; file="$AGES" ;;
    'pve_lvm_thin_pool_data_percent%7B'*) kind=level; file="$LEVELS" ;;
    *) return 1 ;;
  esac
  echo "$kind $want" >> "$ASKED"
  printf '{"status":"success","data":{"resultType":"vector","result":['
  sep=""
  while read -r host value; do
    [ "$host" = "$want" ] || continue
    printf '%s{"metric":{"host":"%s","job":"pve-node"},"value":[1798330000.123,"%s"]}' "$sep" "$host" "$value"
    sep=","
  done < "$file"
  printf ']}}'
}
fstrim() { echo "/hostvar: 4096 bytes trimmed"; echo trim >> "$TRIMMED"; }
STUB

env_of() { yq "select(.kind == \"CronJob\" and .metadata.name == \"$1\") | .spec.jobTemplate.spec.template.spec.containers[0].env[] | select(.name == \"$2\") | .value" "$MANIFEST"; }

# run_guard <node> — one pass with that CronJob's env; unset in the manifest = unset here
run_guard() {
  local name="fstrim-guard-$1" var v; local -a e=()
  for var in POOL_QUERY METER_HOST GUARD_THRESHOLD PROMETHEUS_URL; do
    v="$(env_of "$name" "$var")"
    [ -z "$v" ] || e+=("$var=$v")
  done
  : > "$WORK/asked"; : > "$WORK/trimmed"
  OUT="$(env -u POOL_QUERY -u METER_HOST -u GUARD_THRESHOLD -u PROMETHEUS_URL "${e[@]}" PATH="$GUARD_PATH" \
    LEVELS="$WORK/levels" AGES="$WORK/ages" ASKED="$WORK/asked" TRIMMED="$WORK/trimmed" \
    UNREACHABLE="${UNREACHABLE:-}" NODE_NAME="$1" \
    "${SH[@]}" -c '. "$1"; . "$2"' guard "$WORK/stub.sh" "$WORK/guard.sh" 2>&1)"; RC=$?
  TRIMS="$(grep -c trim "$WORK/trimmed")"
}

levels() { printf '%s\n' "$@" > "$WORK/levels"; }
ages() { printf '%s\n' "$@" > "$WORK/ages"; }

# expect <case> <node> skip|trim <text the output must carry>
expect() {
  run_guard "$2"
  local n=0; [ "$3" = trim ] && n=1
  is "$1: $2 ${3}s" "$RC|$TRIMS" "0|$n"
  case "$OUT" in *"$4"*) ok "$1: $2 says '$4'" ;; *) bad "$1: $2 says '$4'  [got: $OUT]" ;; esac
}
# every <case> skip|trim <text>, with <host> replaced by the guard's own meter host
every() {
  local row node host
  for row in $GUARDS; do
    IFS=: read -r node host <<< "$row"
    expect "$1" "$node" "$2" "${3//<host>/$host}"
  done
}

echo "1. fresh, below the threshold"
levels "pve 62.4" "nx-02 62.4"
ages "pve 60" "nx-02 60"
every fresh skip "pool at 62.4% < 79%"
ages "pve 600.9" "nx-02 600.9"
every age-600.9 skip "pool at 62.4% < 79%"

echo "2. fresh, at the threshold"
levels "pve 79" "nx-02 79"
ages "pve 60" "nx-02 60"
every full trim "pool at 79% >= 79%"

echo "3. stale, below the threshold (the frozen meter)"
levels "pve 75.75" "nx-02 75.75"
ages "pve 1930.4" "nx-02 1930.4"
every stale trim "meter stale: <host>'s pve.prom last written 1930 s ago (limit 600 s)"
ages "pve 601" "nx-02 601"
every age-601 trim "last written 601 s ago"
ages "pve 60" "pve 1930" "nx-02 60" "nx-02 1930"
every oldest-decides trim "last written 1930 s ago"

echo "4. unknown age"
levels "pve 10" "nx-02 10"
: > "$WORK/ages"
every no-age trim "no usable age for <host>'s pve.prom"
ages "pve NaN" "nx-02 NaN"
every age-not-a-number trim "no usable age for <host>'s pve.prom"
ages "pve 60" "pve +Inf" "nx-02 60" "nx-02 +Inf"
every age-one-not-a-number trim "no usable age for <host>'s pve.prom"
ages "pve 60" "nx-02 60"
UNREACHABLE=1
every unreachable trim "no usable age for <host>'s pve.prom"
UNREACHABLE=

echo "5. fresh, no pool sample"
: > "$WORK/levels"
every no-level trim "no pool sample"

echo "6. each guard asks about its own host only"
levels "pve 10" "nx-02 10"
for row in $GUARDS; do
  IFS=: read -r node host <<< "$row"
  run_guard "$node"
  is "$node asks about $host" "$(paste -sd, "$WORK/asked")" "age $host,level $host"
done
ages "pve 60" "nx-02 1930"
expect other-stale cp-01 skip "pool at 10% < 79%"
expect own-stale wk-04 trim "meter stale: nx-02's"
ages "pve 1930" "nx-02 60"
expect other-stale wk-04 skip "pool at 10% < 79%"
expect own-stale cp-01 trim "meter stale: pve's"

echo "7. every guard CronJob in the manifest has a row"
is "guard CronJobs" \
  "$(yq -N 'select(.kind == "CronJob" and .metadata.name == "fstrim-guard-*") | .metadata.name | sub("fstrim-guard-", "")' "$MANIFEST" | sort | paste -sd,)" \
  "$(printf '%s\n' $GUARDS | cut -d: -f1 | sort | paste -sd,)"

echo
echo "guard-test: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
