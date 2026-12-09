#!/usr/bin/env bash
# Longhorn disk tags + bulk-disk registration (ADR-089 storage tiers) — idempotent, like
# scripts/longhorn-register-optane.sh (disk config on a live Longhorn node isn't cleanly
# tofu-managed; the node CR is the authority).
#
# Tiers (tofu/longhorn.tf has the StorageClasses):
#   std  — hp-01's default disk (wk-02's own and thinkcentre's left with their tier exits, below) + hp-01's second SATA
#          (`hg5d`, 2026-08-25) + **m70s's default disk (2026-09-12**, once the Garage zone moved
#          off it onto the dedicated PM961 — see its block below). The DEFAULT class is fenced to std via
#          persistence.defaultDiskSelector, so the scheduler can't drop platform replicas onto the
#          huge/wipe-prone bulk disks.
#   bulk — wk-metal-01's 500G MX500 (generously reserved for the container image store it
#          shares the partition with) + hp-01's and wk-04's SN530, registered here explicitly.
#          wk-02 left this tier on 2026-08-07 (ADR-089); wk-metal-04's `intel1` on 2026-12-08
#          (it is `garage` now).
#   fast — **nx-01's Intel 7600p since 2026-09-24** (registered below), which ends the HOMELESS
#          stretch that began 2026-09-12 when the Optane pair left with thinkcentre and every
#          longhorn-fast PVC went Pending (FU-234). The Optane pair is still unhomed and still
#          belongs to longhorn-register-optane.sh, untouched here.
#          ⚠ `fast` is now also a FENCE, not just a tier: it is the only tag nx-01 carries, and
#          that is what keeps the replica-2 classes (`longhorn-bulk`) off the RIDE/ARC box while
#          replica-1 ride scratch still lands locally. Do not add `bulk` to an nx-01 disk.
#   garage — the Garage zone disks, a FENCE (docs/glossary.md): m70s `pm961` and wk-metal-04
#          `intel1` carry it ALONE (dedicated — no tier class can select them), and so does wk-02
#          `intel0` (2026-12-09, a passed-through NVMe — its block below); wk-metal-01
#          `mx500` carries `bulk` + `garage` while garage-2 still lives there. The six Garage
#          volume CRs get `spec.diskSelector: ["garage"]` from the backfill at the end of this
#          script; the `longhorn-local-xfs` class itself is still selector-less (tofu/longhorn.tf).
#
# Usage: longhorn-tag-disks.sh [--dry-run]
#   --dry-run  every patch goes to the API server as `--dry-run=server` (validated by Longhorn's
#              webhook, nothing persisted) and is printed; the backfill check reads the tags this
#              run WOULD set.
#
# hp-01 carries a SECOND std disk since 2026-08-25 (`hg5d`, a 128G Toshiba HG5d) — this node was
# the ledger's "the one place where the honest answer is buy a disk" (104% of allocatable, under
# Longhorn's 25% floor). Talos mounts it at /var/lib/longhorn/hg5d from machines.yaml's
# `longhorn_disks`; this script is what makes Longhorn aware of it.
#
# Safe to run any time and idempotent: tags on disks with live replicas are metadata-only, and a
# tag that already matches is not re-patched. Run BEFORE the tofu apply that enables
# defaultDiskSelector (untagged disks + selector = unschedulable PVCs).
set -euo pipefail

DRY_RUN=0
case "${1:-}" in
  --dry-run) DRY_RUN=1 ;;
  "") ;;
  *) echo "usage: $0 [--dry-run]" >&2; exit 2 ;;
esac

KUBECONFIG="${KUBECONFIG:-$(dirname "$0")/../tofu/kubeconfig}"
export KUBECONFIG
# kubectl via devbox profile when not on PATH (same trick as reviewer-session.sh)
command -v kubectl >/dev/null 2>&1 || {
  PATH="$(cd "$(dirname "$0")/.." && pwd)/.devbox/nix/profile/default/bin:$PATH"
  export PATH
}

