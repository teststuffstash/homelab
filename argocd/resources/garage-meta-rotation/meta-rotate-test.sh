#!/bin/bash
# shellcheck disable=SC2034  # OUT/RC/want/… are read inside the strings check() evals
# meta-rotate-test — fixtures for meta-rotate.sh (docs/garage.md §The loop as built): the peer
# seed's receiver and source sides, plus the own-snapshot rotation they share "finished" with.
#
# Drives the REAL script: fake meta/data dirs through META_ROTATE_META_DIR /
# META_ROTATE_SNAPSHOTS_DIR, and only `nc`, `timeout` and (for the no-space case) `df` faked on
# PATH — the fake nc writes a fixture file to stdout as if a peer had pushed it, and records its
# argv. Every expected value comes from the fixture inputs and the contract in meta-rotate.sh's
# header (the order's sha256/bytes decide, a finished snapshot is ≥600 s old and ≥90 % of the
# largest), never from a run of the script.
#
# Usage: bash argocd/resources/garage-meta-rotation/meta-rotate-test.sh   (exit 0 = all pass)
# Optional: BUSYBOX=/path/to/busybox runs the script under that busybox's sh and applets (the
# init container's image), with the same fakes in front.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/meta-rotate.sh"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
PASS=0; FAIL=0
ok()  { PASS=$((PASS + 1)); echo "  ok   $*"; }
bad() { FAIL=$((FAIL + 1)); echo "  FAIL $*"; }
check() { if eval "$2"; then ok "$1"; else bad "$1  [$2]"; fi; }

# ---- fakes ---------------------------------------------------------------------------------
FAKE="$WORK/fakebin"; mkdir -p "$FAKE"
if [ -n "${BUSYBOX:-}" ]; then
  for a in sh date stat ls sort awk cat rm mkdir rmdir mv cp sha256sum sync hostname df; do ln -s "$BUSYBOX" "$FAKE/$a"; done
  SH="$FAKE/sh"
else
  SH=/bin/sh
fi
cat > "$FAKE/timeout" <<'EOF'
#!/bin/sh
echo "$1" > "$FAKE_LOG.timeout"; shift; exec "$@"
EOF
cat > "$FAKE/nc" <<'EOF'
#!/bin/sh
echo "$*" > "$FAKE_LOG.nc"
[ -n "${FAKE_NC_PAYLOAD:-}" ] && cat "$FAKE_NC_PAYLOAD"
exit "${FAKE_NC_RC:-0}"
EOF
chmod +x "$FAKE/timeout" "$FAKE/nc"
# df that reports FAKE_DF_AVAIL_KB free (only installed for the no-space case)
mkdir -p "$WORK/fakedf"; cat > "$WORK/fakedf/df" <<'EOF'
#!/bin/sh
echo "Filesystem 1024-blocks Used Available Capacity Mounted"
echo "fake 100 0 ${FAKE_DF_AVAIL_KB} 0% /mnt/meta"
EOF
chmod +x "$WORK/fakedf/df"

# ---- fixture helpers -----------------------------------------------------------------------
NOW=$(date +%s)
new_case() {   # fresh meta + data dirs per case
  C="$WORK/case-$1"; rm -rf "$C"; mkdir -p "$C/meta" "$C/data/meta_snapshots"
  export META_ROTATE_META_DIR="$C/meta" META_ROTATE_SNAPSHOTS_DIR="$C/data/meta_snapshots"
  export FAKE_LOG="$C/fake"; unset FAKE_NC_PAYLOAD FAKE_NC_RC FAKE_DF_AVAIL_KB
  rm -f "$FAKE_LOG".*
}
payload() {    # payload <file> <bytes> — deterministic bytes
  head -c "$2" /dev/zero | tr '\0' 'g' > "$1"
}
snapshot() {   # snapshot <ts-name> <bytes> <age-seconds> — a Garage auto-snapshot (<ts>/db.lmdb file)
  mkdir -p "$C/data/meta_snapshots/$1"; payload "$C/data/meta_snapshots/$1/db.lmdb" "$2"
  printf 's%s' "$1" >> "$C/data/meta_snapshots/$1/db.lmdb"   # distinct content per snapshot
  touch -d "@$((NOW - $3))" "$C/data/meta_snapshots/$1/db.lmdb"
}
sha() { sha256sum "$1" | awk '{print $1}'; }
run() {        # run [args…] — the script as the init container runs it; output in $OUT
  OUT="$(PATH="${EXTRA_PATH:+$EXTRA_PATH:}$FAKE:$PATH" POD_NAME=garage-2 "$SH" "$SCRIPT" "$@" 2>&1)"; RC=$?
}
seed_order() { # seed_order <payload-file-whose-hash-the-order-carries>
  export ROTATE_TARGET=garage-2 ROTATE_GENERATION=7
  SEED_SHA256="$(sha "$1")"; SEED_BYTES="$(stat -c %s "$1")"
  export SEED_SHA256 SEED_BYTES SEED_SOURCE_IP=10.244.8.99
  export SEED_NOT_AFTER=$((NOW + 3600)) SEED_FROM=garage-0 SEED_SNAPSHOT=/mnt/data/meta_snapshots/x/db.lmdb
}
clear_order() { unset ROTATE_TARGET ROTATE_GENERATION SEED_SHA256 SEED_BYTES SEED_SOURCE_IP SEED_NOT_AFTER SEED_FROM SEED_SNAPSHOT SEED_PORT SEED_WAIT_S; }

