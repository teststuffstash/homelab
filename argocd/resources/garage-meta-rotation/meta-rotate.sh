#!/bin/sh
# meta-rotate — the rotation loop's SEED step, run as an init container in every garage pod
# (argocd/platform/garage.yaml extraInitContainers). docs/garage.md §Metadata reclamation.
#
# No-op unless an order in ConfigMap garage-meta-rotation-state (env ROTATE_TARGET /
# ROTATE_GENERATION) names THIS pod with a generation it has not applied yet. Then one of two seeds:
#
#  • OWN snapshot (the controller's order; the pod has a live env): replace the live LMDB env with
#    this pod's latest FINISHED compacted snapshot (Garage's own 6h auto-snapshot,
#    metadata_snapshots_dir on the data volume) and let Garage reconcile the ≤6h delta from its two
#    peers. Node identity (node_key*) and the layout files are untouched, so no layout change follows.
#  • PEER snapshot (a seat order: SEED_SHA256 / SEED_BYTES / SEED_SOURCE_IP / SEED_NOT_AFTER, set by
#    scripts/garage-meta-seed.sh; the pod is on FRESH volumes, no live env): listen once on SEED_PORT,
#    accepting a connection from SEED_SOURCE_IP only, receive a peer's finished snapshot into the meta
#    volume, and install it only if its size and sha256 equal the order's. Nothing else of the peer's
#    is copied — node_key*, peer_list and cluster_layout are siblings of db.lmdb, never inside it, so
#    the pod still comes up as a NEW node id (build-out step 8's layout change still follows).
#    Without SEED_* a fresh volume starts empty, exactly as before (SKIP reason=no-live-env).
#
# Every outcome is one greppable line: ROTATED / SEEDED / SKIP / ROTATE-FAIL / SEED-FAIL / idle — the
# controller reads the first three kinds from the init container's log, the seat script the seed ones.
# Every refusal records the generation (.meta-rotation-gen on the meta volume), so a crash-loop never
# re-seeds; every failure leaves Garage a usable start (the old env, or an empty one that resyncs
# natively).
#
# Why "finished" needs a test: a snapshot in progress has the same name shape as a finished one
# (Garage writes it in place, no rename), and a pod deleted mid-snapshot leaves a truncated file (the
# 2026-09-07 20:21Z one, 2.3 GB of 4.1 — a corrupt seed). Two checks, both cheap: the file was last
# written ≥ MIN_AGE ago, and it is ≥ 90 % of the largest snapshot present. `meta-rotate.sh pick`
# applies the same test on a PEER's data volume (the seat helper's source side), so there is one
# definition. Never `set -e`: a refusal must still start Garage.
set -u
M="${META_ROTATE_META_DIR:-/mnt/meta}"; SNAPS="${META_ROTATE_SNAPSHOTS_DIR:-/mnt/data/meta_snapshots}"
POD="${POD_NAME:-$(hostname)}"
TARGET="${ROTATE_TARGET:-}"; GEN="${ROTATE_GENERATION:-0}"
MIN_AGE="${ROTATE_SNAPSHOT_MIN_AGE_S:-600}"
log() { echo "meta-rotate: $*"; }
record_gen() { echo "$GEN" > "$M/.meta-rotation-gen"; }

# The latest finished snapshot under $SNAPS → best / best_sz (best="" when none).
pick_snapshot() {
  now=$(date +%s); best=""; best_sz=0; max_sz=0
  for f in $(ls -1d "$SNAPS"/*/db.lmdb 2>/dev/null | sort -r); do
    sz=$(stat -c %s "$f"); [ "$sz" -gt "$max_sz" ] && max_sz=$sz
  done
  for f in $(ls -1d "$SNAPS"/*/db.lmdb 2>/dev/null | sort -r); do
    sz=$(stat -c %s "$f"); mt=$(stat -c %Y "$f"); age=$((now - mt))
    if [ "$age" -lt "$MIN_AGE" ]; then log "candidate $f: written ${age}s ago (<${MIN_AGE}s) — possibly torn, skipped"; continue; fi
    if [ $((sz * 10)) -lt $((max_sz * 9)) ]; then log "candidate $f: ${sz}B < 90% of the largest (${max_sz}B) — torn, skipped"; continue; fi
    best="$f"; best_sz=$sz; break
  done
}

