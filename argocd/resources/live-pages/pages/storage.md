# Storage — what each Longhorn tier holds and what is promised on it

<!-- template-note -->
> **This is the TEMPLATE — it holds no numbers.** The same page with every query answered by
> Prometheus is **`live/storage.md`** at the root of your checkout — the island-intake sitting
> syncs it every 60 s (other pods and jails: not yet, `docs/live-pages.md` §Open); `grep -r` and
> ripgrep both find it. No `live/` directory? Render it yourself with `PROMETHEUS` reachable:
> `python3 argocd/resources/live-pages/render.py --once --out live`.
> Mechanism: [ADR-171](../../../../docs/adr.md), [`docs/live-pages.md`](../../../../docs/live-pages.md).
<!-- /template-note -->

Longhorn keeps every PersistentVolume as replicas on node disks. Each disk carries one **tier** tag
(`std`, `bulk`, `slow-bulk`, `scratch`, or none); a StorageClass picks a tier. A Garage zone's disk
carries [`garage`](../../../../docs/glossary.md) — alone it reads here as its own tier, beside
`bulk` the disk stays in `bulk`, and so does a disk tagged `bulk` and `scratch`. The rule
([ADR-089](../../../../docs/adr.md), the [storage ledger](../../../../docs/storage-ledger.md)):
**a tier's committed capacity is the sum of every cap charged against it, and one place owns that
sum** — this page. Numbers come from the recording rules in
[`storage-ledger.yaml`](../../longhorn-alerts/storage-ledger.yaml); a sizing decision quotes them
from `live/storage.md`, with that file's render time.

The rows from STOR-PROM-30D-HELD on are **demand**: what the platform needs next (a retention
promise, a planned addition) set against what the disks hold, so a drive purchase or a volume grow
is judged against live numbers. The demand rules are the `storage-demand` group in the same file.

Terms on this page:

- **allocatable** — a disk's filesystem size minus Longhorn's reservation, summed over disks Longhorn
  may schedule onto (an unschedulable disk holds nothing new, so it is not capacity).
- **committed** — the sizes (caps) of every replica scheduled on those disks. Above allocatable is
  over-provisioning (`storageOverProvisioningPercentage` 200, `tofu/longhorn.tf`), legal on thin volumes.
- **used** — bytes physically on the disks.
- **headroom at caps** — a disk's free space minus what its replicas may still write before every
  volume on it reaches its cap. Negative = the disk cannot hold what is already promised on it.

## Requirement index