# ---- receiver: peer seed on a fresh volume ------------------------------------------------
echo "1. no order present"
clear_order; new_case noorder; run
check "idle line"                  '[[ "$OUT" == *"meta-rotate: idle pod=garage-2 target='"''"'"* ]]'
check "nothing written"            '[ -z "$(ls -A "$C/meta")" ]'
check "nc not started"             '[ ! -e "$FAKE_LOG.nc" ]'

echo "2. fresh volume, order WITHOUT seed fields (the default stays: start empty)"
clear_order; new_case noseed; export ROTATE_TARGET=garage-2 ROTATE_GENERATION=3; run
check "SKIP no-live-env"           '[[ "$OUT" == *"SKIP gen=3 reason=no-live-env"* ]]'
check "generation recorded"        '[ "$(cat "$C/meta/.meta-rotation-gen")" = 3 ]'
check "no env created"             '[ ! -e "$C/meta/db.lmdb" ]'
check "nc not started"             '[ ! -e "$FAKE_LOG.nc" ]'

echo "3. fresh volume, seed order, the peer's bytes arrive intact"
clear_order; new_case good; payload "$C/peer.mdb" 300000; seed_order "$C/peer.mdb"
export FAKE_NC_PAYLOAD="$C/peer.mdb"; run
check "SEEDED verdict"             '[[ "$OUT" == *"meta-rotate: SEEDED gen=7 pod=garage-2 from=garage-0"*"bytes=300000 sha256=$SEED_SHA256"* ]]'
check "LISTENING line first"       '[[ "$OUT" == *"SEED-LISTENING gen=7 pod=garage-2 port=3990 from_ip=10.244.8.99"* ]]'
check "env is the peer's bytes"    'cmp -s "$C/peer.mdb" "$C/meta/db.lmdb/data.mdb"'
check "generation recorded"        '[ "$(cat "$C/meta/.meta-rotation-gen")" = 7 ]'
check "no staging dir left"        '[ ! -e "$C/meta/db.lmdb.seeding" ]'
# nc listens on the default port and accepts the order's source IP only
check "nc -l -p 3990 <source ip>"  '[ "$(cat "$FAKE_LOG.nc")" = "-l -p 3990 10.244.8.99" ]'
# wait = min(SEED_NOT_AFTER - now, SEED_WAIT_S default 1800) = 1800 here (not_after is now+3600)
check "listen bounded by 1800 s"   '[ "$(cat "$FAKE_LOG.timeout")" = 1800 ]'

echo "4. repeated start, same generation already applied (crash-loop)"
rm -f "$FAKE_LOG".*; before="$(sha "$C/meta/db.lmdb/data.mdb")"; run
check "idle already applied"       '[[ "$OUT" == *"idle pod=garage-2 gen=7 already applied"* ]]'
check "nc not started again"       '[ ! -e "$FAKE_LOG.nc" ]'
check "env unchanged"              '[ "$(sha "$C/meta/db.lmdb/data.mdb")" = "$before" ]'