# Free bytes on the meta volume.
meta_avail() { echo $(( $(df -Pk "$M" | awk 'NR==2 {print $4}') * 1024 )); }

# ---- source side of a peer seed: run by the seat helper pod on the PEER's node, its data volume
# mounted read-only at /mnt/data. Prints the order's facts; the hash is taken here so the receiver
# can verify against a value that reached it through the ConfigMap, not through the stream.
if [ "${1:-}" = pick ]; then
  pick_snapshot
  if [ -z "$best" ]; then log "PICK-FAIL reason=no-finished-snapshot dir=$SNAPS"; exit 1; fi
  mt0=$(stat -c %Y "$best")
  sum=$(sha256sum "$best" | awk '{print $1}')
  if [ "$(stat -c %s "$best")" != "$best_sz" ] || [ "$(stat -c %Y "$best")" != "$mt0" ]; then
    log "PICK-FAIL reason=changed-while-hashing path=$best"; exit 1
  fi
  log "PICKED path=$best bytes=$best_sz sha256=$sum"; exit 0
fi

# ---- receiver side of a peer seed (fresh volume, seat order present). Returns after one verdict.
seed_from_peer() {
  sha="${SEED_SHA256:-}"; bytes="${SEED_BYTES:-}"; src="${SEED_SOURCE_IP:-}"
  until_t="${SEED_NOT_AFTER:-}"; port="${SEED_PORT:-3990}"; wait_max="${SEED_WAIT_S:-1800}"
  bad=""
  case "$sha" in *[!0-9a-f]*|"") bad="sha256" ;; esac
  [ "${#sha}" -eq 64 ] || bad="sha256"
  case "$bytes" in *[!0-9]*|""|0) bad="${bad:+$bad,}bytes" ;; esac
  case "$src" in *[!0-9a-fA-F.:]*|"") bad="${bad:+$bad,}source-ip" ;; esac
  case "$until_t" in *[!0-9]*|"") bad="${bad:+$bad,}not-after" ;; esac
  case "$port" in *[!0-9]*|"") bad="${bad:+$bad,}port" ;; esac
  case "$wait_max" in *[!0-9]*|"") bad="${bad:+$bad,}wait" ;; esac
  if [ -n "$bad" ]; then log "SEED-FAIL gen=$GEN reason=bad-order fields=$bad — starting empty"; record_gen; return; fi
  now=$(date +%s)
  if [ "$now" -ge "$until_t" ]; then
    log "SKIP gen=$GEN reason=seed-order-expired not_after=$until_t now=$now — starting empty"; record_gen; return
  fi
  wait_s=$((until_t - now)); [ "$wait_s" -gt "$wait_max" ] && wait_s=$wait_max
  # A torn earlier attempt (the pod died mid-transfer, the generation not yet recorded) goes first.
  rm -rf "$M/db.lmdb.seeding"
  # An empty env dir (no data.mdb) may exist; the seed must not land INSIDE it.
  if [ -e "$M/db.lmdb" ] && ! rmdir "$M/db.lmdb" 2>/dev/null; then
    log "SEED-FAIL gen=$GEN reason=db-dir-not-empty — starting with what is there"; record_gen; return
  fi
  avail=$(meta_avail); need=$((bytes + bytes / 10))
  if [ "$avail" -lt "$need" ]; then
    log "SEED-FAIL gen=$GEN reason=no-space avail=$avail need=$need — starting empty"; record_gen; return
  fi
  mkdir "$M/db.lmdb.seeding"
  log "SEED-LISTENING gen=$GEN pod=$POD port=$port from_ip=$src from=${SEED_FROM:-?} bytes=$bytes wait_s=$wait_s"
  t0=$(date +%s)
  timeout "$wait_s" nc -l -p "$port" "$src" </dev/null > "$M/db.lmdb.seeding/data.mdb"; rc=$?
  got=$(stat -c %s "$M/db.lmdb.seeding/data.mdb" 2>/dev/null || echo 0)
  reason=""
  if [ "$got" -eq 0 ]; then reason="no-transfer nc_rc=$rc"
  elif [ "$got" != "$bytes" ]; then reason="size got=$got want=$bytes nc_rc=$rc"
  else
    sum=$(sha256sum "$M/db.lmdb.seeding/data.mdb" | awk '{print $1}')
    [ "$sum" = "$sha" ] || reason="checksum got=$sum"
  fi
  if [ -n "$reason" ]; then
    rm -rf "$M/db.lmdb.seeding"
    log "SEED-FAIL gen=$GEN reason=$reason — starting empty; the native repair tables path stands"
    record_gen; return
  fi
  sync
  if ! mv "$M/db.lmdb.seeding" "$M/db.lmdb"; then
    rm -rf "$M/db.lmdb.seeding" "$M/db.lmdb"
    log "SEED-FAIL gen=$GEN reason=mv — starting empty"; record_gen; return
  fi
  record_gen
  log "SEEDED gen=$GEN pod=$POD from=${SEED_FROM:-?} snapshot=${SEED_SNAPSHOT:-?} bytes=$got sha256=$sha seconds=$(( $(date +%s) - t0 ))"
}