| Requirement | Phase | Status |
|---|---|---|
| [STOR-TIER-SHAPE](#stor-tier-shape) | P1 | live, informational |
| [STOR-STD-COMMITTED](#stor-std-committed) | P1 | live — ⚖ target proposed, not ruled |
| [STOR-STD-FITS-AT-CAPS](#stor-std-fits-at-caps) | P1 | live — ⚖ target proposed, not ruled |
| [STOR-STD-SPANS-NODES](#stor-std-spans-nodes) | P1 | live |
| [STOR-PROM-30D-HELD](#stor-prom-30d-held) | P1 | demand — ⚖ target proposed, not ruled |
| [STOR-PROM-30D-FITS](#stor-prom-30d-fits) | P1 | demand — ⚖ target proposed, not ruled |
| [STOR-PROM-30D-GROW-DISKS](#stor-prom-30d-grow-disks) | P1 | demand — ⚖ target proposed, not ruled |
| [STOR-GARAGE-ZONE-ROOM](#stor-garage-zone-room) | P1 | demand — ⚖ target proposed, not ruled |
| [STOR-GARAGE-ZONE-DISKS](#stor-garage-zone-disks) | P1 | demand — informational |

## STOR-TIER-SHAPE

Each tier's size, what is committed on it and what is used, over schedulable disks. Informational:
the targets live in the rows below. `bulk` above 100 % committed is deliberate (the registry mirrors
are oversized on purpose — [storage ledger](../../../../docs/storage-ledger.md) §Why the registry
mirrors are deliberately oversized).

```promql live id=STOR-TIER-SHAPE by=tier format=bytes
raw: storage:tier_raw_bytes
allocatable: storage:tier_allocatable_bytes
committed: storage:tier_committed_bytes
used: storage:tier_used_bytes
```

## STOR-STD-COMMITTED

The `std` tier — the default StorageClass, replicated across hp-01 and m70s — is not
over-provisioned: what is committed on it fits what it can allocate. A change that grows a `std`
volume quotes this row before and after (new committed = today's + the growth × replicas).

```promql live id=STOR-STD-COMMITTED by=tier format=percent target="<= 1.0" scope="tier=std"
committed / allocatable: storage:tier_committed_bytes / storage:tier_allocatable_bytes
```

## STOR-STD-FITS-AT-CAPS

Every schedulable `std` disk can hold the volumes on it grown to their caps: headroom at caps is not
negative. A change that grows a volume subtracts the growth from **every disk that holds one of its
replicas** — the tier total above can pass while one disk fails (which replica sits where:
`longhorn_replica_info{volume="<pv name>"}`). The 25 % column is Longhorn's scheduling floor
(`storageMinimalAvailablePercentage`): below it Longhorn refuses new replicas on that disk.

```promql live id=STOR-STD-FITS-AT-CAPS by=node,disk,tier format=bytes target=">= 0" scope="tier=std"
headroom at caps: storage:disk_headroom_at_caps_bytes * on (node, disk) group_left (tier) storage:disk_info{allow_scheduling="true"}
free: max by (node, disk, disk_path) (kube_longhorn_node_disk_available_bytes) * on (node, disk) group_left (tier) storage:disk_info{allow_scheduling="true"}
25 % floor: max by (node, disk, disk_path) (kube_longhorn_node_disk_maximum_bytes) * 0.25 * on (node, disk) group_left (tier) storage:disk_info{allow_scheduling="true"}
```

## STOR-STD-SPANS-NODES

Every `std` volume with two or more replicas has them on two or more nodes. Only hp-01 and m70s
carry schedulable `std` disks, and `replica-soft-anti-affinity` lets Longhorn put both copies on
one node silently when the other has no room. Passing = the query succeeds and matches nothing.

```promql live id=STOR-STD-SPANS-NODES by=volume format=number expect=empty
nodes: storage:volume_nodes:count < 2 and on (volume) storage:volume_replicas:count >= 2 and on (volume) storage:volume_tier:info{tier="std"}
```

## STOR-PROM-30D-HELD

Prometheus holds ~30 days of metrics (operator rule: keep ~30 days; a full disk is resized for 30
days, never answered with a retention cut). The config says `retention: 31d` *or*
`retentionSize` (`argocd/platform/values/kube-prometheus-stack.yaml`); the size cap is what binds,
so the days actually held are read from the oldest sample, never from the `31d`.

```promql live id=STOR-PROM-30D-HELD by=pod format=days target=">= 30"
days held: storage:prometheus_days_held
```

## STOR-PROM-30D-FITS

Prometheus's volume holds 30 days at today's ingest. **Method:** block bytes per day =
`prometheus_tsdb_storage_blocks_bytes` ÷ the span the blocks cover
(`prometheus_tsdb_head_min_time_seconds − prometheus_tsdb_lowest_timestamp_seconds`) — the average
over whatever retention holds now; × 30 days × 1.1 for compaction (the largest block is ~10 % of
the window and its sources stay beside it until compaction ends); + WAL and head chunks
(`prometheus_tsdb_wal_storage_size_bytes`, `prometheus_tsdb_head_chunks_storage_size_bytes`).
Ingest growth is not projected: a rising series count shows up here as the average climbs.
`retentionSize` must then sit between the 30-day need and the volume size. Passing = the volume
size minus the 30-day need is not negative.

```promql live id=STOR-PROM-30D-FITS by=pod format=bytes target=">= 0"
volume − 30-day need: max by (pod) (storage:prometheus_volume_capacity_bytes) - max by (pod) (storage:prometheus_need_30d_bytes)
30-day need: storage:prometheus_need_30d_bytes
volume size: storage:prometheus_volume_capacity_bytes
on disk now: storage:prometheus_on_disk_bytes
retentionSize: max by (pod) (prometheus_tsdb_retention_limit_bytes{job="kube-prometheus-stack-prometheus"})
blocks per day: storage:prometheus_block_bytes_per_day
```

## STOR-PROM-30D-GROW-DISKS

Growing Prometheus's volume to its 30-day need costs the grow on **every disk that holds one of its
replicas** (`std`, two replicas): each disk's headroom at caps (above) minus the grow. A negative row
is the disk that must change first — a replica moved to a disk with room, or a bigger disk — before
the grow is safe. When the volume already holds 30 days the grow is 0 and the row equals today's
headroom.

```promql live id=STOR-PROM-30D-GROW-DISKS by=node,disk format=bytes target=">= 0"
headroom at caps after the grow: storage:prometheus_replica_disk_headroom_after_grow_bytes
headroom at caps now: storage:disk_headroom_at_caps_bytes and on (node, disk_path) storage:prometheus_replica_disk_headroom_after_grow_bytes
grow: storage:disk_headroom_at_caps_bytes - storage:prometheus_replica_disk_headroom_after_grow_bytes
```

## STOR-GARAGE-ZONE-ROOM

Each Garage zone can take the planned addition. Garage runs `replication_factor = 3` over three
zones ([`docs/garage.md`](../../../../docs/garage.md) §Target architecture), so **every zone stores a
full copy**: the whole addition lands on each zone, and the store's usable size is the smallest
zone's. The bound is each zone's data volume filesystem (`garage_local_disk_*{volume="data"}`); the
layout's per-zone capacity (`role_capacity` on `cluster_layout_node_connected`) only weights
placement, and with three zones at rf=3 every zone takes every partition. A zone is named after the
node its Garage pod runs on.

**The planned addition is a parameter, not a reading** (operator, 2026-12-06: oracle needs "two 42GB
zips and all the rest"): **2 × 42 GB** for the zips (`storage:garage_planned_zips_bytes` — edit that
rule to plan a different addition), plus **every oracle bucket filled to its declared quota**
(`storage:garage_oracle_quota_unused_bytes`: quota − used over `ert-*`, `allure-reports`, `oracle-*`,
`*-oracle-fleet`, the buckets oracle-iac's claims declare — [storage ledger](../../../../docs/storage-ledger.md)
§Garage bucket quotas). Quotas count logical bytes and the zips do not compress, so this is an upper
bound on disk. If the zips land inside `ert-snapshots`, that bucket's quota must grow by them too;
the sum already counts them on top of the filled quota.

```promql live id=STOR-GARAGE-PLANNED-ADDITION format=bytes
total addition: storage:garage_planned_addition_bytes
zips: storage:garage_planned_zips_bytes
oracle quotas unused: storage:garage_oracle_quota_unused_bytes
```

Passing = free after the whole addition is not negative in every zone. A negative zone needs its
data volume grown by that much first (next row), plus a layout capacity bump to match.

```promql live id=STOR-GARAGE-ZONE-ROOM by=zone format=bytes target=">= 0"
free after the addition: storage:garage_zone_free_after_addition_bytes
free after the zips only: storage:garage_zone_data_free_bytes - on () group_left () storage:garage_planned_zips_bytes
free now: storage:garage_zone_data_free_bytes
used: storage:garage_zone_data_size_bytes - storage:garage_zone_data_free_bytes
data volume size: storage:garage_zone_data_size_bytes
```

## STOR-GARAGE-ZONE-DISKS

The Longhorn disk under each zone's data volume (replica-1, strict-local, so the node is the zone),
once that volume is grown to take the addition. Two readings: **physical** — the disk's free space
after the addition is written (the volume's actual size grows by what its filesystem then uses
beyond today's actual); **promise** — headroom at caps after the grow. On a `bulk` disk the promise
reading is negative by design (the registry mirrors' caps are oversized on purpose); on a `std` disk
it is the STOR-STD-FITS-AT-CAPS criterion. The smallest physical row is the disk that binds the
addition. A disk that also appears in STOR-PROM-30D-GROW-DISKS pays both grows. Informational:
whether a grown zone may lean on over-committed bulk is a ruling, not a target here.

```promql live id=STOR-GARAGE-ZONE-DISKS by=node,disk format=bytes
free after the addition: storage:garage_data_disk_free_after_addition_bytes
free now: max by (node, disk, disk_path) (kube_longhorn_node_disk_available_bytes) and on (node, disk_path) storage:garage_data_disk_free_after_addition_bytes
headroom at caps after the grow: storage:garage_data_disk_headroom_after_grow_bytes
headroom at caps now: storage:disk_headroom_at_caps_bytes and on (node, disk_path) storage:garage_data_disk_headroom_after_grow_bytes
```