echo "5. corrupted transfer (same size, one byte differs)"
clear_order; new_case corrupt; payload "$C/peer.mdb" 300000; seed_order "$C/peer.mdb"
{ head -c 299999 "$C/peer.mdb"; printf 'X'; } > "$C/wire.mdb"; export FAKE_NC_PAYLOAD="$C/wire.mdb"; run
check "SEED-FAIL checksum"         '[[ "$OUT" == *"SEED-FAIL gen=7 reason=checksum got=$(sha "$C/wire.mdb")"* ]]'
check "no env installed"           '[ ! -e "$C/meta/db.lmdb" ]'
check "staging removed"            '[ ! -e "$C/meta/db.lmdb.seeding" ]'
check "generation recorded"        '[ "$(cat "$C/meta/.meta-rotation-gen")" = 7 ]'
rm -f "$FAKE_LOG".*; run
check "restart does not re-listen" '[ ! -e "$FAKE_LOG.nc" ] && [[ "$OUT" == *"already applied"* ]]'

echo "6. short transfer (sender died mid-stream)"
clear_order; new_case short; payload "$C/peer.mdb" 300000; seed_order "$C/peer.mdb"
head -c 120000 "$C/peer.mdb" > "$C/wire.mdb"; export FAKE_NC_PAYLOAD="$C/wire.mdb" FAKE_NC_RC=1; run
check "SEED-FAIL size"             '[[ "$OUT" == *"SEED-FAIL gen=7 reason=size got=120000 want=300000 nc_rc=1"* ]]'
check "no env installed"           '[ ! -e "$C/meta/db.lmdb" ]'

echo "7. nobody connects (the listen times out)"
clear_order; new_case timeout; payload "$C/peer.mdb" 1000; seed_order "$C/peer.mdb"
export FAKE_NC_RC=143; run
check "SEED-FAIL no-transfer"      '[[ "$OUT" == *"SEED-FAIL gen=7 reason=no-transfer nc_rc=143"* ]]'
check "no env, staging removed"    '[ ! -e "$C/meta/db.lmdb" ] && [ ! -e "$C/meta/db.lmdb.seeding" ]'

echo "8. expired order (a stale seed order must not listen on a later fresh volume)"
clear_order; new_case expired; payload "$C/peer.mdb" 1000; seed_order "$C/peer.mdb"
export SEED_NOT_AFTER=$((NOW - 1)); run
check "SKIP seed-order-expired"    '[[ "$OUT" == *"SKIP gen=7 reason=seed-order-expired"* ]]'
check "nc not started"             '[ ! -e "$FAKE_LOG.nc" ]'
check "generation recorded"        '[ "$(cat "$C/meta/.meta-rotation-gen")" = 7 ]'

echo "9. malformed order"
clear_order; new_case badorder; payload "$C/peer.mdb" 1000; seed_order "$C/peer.mdb"
export SEED_SHA256=deadbeef SEED_SOURCE_IP='10.0.0.1;rm'; run
check "SEED-FAIL bad-order"        '[[ "$OUT" == *"SEED-FAIL gen=7 reason=bad-order fields=sha256,source-ip"* ]]'
check "nc not started"             '[ ! -e "$FAKE_LOG.nc" ]'

echo "10. seed order but the pod has a live env (claims were not deleted)"
clear_order; new_case liveenv; mkdir -p "$C/meta/db.lmdb"; payload "$C/meta/db.lmdb/data.mdb" 5000
payload "$C/peer.mdb" 1000; seed_order "$C/peer.mdb"; snapshot 2026-12-09T10:00:00Z 4000 7200
before="$(sha "$C/meta/db.lmdb/data.mdb")"; run
check "SKIP seed-order-on-live-env" '[[ "$OUT" == *"SKIP gen=7 reason=seed-order-on-live-env"* ]]'
check "live env untouched"         '[ "$(sha "$C/meta/db.lmdb/data.mdb")" = "$before" ]'
check "no own-snapshot rotation"   '[[ "$OUT" != *ROTAT* ]]'

echo "11. a torn earlier attempt is cleared, and an empty env dir does not swallow the seed"
clear_order; new_case torn; mkdir -p "$C/meta/db.lmdb.seeding" "$C/meta/db.lmdb"; payload "$C/meta/db.lmdb.seeding/data.mdb" 777
payload "$C/peer.mdb" 2000; seed_order "$C/peer.mdb"; export FAKE_NC_PAYLOAD="$C/peer.mdb"; run
check "SEEDED"                     '[[ "$OUT" == *"SEEDED gen=7"* ]]'
check "env = peer bytes at the top" 'cmp -s "$C/peer.mdb" "$C/meta/db.lmdb/data.mdb" && [ ! -e "$C/meta/db.lmdb/db.lmdb.seeding" ]'