# default_disk <node> → the disk key whose path is exactly /var/lib/longhorn
default_disk() {
  kubectl -n longhorn-system get nodes.longhorn.io "$1" -o json |
    python3 -c 'import sys,json; d=json.load(sys.stdin); print(next(k for k,v in d["spec"]["disks"].items() if v["path"]=="/var/lib/longhorn"))'
}

# lh_patch <kind> <name> <merge-patch-json> — the ONE write path. --dry-run sends it as a server
# dry-run: the webhook still judges it, nothing is stored.
lh_patch() {
  if [ "$DRY_RUN" = 1 ]; then
    kubectl -n longhorn-system patch "$1" "$2" --type=merge --dry-run=server -p "$3" >/dev/null
    echo "  [dry-run] would patch $1/$2: $(printf '%s' "$3" | tr -s ' \n' ' ')"
  else
    kubectl -n longhorn-system patch "$1" "$2" --type=merge -p "$3" >/dev/null
  fi
}

# Tags this run sets (or would set), one "node/disk=<tags-json>" per line — the backfill's
# tag check reads live tags overlaid with these, so a --dry-run judges the end state.
PLANNED_TAGS=""

tag() { # node disk tags-json — patches only when the live tags differ (order-insensitive)
  local cur
  cur=$(kubectl -n longhorn-system get nodes.longhorn.io "$1" -o json)
  PLANNED_TAGS="${PLANNED_TAGS}$1/$2=$3"$'\n'
  if printf '%s' "$cur" | python3 -c '
import sys, json
disk, want = sys.argv[1], json.loads(sys.argv[2])
have = json.load(sys.stdin)["spec"].get("disks", {}).get(disk, {}).get("tags")
sys.exit(0 if have is not None and sorted(have) == sorted(want) else 1)' "$2" "$3"; then
    echo "  $1/$2 tags=$3 (unchanged)"
    return 0
  fi
  lh_patch nodes.longhorn.io "$1" "{\"spec\":{\"disks\":{\"$2\":{\"tags\":$3}}}}"
  echo "  $1/$2 tags=$3"
}

schedule() { # node disk on|off — the disk's allowScheduling, patched only when it differs
  local want=true cur
  [ "$3" = on ] || want=false
  cur=$(kubectl -n longhorn-system get nodes.longhorn.io "$1" -o jsonpath="{.spec.disks.$2.allowScheduling}")
  if [ "$cur" = "$want" ]; then
    echo "  $1/$2 allowScheduling=$want (unchanged)"
    return 0
  fi
  lh_patch nodes.longhorn.io "$1" "{\"spec\":{\"disks\":{\"$2\":{\"allowScheduling\":$want}}}}"
  echo "  $1/$2 allowScheduling=$want"
}

# thinkcentre was in this loop until 2026-09-12, when it left cluster duty for the R12
# management-box pilot (16 replicas evicted, node deleted). Its default disk and the two Optanes
# went with it — nothing here refers to the node any more, on purpose: a patch against a
# nonexistent Longhorn node CR is a silent no-op, not an error.
tag hp-01 "$(default_disk hp-01)" '["std"]'

# m70s's DEFAULT disk joins std, 2026-09-12 — the fleet direction's "Micron → std". It became a
# real std candidate the moment garage-1's meta+data rotated onto the dedicated PM961 (below):
# 474.6G with 416G free, DRAM-cached, and on a box that is NOT the pve thin pool. Before the
# rotation this disk held the zone's 180G and tagging it would have put platform replicas on the
# Garage spindle — the 2026-09-01 collision, by choice instead of by accident.
tag m70s "$(default_disk m70s)" '["std"]'