if [ -z "$TARGET" ] || [ "$TARGET" != "$POD" ]; then
  log "idle pod=$POD target='$TARGET' gen=$GEN"; exit 0
fi
applied="$(cat "$M/.meta-rotation-gen" 2>/dev/null || echo 0)"
if [ "$applied" = "$GEN" ]; then log "idle pod=$POD gen=$GEN already applied"; exit 0; fi
live="$M/db.lmdb/data.mdb"
if [ ! -f "$live" ]; then
  if [ -n "${SEED_SHA256:-}" ]; then seed_from_peer; exit 0; fi
  log "SKIP gen=$GEN reason=no-live-env"; record_gen; exit 0
fi
# A peer seed is for fresh volumes only: an order that finds a live env (claims not deleted, or the
# env already installed by a start that died before recording) leaves it alone.
if [ -n "${SEED_SHA256:-}" ]; then
  log "SKIP gen=$GEN reason=seed-order-on-live-env — live env kept"; record_gen; exit 0
fi

pick_snapshot
if [ -z "$best" ]; then log "SKIP gen=$GEN reason=no-finished-snapshot"; record_gen; exit 0; fi

old_sz=$(stat -c %s "$live")
avail=$(meta_avail)
need=$((best_sz + best_sz / 10))
if [ "$avail" -ge "$need" ]; then mode=copy-then-drop
elif [ $((avail + old_sz)) -ge "$need" ]; then mode=drop-then-copy
else log "SKIP gen=$GEN reason=no-space avail=$avail old=$old_sz need=$need"; record_gen; exit 0; fi

log "ROTATING gen=$GEN pod=$POD from=$best snapshot_bytes=$best_sz live_bytes=$old_sz mode=$mode"
t0=$(date +%s)
if ! mv "$M/db.lmdb" "$M/db.lmdb.rotating"; then log "ROTATE-FAIL gen=$GEN reason=mv"; record_gen; exit 0; fi
[ "$mode" = drop-then-copy ] && rm -rf "$M/db.lmdb.rotating"
if mkdir "$M/db.lmdb" && cp "$best" "$M/db.lmdb/data.mdb"; then
  rm -rf "$M/db.lmdb.rotating"
  record_gen
  log "ROTATED gen=$GEN pod=$POD from=$best old_bytes=$old_sz new_bytes=$(stat -c %s "$M/db.lmdb/data.mdb") seconds=$(( $(date +%s) - t0 ))"
else
  rm -rf "$M/db.lmdb"
  if [ -d "$M/db.lmdb.rotating" ]; then
    mv "$M/db.lmdb.rotating" "$M/db.lmdb"
    log "ROTATE-FAIL gen=$GEN reason=copy live-env-restored"
  else
    mkdir -p "$M/db.lmdb"
    log "ROTATE-FAIL gen=$GEN reason=copy live-env-LOST — Garage starts with empty tables and resyncs natively from its peers (ADR-114's corrupt-node primitive; GarageTableEmpty will fire)"
  fi
  record_gen
fi
exit 0