echo "12. no space on the meta volume"
clear_order; new_case nospace; payload "$C/peer.mdb" 300000; seed_order "$C/peer.mdb"
# need = bytes + bytes/10 = 330000; 100 KiB free = 102400 < 330000
export FAKE_DF_AVAIL_KB=100; EXTRA_PATH="$WORK/fakedf" run; unset EXTRA_PATH
check "SEED-FAIL no-space"         '[[ "$OUT" == *"SEED-FAIL gen=7 reason=no-space avail=102400 need=330000"* ]]'
check "nc not started"             '[ ! -e "$FAKE_LOG.nc" ]'

echo "13. wait is capped by the order's deadline"
clear_order; new_case deadline; payload "$C/peer.mdb" 1000; seed_order "$C/peer.mdb"
export SEED_NOT_AFTER=$((NOW + 300)) FAKE_NC_PAYLOAD="$C/peer.mdb"; run
w="$(cat "$FAKE_LOG.timeout")"
# not_after - now, now read a moment later inside the script: 300 at most, a few seconds less at worst
check "timeout ≤ 300 and > 290"    '[ "$w" -le 300 ] && [ "$w" -gt 290 ]'

# ---- source side: `meta-rotate.sh pick` on a peer's data volume ---------------------------
echo "14. pick: newest finished snapshot, skipping an in-progress one and a torn one"
clear_order; new_case pick
snapshot 2026-12-09T00:00:00Z 400000 43200   # finished, old
snapshot 2026-12-09T06:00:00Z 410000 21600   # finished, newest finished → the pick
snapshot 2026-12-09T12:00:00Z 120000 1200    # old enough but ~120k < 90% of the largest (~420k) → torn
snapshot 2026-12-09T18:00:00Z 420000 60      # written 60 s ago (< 600) → possibly in progress
want="$C/data/meta_snapshots/2026-12-09T06:00:00Z/db.lmdb"
run pick
check "rc 0"                       '[ "$RC" = 0 ]'
check "PICKED the 06:00 one"       '[[ "$OUT" == *"PICKED path=$want bytes=$(stat -c %s "$want") sha256=$(sha "$want")"* ]]'
check "in-progress skipped"        '[[ "$OUT" == *"T18:00:00Z/db.lmdb: written "*"possibly torn, skipped"* ]]'
torn="$C/data/meta_snapshots/2026-12-09T12:00:00Z/db.lmdb"
check "torn skipped"               '[[ "$OUT" == *"T12:00:00Z/db.lmdb: $(stat -c %s "$torn")B < 90% of the largest"* ]]'

echo "15. pick: nothing finished"
clear_order; new_case pickfail; snapshot 2026-12-09T18:00:00Z 420000 60; run pick
check "rc 1, PICK-FAIL"            '[ "$RC" = 1 ] && [[ "$OUT" == *"PICK-FAIL reason=no-finished-snapshot"* ]]'

# ---- regression: the controller's own-snapshot rotation is unchanged ----------------------
echo "16. own-snapshot rotation (live env, no seed fields)"
clear_order; new_case own; mkdir -p "$C/meta/db.lmdb"; payload "$C/meta/db.lmdb/data.mdb" 900000
snapshot 2026-12-09T06:00:00Z 200000 7200
export ROTATE_TARGET=garage-2 ROTATE_GENERATION=4; run
check "ROTATED"                    '[[ "$OUT" == *"ROTATED gen=4 pod=garage-2"*"old_bytes=900000 new_bytes=$(stat -c %s "$C/data/meta_snapshots/2026-12-09T06:00:00Z/db.lmdb")"* ]]'
check "env = own snapshot"         'cmp -s "$C/data/meta_snapshots/2026-12-09T06:00:00Z/db.lmdb" "$C/meta/db.lmdb/data.mdb"'
check "generation recorded"        '[ "$(cat "$C/meta/.meta-rotation-gen")" = 4 ]'
check "nc not started"             '[ ! -e "$FAKE_LOG.nc" ]'

echo
echo "meta-rotate-test: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
