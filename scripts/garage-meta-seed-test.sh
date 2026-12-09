#!/bin/bash
# shellcheck disable=SC2034  # OUT/RC/want/… are read inside the strings check() evals
# garage-meta-seed-test — scripts/garage-meta-seed.sh against a fake kubectl (KUBECTL seam).
#
# The fake answers the reads the script makes from a small state dir, records every write (the
# helper pod manifest, the ConfigMap, the exec'd nc), and runs the REAL meta-rotate.sh `pick` for
# the helper's exec, over a fixture snapshot dir — so the order's sha256/bytes are what the source
# side really computed. Expected values come from the fixtures (sha256sum of the snapshot the
# finished rule selects) and the script's contract (gen = previous + 1, not_after = now + TTL,
# FINISHED_AT = STARTED_AT), never from a run.
#
# Usage: bash scripts/garage-meta-seed-test.sh   (exit 0 = all pass)
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SEED="$ROOT/scripts/garage-meta-seed.sh"
RECV="$ROOT/argocd/resources/garage-meta-rotation/meta-rotate.sh"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
PASS=0; FAIL=0
ok()  { PASS=$((PASS + 1)); echo "  ok   $*"; }
bad() { FAIL=$((FAIL + 1)); echo "  FAIL $*"; }
check() { if eval "$2"; then ok "$1"; else bad "$1  [$2]"; fi; }

cat > "$WORK/kubectl" <<'EOF'
#!/bin/bash
# fake kubectl: argv after "-n garage" is what matters
S="$FAKE_STATE"; args=("$@"); while [ "${args[0]}" != "-n" ]; do args=("${args[@]:1}"); done; args=("${args[@]:2}")
echo "${args[*]}" >> "$S/calls"
jp() { for a in "${args[@]}"; do case "$a" in jsonpath=*) echo "${a#jsonpath=}";; esac; done; }
cmval() { sed -n "s/^  $1: \"\(.*\)\"$/\1/p" "$S/cm.yaml" 2>/dev/null; }
case "${args[0]} ${args[1]:-} ${args[2]:-}" in
  "get pod garage-meta-seed-src") [ -e "$S/helper" ] || exit 1
     case "$(jp)" in *podIP*) echo 10.244.8.99;; *) echo pod/garage-meta-seed-src;; esac ;;
  "get pod "*)
     case "$(jp)" in
       *Ready*) echo "$FAKE_SRC_READY";;
       *nodeName*) echo wk-metal-04;;
       *containers*) echo "$FAKE_SRC_IMG";;
       *podIP*) echo 10.244.0.50;;
     esac ;;
  "get sts garage")
     case "$(jp)" in *initContainers*) echo docker.io/library/busybox:stable;; *) echo "$FAKE_STS_IMG";; esac ;;
  "get configmap garage-meta-rotation-state")
     [ -e "$S/cm.yaml" ] || exit 1
     case "$(jp)" in
       *data.*) k="$(jp)"; k="${k#*data.}"; cmval "${k%\}}";;
       *) echo configmap/garage-meta-rotation-state;;
     esac ;;
  "create -f -"*|"replace -f -"*)
     cat > "$S/in.yaml"
     if grep -q '^kind: Pod' "$S/in.yaml"; then mv "$S/in.yaml" "$S/helper.yaml"; touch "$S/helper"
     else [ "${args[0]}" = replace ] && [ ! -e "$S/cm.yaml" ] && exit 1; mv "$S/in.yaml" "$S/cm.yaml"; echo "${args[0]}" > "$S/cm.verb"; fi ;;
  "wait "*) exit 0 ;;
  "exec garage-meta-seed-src --")
     if [ "${args[4]:-}" = /script/meta-rotate.sh ]; then
       META_ROTATE_SNAPSHOTS_DIR="$FAKE_SNAPS" /bin/sh "$FAKE_RECV" pick
     else
       echo "${args[*]:7}" > "$S/nc.args"
       echo "meta-rotate: $FAKE_VERDICT gen=$FAKE_GEN pod=garage-2" >> "$S/log"
     fi ;;
  "logs garage-2 -c") cat "$S/log" 2>/dev/null ;;
  "delete pod garage-meta-seed-src") rm -f "$S/helper"; touch "$S/helper.deleted" ;;
  *) echo "fake kubectl: unhandled: ${args[*]}" >&2; exit 3 ;;