# hp-01's second std disk. Skipped when already registered — re-patching mid disk-sync trips the
# longhorn validator (same guard as wk-metal-01/mx500 below). storageReserved is 0 on purpose:
# unlike the default disks this one holds nothing but Longhorn data (no container image store),
# and the 25% minimal-available floor still applies globally.
if kubectl -n longhorn-system get nodes.longhorn.io hp-01 -o jsonpath='{.spec.disks.hg5d.path}' 2>/dev/null | grep -q .; then
  echo "  hp-01/hg5d already registered — skip"
else
  lh_patch nodes.longhorn.io hp-01 '{
    "spec": {
      "disks": {
        "hg5d": {"path":"/var/lib/longhorn/hg5d","allowScheduling":true,"evictionRequested":false,"storageReserved":0,"tags":["std"],"diskType":"filesystem"}
      }
    }
  }'
  echo "  hp-01/hg5d registered (std)"
fi
# hp-01's THIRD disk — the Intel 7600p NVMe (2026-09-12), registered `std` like hg5d. Talos mounts
# it at /var/lib/longhorn/intel7600p from machines.yaml's `longhorn_disks`. storageReserved 0 for
# the same reason as hg5d: it holds nothing but Longhorn data (no Talos, no container image store).
# Why it exists: thinkcentre leaves cluster duty, so std drops to two schedulable nodes and hp-01's
# 127G hg5d cannot hold its mandatory copy of a ~141G tier. Anti-affinity is SOFT here, so without
# the capacity Longhorn silently co-locates both replicas of a volume on m70s.
# Skip when already registered: re-patching mid disk-sync trips the longhorn validator.
if kubectl -n longhorn-system get nodes.longhorn.io hp-01 -o jsonpath='{.spec.disks.intel7600p.path}' 2>/dev/null | grep -q .; then
  echo "  hp-01/intel7600p already registered — skip"
else
  lh_patch nodes.longhorn.io hp-01 '{
    "spec": {
      "disks": {
        "intel7600p": {"path":"/var/lib/longhorn/intel7600p","allowScheduling":true,"evictionRequested":false,"storageReserved":0,"tags":["std"],"diskType":"filesystem"}
      }
    }
  }'
  echo "  hp-01/intel7600p registered (std)"
fi

# (thinkcentre's 15Gi storageReserved patch lived here until 2026-09-12 — it went with the node.
# The lesson it carried is general and now sits in docs/storage-ledger.md: Longhorn's auto-sized
# 30% reservation fenced off a third of a disk from a tier with 10.5G of scheduling room, and nine
# std replicas sat PENDING with 67G physically free, 2026-08-07.)
# wk-02 was in this script (std tag, 30Gi storageReserved, allowScheduling=false) until it left
# the std tier on 2026-09-14 — the Xeon's thin pool serves no Longhorn capacity
# (docs/storage-ledger.md). Like thinkcentre, nothing here refers to that DEFAULT disk any more, on
# purpose (the one wk-02 block further down registers `intel0`, a passed-through physical NVMe
# outside the pool, 2026-12-09): these patches address the disk by KEY, so a
# patch against a removed disk entry would merge it back into the node CR, and a record with no
# filesystem behind it reads as DiskFilesystemChanged (LonghornDiskNotReady). Its tier history
# (dual std+bulk → bulk-only → std-only → out) is ADR-089 + the ledger's.

# m70s: register the PM961 (the ADR-114 zone's DEDICATED data disk, fitted 2026-09-12 on a
# Gembird PEX-M2-01 in the x16 LP slot — the box's only x4-capable slot). Talos mounts it at
# /var/lib/longhorn/pm961 from machines.yaml's `longhorn_disks`; this is what makes Longhorn aware
# of it. Tagged `garage` ALONE: no tier class (std/bulk/fast) can select it, and garage-1's
# volume CRs select it by name (the backfill below) — `longhorn-local-xfs` itself is still
# selector-less, so the class alone does not keep a zone on this disk. storageReserved 0: unlike the node's
# default disk this one carries nothing but Longhorn data — no Talos, no container image store,
# which is the whole point of buying it (the 2026-09-01 collision, ledger §2026-09-07).
# Skip when already registered: re-patching mid disk-sync trips the longhorn validator.
if kubectl -n longhorn-system get nodes.longhorn.io m70s -o jsonpath='{.spec.disks.pm961.path}' 2>/dev/null | grep -q .; then
  tag m70s pm961 '["garage"]'
