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
(`std`, `bulk`, `slow-bulk`, `fast`, or none); a StorageClass picks a tier. The rule
([ADR-089](../../../../docs/adr.md), the [storage ledger](../../../../docs/storage-ledger.md)):
**a tier's committed capacity is the sum of every cap charged against it, and one place owns that
sum** — this page. Numbers come from the recording rules in
[`storage-ledger.yaml`](../../longhorn-alerts/storage-ledger.yaml); a sizing decision quotes them
from `live/storage.md`, with that file's render time.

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