esac
EOF
chmod +x "$WORK/kubectl"
export KUBECTL="$WORK/kubectl" FAKE_RECV="$RECV" POLL_S=0 LISTEN_WAIT_S=2 VERDICT_WAIT_S=2

NOW=$(date +%s)
new_case() {
  export FAKE_STATE="$WORK/$1"; rm -rf "$FAKE_STATE"; mkdir -p "$FAKE_STATE/snaps"
  export FAKE_SNAPS="$FAKE_STATE/snaps" FAKE_SRC_READY=True FAKE_SRC_IMG=docker.io/dxflrs/amd64_garage:v2.5.0 \
         FAKE_STS_IMG=docker.io/dxflrs/amd64_garage:v2.5.0 FAKE_VERDICT=SEEDED FAKE_GEN=3
  # the previous order in the live ConfigMap: gen 2 (the shape read live 2026-12-09)
  printf 'data:\n  ROTATE_TARGET: "garage-2"\n  ROTATE_GENERATION: "2"\n  STATE: "done"\n' > "$FAKE_STATE/cm.yaml"
}
snap() {  # snap <ts> <bytes> <age-s>
  mkdir -p "$FAKE_SNAPS/$1"; head -c "$2" /dev/urandom > "$FAKE_SNAPS/$1/db.lmdb"; touch -d "@$((NOW - $3))" "$FAKE_SNAPS/$1/db.lmdb"
}
cm() { sed -n "s/^  $1: \"\(.*\)\"$/\1/p" "$FAKE_STATE/cm.yaml"; }
run() { OUT="$(bash "$SEED" "$@" 2>&1)"; RC=$?; }

echo "1. order: picks the source's finished snapshot and writes a full seed order"
new_case order; snap 2026-12-09T06:00:00Z 50000 7200; snap 2026-12-09T12:00:00Z 52000 30
want="$FAKE_SNAPS/2026-12-09T06:00:00Z/db.lmdb"   # the 12:00 one is 30 s old → not finished
run order garage-2 garage-0
check "rc 0"                        '[ "$RC" = 0 ]'
check "ConfigMap replaced"          '[ "$(cat "$FAKE_STATE/cm.verb")" = replace ]'
check "target"                      '[ "$(cm ROTATE_TARGET)" = garage-2 ]'
check "generation = previous + 1"   '[ "$(cm ROTATE_GENERATION)" = 3 ]'
check "sha256 of the picked file"   '[ "$(cm SEED_SHA256)" = "$(sha256sum "$want" | cut -d" " -f1)" ]'
check "bytes"                       '[ "$(cm SEED_BYTES)" = 50000 ]'
check "snapshot path"               '[ "$(cm SEED_SNAPSHOT)" = "$want" ]'
check "source ip = helper ip"       '[ "$(cm SEED_SOURCE_IP)" = 10.244.8.99 ]'
check "not_after = started + 3600"  '[ $(( $(cm SEED_NOT_AFTER) - $(cm STARTED_AT) )) = 3600 ]'
check "cooldown clock = now"        '[ "$(cm FINISHED_AT)" = "$(cm STARTED_AT)" ]'
check "no key of the old order"     '! grep -q "STATE: \"done\"" "$FAKE_STATE/cm.yaml"'
check "helper on the source node"   'grep -q "nodeName: wk-metal-04" "$FAKE_STATE/helper.yaml"'
check "helper mounts data-garage-0 read-only" 'grep -q "claimName: data-garage-0, readOnly: true" "$FAKE_STATE/helper.yaml" && grep -q "mountPath: /mnt/data, readOnly: true" "$FAKE_STATE/helper.yaml"'
check "helper is not a garage pod"  '! grep -q "app.kubernetes.io/name: garage[ ,}]" "$FAKE_STATE/helper.yaml"'