else
  lh_patch nodes.longhorn.io m70s '{
    "spec": {
      "disks": {
        "pm961": {"path":"/var/lib/longhorn/pm961","allowScheduling":true,"evictionRequested":false,"storageReserved":0,"tags":["garage"],"diskType":"filesystem"}
      }
    }
  }'
  echo "  m70s/pm961 registered (garage — the zone disk)"
fi

# wk-metal-01: register the MX500 (system disk; 100Gi reserved for Talos + compute-tier
# scratch). The node CR exists even while longhorn-manager is still scheduling onto the
# tainted node — the disk mounts once the manager pod arrives (taintToleration, longhorn.tf).
# `bulk` + `garage`: the disk stays in the bulk tier AND holds the garage-2 zone, so the zone's
# volume CRs can select `garage`. Drop `garage` here when garage-2 leaves the node.
# Registered already → only the tags are reconciled (a full re-patch mid disk-sync trips the
# longhorn validator).
if kubectl -n longhorn-system get nodes.longhorn.io wk-metal-01 -o jsonpath='{.spec.disks.mx500.path}' 2>/dev/null | grep -q .; then
  tag wk-metal-01 mx500 '["bulk","garage"]'
else
lh_patch nodes.longhorn.io wk-metal-01 '{
  "spec": {
    "allowScheduling": true,
    "disks": {
      "mx500": {"path":"/var/lib/longhorn","allowScheduling":true,"evictionRequested":false,"storageReserved":107374182400,"tags":["bulk","garage"],"diskType":"filesystem"}
    }
  }
}'
echo "  wk-metal-01/mx500 registered (bulk+garage, 100Gi reserved)"
fi

# wk-metal-04: the THIRD bulk zone (2026-08-07). Same shape as wk-metal-01 — a tainted,
# wipe-on-PXE compute-tier node whose disk is bulk-ONLY — but the roomiest box in the fleet
# (477.6G partition, 16GB RAM) and it was carrying no Longhorn at all while the bulk tier was
# pinned to wk-02's 253G thin-provisioned VM disk.
#
# WHY 150Gi RESERVED (not the 100Gi wk-metal-01 got): on Talos, /var/lib/longhorn shares the
# EPHEMERAL partition with the containerd + kata image store, and these two genuinely compete —
# wk-metal-01's image store measured 137.5G on 2026-08-07, more than its whole reservation. The
# kubelet's own floor (evictionHard nodefs.available<10%, tofu/metal.tf) is another 47.8G here,
# and it evicts PODS, so losing that race takes rides down. 150Gi = ~100G image working set +
# the eviction floor. That leaves ~327G schedulable, which is what the per-ride 20Gi
# longhorn-scratch churn needs (worst observed: 9 concurrent = 180Gi, 2026-07-25).
if kubectl -n longhorn-system get nodes.longhorn.io wk-metal-04 -o jsonpath='{.spec.disks.sata500.path}' 2>/dev/null | grep -q .; then
  echo "  wk-metal-04/sata500 already registered — skip"
else
lh_patch nodes.longhorn.io wk-metal-04 '{
  "spec": {
    "allowScheduling": true,
    "disks": {
      "sata500": {"path":"/var/lib/longhorn","allowScheduling":true,"evictionRequested":false,"storageReserved":161061273600,"tags":["bulk"],"diskType":"filesystem"}
    }
  }
}'
echo "  wk-metal-04/sata500 registered (bulk, 150Gi reserved)"
fi
# wk-metal-04's DEMOTE (2026-09-09): two Intel SSD Pro 7600p 256G (DRAM-cached — the buying
# criterion, docs/storage-ledger.md §2026-09-05) mounted by Talos at /var/lib/longhorn/intel{0,1}
# from machines.yaml `longhorn_disks`. They WERE the bulk tier on this node until 2026-12-08; the
# DRAM-less SA400 (486 ms / 26 MB/s sustained) drops to `slow-bulk`: nothing new lands on it,
# what already sits there (registry mirrors, garage-0's zone volumes until the rotation) stays.
# storageReserved 0: Longhorn data only, no image store on these (the hg5d shape).
# intel0 out 2026-10-26 (the box's x16 slot corrupts data — machines.yaml).
# intel1 is garage-0's DEDICATED zone disk since 2026-12-08: tag `garage` alone and schedulable —
# a volume selecting `bulk` can never land on it, and the node keeps no bulk disk.
if kubectl -n longhorn-system get nodes.longhorn.io wk-metal-04 -o jsonpath='{.spec.disks.intel1.path}' 2>/dev/null | grep -q .; then
  # tag FIRST, then schedulable: the disk never reads schedulable under its old tag.
  tag wk-metal-04 intel1 '["garage"]'
  schedule wk-metal-04 intel1 on
else
  lh_patch nodes.longhorn.io wk-metal-04 '{"spec":{"disks":{"intel1":{"path":"/var/lib/longhorn/intel1","allowScheduling":true,"evictionRequested":false,"storageReserved":0,"tags":["garage"],"diskType":"filesystem"}}}}'
  echo "  wk-metal-04/intel1 registered (garage, 0 reserved)"
fi
tag wk-metal-04 sata500 '["slow-bulk"]'
# `longhorn-local-xfs` (garage's zone class) is selector-less, so a tag alone does not keep the
# SA400 out of the candidate set on a three-disk node: it is UNSCHEDULABLE outright (2026-09-09,
# the garage-0 rotation onto the 7600p). Existing replicas stay; nothing new lands.
schedule wk-metal-04 sata500 off

# m70s: the ADR-114 third PHYSICAL Garage zone (2026-09-07). Whole-disk EPHEMERAL on a 512G
# Micron 2300 (DRAM-cached — it clears the data-disk criterion), so the Longhorn disk is the
# default one, shared with the containerd image store like the laptops.
# ⚠ TAGGING POLICY CHANGED 2026-09-12 (this disk is tagged `std` at the top of the script now).
# It was deliberately UNTAGGED while the zone lived here: the only class meant to land was
# `longhorn-local-xfs` (selector-less, replica-1, strict-local — tofu/longhorn.tf) placed by the
# consumer's zone affinity, and a std tag would have invited platform replicas onto the disk the
# zone existed for. That reason EXPIRED when garage-1's meta+data rotated onto the dedicated
# PM961 (`pm961` below): the zone no longer lives here, so the disk is now the node's std slice —
# 474.6G on a DRAM-cached drive that is NOT the pve pool, which is what lets wk-02's pooled disk
# stop taking new replicas. The fence that still matters is the OTHER direction: `pm961` carries
# `garage` only, so std can never land on the zone's spindle.
# 100Gi reserved, re-checked 2026-09-12 and KEPT: the partition's non-Longhorn users measure
# 58.1G today (Talos + containerd image store + logs, with Longhorn at 0 scheduled after the
# rotation), so the reserve still covers them with ~42G of image-store growth before it binds —
# runner-image-prepull's working set + the kubelet's 10% nodefs floor (51G), with the imageGC
# 60/50 floor (metal.tf, longhorn_default_disk) keeping the rest honest. Revisit if the prepull
# set grows: the number to compare is `storageMaximum - storageAvailable - storageScheduled`.
if kubectl -n longhorn-system get nodes.longhorn.io m70s -o jsonpath='{.spec.disks.nvme.path}' 2>/dev/null | grep -q .; then
  echo "  m70s/nvme already registered — skip"