echo "2. order refuses a source on another Garage version"
new_case version; snap 2026-12-09T06:00:00Z 50000 7200; export FAKE_STS_IMG=docker.io/dxflrs/amd64_garage:v2.6.0
run order garage-2 garage-0
check "rc 1, names both images"     '[ "$RC" = 1 ] && [[ "$OUT" == *"v2.5.0"*"v2.6.0"* ]]'
check "no helper, order untouched"  '[ ! -e "$FAKE_STATE/helper.yaml" ] && [ "$(cm ROTATE_GENERATION)" = 2 ]'

echo "3. order refuses: source = target, source not Ready, no finished snapshot"
new_case same; run order garage-1 garage-1
check "same pod refused"            '[ "$RC" = 1 ] && [ ! -e "$FAKE_STATE/helper.yaml" ]'
new_case notready; export FAKE_SRC_READY=False; run order garage-2 garage-0
check "not Ready refused"           '[ "$RC" = 1 ] && [ ! -e "$FAKE_STATE/helper.yaml" ]'
new_case nosnap; snap 2026-12-09T12:00:00Z 52000 30; run order garage-2 garage-0
check "no finished snapshot → rc 1, order untouched" '[ "$RC" = 1 ] && [[ "$OUT" == *PICK-FAIL* ]] && [ "$(cm ROTATE_GENERATION)" = 2 ]'
check "…and the helper is taken down" '[ -e "$FAKE_STATE/helper.deleted" ] && [ ! -e "$FAKE_STATE/helper" ]'

echo "4. send: waits for LISTENING, streams to the new pod, reports SEEDED"
new_case send; snap 2026-12-09T06:00:00Z 50000 7200; run order garage-2 garage-0
echo "meta-rotate: SEED-LISTENING gen=3 pod=garage-2 port=3990" > "$FAKE_STATE/log"
run send garage-2
check "rc 0"                        '[ "$RC" = 0 ] && [[ "$OUT" == *"SEEDED gen=3"* ]]'
check "nc to target ip:port, the ordered file" '[ "$(cat "$FAKE_STATE/nc.args")" = "10.244.0.50 3990 $FAKE_SNAPS/2026-12-09T06:00:00Z/db.lmdb" ]'
check "helper removed"              '[ -e "$FAKE_STATE/helper.deleted" ]'

echo "5. send: receiver says SEED-FAIL → rc 1, the native path stands"
new_case sendfail; snap 2026-12-09T06:00:00Z 50000 7200; run order garage-2 garage-0
echo "meta-rotate: SEED-LISTENING gen=3 pod=garage-2" > "$FAKE_STATE/log"; export FAKE_VERDICT=SEED-FAIL
run send garage-2
check "rc 1, says native path"      '[ "$RC" = 1 ] && [[ "$OUT" == *"native path stands"* ]]'

echo "6. send: the init container never listened (claims not deleted: it SKIPped)"
new_case nolisten; snap 2026-12-09T06:00:00Z 50000 7200; run order garage-2 garage-0
echo "meta-rotate: SKIP gen=3 reason=seed-order-on-live-env — live env kept" > "$FAKE_STATE/log"
run send garage-2
check "rc 1, nothing streamed"      '[ "$RC" = 1 ] && [ ! -e "$FAKE_STATE/nc.args" ] && [[ "$OUT" == *"did not listen"* ]]'

echo "7. send: a stale LISTENING line of an OLDER generation is not this order's"
new_case stale; snap 2026-12-09T06:00:00Z 50000 7200; run order garage-2 garage-0
echo "meta-rotate: SEED-LISTENING gen=2 pod=garage-2" > "$FAKE_STATE/log"
run send garage-2
check "rc 1, nothing streamed"      '[ "$RC" = 1 ] && [ ! -e "$FAKE_STATE/nc.args" ]'

echo
echo "garage-meta-seed-test: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