else
lh_patch nodes.longhorn.io m70s '{
  "spec": {
    "allowScheduling": true,
    "disks": {
      "nvme": {"path":"/var/lib/longhorn","allowScheduling":true,"evictionRequested":false,"storageReserved":107374182400,"tags":[],"diskType":"filesystem"}
    }
  }
}'
echo "  m70s/nvme registered (untagged, 100Gi reserved)"
fi

# hp-01's FOURTH disk — the WD SN530 NVMe (2026-09-24), registered **bulk**, not std. It is the
# capacity that takes `bulk` off 91.5% committed (docs/storage-ledger.md §the operator ruling of
# 2026-09-24) and makes room for FU-280's first-party registry store. It also gives `bulk` its
# FIRST always-on member — ADR-089 recorded the tier as having none, only tainted wipe-on-PXE
# laptops. storageReserved 0 like hg5d/intel7600p: Longhorn data only, no Talos, no image store.
# Talos mounts it at /var/lib/longhorn/sn530 from machines.yaml's `longhorn_disks`.
# Skip when already registered: re-patching mid disk-sync trips the longhorn validator.
if kubectl -n longhorn-system get nodes.longhorn.io hp-01 -o jsonpath='{.spec.disks.sn530.path}' 2>/dev/null | grep -q .; then
  echo "  hp-01/sn530 already registered — skip"
else
  lh_patch nodes.longhorn.io hp-01 '{
    "spec": {
      "disks": {
        "sn530": {"path":"/var/lib/longhorn/sn530","allowScheduling":true,"evictionRequested":false,"storageReserved":0,"tags":["bulk"],"diskType":"filesystem"}
      }
    }
  }'
  echo "  hp-01/sn530 registered (bulk)"
fi

# nx-01's freed Intel 7600p (2026-09-24), registered **fast** — the tier's first backing disk since
# the Optane pair left with thinkcentre on 2026-09-12 (FU-234), so `longhorn-fast` stops being a
# class whose PVCs hang Pending. `fast` and NOT `bulk` is the whole point: `bulk` is read by
# `longhorn-bulk` (replica-2 — the registry mirrors, FU-280's store) as well as by
# `longhorn-scratch`, and nx-01's role fence is "ride-local scratch only, never a service"
# (machines.yaml, the ⚠ block on this node). A diskSelector is inclusive-AND with no negation, so
# the tag IS the fence. FU-159 already scopes `fast` to exactly this use.
# storageReserved 0: this disk carries Longhorn scratch only — EPHEMERAL (Talos /var + the
# containerd image store + ride scratch) lives on the BC711, pinned by serial.
if kubectl -n longhorn-system get nodes.longhorn.io nx-01 -o jsonpath='{.spec.disks.intel7600p.path}' 2>/dev/null | grep -q .; then
  echo "  nx-01/intel7600p already registered — skip"
else
  lh_patch nodes.longhorn.io nx-01 '{
    "spec": {
      "disks": {
        "intel7600p": {"path":"/var/lib/longhorn/intel7600p","allowScheduling":true,"evictionRequested":false,"storageReserved":0,"tags":["fast"],"diskType":"filesystem"}
      }
    }
  }'
  echo "  nx-01/intel7600p registered (fast)"
fi

# wk-04's WD SN530 (2026-09-24), registered **bulk** — the FIRST Longhorn disk on a VM node that is
# not the VM's own root disk, and allowed only because it is a PCIe-PASSED-THROUGH physical NVMe
# (tofu/variables.tf `hostpci_id`), not a slice of nx-02's nvme-thin pool. Pool-backed Longhorn
# capacity is what ADR-089's wk-02 consequence and the 2026-08-24 meta-wipe incident rule out.
# Pairs with hp-01's SN530 above: two identical drives, which is what FU-280's registry trial runs
# on so the measurement has one variable.
# ⚠ Zone: wk-04 is zone `nx-02`, one half of the twin chassis shared with nx-01. Safe because this
# is `bulk`'s ONLY member in that chassis (nx-01 carries `fast` alone), so longhorn-bulk cannot put
# both replicas of a volume inside the twin. Re-ask if a second bulk disk lands on an nx node.
# Skip when already registered: re-patching mid disk-sync trips the longhorn validator.
if kubectl -n longhorn-system get nodes.longhorn.io wk-04 -o jsonpath='{.spec.disks.sn530.path}' 2>/dev/null | grep -q .; then
  echo "  wk-04/sn530 already registered — skip"
else
  lh_patch nodes.longhorn.io wk-04 '{
    "spec": {
      "disks": {
        "sn530": {"path":"/var/lib/longhorn/sn530","allowScheduling":true,"evictionRequested":false,"storageReserved":0,"tags":["bulk"],"diskType":"filesystem"}
      }
    }
  }'
  echo "  wk-04/sn530 registered (bulk)"
fi

# wk-02's Intel 7600p `intel0` (2026-12-09), registered **garage** — the garage-2 zone's dedicated
# disk (docs/storage-ledger.md §"2026-12-08 — PLAN, not yet run: Garage onto dedicated disks",
# leg 3). The second Longhorn disk on a VM node and allowed on the same terms as wk-04's above: a
# PCIe-PASSED-THROUGH physical NVMe (tofu/variables.tf `hostpci_mapping`), not a slice of the pve
# thin pool. It is the ONLY disk on wk-02's node CR — the VM's default disk left with the std tier
# on 2026-09-14 and stays out (the note further up) — so nothing but the `garage`-selected and the
# selector-less volumes can land on this node at all.
# storageReserved 0: Longhorn data only (Talos and the image store are on the VM's root disk).
# Skip when already registered: re-patching mid disk-sync trips the longhorn validator.
if kubectl -n longhorn-system get nodes.longhorn.io wk-02 -o jsonpath='{.spec.disks.intel0.path}' 2>/dev/null | grep -q .; then
  echo "  wk-02/intel0 already registered — skip"
else
  lh_patch nodes.longhorn.io wk-02 '{
    "spec": {
      "disks": {
        "intel0": {"path":"/var/lib/longhorn/intel0","allowScheduling":true,"evictionRequested":false,"storageReserved":0,"tags":["garage"],"diskType":"filesystem"}
      }
    }
  }'
  # the backfill below reads live tags overlaid with the planned ones: a --dry-run judges the end state
  PLANNED_TAGS="${PLANNED_TAGS}wk-02/intel0=[\"garage\"]"$'\n'
  echo "  wk-02/intel0 registered (garage)"
fi

# ---- The Garage fence, volume half: spec.diskSelector ["garage"] on the six zone volume CRs ----
# `longhorn-local-xfs` has no diskSelector, so on a node with two schedulable disks a replica
# replacement may move a zone to the other one (m70s, 2026-10-13 — docs/storage-ledger.md §the
# selector-less audit). A volume CR carries its own selector; patching it moves no data.
# PV names are resolved from the PVCs at run time. Checks run for ALL six before any patch, and
# the step REFUSES when a replica sits on a disk without the `garage` tag (Longhorn would then
# hold the replica mis-placed) or a volume already carries a different selector. A PVC that does
# not exist (fresh cluster, a zone mid-rotation) is reported and skipped — re-run afterwards.
echo "garage volume diskSelector:"
backfill=$(PLANNED_TAGS="$PLANNED_TAGS" python3 - <<'PY'
import json, os, subprocess, sys

def get(*args):
    return json.loads(subprocess.run(["kubectl", *args, "-o", "json"], check=True,
                                     capture_output=True, text=True).stdout)

WANT = ["garage"]
pvcs = {p["metadata"]["name"]: p for p in get("-n", "garage", "get", "pvc")["items"]}
vols = {v["metadata"]["name"]: v for v in get("-n", "longhorn-system", "get", "volumes.longhorn.io")["items"]}
reps = get("-n", "longhorn-system", "get", "replicas.longhorn.io")["items"]
# (node, diskUUID) -> (disk key, tags); planned tags from this run overlay the live ones
planned = dict(l.split("=", 1) for l in os.environ.get("PLANNED_TAGS", "").splitlines() if l)
disks = {}
for n in get("-n", "longhorn-system", "get", "nodes.longhorn.io")["items"]:
    node = n["metadata"]["name"]
    for key, d in (n["spec"].get("disks") or {}).items():
        uuid = (n.get("status", {}).get("diskStatus") or {}).get(key, {}).get("diskUUID")
        tags = json.loads(planned[f"{node}/{key}"]) if f"{node}/{key}" in planned else d.get("tags") or []
        disks[(node, uuid)] = (key, tags)

errors, todo = [], []
for pvc in [f"{kind}-garage-{i}" for i in (0, 1, 2) for kind in ("meta", "data")]:
    if pvc not in pvcs or not pvcs[pvc]["spec"].get("volumeName"):
        print(f"  SKIP garage/{pvc}: no bound PVC", file=sys.stderr)
        continue
    vol = pvcs[pvc]["spec"]["volumeName"]
    if vol not in vols:
        errors.append(f"garage/{pvc}: PV {vol} has no Longhorn volume CR")
        continue
    have = vols[vol]["spec"].get("diskSelector") or []
    if have not in ([], WANT):
        errors.append(f"garage/{pvc} ({vol}): diskSelector is {have}, not empty or {WANT} — not overwritten")
    placed = [r for r in reps if r["spec"].get("volumeName") == vol and r["spec"].get("nodeID")]
    if not placed:
        errors.append(f"garage/{pvc} ({vol}): no placed replica — cannot verify its disk")
    where = []
    for r in placed:
        node, uuid = r["spec"]["nodeID"], r["spec"].get("diskID")
        key, tags = disks.get((node, uuid), (None, []))
        where.append(f"{node}/{key}")
        if "garage" not in tags:
            errors.append(f"garage/{pvc} ({vol}): replica {r['metadata']['name']} sits on {node}/{key} "
                          f"(tags {tags}) — that disk does not carry `garage`")
    todo.append((vol, pvc, have == WANT, ",".join(where)))

if errors:
    print("REFUSED — no volume patched:", file=sys.stderr)
    for e in errors:
        print("  " + e, file=sys.stderr)
    sys.exit(1)
for vol, pvc, done, where in todo:
    print(f"{vol} {pvc} {'ok' if done else 'patch'} {where}")
PY
)
while read -r vol pvc state where; do
  [ -n "$vol" ] || continue
  if [ "$state" = ok ]; then
    echo "  $pvc ($vol on $where) diskSelector=[\"garage\"] (unchanged)"
  else
    lh_patch volumes.longhorn.io "$vol" '{"spec":{"diskSelector":["garage"]}}'
    echo "  $pvc ($vol on $where) diskSelector=[\"garage\"]"
  fi
done <<<"$backfill"

echo "disk status:"
kubectl -n longhorn-system get nodes.longhorn.io -o json | python3 -c '
import sys,json
for i in json.load(sys.stdin)["items"]:
    n=i["metadata"]["name"]
    for k,v in sorted(i.get("spec",{}).get("disks",{}).items()):
        st=i.get("status",{}).get("diskStatus",{}).get(k,{})
        mx=int(st.get("storageMaximum",0))//10**9
        print("  %s/%s: tags=%s sched=%s max=%dG" % (n, k, v.get("tags"), v.get("allowScheduling"), mx))'
