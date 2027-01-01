# Storage ledger — who owns the sum of the caps

**Tracked by:** FU-093. **Decision:** ADR-089 (storage tiers with quota-as-contract).
**Style sibling:** [`ip-plan.md`](ip-plan.md) — same idea, different resource.

ADR-089 says every claim states its cap. It does **not** say who owns the **sum**. That gap is this
document: without one authority per tier, two honest accountings can both fit their own budget and
jointly blow the tier — which is exactly what happened.

## The one hard rule

> **A tier's committed capacity is the sum of every cap charged against it, across every repo, and
> exactly one ledger owns that sum.** A claim that doesn't appear in the ledger doesn't exist.

## Current shape — live, not typed here

The numbers (each tier's raw / allocatable / committed / used, every disk's headroom at caps, the
co-location check) are **`live/storage.md`** in any synced checkout: the requirement page
[`argocd/resources/live-pages/pages/storage.md`](../argocd/resources/live-pages/pages/storage.md)
rendered from Prometheus every 60 s ([ADR-171](adr.md), [`live-pages.md`](live-pages.md)), from
the recording rules in [`storage-ledger.yaml`](../argocd/resources/longhorn-alerts/storage-ledger.yaml).
The hand-typed table that stood here (last read 2026-10-31) is gone: a 2026-12-01 sizing decision
quoted it a month stale and divided by a total that included an unschedulable disk (homelab#4034).
Tier membership: `machines/machines.yaml` `longhorn_disks`. The judgments below stay prose.

⚠ **Only TWO nodes carry schedulable std disks** (hp-01 `hg5d` + `intel7600p`, m70s
`nvme`; their sums: `live/storage.md` STOR-TIER-SHAPE). thinkcentre left cluster duty 2026-09-12
(runbook §"Retire a node from cluster duty") and wk-02 left the std tier 2026-09-14, so every r=2 std
volume must hold one copy on m70s and one on hp-01 — **there is no third zone to rebuild onto, and
`replica-soft-anti-affinity=true` makes the failure mode silent CO-LOCATION of both copies, not a
Pending volume.** Check for it after any eviction (the one-liner is in the runbook recipe).

**`fast` is retired (2026-12-25).** Ride scratch has its own tag, `scratch` — §Amendment, 2026-12-25 below.
FU-159's ruling carries over to it: scratch disks hold throwaway volumes, NEVER load-bearing data/metadata.

**`bulk` committed above 100 % is deliberate, not drift** — the registry mirrors were oversized on
purpose (see homelab#116 below), which spends nominal headroom to buy the thing that actually
matters; physical use is what `LonghornDiskFillingUp` watches (today's figures: `live/storage.md`).

**hp-01 was the tight node and no knob fixed it** — 104% of allocatable, 70% physical, 43.3G of
that the container image store on the smallest disk in the tier, and a reservation that did not
even cover its own images, so lowering it would only have moved the lie. This section said the
honest answer was *buy a disk*; **that happened on 2026-08-25**. A second 128G SATA SSD (a Toshiba
HG5d, `hg5d`, tagged `std`) is mounted at `/var/lib/longhorn/hg5d` and adds **119.2G raw / 116.8G
free** to the tier — declared in `machines/machines.yaml`'s `longhorn_disks`, provisioned by Talos
at boot, registered by `scripts/longhorn-tag-disks.sh`. hp-01's original disk stays at 117G with
its image store; the new one carries Longhorn data only, hence `storageReserved: 0`.

Two things that made it more than a bolt-on. The disk arrived with a **bootable Windows install**
(MBR, a flagged 350M "System Reserved" NTFS + 118.9G NTFS), so it needed `talosctl wipe disk` first
— Talos refuses to partition a device that already carries a partition table. And it is now the
*second* 128G SATA SSD in that box, which makes `/dev/sdX` an unsafe way to name either of them:
the entry is pinned to `/dev/disk/by-id/wwn-0x500080db1007e129` precisely because `longhorn_disks`
*partitions* what it points at. The node's `install_disk` followed on 2026-09-24: it is
`/dev/disk/by-id/wwn-0x5001b44e2face231` (the SanDisk system disk, read live as `SystemDisk = sda`).

**The hypervisor is still not where a spare SATA SSD goes**, but the reason is cost, not
impossibility (operator, 2026-08-25): pve's board exposes the ports and they are disabled in
firmware, so enabling them is a BIOS session with the whole cluster down. The direction for
ADR-114's remaining capacity is therefore **cheap boxes with their own storage**, not more disks
in pve — see the hypervisor section for what that firmware state actually looks like.

## The double-booking that started this (2026-07-22, closing oracle-iac#40)

Two accountings against the same ~150Gi bulk tier:

| Source | Charged |
|---|---|
| oracle-iac `infra/garage-workspace.yaml` | loki 40 + agent-transcripts 20 + ert-snapshots 90 = **150Gi** |
| oracle-iac#40's own accounting | allure-reports 20 + snapshots + artifact bucket |
| *Neither* | Phase-1 `argo-artifacts` 10Gi, per-repo `argo-artifacts-oracle-fleet` 2Gi (the AgentStack `argo.artifacts` knob, 2026-07-22) |

Live caps to reconcile: `kubectl get workspaces.tf.upbound.io` (8 garage workspaces).

### Garage bucket quotas vs the layout (re-read 2026-10-29) — the sum is homelab's to keep

The stacks state what they need (ADR-089: every bucket claim carries `max_size`); **whether the
cluster can honour the sum is answered here, not in any one claim** (operator, 2026-09-14 — the
oracle-iac `ert-snapshots` note used to carry its own pool math and it went stale the day the
three-zone layout replaced the bulk volume). Read from `garage bucket info` (or
`garage_bucket_quota_bytes` / `garage_bucket_bytes`), `garage stats` and `garage layout show`:

| bucket | quota | used | owner |
|---|---|---|---|
| ert-snapshots | **120Gi** *(oracle-iac#800)* | 84.7 GiB | oracle-iac |
| ert-whatif-control / ert-whatif-candidate | **18Gi + 18Gi** | 1.1 / 7.9 GiB | oracle-iac (`oracle-fleet/infra/whatif-garage-workspace.yaml`, #1075/#1081) |
| ert-whatif | 4Gi | 2 MB | oracle-iac (same Workspace; `runs/` only, 7-day prune) |
| agent-transcripts | **40Gi** *(2026-12-25)* | 18.2 GiB (2026-12-25) | homelab (FU-228) |
| jail-transcripts | 20Gi | 1.4 GiB | homelab |
| allure-reports | 20Gi | 2.5 GiB | oracle-iac |
| loki | 16Gi | 4.9 GiB | homelab |
| argo-artifacts (+ `-oracle-fleet`) | 10Gi + 2Gi | ~3 MB | homelab |
| idp-specs | 1Gi *(idp-iac#14)* | — (new) | idp-iac (`idp-system/agent/agentstack.yaml` provision `specs`) |
| the rest (specs ×4, sleep-*, tofu-state, probe, opnsense backup, renovate-cache 1Gi) | ≈23Gi | ~0.8 GiB | mixed |
| **sum promised** | **≈290 GiB logical** | **112.6 GiB logical** (20 buckets) | |
| **the layout** | **130.4 GiB per zone, rf=3 → usable = one zone** | **≈70 GiB physical per zone** (150Gi data volumes, 80 GiB free on each) | homelab |

Two numbers make the table honest. **Logical vs physical:** the store holds 112.6 GiB of objects in
≈70 GiB per zone — Garage's block compression on this mix, ~1.6× (1.65× on 2026-09-14; the ERT
dumps compress, a `corpus.sqlite` may not — measure before leaning on it). **Promised vs possible:**
quotas are over-committed 2× against the layout on purpose (the same posture as the bulk tier's
registry mirrors above); the belt that makes that safe is `GarageBucketQuotaNear` (80 % of a
quota) plus the disk-fill belts in `garage-alerts/`. A quota counts LOGICAL bytes and frees the
moment an object is deleted; the physical blocks are reclaimed by Garage's block GC after its
grace period (upstream durability doc), so disk headroom lags quota headroom by about a day —
a cleanup job does not buy the concurrent writer room the same hour.

**The what-if buckets fit (oracle handoff 2026-10-09, oracle-iac#1076/#1081).** oracle asked for
40Gi and split it three ways rather than adding to it: one output bucket per arm, because both arms
write the same keys. The joint worst case adds ≈61–75 GiB physical per zone: every what-if bucket
full and incompressible (+40), plus `ert-snapshots` at its quota (+35 logical, ≈21–35 physical).
That is under today's 80 GiB free per data volume, with ≈5–19 GiB to spare, provided nothing else
grows in the same window. The steady state is far below that: one run keeps ≈9 GiB per arm, and
every run empties both arms at its start. So the pool honours the 40Gi beside `ert-snapshots`' 120Gi.
The margin in the joint worst case is the over-commit posture above, not slack. Growing
`ert-snapshots` or the what-if buckets again first needs the data volumes grown, which is
the ceilings question below.

**`agent-transcripts` to 40Gi (2026-12-25).** It stood at 91 % of 20Gi and grew 1–1.5 GB a day, about two
days from refused uploads. Each data volume had 82 GB (76 GiB) free that day. The joint worst case above
(≈61–75 GiB) plus 20 GiB more of transcripts, how well they compress not measured, no longer fits in
that; the steady state does. So the raise buys about two weeks for the 30-day retention of FU-228, and is
not a new standing size.

**Ceilings — the data volume, not the disk** (Longhorn node + volume CRs, 2026-10-29; volumes are
thin, so `actual` includes freed but untrimmed blocks) — **superseded 2026-12-09**: each Garage data
volume now sits on a `garage`-tagged dedicated disk (§2026-12-08/09); the rows below are the 10-29 reading:

| zone | disk under `data-garage-N` | disk max / available | volume actual / size | can the disk hold the full volume? |
|---|---|---|---|---|
| wk-metal-04 (garage-0) | `intel1` | 255 / 104 GB (354 GB scheduled) | 81 / 161 GB | yes — +80 GB needed, 104 GB available |
| m70s (garage-1) | `nvme` (moved off `pm961`, which is now empty) | 509 / 146 GB | 143 / 161 GB | yes — +18 GB needed |
| wk-metal-01 (garage-2) | `mx500` | 497 / 106 GB (461 GB scheduled) | 114 / 161 GB | yes — +47 GB needed |

Every zone can hold its full 150Gi data volume today, so **usable is bounded by the volume size and
the 130.4 GiB layout**, not by a disk. That reverses the 2026-09-14 reading, when `wk-metal-04`'s
`intel1` was over-committed and had zero room. Raising usable above ≈130 GiB per zone means a data
volume grow plus a layout bump. On `intel1` and `mx500` that is a scheduling question, because
both disks are heavily scheduled with thin volumes. Dedicated zone disks landed 2026-12-08/09 (§2026-12-08/09); a larger usable still means a volume
grow plus a layout bump.
**Splitting a bucket
buys no placement** — rf=3 over three zones puts every block on every zone regardless of bucket;
split only for quota isolation (e.g. the ert-delta step artifacts out of `ert-snapshots`) or
retention.

## The other half: nothing meters it

A ledger that isn't measured is a spreadsheet. Four sightings in six days, all the same class —
**a cap breach is invisible until a workload fails**:

1. **2026-07-22** — Garage exports **no** metrics to Prometheus at all (checked: zero `garage_*`
   series). Breaches surface only as faulted writes.
2. **2026-07-25** — Garage LMDB-full at 03:42 surfaced only as a failed sleep-ingester Job (the meta
   volume was 10Gi from then until the 2026-08-25 rebuild grew it to 30Gi, rf=1 on wk-02 —
   FU-137).
3. **2026-07-25** — the **Longhorn** side of the bulk tier: 9 retro rides' 20Gi scratch allocations
   pushed both bulk disks past `storageScheduled` cap → new scratch PVCs faulted
   (`ReplicaSchedulingFailure`) → every ride/worker Init wedged. Immediate mitigations: scan
   janitor grace 2h→30min, launcher-side pod self-clean in the retro orchestrator.
4. **2026-07-27** — homelab#56 (responder-filed): `NodeDiskIOSaturation` on wk-02 sdl, `aqu-sz`
   ~15–17 sustained 2h+, no rebuilds or degraded volumes — plain workload IO grinding a near-full
   bulk disk. The alert was, again, the only visibility.

> **Fourth fill, 2026-09-03** — the pool hit 100 % again, this time pausing cp-01, wk-01 and wk-02 on
> `io-error` (API down ~8 min, no alert); trigger = a 4.9 GiB image pull onto wk-02. Recovery: +1 GB
> extend, four fstrims, ci-runner-01 destroyed → 64 %. Thin volumes 408 GB on the 353.84 GB pool (488 GB again once ci-runner-01 was recreated, 09-04). Record:
> [incident](incidents/2026-09-03-pve-thin-pool-fourth-fill-prepull.md); the meter is FU-093's blocking act.

## The Longhorn side has a SECOND sum — provisioning, not bytes (2026-08-04)

The rule above meters **bytes committed vs bytes available**. Longhorn enforces a different sum
first, and a tier can pass the byte check while failing this one: `storageOverProvisioningPercentage`
bounds what may be *promised* per disk at `(max − reserved) × pct`, regardless of free space.

homelab#94 fired twice on it. At `pct = 100`, with real free space sitting unused:

| std disk | physically free | provisioning headroom |
|---|---|---|
| hp-01 | 25.2G | 7.9G — and under the 25% minimal-available floor → `DiskPressure` |
| thinkcentre | 87.3G | **0.7G** |
| wk-02 | 99.8G | **−0.1G** |

A 2Gi volume could not place **anywhere**, which stalled the platform coordinator. Note the trap:
Longhorn reports `Schedulable=True` on a disk that cannot accept the volume in question — the
status field answers "is this disk usable at all", not "does what I need fit". **Measure
`max − reserved − scheduled`; do not trust `Schedulable`.**

**Raised to 200 (operator, 2026-08-04, `tofu/longhorn.tf`).** It bought immediate headroom and the
volume scheduled. What it did NOT do is create disk — it converts a loud early failure (cannot
schedule, nothing breaks) into a late destructive one (volume fills mid-write, goes read-only).
That trade is only sound with metering, so the **Longhorn per-disk alert below stops being optional
and becomes the prerequisite it was always described as.**

## A THIRD sum: the hypervisor underneath (2026-08-07)

The two sums above both live inside Kubernetes. wk-02's "disk" is an **LVM thin volume on pve**,
and that layer has its own sum that neither the ledger nor Longhorn can see. It was at **99.14%**:

```
data          337.86g  Data% 99.14   ← 2.9G free
vm-8112-disk-0 240.00g  96.95% allocated   (guest was using ~118G)
LVs promised: 448G on a 337.86G pool;  VG free: 16G
```

At 100% a thin pool stops accepting writes and **every VM on it goes read-only together** —
cp-01, wk-01, wk-02 and ci-runner-01, i.e. the control plane and the CI runner. Nothing watched
it: there is no Proxmox exporter, so no alert could have fired, and Longhorn cheerfully reported a
healthy 253G disk sitting on 2.9G of real headroom.

It also only ratchets **up**: `scsi0` had `discard=ignore`, so blocks freed inside the guest were
never returned to the pool. That is why the guest could use 118G while the pool held 232G for it.

**The lesson that generalises:** *"always-on" is not the same property as "durable".* wk-02 was
treated as the reliable half of the bulk tier precisely because it is a VM that never powers off
— while its bytes sat on a single consumer NVMe, shared with three other VMs, on a pool with 2.9G
to spare. The two laptops/desktops it was trusted over are independent physical disks in
independent boxes. That reasoning is what moved Garage's replicas to them (ADR-089 addendum). (The META volume
moved back to a single wk-02 replica on 2026-08-25 to buy restore headroom — FU-137's trailing
⚠; the ADR-114 build-out is what returns its redundancy.)

**RESOLVED 2026-08-07 — and it did not hold.** The pool refilled to 100% by 2026-08-18 and
again 2026-08-24 (the autoextend belt fired at 80% on 08-17 and failed exactly as the caveat
below predicted — 257 VG extents left), froze wk-01 twice, and wiped Garage's metadata:
[incident](incidents/2026-08-24-pve-thin-pool-garage-meta-wipe.md). `discard=on` returns
nothing on its own — Talos guests never fstrim, so freed blocks only came back with the 08-07
and 08-24 manual trims. **The trim is automated since 2026-08-25** — a privileged CronJob (daily; twice daily since 2026-09-04)
per pool VM, `argocd/resources/node-fstrim/`, with the reclaim pushed to the pushgateway and two
alerts on the belt itself (below). It went in at 78.72% and took the pool to **62.99%** on its
first run: wk-02 returned 236 GiB, wk-01 76 GiB, cp-01 and wk-03 36 GiB each. Metering the *pool*
is still open — nothing outside pve can see it.

**Metal (FU-093).** Metal nodes were left out of the CronJob by design. nx-01 joined on 2026-11-23
(`fstrim-nx-01`, twice daily, #3708; **hourly since 2026-12-06**, kept by the 2026-12-13 verdict of
[`spikes/ephemeral-trim-cadence.md`](spikes/ephemeral-trim-cadence.md)): its EPHEMERAL BC711 had **zero discards in 44 days of uptime**
and stalled in flash GC under ARC-runner load — `NodeDiskIOSaturation` daily for 14 days. One trim
took busy write latency from 614 ms to 103 ms and busy throughput from 79 to 376 MB/s. The other
metal SSDs also showed zero discards since boot on 2026-11-22 (wk-metal-02 sda, wk-metal-03 sda,
m70s nvme0n1/nvme1n1, hp-01 nvme1n1 and sda/sdb, wk-metal-04 sdb–e). The rule: a node joins when
its own disk shows the signature (high `aqu` with zero discards), one CronJob each, not blanket.
Pool extended by 15G from VG free, `thin_pool_autoextend_threshold` set
to 80 (LVM warned it was disabled; it is a belt that can only consume free VG extents, not
capacity), then `discard=on` + `ssd=1` on wk-02's scsi0 and a trim:

| | before | after |
|---|---|---|
| pve thin pool `data` | **99.14%** → 94.92% (post-extend) | **47.69%** |
| `vm-8112-disk-0` (wk-02) | 96.95% | **27.51%** |

253 GB returned. Recipe — including the two ways that do NOT work — in
[`runbook.md`](runbook.md) §"Reclaiming thin-pool space from a Talos VM".

**What pve can physically take is the operator's hardware inventory, not this repo's** (slots and
ports were copied here and went stale twice). Growth shapes, cheapest first: (a) a second NVMe →
new PV, extend the VG/pool (no migration — a data disk needs no boot support; one shutdown to fit
it); (b) replace the 500 G NVMe with a larger one (a migration); (c) SATA SSDs, which need a BIOS
session first. Wear is not the constraint: the WD Blue SN580 (DRAM-less
consumer TLC) reads 4 % used at 40 TB written over 2,474 power-on hours — ~390 GB/day, roughly
seven years to its 300 TBW rating at that rate.

### History — where the physical bytes were (2026-08-04, post-raise; SUPERSEDED by the table at the top — kept as the pre-fence record)

| tier | physical used | committed | committed as % of physical |
|---|---|---|---|
| `std` (hp-01 + thinkcentre) | 110.5G / 226.6G (49%) | 135.0G | 60% |
| `bulk,std` (wk-02, one disk in both tiers) | 138.0G / 235.9G (58%) | **246.0G** | **104%** |
| `bulk` (wk-metal-01) | 272.0G / 463.4G (59%) | 230.0G | 50% |
| `fast` (Optane ×2) | 9.7G / 26.7G (36%) | 17.0G | 64% |

Two things this says, and they are not the same thing:

1. **The cluster is not out of disk** — every tier is 36–59% physically used.
2. **wk-02 is committed at 104% of its own physical size**, and hp-01 is 78% full with 26G free.
   So the pressure is *distribution*, not total capacity: one disk carries commitments it cannot
   honour if the volumes on it ever fill, while thinkcentre sits at 18% used. Adding disk is not
   the first lever — rebalancing replicas off wk-02, and reclaiming hp-01, are.

The honest summary: raising the percentage removed a scheduling wall that was blocking work, and in
exchange it removed the mechanism that was refusing to let wk-02 get any more overcommitted. That
refusal was doing real work. Metering is what replaces it.

## The tier fence was only ever half-applied (2026-08-07)

ADR-089 calls the `std` fence "load-bearing" because Longhorn schedules onto the emptiest disk and
**empty-selector volumes match any disk**. The fence was implemented as the chart's
`persistence.defaultDiskSelector`, which stamps `diskSelector: ["std"]` onto **newly created**
PVCs only. Every volume that predated it kept an **empty** selector — 14 of them, i.e. essentially
the entire platform: prometheus, loki, garage-meta, home-assistant, both forgejo and both
infisical Postgres volumes, redis, unifi ×2, nix-cache, uv-cache, gitea-shared.

It was not theoretical. `garage/meta-garage-0` had a replica on wk-metal-01 — Garage's *metadata*,
on the wipe-prone laptop the fence exists to keep platform data off. And it was caught live: the
first replica moved during this session rebuilt onto **wk-metal-04**, the emptiest disk in the
cluster, exactly as the ADR predicted an unfenced volume would.

Fixed by stamping `spec.diskSelector: ["std"]` onto all 14 volumes. Longhorn does not relocate
existing replicas on a selector change — it only constrains the next placement — so misplaced
replicas were deleted individually and allowed to rebuild inside the fence.

**Generalisable trap:** a StorageClass parameter is a *creation-time* default, never a retroactive
invariant. Any fence introduced after volumes exist has to be backfilled onto the existing objects,
and "the setting is in the chart" is not evidence that it applies to anything already running.

## Rebuildable caches: storage, automatic limit, sizing signal (ADR-161)

The rule is [ADR-161](adr.md): storage sized well above the working set, an automatic limit, and a
signal when the limit fires regularly. Grow first; a limit that fires regularly means grow again,
never tighten it. This table is the application, read 2026-11-08 (used = kubelet volume stats).

| Cache | Storage / used | Automatic limit | Sizing signal | Gap |
|---|---|---|---|---|
| Registry mirrors (ghcr, docker-io, mcr) | 150 / 40 / 40 Gi, 23 / 2 / 1 GB | proxy TTL, weekly safe GC, full wipe at 90 % | `RegistryMirrorWipedRepeatedly` | none (§below) |
| Kubelet image store, every node | node disk | image GC 60 % → 50 % | node disk belts | no per-firing signal |
| Management box `/nix` | 120 GB disk | `nix.gc` weekly over 60 d, `min-free` 5 GiB | mgmt-probe store gate | none |
| `pypi-cache`, `npm-cache`, `devbox-search` | 20 / 10 / 1 Gi, under 1 GB each | nginx `max_size` LRU | PVC belts only | none while far below the limit |
| `nix-cache` | 40 Gi, 17.1–17.8 GB when grown | nginx `max_size=32g` LRU | `NixCacheAtEvictionLimit` | none |
| Forgejo runner DinD, agent ride Docker | pod lifetime | deleted with the pod | n/a | none |
| `arc-uv-cache` | 20 Gi, 3.6 GB (+0.5 GB in 17 d) | **none** | `KubePersistentVolumeFillingUp` | no cleanup |
| `ci-runner` VMs (docker images, build cache, `/nix`) | 120 Gi disk, 66–68 GB used | `kind-janitor` at 70 % used, oldest first down to 60 %, only with no job running | `CiRunnerCacheCleanedRepeatedly` | none |
| Jail host `pop-os` (`/nix`, Docker) | not read | none found in the jail tooling | no metrics | unmeasured |

## Why the registry mirrors are deliberately oversized (homelab#116)

`--delete-untagged` was the bulk tier's largest single consumer of *reclamation*, and it had to go:
in a pull-through cache it deletes exactly the digest-pinned images we pin, leaving a layer link
whose blob is gone, so the mirror serves `200` with **0 bytes** forever. ⚠ A SECOND path to the
same symptom needs no wipe at all: the registry's in-memory blob-descriptor cache serving a GC'd
blob until restart (homelab#240/#241, 2026-08-11) — the valve below does not cover it. Its replacement valve is a
**full store wipe** at 90% (ADR-080 — a pull-through cache is rebuildable by definition, and a wipe
cannot dangle a link).

A wipe is correct but costs a day of slow builds while the cache re-warms, so the design pushes it
toward *never*: **ghcr 40→100Gi** (19.4G actual) and **docker-io 20→40Gi** (2.3G actual) the same
day. That is what spends `bulk`'s nominal headroom down to 90% — a deliberate purchase of
correctness with capacity, affordable only because wk-metal-04 joined the tier. If wipes ever start
happening, `RegistryMirrorWipedRepeatedly` says the fix is a **bigger PVC, never a lower
threshold**.

### thinkcentre leaves the std tier (2026-09-12) — what an eviction of a whole node costs

The operator retired `thinkcentre` from cluster duty (→ the R12 management-box pilot). The storage
half, for the next one: **16 replicas, 76 G scheduled, evicted in 3 min 19 s** (18:58:42 →
19:02:01Z) with `allowScheduling=false` + `evictionRequested=true` on the node CR, **0 degraded
volumes at any point** and no client-visible effect — Longhorn rebuilds the replacement first and
deletes the old replica after. It landed as **+45 G on m70s `nvme` and +36 G on hp-01
`intel7600p`** (Longhorn's most-free-disk pick).

Three things made it cheap, and all three are preconditions, not luck:

1. **The capacity was bought first.** hp-01's 7600p went in the same afternoon precisely because
   std would drop to two schedulable nodes (see the row above); evicting into a tier without room
   silently co-locates both copies of a volume.
2. **Every one of the 16 volumes had its other copy on wk-02** — a fenced but healthy disk — so
   the rebuild target set (m70s, hp-01) could not collide with the surviving replica. Co-location
   was structurally impossible on this pass, and the post-eviction check confirmed it. That will
   NOT hold for the next one: wk-02's 21 remaining replicas leave organically onto the same two
   nodes, and from then on every std volume is m70s + hp-01 with no spare zone.
3. **The `fast` tier had zero consumers**, so losing both Optanes with the box cost nothing
   (FU-159's scratch-only ruling is why it was empty). The tier was re-homed on nx-01's 7600p
   instead (2026-09-24), and the Optanes stay shelved: 16 GB each fits no 20Gi ride claim (FU-234).

### The PyPI cache is in the mirror family but not on the mirror tier (2026-09-06)

`pypi-cache` (homelab#1300 → #1404, consumers wired by #1457) is the fourth pull-through cache,
and its **valve is different**: nginx `proxy_cache_path max_size` (16g packages + 1g index) LRU-
evicts inside the volume, so there is no 90 % wipe threshold and no `RegistryMirrorWiped*` alert
to inherit — the bound is the config, on a 20Gi PVC (19.5 G usable, ~2.5 G above the two zones'
combined cap; `proxy_max_temp_file_size 8192m` with `use_temp_path=off` means a burst of large
wheels can transiently exceed `max_size` before the cache manager trims, and ENOSPC there is a
failed download, not data loss). Empty at wiring time (56 K used).

**Tier:** the seat pinned it to the default `longhorn` (std) class on 2026-09-05, following the
nix-cache shape — but ADR-091 put the registry mirrors' cache PVCs on **`longhorn-bulk`**
("re-warmable"), and the ledger's own reading is that `std` is the tight tier. What a warm cache
costs on `std`: up to ~17 G physical on each of its two replica disks. ⚠ **The 2026-09-05 reading
of this paragraph is superseded** — it turned on `thinkcentre/default-disk` having only 20 G of
growth headroom, and thinkcentre left the tier on 2026-09-12. Today the schedulable std disks have
308 G (m70s `nvme`), 202 G (hp-01 `intel7600p`) and 74 G (hp-01 `hg5d`) of provisioning headroom,
so a warm PyPI cache is no longer the disk-filling risk it was. The tier question stands on the
ADR-091 argument alone (re-warmable caches belong on `bulk`), not on capacity.
On `bulk` the same cache is noise (190 G / 288 G free on the two disks; wk-metal-04's 161 G
reservation already protects its image store). The cheapest moment to move it is while it is empty
— a `storageClassName: longhorn-bulk` PVC recreate (the field is immutable) costs nothing today
and a day of re-warm later. Not done in the PR that wired the consumers (#1457 does not touch the
PVC); operator call, since the 09-05 pin was operator-approved. Requirement-register shape:
*want* — "caches on the re-warmable tier", pointer this section.

## The scratch class rides `bulk`, and that is now the wrong shape (2026-09-24)

**Settled 2026-12-25** (FU-234): scratch has its own tag, §Amendment, 2026-12-25.

`longhorn-scratch` is replica-1 with **`diskSelector: bulk`** and `dataLocality: best-effort`
([ADR-089](adr.md) addendum, FU-081). That was right when `bulk` was the only tier with room. Two
things make it wrong now.

**1. Ride scratch and the registry mirrors share one budget.** `bulk` is three disks on two nodes
— wk-metal-01 `mx500`, wk-metal-04 `intel0`/`intel1`, 1009 G — at **91.5 % committed with `intel0`
at 105 % of its own size** (read 2026-09-24). The mirrors are ~537 G of the 923 G scheduled. The
2026-07-25 wedge is exactly this collision: nine retro rides' 20Gi scratch allocations pushed both
bulk disks past `storageScheduled`, every new scratch PVC faulted, and every ride/worker Init hung.

**2. `best-effort` locality cannot help a node with no `bulk` disk.** The selector still binds
placement, so a ride on a node outside the tier gets its scratch **over the network**:

| box | role | local `bulk` disk | scratch today |
|---|---|---|---|
| `nx-01` | RIDE/ARC, 40 vCPU / 64 GB — the biggest ride box | **none** | **remote** |
| `wk-metal-03` | the last laptop worker, kata/ride tier | **none** | **remote** |
| `wk-metal-04` | kata + `bulk` | yes | local |
| `wk-metal-01` | kata/ride + `bulk` (back in the pool 2026-12-09) | yes | local — no PCIe expansion, so its image store and replicas share one partition (the standing exception, below) |

**What ADR-089's addendum actually decided, and what moves.** Its load-bearing claim is
*replica-1, no redundancy* — "losing the replica kills a ride that dies with it anyway" — and that
**stands**. Only its placement clause ("on the bulk disks") changes, and placement stopped being
ADR material on 2026-09-07 (§"what the Longhorn engine actually costs"); it lives in this document.
No ADR amendment is needed.

### The plan, in order

1. **BLOCKER, do first — the selector-less audit.** `longhorn-local-xfs` (Garage's class) and
   `longhorn-static` carry **no `diskSelector`** and can therefore place on any disk, tag or no tag.
   The hazard is real but has never fired: it was fenced BY HAND twice (§the audit below). Settle
   it **before** any Longhorn disk exists on `nx-01`, not after — the ledger's nx deferral names
   this as the one thing role-separation does not cover.
2. ~~**Decide the tag, and prefer not to coin one.**~~ **SUPERSEDED by the operator ruling below —
   no tag is coined at all.** Kept for the reasoning, which still holds if a tag is ever needed:
   `longhorn-fast` already exists as replica-1
   **`strict-local`**, and FU-159's ruling already scopes it to "SCRATCH for disk-write-heavy pods
   (CI builds and the like) … NEVER load-bearing data/metadata" — the semantics we want, already
   declared. A new name would need a [glossary](glossary.md) row in its coining commit (FU-163);
   reuse needs none. Coin one only if `strict-local` turns out wrong for ride scratch.
3. **Register `nx-01`'s freed Intel 7600p** (`nvme-eui.5cd2e42a81a41125`, 256 G) as a tagged
   Longhorn disk — `machines.yaml` `longhorn_disks` + `scripts/longhorn-tag-disks.sh`. The drive is
   free because EPHEMERAL moved to the BC711 on 2026-09-24 (see the nx-01 row in `machines.yaml`),
   and it is the fleet's best measured all-rounder (§the 7600p row in the drive table).
4. ~~**Repoint ride scratch off `bulk`**~~ — **SUPERSEDED: `longhorn-scratch` keeps selecting
   `bulk` unchanged** (operator ruling below). What survives of this step is the second half, and it
   is still open: **decide which of the two replica-1 scratch classes survives** — `longhorn-scratch`
   (best-effort, selector `bulk`) and `longhorn-fast` (strict-local, selector `fast`) are one class
   too many, and keeping both is how a consumer picks the wrong one.
5. ~~**Give one `wk-metal-04` disk the same tag**~~ — **SUPERSEDED: there is no "same tag"**
   (operator ruling below); wk-metal-04's `intel0`/`intel1` are already `bulk`, so its rides already
   get local scratch. The shape note stands as the fleet rule, not a step: the SA400 carries Talos +
   the image store while the 7600p pair carries Longhorn — images and replicas on separate spindles.
6. **Re-read `bulk`'s committed %** afterwards. The point of the exercise is that ride scratch and
   the re-warmable caches stop drawing on one budget; if the number does not move, it did not work.

### Claim — `registry-data`, 150 Gi on `longhorn-bulk` (2026-09-24, the first-party registry)

ADR-089's one hard rule: every claim is stated here. **150 Gi, `longhorn-bulk` (replica-2), so
300 Gi of committed tier**, in ns `registry`, manifests in
[`argocd/resources/registry/registry-fs.yaml`](../argocd/resources/registry/registry-fs.yaml).
It is the filesystem store `registry.teststuff.net` moves onto (FU-280's rollout, operator
2026-09-24). It **replaces** phase 1's `registry-fs-trial` claim of the same size, which was
deleted to free the same two disks. Sized at ~3× the Garage bucket's 51.5 GB quota (14-day peak
42 GB); `RegistryVolumeAlmostFull` fires under 15 % free. When the S3 registry is removed after the
soak, the bucket's quota leaves the Garage tally.

**Placement is a scheduler PREFERENCE, not a constraint — the size-as-selector premise was FALSE**
(found 2026-09-24, the first bind). The trial was sized to 150 Gi on the arithmetic that Longhorn
only places a replica where `available − size > max × 25 %`, which would have left only the two
SN530s eligible. **The first `registry-data` bind landed on wk-metal-01 `mx500` + wk-metal-04 `intel0`**
while the trial still held the SN530s. For a NEW (empty) replica the binding gate is over-provisioning,
`scheduled + size ≤ (max − reserved) × 200 %`, and `mx500` (430 + 150 ≤ 726) and `intel0`
(250 + 150 ≤ 476) both pass. Among eligible disks the scheduler prefers the most usable
space. That is why the empty SN530s won for the trial, and won again once the trial was deleted
and the empty claim recreated (replicas: hp-01 + wk-04 `sn530`, verified). **Nothing holds it
there.** A replica rebuild after a node loss or eviction may put a copy back on a Garage-zone
disk, and 200 % over-provisioning lets that happen past the disk's physical room. The durable fix
is a disk tag, which contradicts the "a tag only EXCLUDES" ruling that sent nx-01 to `fast`, so it
is the operator's call (FU-280). ⚠ After any `bulk` eviction, re-read
`kubectl -n longhorn-system get replicas.longhorn.io -l longhornvolume=<registry-data's pv>`.

### The selector-less audit, run 2026-09-24 — done, and it is NOT a gate

FU-234 named it a blocker. All eight Longhorn StorageClasses read live.
Six are fenced — `longhorn` / `longhorn-single` / `longhorn-local-std` → `std`, `longhorn-bulk` /
`longhorn-scratch` → `bulk`, `longhorn-fast` → `fast`. **Two are not:**

| class | replicas | locality | binding | consumers | reach |
|---|---|---|---|---|---|
| `longhorn-local-xfs` | 1 | `strict-local` | WaitForFirstConsumer | Garage's 6 PVCs (3 zones × data+meta) | any schedulable disk **on whichever node its consumer lands on** |
| `longhorn-static` | 2 (the global `default-replica-count`) | — | **Immediate** | **none** — 0 PVCs, 0 PVs | **any schedulable disk in the fleet** |

**1. It does not gate registering the new disks.** Step 1 above called it a blocker on "any
Longhorn disk existing on `nx-01`". It is not, for either class. `longhorn-local-xfs` is
`strict-local` and its only consumer is the Garage StatefulSet, whose pods are zone-pinned; `nx-01`
is tainted `homelab.io/ephemeral=true:NoSchedule` and no Garage pod tolerates it, so a `bulk` disk
on `nx-01` (or `hp-01`) is unreachable by this class — *no consumer of it can schedule there*.
`longhorn-static` places nothing because nothing uses it. **Register the disks; the fix below is a
belt, not a gate.**

**2. The live exposure is one disk on one node.** The class's documented fence is *"one disk per
zone node"* (`tofu/longhorn.tf`), and that premise is **false today**: wk-metal-04 has three
Longhorn disks and m70s has two. Per zone node —

| zone node | candidates | verdict |
|---|---|---|
| wk-metal-01 | `mx500` only | no choice |
| wk-metal-04 | `intel0`, `intel1` (both `bulk`); `sata500` unschedulable | two candidates, both acceptable |
| **m70s** | `nvme` (`std`, shared with Talos + the container image store, 100 G reserved) and `pm961` (the zone's **dedicated** spindle) | **two candidates, one wrong** |

**3. The record overstated the evidence — and the truth is the better argument.** Step 1 and the
`nx-01`/`nx-02` requirement row both assert *"a volume already landed on the wrong disk on m70s for
exactly this reason (§2026-09-21)"*. **§2026-09-21 records no such event.** It records the
hypothetical (*"a CNPG volume **could** land on the PM961"*) and the decision to coin a second
class, `longhorn-local-std`, rather than reuse the selector-less one. What the record *does* show is
**two deliberate hand-mitigations and zero misplacements**:

- **2026-09-12** (§the zone-rotation table, third run): the rotation onto `pm961` was executed *"with
  the node's OTHER Longhorn disk temporarily `allowScheduling=false`, so the re-cut claims could
  only land on the new spindle."* The hazard was real enough to fence by hand, in the recipe.
- **2026-09-21**: an entire second StorageClass coined to keep the `std` fence true.

Two mitigations that a human has to remember is a stronger case for a mechanism than an incident
would be. The false claim is corrected in both places by this edit.

⚠ **Overtaken (live read 2026-10-31): the misplacement has since happened.** garage-1's data and
meta volumes sit on m70s `nvme` (std, the shared Micron) and `pm961` is empty (§Current shape;
the 2026-10-29 ceilings table above already read it). **When and how (replica CRs, read 2026-12-08):**
Longhorn created a new replica for both volumes on `nvme` at 2026-10-13T06:10:32Z — the minute m70s's
switch port wedged and the node went dark for ~6 min (TICK-LOG 2026-10-13) — and they went healthy at
06:20Z (meta) and 06:38Z (data), a full local copy; the copies on `pm961` were then removed. The trigger
is inferred from the matching minute (October's Longhorn logs are gone). The disk choice follows from
the settings: the class has no `diskSelector`, so both m70s disks were eligible, and
`replica-disk-soft-anti-affinity` prefers a disk the volume has no replica on. Nothing fences it from
flipping again on the next replica replacement. (Fenced 2026-12-08 — §2026-12-08/09.)

**4. The fix is known, and its cost is now known too.** ADR-089 already records the pattern: a
`diskSelector` on a StorageClass *"turned out to apply only to PVCs created after it (14 legacy
volumes had an empty `diskSelector`) — backfilled"*. So the volume CR carries its own selector and
live volumes are patchable; no data moves. The shape would be: tag the three zone disks (`mx500` →
`[bulk, garage]`, `intel1` → `[bulk, garage]`, `pm961` → `[garage]` — a disk may carry several tags,
so no tier changes hands), backfill the six volume CRs, then put `diskSelector: garage` on the
class. It would retire the by-hand `allowScheduling=false` step from
[`garage.md`](garage.md) §step 8.

⚠ **Two reasons it is not done here, both for the operator.** It **coins a name** (`garage`), which
needs a [glossary](glossary.md) row in its coining commit (FU-163) — and while the 2026-09-24 ruling
admits exactly this case (*a tag is for a disk you want to EXCLUDE from something*: keep the zones
off m70s's shared `std` disk), one tag across three disks is still a name, not a no-op. And
`kubernetes_storage_class.parameters` is **immutable**, so the tofu change is a *replace* of a class
with six bound PVs — safe in principle (an SC is consulted only at provisioning) but a live apply
that wants a window, on the main root, i.e. through the box.

**Re-run for `wk-04`, 2026-09-24**, because the Requirements row demands this check *before* a
first Longhorn disk lands on an nx node and wk-04 is untainted (so the nx-01 argument above — "no
Garage pod tolerates the taint" — does not carry over). Result: **still not a gate.**
`longhorn-local-xfs` is fenced by its consumer's **required** node affinity, read live — the Garage
StatefulSet pins `topology.kubernetes.io/zone In [wk-metal-01, wk-metal-04, m70s]` (since 2026-12-09:
`[wk-metal-04, m70s]`, or `proxmox` with the `homelab.io/garage-disk` label), and wk-04's zone
is `nx-02`, so a zone volume cannot be scheduled there at all. `longhorn-local-std` selects `std`;
wk-04's disk is `bulk`. `longhorn-static` still has zero consumers fleet-wide. The fence for
`longhorn-local-xfs` is therefore the one `tofu/longhorn.tf` claims it is — *"the consumer's node
affinity"* — and here it holds, unlike the within-node case on m70s.

**`longhorn-static` needs no fix and cannot have one.** It is created by longhorn-manager from the
`default-longhorn-static-storage-class` setting, so deleting it is futile — it returns. It has no
consumers, nothing in this repo names it, and the only way to reach it is to write it into a
manifest by hand. Left as-is, recorded here so the next audit does not re-derive it.

### ⚠ Operator ruling, 2026-09-24 (later the same day) — ONE tier, not a tier per drive

The step list above leans toward reusing `fast` or coining a `scratch` tag. **The operator ruled
against tier proliferation**: *"I dont want to have a storageclass and tier name per each nvme drive
I happen to have."* What that changes:

- **`registry2` is a `bulk` workload, not a new tier.** The spike already says bulk's definition
  ("rebuildable, degradation on wipe acceptable") *matches this store's profile exactly*, and the
  store needs ≥2 replicas because replica-1 was ruled out on availability grounds (rebuilding it
  needs ghcr, the thing ADR-121 exists to be independent of). `longhorn-bulk` is replica-2. The
  spike raised **two** objections against `bulk`, and both are answered — the first by hardware, the
  second below:
  - **capacity** — the two WD SN530s fitted 2026-09-24 (hp-01 x16, nx-02 x8) ARE that capacity.
  - **"wipe-on-PXE laptops"** — a PXE reinstall wipes a metal node's disks, and this plan puts bulk
    disks on two *more* PXE nodes (hp-01, nx-01). It is answered by replica-2 plus node count, not
    waved away: a single wipe costs one replica and Longhorn rebuilds from the other, which is what
    the second replica is *for*. The failure that would actually lose the store is both replicas
    gone — i.e. `replica-soft-anti-affinity=true` having silently CO-LOCATED them, the same trap
    §"the std tier has no third zone" names. **Consolidation makes that strictly less likely, not
    more**: `bulk` today is 3 disks on **2** nodes (wk-metal-01, wk-metal-04) — the very shape the
    ledger flags as dangerous for `std` — and becomes 5 disks on **4** (+ hp-01, + nx-01). The
    discipline is **drain first**: evict the node's Longhorn replicas and let them rebuild
    elsewhere *before* the wipe ([`runbook.md`](runbook.md) §"Retire a node" step 1 "Storage out
    first"; [`provisioning.md`](provisioning.md) already carries it on the wk-metal-01 row — *"a
    wipe destroys bulk replicas; drain first"*). ⚠ **Do NOT reach for
    `replica-replenishment-wait-interval` here** — **FU-285** measured it NOT to prevent
    co-location when a *disk* goes away (2026-09-23, wk-metal-04, with the interval raised
    600 → 28800 s), because a replica on a MISSING DISK takes a different path from one on a DOWN
    NODE. The timer governs the down-node case (which is why it was the right knob for the
    2026-09-24 hp-01 *insertion* window); the wipe case is the missing-disk one, and FU-285 is open
    precisely because the knob that governs it has not been named yet. Check placement per volume
    afterwards either way.
- **Consolidating fixes the over-commitment outright.** `bulk` today is **1009 G allocatable /
  923 G committed (91.5 %, `intel0` at 105 % of its own size)**. Corrected 2026-09-24 against live
  hardware, because the first version of this line counted drives that are not cluster storage:

  | | allocatable | committed | |
  |---|---|---|---|
  | today | 1009 G | 923 G | **91.5 %** |
  | **+ hp-01's SN530 (256 G, fitted and visible — done in this change)** | **~1247 G** | 923 G | **74 %** |
  | + nx-02's SN530, **PCIe-passed-through to wk-04** (wired 2026-09-24) | ~1485 G | 923 G | 62 % |

  ⚠ **nx-02 is a hypervisor, not a cluster member**, so its SN530 reaches the cluster only through
  `wk-04`. **Not as a thin-pool LV** — that is the third sum this document tracks, and the
  2026-08-24 meta-wipe is what it costs — but by **PCIe passthrough** (`0000:82:00.0`, alone in
  IOMMU group 15; VT-d was already enabled, so no BIOS session was needed). Passthrough also keeps
  the guest's `nvme-eui.*` by-id identical to the host's and leaves SMART readable to the
  in-cluster exporter (FU-284); a thin-pool LV or a raw-block `-scsiN` passthrough does neither.
  Read live before wiring: the SN530 was raw — no PV, no holders — and `nvme-thin` is the OTHER
  NVMe, the Micron 2200S, untouched.
  The 91.5 % objection dissolves at **74 %** with hp-01's drive alone; the 61 % figure this section
  first carried assumed both, and nx-01's drive besides.
- ~~**`nx-01`'s freed 7600p joins `bulk` too**~~ — **SUPERSEDED the same day, see the block below.**
  **A tag is only warranted for a disk you want to EXCLUDE from something** — which turns out to be
  exactly the case on nx-01.
- **Demote by measurement, not in advance.** The one real risk is shape, not profile: `longhorn-bulk`
  is replica-2 and **a write waits for the slowest replica** (§2026-09-05). The drives differ on the
  axis that matters — sustained sequential over a 200 GiB span: 7600p **298 MiB/s mean / 226 MiB/s
  floor, no cliff**; SN530 **138–163 mean but an 8–68 MiB/s floor** past its SLC cache; MX500 is SATA.
  Whether that binds is unknown and **phase 1 of FU-280 is the measurement**: a 10.6 GB push at the
  SN530's mean is ~78 s, inside the 180 s that exhausted the cache in the bench, and the real
  end-to-end LAN push measured **3.4 MB/s** — far below even its floor. If it does bind, the escape
  hatch already exists and is already named: **`slow-bulk`**, which is exactly how the Kingston SA400
  got there — demoted *after* measurement, never before.

### ⚠ Amendment, 2026-09-24 (operator) — nx-01 takes `fast`, not `bulk`

The ruling above sent nx-01's freed 7600p into `bulk` so `longhorn-scratch` would reach it
unchanged. **That does not survive contact with nx-01's role fence**, and the operator ruled
option 1 below the same day. `bulk` has **two readers with opposite intents**:

| class | replicas | locality | selector | holds | wanted on nx-01? |
|---|---|---|---|---|---|
| `longhorn-scratch` | 1 | `best-effort` | `bulk` | throwaway ride scratch | **yes** |
| `longhorn-bulk` | 2 | `disabled` | `bulk` | the registry mirrors (~537 G), FU-280's store | **no** |

Longhorn's `diskSelector` is **inclusive-AND with no negation**, so one tag cannot express both:
tagging nx-01's disk `bulk` buys ride scratch *and silently makes the RIDE/ARC box a service
replica host* — against its own declared fence (*"ride-local scratch only, never `std` or a
service"*, `machines.yaml` and §Requirements' nx row).

**The resolution coins nothing: nx-01's 7600p is tagged `fast`.** `longhorn-fast` already
exists (replica-1, `strict-local`), has been **homeless since the Optane pair left with thinkcentre
on 2026-09-12** (FU-234), and FU-159's operator ruling already scopes it to precisely this —
*"SCRATCH for disk-write-heavy pods (CI builds and the like) … NEVER load-bearing data/metadata"*.
So the ruling's substance holds — **no new tier, no coined name** — and only its mechanism changed.
What it buys:

- nx-01 gets **local** ride scratch. It is the fleet's biggest ride box (40 threads, 64 GB) and has
  been taking its scratch over the network, because `longhorn-scratch` selects `bulk` and
  `best-effort` locality cannot help a node outside the tier.
- **nx-01 stays service-free by construction**, not by promise — the tag *is* the fence.
- The `fast` tier stops being homeless, so a `longhorn-fast` PVC stops hanging Pending (half of
  FU-234).
- The chassis-sharing question stays parked correctly: the only class reaching nx-01 is
  **replica-1**, and zone anti-affinity is meaningless for a single replica, so the deferred
  collapse of the nx zone names (operator, 2026-09-23) keeps its original trigger — a *replicated*
  volume landing on either node.

**What stays open** is the still-unresolved half of step 4: `longhorn-scratch` (best-effort,
`bulk`) and `longhorn-fast` (strict-local, `fast`) are **one replica-1 scratch class too many**, and
keeping both is how a consumer picks the wrong one. Retiring one is a separate change — it wants a
consumer migration, not a tag.

**`bulk` still gains hp-01's SN530** (always-on, untainted), which is the capacity half and is
unaffected by any of this. FU-280's store sits on `longhorn-bulk` across `mx500`/`intel0`/`intel1`/
`sn530` — **4 disks on 3 nodes**, better anti-affinity than today's 3 on 2, and it never needed
nx-01. (2026-12-08: `intel1` is `garage`-only and `intel0` went to pve, so `bulk` is `mx500` + `sn530`.)

**Also true and not a tier decision:** `bulk`-tagged disks today carry garage-0 and garage-2's
data+meta volumes, which are `longhorn-local-xfs` — **selector-less**, so they landed there only
because they are node-pinned to those nodes. Nobody chose that. It is the same selector-less hole the
plan lists as its blocker, which makes that audit a live cleanup rather than hygiene. Fenced 2026-12-08 (#4228): the six Garage
volumes carry `diskSelector: [garage]`; the class-level selector is still open (§2026-12-08/09).

### ⚠ Amendment, 2026-12-25 (operator) — scratch gets its own tag, `fast` is retired

**Applied 2026-12-25 19:56Z** (FU-234, closed).

Three months on, the 2026-09-24 resolution had not worked: `longhorn-fast` never had a claim, the
launcher still asked for `longhorn-scratch` (selector `bulk`), and nx-01 has no `bulk` disk. Read
live on 2026-12-25: all 49 docker rides of the past 7 days ran on nx-01, with their scratch on
other nodes' `bulk` disks over the network, and nx-01's 7600p held nothing. The operator's
reading: `fast` is a per-node optimisation, not a tier, and scratch-on-`bulk` was a stopgap.

**`longhorn-scratch` selects `scratch`.** A Longhorn disk carries several tags and a class matches
any disk that has its own, so the fence no longer needs a second class:

| disk | tags | why |
|---|---|---|
| nx-01 `intel7600p` | `scratch` | local ride scratch; still no replica-2 class can reach the node |
| wk-metal-01 `mx500` | `bulk`, `scratch` | a kata node with a disk: its rides stay local |
| hp-01 `sn530`, wk-04 `sn530` | `bulk` | not kata nodes — they held ride scratch only because `bulk` included them |

This reverses "coin no tag" above (the [glossary](glossary.md) row is in the coining change) and
ends the two-classes question of step 4: `longhorn-fast` and the `fast` tag are gone. Ride scratch
on nx-01 no longer draws on the registry mirrors' budget (the 2026-07-25 collision). On
wk-metal-01 it still does: `mx500` carries both tags, so scratch and replica-2 volumes share that
disk, and it is the only scratch disk left while nx-01 is down. A kata node without a `scratch`
disk (wk-metal-02/-03/-04) gets its scratch from another node's, as before.

**Sizing (read live 2026-12-25).** Longhorn schedules up to 200 % of a disk's size less its
reservation and refuses new replicas under 25 % free:

| disk | size | scheduled now | room to schedule | 20Gi volumes |
|---|---|---|---|---|
| nx-01 `intel7600p` | 255 GB | 0 | 510 GB | 23 |
| wk-metal-01 `mx500` | 497 GB (107 GB reserved) | 442 GB (the `bulk` volumes) | 338 GB | 15 |

So 38 volumes (≈ 760Gi) can be scheduled against 540Gi of grants (240Gi platform + 3 × 100Gi).
**It does not fit if the volumes fill**: above the 25 % floor nx-01 holds ~178 GiB (8 full
volumes) and `mx500` ~90 GiB of its present free space, less than the old four-disk shape's
420 GiB. That is accepted: the volumes are thin, the most `longhorn-scratch` claims alive at once in
the last 30 days was 3, and the worst ever observed was 9 (2026-07-25). With nx-01 down, `mx500`
alone takes 15, on a fleet that then fits only a few rides by memory. `LonghornDiskFillingUp`
watches the physical side.

**Rollout order matters:** `scripts/longhorn-tag-disks.sh` first, then the tofu apply — the class's
selector is immutable, so tofu replaces it, and with no `scratch` disk every ride PVC faults.

**Not done here:** the AgentStack claim's `storage.fast` key and its ResourceQuota line stay as
inert leftovers (claims in other repos set the key). The writes that load nx-01's BC711 — runner
work directories and ride workspaces, on EPHEMERAL — do not move with this; only the dind layer
store does.

### The fleet rule this is really about

Not "two drives per ride box" but **images and Longhorn never share a spindle on a box that runs
rides**. `wk-metal-04` already satisfies it; `nx-01` does after 2026-09-24; `wk-metal-01` *cannot*
(no expansion); it ran no rides 2026-09-16 → 2026-12-09, and since the operator put it back in the
kata pool on 2026-12-09 it is the one standing exception to this rule (`machines.yaml`).

**`wk-metal-03` is the open case** (operator, 2026-09-24): it is the last laptop worker and moves
**off the ride tier as more machines arrive**. Until then it either splits its single disk — giving
up image-store headroom to do it — or accepts remote scratch. Remote is the honest default: a
laptop with one M.2 cannot satisfy the rule, which is an argument for rides not living on laptops
rather than for buying more drives.

## Build

- **The ledger itself — BUILT 2026-08-02 (FU-093a)**: `devbox run storage-ledger`
  (`scripts/storage-ledger-check.sh`) sums every `max_size` across the LIVE
  `workspaces.tf.upbound.io` set (cluster-sourced — covers all repos' claims with no cross-repo
  checkout) against the garage data PVC capacity. >80% warns, >100% exits 1 (the iac-lane
  "mechanical" predicate refusal). Per-tier, because per-repo accounting is what allowed the
  double-book. **First run found the tier LIVE-OVERCOMMITTED: 181Gi committed / 150Gi capacity
  (121%)** — biggest lines: ert-snapshots 90, loki 40, agent-transcripts 20. **Reconciled
  2026-08-03** (operator decision: right-size the oversized caps, no PVC grow): loki 40→8Gi
  (698MiB actual at 30-day retention) and agent-transcripts 20→5Gi (448MiB actual) → **134Gi/150
  (89%)**. ert-snapshots keeps 90Gi — its 2×42GB snapshot pairs need ~78GiB, the one cap that was
  honest. The tier sits in the >80% WARN band deliberately: the next claim is a capacity
  decision, not a rubber stamp. **135Gi/150 (90%) since 2026-08-04** — `tofu-state` took 1Gi
  ([`tofu-state.md`](tofu-state.md)); it was sized against the actual 1.4MB main-root state
  precisely because the tier has no room for a round-number guess.
- **Guest fstrim — BUILT 2026-08-25** (`argocd/resources/node-fstrim/`, FU-093's "periodic trim").
  A CronJob per pool VM (`zone: proxmox`; daily, **twice daily since 2026-09-04** — the fourth
  fill happened 19 h after a run), staggered, privileged, `/var` hostPath'd; the
  runbook recipe made a schedule. It pushes `node_fstrim_bytes_trimmed` / `_success` /
  `_last_run_timestamp` per node, and `NodeFstrimFailed` + `NodeFstrimStale` alert on the belt —
  because the historical failure was not a trim that broke, it was a reclaim path with no owner.
  ⚠ What this does NOT do: watch the pool — that is the pool meter below (built 2026-09-04, after
  the fourth fill); these alerts prove the mechanism runs, the meter says whether it suffices.
  ⚠ **One metal member since 2026-11-23: nx-01's EPHEMERAL** (BC711) — not pool reclaim but write
  latency: untrimmed for 44 days under ARC churn it hit flash-GC steady state (`NodeDiskIOSaturation`
  daily, ~1 s writes); one trim restored it. Evidence + scope rule: the `fstrim.yaml` header.
  ⚠ Nor does it reach **ci-runner-01** — same pool, not a k8s node; it is an ordinary Linux guest
  and its own `fstrim.timer` is the cover. Unverified, and worth a look.
- **Second layer — in-volume reclaim, BUILT 2026-10-30** (FU-093 (a)): the weekly Longhorn
  `filesystem-trim` RecurringJob (`argocd/resources/longhorn-backup/filesystem-trim.yaml`, every
  volume) + `removeSnapshotsDuringFilesystemTrim` (`tofu/longhorn.tf`). A node-level fstrim cannot
  reclaim space *inside* a replica's sparse file, and a removed snapshot parented on volume-head is
  never coalesced without the setting — mirror-ghcr-data's 133G one (10-13) took wk-04/`sn530`
  past 90 %.
- **pve thin-pool metering — BUILT 2026-09-04** (FU-093's blocking act after the
  [fourth fill](incidents/2026-09-03-pve-thin-pool-fourth-fill-prepull.md)). Debian's packaged
  node_exporter on the hypervisor plus a one-minute systemd timer feeding its textfile collector
  (`ansible/pve-node-exporter.yml`, idempotent; re-run after a pve reinstall): `lvs` → the pool's
  `data%`/`metadata%`/size, every thin LV's promise + allocation (the overcommit sum, live), `vgs`
  → VG free extents (what autoextend could consume — 28 MB), and `qm status --verbose` → each
  guest's `qmpstatus` (`io-error` = paused on a failed write, the 09-03 signature). Scraped as a
  static LAN target (`argocd/resources/pve-metrics/`, job `pve-node`) with six belts:
  `PveThinPoolFillingUp` (>80 %, warning), `PveThinPoolAlmostFull` (>90 %, critical),
  `PveThinPoolMetadataHigh`, `PveVmIoError` (critical), and the meter's own liveness
  (`PveMetricsStale` on the textfile mtime, `PveMetricsAbsent`) — promtool-fixtured. Chosen over
  an in-cluster Proxmox-API exporter: no credential to mint/store/rotate (the tofu token's role
  cannot create users anyway), and the host's NVMe/memory series come free. The same series gates
  the runner-image pre-puller's pool-VM pulls at 75 % (FU-208). ⚠ Shared fate stands: at 100 %
  Prometheus is down with the pool — the belt is for the approach, so the 80 % warning is the
  load-bearing one.
- **Garage metering — BUILT 2026-08-25/26** (homelab#934 → #965, `3d5fa082`): the chart flags
  flipped (`monitoring.metrics.enabled` + `serviceMonitor.enabled` in
  `argocd/platform/garage.yaml`), so the already-running exporter's 48 families are scraped, and
  `argocd/resources/garage-alerts/prometheusrule.yaml` ships the two belts this section asked
  for — **`GarageDiskFillingUp`** (`garage_local_disk_avail/total < 0.2`, the usage half) and
  **`GarageTableEmpty`** (`table_size == 0` — the direct detector for the
  [2026-08-24 wipe class](incidents/2026-08-24-pve-thin-pool-garage-meta-wipe.md)), plus
  `GarageAdminMetricsAbsent` as the scrape-coverage belt, promtool-fixtured. ⚠ Shared-fate
  caveat stands: on the day, Prometheus was dark while the wipe happened — the belt is for the
  NEXT one. Defect tail riding the loop: #977/#978 (+ their #1015/#1016 sprouts).
- **Disk HEALTH metering — BUILT 2026-09-23 (FU-284)**, and until that day nothing in the fleet
  watched a drive's media at all. Every meter above counts BYTES; none of them can see the disk
  underneath degrading. Two of this repo's expensive storage episodes were exactly that blind spot:
  wk-metal-04's SA400 on a degraded 3.0-of-6.0 Gb/s link with 1,867 interface CRC errors
  (§2026-09-05 — found by hand, after ~5.8 h of an ERT parse had already been spent on it) and
  thinkcentre's flapping NIC cable before it. **What runs:** a privileged `smartctl_exporter`
  DaemonSet on every Talos node (`argocd/resources/smartctl-exporter/`, image pinned by digest),
  and the SAME metric names from a 15-minute textfile collector on the two hypervisors
  (`ansible/roles/pve-node-exporter/files/smart-textfile-metrics.py`) — one rule group covers both
  via `job=~"smartctl-exporter|pve-node"`. **The design call:** this fleet buys used drives with
  disclosed defects (the S4510 lot's retired blocks), so the defect belts read
  `max_over_time − min_over_time` over a window, never an absolute threshold — a standing non-zero
  count is normal here and only GROWTH is a signal. That also discharges the buying discipline's
  standing "compare SMART before/after" as a belt instead of an intention. Nine alerts,
  promtool-fixtured, including the meter's own per-half liveness. ⚠ **Not covered: NVMe PCIe lane
  width.** `smartctl_device_interface_speed` is SATA-only, which is why two x1-wired M.2 adapters
  sat unnoticed in the NX boxes; it is a fit-time property and the check is in
  [`runbook.md`](runbook.md) §Reading a fleet disk's identity and health — FU-284's residual.
  **2026-09-24 made both halves of that residual concrete.** (a) The lane-width gap cost eight
  days: nx-01's 7600p and nx-02's Micron 2200S both ran x1 of x4 on mis-wired adapters. A hand
  `LnkSta` read found them and they were fixed the same day; nothing in the belt could have said so.
  (b) **`DiskMediaErrorsGrowing` is silently BLIND on one drive.** nx-01's SK hynix BC711 reports a
  misparsed 128-bit `media_errors` of 1.388e26. `critical_warning` 0, `available_spare` 100 % and
  `percentage_used` 0 % prove it is a parse artifact, not a defect. It does not false-fire, because the
  value is constant (max − min = 0). But float64's ULP at that magnitude is 2^34 ≈ 1.7e10, so a genuine +1 on
  that drive rounds away and can never trip the alert.
  **2026-12-12 — the blindness is now a belt (leg (a) closed).** A host-side raw read was rejected:
  nx-01 is a Talos node with no host shell, so it would mean a second collector in the DaemonSet for
  one drive, and the float is lost at ingestion either way. A fleet survey (every `smartctl_device_*`
  series, both jobs, max over 30 d) found exactly ONE value at or above 2^53 — this one. The packed
  vendor raws (`Temperature_Celsius` raw ~1e11 on eight SATA drives, nx-01's SU630
  `Unknown_Attribute`/`Media_Wearout_Indicator`) are implausible as readings but below 2^53 and read by
  no belt; every belt-read field was in range (spare ≤ 100, wear ≤ 56 %, critical_warning 0, defect
  raws ≤ 100). The boundary is the float format's, not a guess about what a drive can count: at 2^53
  the next integer is unrepresentable. So each growth belt (`DiskMediaErrorsGrowing`,
  `DiskDefectsGrowing`, `DiskCrcErrorsGrowing`) now drops a counter at or above 2^53 (an `unless`),
  and the record `disk:health_counter_unrepresentable` lists exactly those — every counter is either
  watched or listed. The list is the disks live page's `DISK-HEALTH-SIGHTED` row (requirement: empty;
  next step written on the page); `DiskHealthCounterUnrepresentable` (warning, `triage: dig`) fires
  only for the first 3 days of a NEW listing, so the standing BC711 lives on the page instead of
  repeating every 3 h. Replay on 2026-12-12: the record lists nx-01 nvme1 `media_errors` and nothing
  else; the alert fires on nothing (the BC711 predates the 3–10-days-ago window). Fixture:
  `disk-health.promtool-test`, the growth-belts'-blindness group.
  **2026-12-28 — the belts follow a drive by its serial (#5614).** On 2026-12-27 a reboot gave four
  drives on two nodes other device names, and every windowed read was keyed `(job, node, device)`:

  | node | serial | model | name before → after | `percentage_used` | `media_errors` |
  |---|---|---|---|---|---|
  | nx-01 | `CYA5N060310805K39` | SK hynix BC711 | `nvme1` → `nvme0` | 14 → 15 (12-23 19:50Z) → 16 (12-26 22:55Z) | 1.3880547726167931e+26 |
  | nx-01 | `BTHH82940HA4256B` | Intel 7600p | `nvme0` → `nvme1` | 4 | 0 |
  | m70s | `21052D0C4364` | Micron MTFDHBA512TDV | `nvme1` → `nvme0` | 9 | — |
  | m70s | `S35ENX0J522440` | Samsung MZVLW256HEHP | `nvme0` → `nvme1` | 3 | — |

  nx-01 was not scraped from 00:51Z to 07:51Z; m70s changed names between 00:00Z and 01:00Z with no
  such gap. **What fired falsely:** `DiskHealthCounterUnrepresentable` (the standing BC711 value read
  as a new listing), `DiskWearRateHigh` pending on nx-01 `nvme0` (two drives read as a 12-point gain),
  four `live/disks.md` rows under the 180 d wear target, and the two nx-01 drives' written-per-day
  exchanged. **What they key on now:** every read across hours or days joins each sample to the
  `smartctl_device` row of the same scrape and stitches by `(job, node, serial_number)`; a drive with
  no serial keeps its device name, and the [15m] reads are unchanged. This also ends the accepted
  one-off `DiskDefectsGrowing` on a drive replaced in the same slot.
- **Longhorn metering — BUILT 2026-08-04** (`02cf8bb`,
  `argocd/resources/longhorn-alerts/prometheusrule.yaml`). Both sums, as specified:
  `LonghornDiskFillingUp`/`LonghornDiskAlmostFull` on physical bytes (85%/93%) and
  `LonghornNodeOverProvisioned` on the provisioning sum (>150%). ⚠ Metric-shape compromise
  recorded there: Longhorn exports `scheduled` only **per node**, not per disk, so the
  provisioning rule is node-scoped — exact for the one-disk nodes, pessimistic for the
  multi-disk ones (hp-01's three std disks and m70s's std + Garage spindle each sum together;
  it was thinkcentre's std disk + its two Optanes until 2026-09-12).
- **Longhorn disk-health belt — BUILT 2026-10-24** (`LonghornDiskNotReady` in
  `argocd/resources/longhorn-alerts/prometheusrule.yaml`, fixture `disk-not-ready.promtool-test`):
  `longhorn_disk_status{condition="ready"} == 0` for 1 h. Every byte/provision row above and the
  SMART belts were blind to wk-metal-04's `intel0` going Ready=False/NoDiskInfo on 2026-10-20
  (nvme `Identify namespace failed (-5)`, SMART still "passed") — four silent days. A disk whose
  series is absent (node/manager down) is out of its scope.
- **Longhorn engine-move belt — BUILT 2026-10-11** (`argocd/resources/longhorn-alerts/engine-move.yaml`,
  FU-301 S9). Operator ruling 2026-10-11: the progress and outcome of a box-run engine move are read
  from CLUSTER truth, never from the management box's own metrics (the box can be mistaken about
  itself, and a box gone for a day must leave belts that still work). Two kube-state-metrics
  customResourceState series — `kube_longhorn_engineimage_ref_count` (EngineImage `refCount`, engines +
  replicas; 160 at 42 volumes) and `kube_longhorn_volume_engine_info` (per-volume `currentImage` /
  `spec.image` / robustness / state / replicas) — feed `LonghornVolumesOnOldEngine` (volumes still off
  the manager's engine tag 2 h after the chart ran it) and `LonghornEngineMoveStalled` (two images in
  use and the old one's refCount flat for 1 h — the box's per-move bound), plus the recording rules
  `longhorn:volumes_off_default_engine:count` and `longhorn:engine_images_in_use:count`. Longhorn's own
  exporter has no image label on `longhorn_volume_*`, which is why the CRs are the source. The move
  mechanism itself: [`management-box.md`](management-box.md) §Helm release applies, item 4.
- **The quota half of ADR-089 — ARMED 2026-08-07, and it had never been armed before.** The XRD
  carried `spec.repos[].storage` from day one, no claim in any stack ever set it, so the
  Composition's `{{- if $r.storage }}` never fired and `kubectl get resourcequota -A` returned
  **nothing, cluster-wide**. The "over-cap PVC fails fast at CREATE with a legible error instead
  of wedging unschedulable" promise was therefore decorative for the whole life of the ADR — and
  the unbounded version is exactly what produced the 2026-07-25 scratch exhaustion in the list
  above. Now set: platform repos in `agents/fixer/openrouter-operator/agentstack.yaml`; the three
  docker-mode repos (`sleep-tracking`, `oracle-fleet`, `circles`) via their own IaC repos, at
  `scratch: 60Gi` = 20Gi × 3 concurrent rides — **raised to 100Gi = 5 rides on 2026-09-04**
  (oracle-iac#563, sleep-iac#85, circles-iac#78; homelab#1321): a Completed ride keeps its 20Gi
  for 30–60 min until the scan janitor's grace (FU-116) releases it, so ×3 was a per-HOUR cap on
  finished rides, not a concurrency cap. Headroom at the raise: 216 + 237 GiB free on the two
  bulk disks, scratch replica-1. The platform's own namespace followed in 2026-11: `homelab` 40Gi → 100Gi
  (homelab#3563) — its cap was sized for two rides while the scan lets three run, and a finished pod
  kept one of the two volumes for up to 2 h.

## Requirements — what is NEEDED, not what exists (2026-09-04)

The tables above say what the tiers hold and what is charged against them. Nothing said what the
platform *needs* — the operator asked (2026-09-04), and the answer was "nowhere": ROADMAP carries
one line ("Compute HA — 3-node Proxmox cluster, Ceph") and ADR-114 a direction ("cheap boxes with
their own storage"). This section is that register. One row per requirement, sized where the
evidence allows; **need** = a failure has already happened without it, **want** = it buys a known
improvement. Status lives with the pointer (FU/issue), not here.

**This register is the DEMAND side only.** Which box, from which seller, for how much — and the
inventory of what the fleet already owns down to drive models and health — live in the private
`teststuff/hardware` repo on the homelab Forgejo (created 2026-09-07), which mirrors the rows
below as spec envelopes and answers them from the second-hand market. Nothing there is load-bearing
for this document: keep stating the need and its evidence here, and let the supply side shop.

| requirement | size | why (evidence) | class | pointer |
|---|---|---|---|---|
| **pve thin pool honest** — promised ≤ pool, or the pool grows | today **488 GB promised on a 353.84 GB pool** (`lvs`: <353.84g after the 09-03 +1 GB extend) (wk-02 240, ci-runner-01 80, wk-01 80, cp-01 40, wk-03 40, LXC 8 — 408 only while ci-runner-01 was destroyed, 09-03/04); a second NVMe extends the pool (cheapest — see §hypervisor), a 1 TB NVMe replaces the 500 GB, or wk-02's 240 GB disk leaves the pool | four 100 % fills in a month, the fourth took the control plane down 8 min; twice-daily fstrim + the meter are belts, not capacity | need | FU-093, ADR-114 (new box, not more disks in pve) |
| **scratch for 5 concurrent docker rides per stack** | 100Gi × 3 stacks + 240Gi platform = 540Gi of grants, replica-1 on the two `scratch` disks: 848 GB can be scheduled (38 × 20Gi), ~270 GiB sits above Longhorn's 25 % floor if volumes fill (read 2026-12-25; §Amendment, 2026-12-25 — accepted, 30-day peak 3 claims) | 60Gi wedged the fourth dispatch inside an hour (homelab#1321) | need | #1321 (done 2026-09-04) |
| **a third PHYSICAL zone for Garage rf=3** — **MET 2026-09-07** (`m70s`; all six Garage volumes on `longhorn-local-xfs` across wk-metal-01 / wk-metal-04 / m70s at the time; since 2026-12-09 wk-metal-04 / m70s / wk-02 on pve — §2026-12-08/09) | residual **want** (met 2026-12-08 — garage-1 on the dedicated `pm961`): a *dedicated* data disk in m70s — garage-1 shares the OEM Micron 2300 with Talos + the image store (kubelet imageGC 60/50 is the belt); supply side = the same NVMe lot as the SA400 demote | ADR-114's redundancy story used to end on a VM that pauses when the pool fills; meta rode rf=1 on wk-02 from 08-25 to 09-07 | need → met | FU-137, ADR-114 |
| **Longhorn in-volume reclaim** | ~41 GiB one-off on wk-02 (Prometheus 12, loki 10, garage-meta 8), then the volumes' own churn | node fstrim cannot reach blocks inside replica sparse files; measured 2026-09-04 | want → built 2026-10-30 | §Second layer above |
| **registry mirrors never wipe** | grow the PVC (ghcr 100Gi at ~19 G actual) whenever `RegistryMirrorWipedRepeatedly` fires — never lower the threshold | a wipe costs a day of slow builds (homelab#116) | want | §mirrors above |
| **image store off the Longhorn bulk partition on the kata laptops** | a second partition or disk per laptop, or kubelet imageGC below the Longhorn reserve | <25 % free on the shared partition = no scratch PVC = every docker ride wedged (2026-09-01) | want | PR#1193's floor alert is the belt |
| **a Garage zone node's envelope** (the register had no row; measured 2026-09-10, garage.md §Target architecture) | ≥ 4 threads at desktop-class clocks (the chain is serial: clock and IPC over core count — m70s's 2C/4T @ 4.0 GHz returns a PUT in 0.68 s, the 4-core 3.4 GHz Ivy Bridge 0.66 s, the 2C ULV X240 1.99 s); **≈ 2 cores free at peak** for Garage (0.8) + the Longhorn engine (up to 1.1) + kernel; **16 GB** so the compacted LMDB (5–6 GB, up to 24 GB before rotation) sits in page cache (X240 at 8 GB: 200–1,800 major faults/s; m70s at 16 GB: 50); DRAM NVMe; **no rides on the node** | both stall episodes (09-08 SA400 windows, 09-10 08:25Z release on wk-metal-01: node 9 % idle, every endpoint p99 28–100 s, quorum races lost) were a ride sharing the zone node; the X240 zone paces GC, resync and PutObject for the whole cluster (mean 1.99 s vs 0.66 s) | need | FU-137 (the garage-2 move), the fleet-role assignment, now durable in `ROADMAP.md` §Hardware strategy: SFFs = std + Garage zones, laptops = control planes |
| **a RIDE/ARC box** — the "gaming PC" of the fleet-role assignment | desktop-class, tainted, own SSD carrying **no Longhorn replica**, **VT-x** (kata) and **AVX2** (Bun/opencode rides exclude `wk-metal-04` and `m70s` today). Sizing is **extrapolated, not measured**: an ARC runner requests ~2.5 Gi (FU-218) and a kata ride ~5 Gi ([`spikes/ride-latency-breakdown.md`](spikes/ride-latency-breakdown.md)), so ~32 GB would hold ~6 concurrent with headroom, and ≥ 6 fast cores follows the register's "per-core speed sets finish time" (pytest is serial; the IDP Maven/Spring suites are per-core-bound) — **the first IDP CI job's CPU-seconds and peak RSS are what would size this properly** | live labels 2026-09-12: ARC hosts **5**, kata-capable **2**; promoting `wk-metal-02`/`-03` to control planes takes those to **3** and **1**, and to **1** and **0** if this register's own zone-node row (no rides on a Garage zone node) is honoured — `wk-metal-01`/`-04` are two of the three zones, so that row is *already* violated today. ⚠ Cheaper lever first, from the same 2026-09-09 sitting: cilium-agent Burstable (~1.3 cores/node of request tax) before any purchase | **want** — becomes a **need** the day the promotion lands (this register's classes: need = a failure has already happened) | ROADMAP §Hardware strategy; FU-218, FU-235, FU-093 |
| **`nx-01` and `nx-02` are ONE failure domain, not two** | they are the two nodes of a single NX-6035-G5 2U twin: shared backplane, shared 1+1 PSUs. Both carry `topology.kubernetes.io/zone` labels of their own (`nx-01`, `nx-02`) because they are separate machines for scheduling, and both are declared storage-free, so nothing is misplaced today. ~~**The rule: before any Longhorn replica or Garage zone is placed on either, collapse the two to ONE zone name**~~ — **DEFERRED by operator ruling 2026-09-23.** The two nodes ARE two physically separate machines (separate boards, CPUs, RAM) and the operator wants the scheduler to keep seeing them that way: **for some services two replicas inside the chassis may be an acceptable trade, and that is a per-service call to make when it comes up, not a blanket rule to pre-empt.** Until then the fence is **ROLE, not zone name**: `nx-01` is pure metal ephemeral ARC/kata and nothing important lands on it — ride-local scratch only, never `std` or a service. ⚠ What the deferral does NOT cover, and must be checked before the first Longhorn disk lands on either node: **a selector-less StorageClass can place a replica on any disk regardless of intent** (`longhorn-local-xfs` is selector-less by design; nothing has ever been misplaced, but the hazard was fenced by hand twice — §the selector-less audit, 2026-09-24). Role separation is an intent; a diskSelector is a mechanism. The rename cost still scales with what is on the disk: throwaway scratch costs nothing, a registry replica costs a rebuild from its peer | found in review of the wk-04 onboarding, 2026-09-15; deferred 2026-09-23; the chassis facts are the private hardware register's `docs/nx-6035-g5.md` | **deferred** — decide per service at placement time | `machines/machines.yaml` (both rows carry the note) |
| **storage spread equally — no box holds more than one zone's share** | a placement rule, not a purchase: Garage places by capacity and Longhorn by free space, so the fattest box becomes the centre of gravity unless the tier is spread | operator direction 2026-09-09 (the fleet-role sitting); the 2026-09-01 collision and the garage-1-on-the-shared-Micron rotation are both this shape | **need** | ROADMAP §Hardware strategy |
| **`fast` big enough to be the scratch tier** (replica-1) | **MET 2026-09-24**: nx-01's 7600p (238 G) took the tag. The Optane pair (16 GB each, ~13 G usable) is shelved, since no 20Gi ride claim fits one (FU-234) | FU-159 ruling: `fast` = scratch for disk-write-heavy pods, never load-bearing data; it was unused at 1.4 G because nothing fits, which is what made retiring its host node safe | want | FU-234, FU-159 |
| **Prometheus holds 30 days** — the volume sized for 30 days at today's ingest, never a retention cut | live: the 30-day need, the volume, and the grow's cost on each replica disk ([storage page](../argocd/resources/live-pages/pages/storage.md) STOR-PROM-30D-*, `live/storage.md`) | operator rule (keep ~30 days of metrics/logs; a full disk is resized); the size cap binds before `31d` | need | live page; homelab#4034 |
| **Garage room for oracle's planned addition** — two 42 GB zips + every oracle bucket at its declared quota, on every zone (rf=3) | live: per-zone free before/after and the disk under each data volume ([storage page](../argocd/resources/live-pages/pages/storage.md) STOR-GARAGE-*); the addition is a parameter in `storage-ledger.yaml` | operator, 2026-12-06 | need — planned | live page; FU-137 (dedicated zone disks) |

What is NOT a requirement: total bytes. Every tier is 42–68 % physically used; the pressure is
distribution (one thin pool under four VMs, one shared partition per laptop) — the same reading
as the 2026-08-04 history table.

## Consumer

The ledger is not only bookkeeping — it is the **guardrail that defines "mechanical"** for the
infra-fixer lane: a wrapper change is auto-mergeable only if it is schema-valid *and* within the
tier quota ([`agents/iac-lane.md`](agents/iac-lane.md) §rollout matrix). The ledger exists since
2026-08-02 (`devbox run storage-ledger`, §Build); no lane gate invokes it yet — it is run by hand.

Related: oracle-iac#40 closing comment, oracle-iac#95, TICK-LOG §scratch-pool, FU-116 (the PVC
leak that feeds the Longhorn side).

## 2026-09-05 — where a 9-hour Garage write job spends its time (the ERT parse, FU-137 sighting)

Measured over the job's 8 h window (Prometheus: Garage's `api_s3_*`, Longhorn volume latencies,
node_exporter per-write latency), when the operator asked whether "meta on the wrong node" was
the cause:

| | value |
|---|---|
| PutObject calls / avg server time | 248,482 / 220 ms (85 % of all S3 server time) |
| parse pod CPU | 0.39 cores avg — the job WAITS on Garage |
| `data-garage-0` (Longhorn rf=2: wk-metal-01 + wk-metal-04) write latency | **150 ms** per write |
| wk-metal-04 `sda` physical write latency | **185 ms** at 33 % util (HDD-class; wk-metal-01: 7.5 ms) |
| `meta-garage-0` (rf=1 on wk-02, attached from wk-01) write latency | 2.9 ms, ~1,750 write IOPS |

Reading: rf=2 means every data write waits for the SLOWEST replica, and that is wk-metal-04's
disk — the 150 ms term dominates a PUT; the metadata network hop is ~15–25 % on top (the
`NodeMemoryMajorPagesFaults` on wk-01 during the job is LMDB's mmap faulting over Longhorn).
Levers, in order of win: (1) the APP writes ~250k tiny objects — batching them is hours→minutes
on any layout (oracle-fleet#466 is the resume half); (2) **ADR-114** (Garage rf=3 on node-local
XFS, Garage's own 2-of-3 write quorum) takes the slowest node off the critical path — FU-137's
overdue build-out; (3) pinning `garage-0` to wk-02 with meta `dataLocality: best-effort` removes
only the meta hop (~1–1.5 h of a 9 h job). Not done: an interim rf=1 data volume (reopens the
2026-08-24 class). **Answered the same evening (SMART + sysfs read via an ephemeral privileged pod):** the disk
is a KINGSTON SA400S37480G (SATA SSD, 5 % endurance used, health PASSED, not near-full) on a
**degraded SATA link — negotiated 3.0 Gb/s of 6.0, 1,867 interface CRC errors, 23 PhyRdy→PhyNRdy
transitions / COMRESETs lifetime, one logged `ICRC, ABRT` on a WRITE DMA EXT** (wk-metal-01's
link: 6.0 Gb/s, flat 0.6–18 ms). Latency over 7 d alternates ~1 ms ↔ 50–215 ms in lockstep with
write size (NCQ retries after CRC errors stall the queue on large transfers). Same signature as
the thinkcentre NIC-cable precedent. ~~**Remedy = replace the SATA data cable / reseat**~~ —
**DONE 2026-09-06, and it was NOT the constraint. See §2026-09-06 below before acting on this
paragraph.**
Fleet gotcha recorded: Kingston SA400's vendor attribute 231 `SSD_Life_Left` reads 6 while the
standardized `Percentage Used Endurance Indicator` reads 5 % — trust the standardized field.
Also confirmed: Talos never trims ANY node (the fstrim CronJob is pve-VM-only by design).

## 2026-09-06 — the cable was a fault, not the constraint: the SA400 is the bottleneck

The cable was swapped (operator at the box, 12:40–14:00Z window, `scripts/node-maintenance.sh`).
**Link confirmed healthy: 6.0 Gbps, 0 ATA errors since boot** — the §2026-09-05 diagnosis above was
correct about the fault and wrong about the ceiling.

The Longhorn replica rebuild that followed is a clean benchmark of the drive on a healthy link:

| | value |
|---|---|
| rebuild window (`data-garage-0` replica onto wk-metal-04) | **13:25Z → ~15:35Z ≈ 2 h 10 min** |
| sustained write throughput, whole window | **24–32 MB/s, flat** (node_exporter `sda`) |
| write latency / util at the time | **486 ms / 76 %** (source disk 7 ms, NIC 22 %) |
| link it had | 6.0 Gbps = 600 MB/s |

**The arithmetic that settles it:** the drive delivers **under 5 % of its healthy link** — and under
10 % of the *degraded* 3.0 Gbps one. A cable was never capable of being the limit. The flat ceiling
across 2 h is the signature of a **DRAM-less** SSD past its SLC cache: no room to hold the FTL
mapping table, so sustained small random writes — Garage's exact shape — collapse.

The fleet's own controlled A/B, same rebuild traffic, same cluster:

| node | drive | cache | sustained write |
|---|---|---|---|
| wk-metal-01 | Crucial MX500 | DRAM | flat **0.6–18 ms** |
| wk-metal-04 | Kingston SA400 | **DRAM-less** | **486 ms @ 26 MB/s** |

**DONE 2026-09-09 (PR#1570): wk-metal-04 carries two Intel SSD Pro 7600p 256 GB** (SSDPEKKF256G8L,
SM2262 + 2 × 256 MB DDR4 DRAM, 3D TLC — the R2 lot) on Axagon PCEM2-N x4 adapters in its two
x16-length slots: `machines.yaml` `longhorn_disks` `intel0`/`intel1` (by eui; Talos partitioned +
mounted them at `/var/lib/longhorn/intel{0,1}`, XFS, one reboot), registered `bulk` with 0
reserved (255 G each, Ready + Schedulable); the SA400 default disk is retagged **`slow-bulk`** —
its 408 G of existing volumes stay, nothing new lands. **garage-0's zone ROTATED onto the 7600p
2026-09-09 20:05Z** (garage.md §The build-out step 8, second run — the rate row in §The rf=3
build-out as run below): the SA400 set `allowScheduling: false` first (`longhorn-tag-disks.sh`,
because `longhorn-local-xfs` is selector-less and a tag alone leaves three candidates), then
pod + both PVCs deleted, the StatefulSet re-created them in 31 s and Longhorn placed BOTH on
`intel1` (its most-free-disk pick; the registry mirrors already sat on `intel0`), new node id
`d93314cf5564e762`, layout v3. **The SA400 now carries no Longhorn replica at all** — Talos +
the image store only. Arrival read (SMART `percentage_used`, Opal state) not yet taken —
runbook §Reading a fleet disk's identity.

**Remedy = replace the DRIVE with a DRAM-equipped one** (the MX500 in wk-metal-01 is the known-good
reference in this fleet). Not the cable, not TRIM alone. ⚠ **Buying criterion for any Garage/Longhorn
data disk from here: DRAM cache, not €/GB** — the cheap DRAM-less tier reproduces this fault exactly.
Interim levers, unchanged: FU-137 rf=3 (2-of-3 quorum takes the slowest node off the write path —
mitigates, does not fix this node) and the never-run TRIM (FU-093 (b)).

Operator reports this as a repeat — hours-long rebuilds on this drive have happened before (the
earlier occurrence is not recorded here; this entry is the first with numbers). Cost is not theoretical — [oracle-fleet#467](https://github.com/teststuffstash/oracle-fleet/issues/467)
measures 248k PUTs × 220 ms ≈ 5.8 h of a single ERT parse run waiting on this path.

## 2026-09-07 — what the Longhorn engine actually costs, and why placement stops being an ADR

**Operator ruling, same day: storage PLACEMENT is not ADR material any more — it lives here.**
ADR-114 decreed one answer for the whole platform ("node-local XFS — Longhorn drops out of the
Garage data path entirely"). That does not survive contact with a fleet that is about to get ~10
more disks: the right backing for a workload is a *measured, per-workload* choice, and the mix will
be genuinely messy (some raw, some Longhorn, decided after profiling). ADRs record forks with
alternatives rejected; this is a rolling measurement register, and it belongs in the ledger. **The
ADR-114 amendment is exactly that: placement moves here.** Nothing supersedes ADR-114's *other*
half — rf=3 across physical zones, engines replicate and storage stores singles — which stands.

**And ADR-114's stated reason was half wrong.** It bundled two claims: *"engines replicate; storage
stores singles"* (true, and satisfied by a **replica-1** Longhorn volume — this cluster already runs
`longhorn-fast`, `longhorn-scratch` and `longhorn-single` at `numberOfReplicas: 1`) and *"not
Longhorn; ext4 inode limits bite"* (an argument against **ext4**, not against Longhorn — a
StorageClass takes `fsType: xfs`; every class here is ext4 **by configuration, not by constraint**).
Only the first claim was ever load-bearing.

### The measurement (m70s, 2026-09-07, N=2)

Same node, same physical Micron 2300, two partitions of it: **A** = raw node-local XFS
(`/var/mnt/garage`, the Talos user volume), **B** = a Longhorn volume, `numberOfReplicas: 1`,
`fsType: xfs`, replica fenced onto m70s by a throwaway `abtest` disk tag. `fio` in a pod pinned to
the node; the rig was torn down after (disk removed, `spec.disks={}`).

| job | metric | A raw XFS | B Longhorn r1 |
|---|---|---|---|
| 4k randwrite, depth 1, **fsync every write** | IOPS | 968 · 970 | 1840 · 1853 |
| | fsync p50 / p99 | 954 / 1761 µs | 514 / 1036 µs |
| 4k randwrite, O_DIRECT, depth 32 | IOPS | 154 985 · 154 584 | 15 026 · 12 855 |
| | bandwidth | 605 · 604 MiB/s | **58.7 · 50.2 MiB/s** |
| | clat p50 / p99 | 152 / 913 µs | 2007 / 4177 µs |
| 1M seq write, O_DIRECT, depth 4 | bandwidth | 2753 · 2622 MiB/s | **354 · 342 MiB/s** |
| | clat p50 | 1286 µs | 10 813 · 11 206 µs |

**The engine costs ~10× on concurrent small writes, ~7.7× on streaming, and 8–14× on latency.** It
also adds variance: the raw arm repeats to within 0.3 %, the Longhorn arm spreads 14 % on IOPS and
86 % on p99.

**But it is not the binding constraint for Garage.** Longhorn replica-1's floor here is 50–59 MiB/s
small-object and 342–354 MiB/s streaming, against a workload measured at ~150–220 ms per PUT
(§2026-09-05) and a LAN registry push that managed 3.4 MB/s end to end. The tax is one to two orders
of magnitude above what this workload pulls, which is why the operator took Longhorn on
maintainability grounds and the numbers agree rather than decide.

> ⚠ **Amended 2026-09-10 — the ratio above was measured on the wrong axis.** The 09-07 A/B
> compared MB/s and IOPS at depth 32; this workload is a *serial* chain (one LMDB writer, fsync
> per transaction, then the iSCSI → engine → replica hops) at depth one, and the engine's cost
> there shows up as **node CPU and per-request latency, not bandwidth**. Live 24 h read, the
> three zone nodes: the Longhorn `instance-manager` averages **0.52 / 0.64 / 0.88 core** (peak
> 1.1) on m70s / wk-metal-04 / wk-metal-01 — the largest CPU consumer on every zone node and
> **five to eight times Garage itself** (0.11–0.16 core avg, 0.8 peak). The physical disks sit
> at 7–15 % utilization while the Longhorn block device in front of them reads 34–54 % (96 % on
> wk-metal-01 in a drain): the busy-ness is the engine and the serial fsync path, not the flash.
> Per S3 request the meta volume sees ~1,000 disk writes (1.9k–4.1k write IOPS for 1.2–2.5
> req/s per pod). So "one to two orders of magnitude of headroom" was true of throughput and
> false of the bill; **raw XFS is the CPU lever** (≈ one core per zone node) — it does not
> remove LMDB's write amplification, the page ratchet, or the GC/resync churn. The missing
> measurement is CPU per fsync'd IOP at depth one, raw vs replica-1 — the same experiment that
> settles FU-223.

⚠ **One number that must not be quoted as a win: Longhorn is NOT 1.9× faster at durable writes.**
Same physical device — a flushed write cannot be twice as fast through an extra layer. The plausible
reading is that the engine acknowledges the flush without pushing it to the device the way raw XFS
does. That is load-bearing here, because ADR-114 set `metadata_fsync = true` precisely because
LMDB's default `MDB_NOSYNC` was the mechanism of the 2026-08-24 wipe. **Whether Longhorn honours
fsync end-to-end must be settled before `metadata_fsync = true` on a Longhorn-backed meta volume is
trusted to mean what it says** — FU-223.

**Caveats, so the ratios are not over-read:** 2 GB working set over 45 s, so the A arm's 2.7 GB/s and
155k IOPS are SLC-cache burst, not sustained — the ratios are the finding, the absolute A figures are
optimistic. Replica-1 on one node means no cross-node traffic, so this is the **floor** of engine
overhead, not what replica-2 costs.

### Consequence for the single-disk nodes

A one-disk box has nowhere to put a *dedicated* Longhorn disk: `machine.disks` partitions a whole
device, and a Talos **user volume mounts at `/var/mnt/<name>`, which longhorn-manager cannot see**
(it host-mounts only `/var/lib/longhorn`). So Longhorn's disk there is the default one, on the Talos
EPHEMERAL partition — **shared with the containerd image store**, which is precisely the collision
that wedged every `docker:true` worker on 2026-09-01 (§the ADR-089 addendum). The existing mitigation
— kubelet `imageGCHighThresholdPercent: 60` / `Low: 50` in `tofu/metal.tf` — is currently gated on
`kata`, so a non-kata storage node does not get it. Any single-disk node that becomes a Longhorn
storage node needs that gate widened.

### The rf=3 build-out as run (2026-09-07 evening) — what a resync costs, and from where

The FU-137 question was "what does a full-table resync cost?", because the rotation loop's cadence
hangs on it. The answer has two halves and the first is a warning: **it depends on where the source
node's metadata lives, by two orders of magnitude.**

| leg | mechanism | source | measured |
|---|---|---|---|
| **rotation of the zone onto a DEDICATED disk (step 8, third run, 2026-09-12 14:10:54Z → 16:20:15Z)** | pod + both PVCs deleted with the node's OTHER Longhorn disk temporarily `allowScheduling=false`, so the re-cut claims could only land on the new spindle; `layout assign/remove/apply --version 4` + `skip-dead-nodes`; `repair tables` + `repair blocks` from two healthy peers, 8 workers / tranquility 0 on the new pod only | garage-1 off the OEM Micron 2300 (shared with Talos + the image store) → **its own Samsung PM961** in m70s's x16 LP slot | **2 h 09 min** total. Pod Ready in ~25 s. **Tables: 2.0 M items ≈ 15.5k/min** (object 1.018 M the long pole at ~7.9k/min, version 427k and block_ref 540k done inside ~50 min); **blocks: the 441k fetch queue drained in ~80 min ≈ 92/s** — ⚠ **CPU-bound, not disk-bound**: m70s is 2C/4T and the 8/0 setting (measured on wk-metal-04, a 4-core desktop) pinned it at **90 % busy in 10 min, 79–86 % for the duration**. Converged clean: identical table counts on all three nodes, 3 resync errors = the 3 pre-existing corrupted Loki chunks, layout v4 the single live version, workers reset to 1/2 afterwards. **The consumer cost is now measured, and it is the rebuilding node's OWN request path, not a quorum effect:** p99 on garage-1 4.86 s (14:30Z) → 6.94 s (14:55Z) while garage-0/garage-2 stayed 0.07–0.59 s; garage-1 coordinated **17 %** of client requests in that window, so ~1 request in 6 paid the tail and the class-level dashboard line read 6.8–7.5 s. SLO availability (HTTP 200) **100 %** on all three, write probe 0 failures. **What the run changed in the recipe** (`garage.md` step 8): the node is now pulled OUT of the S3 client path for the rebuild — every pod carries `garage.teststuff.net/serve-s3`, only the two client Services select on it, and the seat removes it from the rebuilding pod with a one-pod-out precheck. Saturation itself is fine once nobody is served (this run peaked at 90 %, never 95 %+, and finishing sooner is the shorter exposure), so worker counts are sized down only while a pod still serves clients. The reason it stayed in on THIS run: readiness is `/health`, a CLUSTER signal added for rollout serialization (#1555), and Garage has no "I'm behind" state — a lagging node fetches missing blocks from peers, slow but never wrong. Any future automation of the exclusion must stay single-actor with that invariant (the metadata loop's shape), never a readiness probe each node evaluates for itself. Co-tenant workloads on the box (loki-0, the eventbus, the sensors) still feel a saturated node: named, not solved |
| downtime of the rf 1→3 flip | delete `cluster_layout` → orphan-delete STS → pod → 3 pods → `layout apply` | — | **2 min 34 s** (20:32:42 → 20:35:16Z) |
| table sync, Garage-native | `repair tables`, Merkle walk on garage-0 | garage-0's 26 GB leaked LMDB, **network-attached** (pod wk-metal-04, replica wk-02) | **~3,000 items/min** → 35 h for 3.2M items × 2 peers |
| block push, Garage-native | `repair blocks` on garage-0, 8 workers, tranquility 0 | same node | **0.5–12 blocks/s** (workers Busy on page faults, not on I/O) |
| metadata seed | compacted snapshot streamed pod-to-pod (`nc`) | 4.1 GB finished snapshot | **38 s** (~108 MB/s); delta sync after: seconds |
| block seed (first peer) | `tar \| nc` of the data dir into the running pod's volume | ro same-node mount of `data-garage-0` on wk-metal-04 (SA400) | **68 GB / 558k files in 37 min ≈ 31 MB/s** |
| resync drain on a seeded node | `repair blocks` verifying present files | local XFS | **~255 blocks/s** |
| **block resync, Garage-native, from a HEALTHY peer** | garage-2's `repair blocks` fetching from garage-1 (seeded, local meta + data) | garage-1 on m70s (NVMe) → wk-metal-01 (MX500), 8 workers, tranquility 0 | **~155 blocks/s ≈ 19 MB/s** — the FU-137 number |
| **rotation of a zone, Garage-native (step 8)** | new garage-0 (`repair tables` + `repair blocks`) from two healthy peers, local volumes | onto wk-metal-04's **SA400** (the known write bottleneck), tables and blocks sharing the disk | tables **~27k items/min** (435k in 16 min → ~2 h for 3.2M); blocks **~14/s ≈ 1.7 MB/s** → ~11 h — left running at wind-down |
| **LMDB size the seed method leaves behind** (read 2026-09-09, identical tables, 1.93 M objects) | snapshot-seeded garage-1 / natively-synced garage-2 / natively-rotated garage-0 | — | **6.3 GB / 16.2 GB / 27.9 GB** — the native path re-bloats the env it was meant to reclaim; `GarageDiskFillingUp` re-fired on garage-0 within a day (garage.md §Metadata reclamation) |
| **the rotation LOOP's first run, unattended (2026-09-09 08:45Z, garage-0)** | `GarageDiskFillingUp` → controller gate → `delete pod` → `meta-rotate` init container swaps in the pod's own 05:14Z snapshot → `repair tables` → converge (garage.md §The loop as built) | garage-0's own auto-snapshot on its data volume (SA400) | **27.83 GB → 4.68 GB; seed 76 s (≈62 MB/s copy), Ready 100 s, converge 55 s — 4 min 08 s delete-to-DONE**, quorum served throughout, meta 11.4 % → 81.8 % free, alert cleared. Three gate refusals first (insert=1, Merkle 2597, resync 8081 → thresholds set from 7-day measurements: table queues 10k, resync 100k; a live store is never at zero) |
| **rotation of the zone onto NVMe (step 8, second run, 2026-09-09 20:05Z → 00:08Z)** | pod + both PVCs deleted, StatefulSet re-created them on `longhorn-local-xfs` (`intel1`), `layout assign/remove/apply --version 3` + `skip-dead-nodes`, `repair tables` + `repair blocks` from two healthy peers, 8 workers / tranquility 0 on the new pod only (peers at defaults) | garage-1 (m70s NVMe) + garage-2 (MX500) → wk-metal-04 **7600p** | pod Ready in **31 s**; **blocks: 562k in ≈85 min** — 225/s for the first 10 min, ~70–120/s once the object walk shared the disk (vs 14/s onto the SA400, 155/s onto the MX500); **tables: 3.7 M items in 3 h 55 min ≈ 16k/min**, the object table the long pole (1.70 M at 3k–20k/min, slowest while a consumer wrote at 22:06–22:42Z); layout collapsed to a single live version by itself at 00:08Z once both peers synced v3 — `--allow-missing-data` never needed after `skip-dead-nodes`. Quorum served throughout: write probe 0 failures, SLO availability (HTTP 200) 100 % but for three 10-s probe timeouts. LMDB left behind: **15.2 GB** natively synced (3.2 × the 4.7 GB compacted, the last row's pattern) — and serving the sync + GC pushed **garage-2's meta to 88 % full**, the loop's next target. ⚠ "Worth it for consumers" is NOT yet measured: PutObject p99 30 min after convergence = 4.8 s (= the 09-09 baseline); the comparable read is per-pod `UploadPart`/`ListObjectsV2` latency during the next delta run against the 09-08 figures below (27 s / 35.7 s on garage-0). **Partial answer 2026-09-12** (the row above): with all three zones on their own NVMe, steady-state p99 reads PutObject 0.45–0.66 s, GetObject 0.05–0.60 s, ListObjectsV2 0.49–0.64 s — an order under the 4.8 s/35.7 s figures, but at a LIGHTER load than an oracle delta run and after three changes (garage-0 → 7600p, the meta rotation loop, garage-1 → PM961), so it is an observation, not an attribution. `UploadPart` still needs a delta run to read |

**Reading:** the Garage-native resync is not slow — a node whose LMDB page faults across the network
is. Every refcount lookup and Merkle descent on garage-0 was a scattered 4 KiB read on a volume
whose replica sat on another box, the exact pathology §Durability already recorded for the forensic
rebuild (~0.3 MB/s scattered vs ~100 MB/s sequential). `resync-worker-count` did not help because
eight workers page-faulting are still page-faulting. So the number the rotation loop needs is the
LAST row: once ONE peer was seeded (local meta, local blocks), the second new node synced from it
natively at ~155 blocks/s — 559k blocks in ~1 h, no helpers — and the step-8 rotation of garage-0 is
the third data point — same shape on the table side (~27k items/min from healthy peers), but the
block side landed at 14/s on the SA400 zone against 155/s on the MX500 zone: the rotation cadence is
set by the slowest zone's disk, and that disk is the one already on the buy list. The block seed was needed exactly once, to break the
network-attached-source pathology; after that the supported path is fast enough on its own —
for BLOCKS. For metadata the last row overrides: the native resync is fast enough but leaves a
3–4× bloated env, so the rotation seeds meta from a snapshot and resyncs only blocks natively.

**The SA400 zone under rf=3 load (2026-09-09 read, the oracle handoffs).** With all three pods
still on the build-out's `resync-worker-count 8 / tranquility 0` (never reset — it survives until
a pod restart), wk-metal-04 ran at load1 up to 70, iowait 30–70 %, and `sdc` write latency
300–760 ms for hours at a time. Consequences measured over the 2026-09-08 22:05–22:42Z upload
window: garage-0 unreachable to both peers (ping timeouts, "Too many failed pings … closing
connection", quorum-of-3 read repairs failing) — hourly, every hour, for 3 days; UploadPart
mean 27 s on garage-0 vs 10.7 s on garage-2 (p99 100 s vs 50 s); ListObjectsV2 p99 35.7 s on
garage-0 vs 4.5 s on garage-1 (store-wide p99 0.8 s → 16 s over 8 days as the env bloated);
8 × `500 … error reading a body` on the ERT corpus-image parts. Workers reset to upstream
defaults (1 / 2) on all three pods 2026-09-09 05:50Z; the disk swap stays the fix. **What alerted:
nothing Garage-shaped.** `NodeDiskIOSaturation` fired four short episodes on the box (137 min
in 3 days) and `NodeMemoryMajorPagesFaults` two; the responder received them and each resolved
inside its 15-min window, so no issue. `rpc_timeout_counter` crossed 0.2/s in 5 of 72 hours;
the hourly dropouts lived only in the peers' logs. Closed by the `/health`-per-pod probe +
`GarageClusterDegraded/Flapping/PeerRpcTimeouts` (garage.md §Belts).

Also observed while measuring (operator, Grafana "top pods by CPU throttling ratio"): `longhorn-manager`
pods throttle 4–14 % of CFS periods at their 150m req==limit, cilium agents 4–13 %. `instance-manager`
— the I/O path — has no CPU limit, so §The measurement above is not a throttling artefact; the manager
is the attach/rebuild plane and that is FU-224.

## 2026-09-21 — CNPG goes replica-1 node-local on std (ADR-114's CNPG half, FU-137)

**Placement:** the platform's three CNPG clusters (forgejo-pg, infisical-pg, grafana-pg) move
from the default class (Longhorn r2, best-effort) to **`longhorn-local-std`** — r1, strict-local,
`diskSelector: std`, XFS, WaitForFirstConsumer (`tofu/longhorn.tf`) — each pinned
`topology.kubernetes.io/zone In [hp-01, m70s]`.

**Why r2 was the wrong layer.** Read live 2026-09-21: the only untainted boxes with a std disk are
hp-01 and m70s, so every r2 Postgres volume already had one replica on each — four copies of each
database across two disks, a cross-node hop on every fsync'd commit, a third best-effort replica
stuck unschedulable whenever an instance ran on a diskless node (wk-04), and the whole std tier's
capacity floor paying twice for data Postgres already streams to its standby. Replica-1 halves the
std footprint (24 Gi → 12 Gi provisioned for the three) and makes the failure domain of an
instance exactly its zone, which is what the required zone anti-affinity assumes.

**Why not `longhorn-local-xfs`.** It carries no diskSelector — its fence is the Garage pods' own
zone affinity — so on m70s a CNPG volume could land on the PM961, the Garage zone's DEDICATED disk
(the 2026-09-12 dedicated-spindle move). A second class with the `std` fence is the cheap way to
keep both fences true.

**What it costs.** An instance can only run where its disk is: two eligible zones for two
instances, so a zone outage leaves the cluster on one instance until the box returns (the card's
Pending signature), and `node-maintenance` treats these volumes as zone volumes (WARN, never
MOVE). The zone list is hand-kept in three places (the two manifests + `tofu/forgejo-pg.tf`) —
grow it when a std disk joins another untainted zone. hp-01's retirement (fleet-roles direction)
must move its instances onto the replacement std box first. Stack clusters (oracle-pg) keep the
default class until the zone list becomes a node label a stack can name (FU-137).

## 2026-12-08/09 — Garage onto dedicated disks: legs 1 and 2 and the fence ran overnight, leg 3 the next evening

Operator order 2026-12-08: run unattended overnight (the plan: PR #4221, `LEG3: run` #4225). Target:
each Garage zone on a disk that holds nothing else — m70s `pm961`, wk-metal-04 `intel1`, and the
Intel 7600p `intel0` fitted in pve's x16 slot on 2026-12-08. Why: §the selector-less audit above
(garage-1 slid onto the shared `std` disk on 2026-10-13). Times are UTC, 2026-12-08.

**Leg 1 — the registry mirrors left wk-metal-04 `intel1` (22:05 → 22:16).** `intel1` and hp-01 `sn530`
unschedulable, then per volume `numberOfReplicas` 2 → 3, third replica healthy on wk-04 `sn530`, back to 2.

| Volume | Actual size | Rebuild onto wk-04 |
|---|---|---|
| `mirror-mcr-data` | 2.0 GiB | 41 s |
| `mirror-docker-io-data` | 5.5 GiB | under 2 min |
| `mirror-ghcr-data` | 28.1 GiB | 413 s (≈ 70 MiB/s, source wk-metal-01 SATA) |

On the decrease Longhorn removed the surplus replica itself, and each time it took the one on the
unschedulable disk — no replica was deleted by hand. All three mirrors: healthy, replicas on
wk-metal-01 + wk-04. wk-metal-04 has no schedulable `bulk` disk any more; `longhorn-scratch`
(`bulk`, best-effort, one replica) still serves its rides, from another node's disk.

**Leg 2 — garage-1 from m70s `nvme` to `pm961` (22:17 → 23:54).** The recipe of
[garage.md](garage.md) §The build-out step 8, fourth run.

- Belt: `garage meta snapshot` on garage-0 (2 min 35 s) and garage-2 (8 min 8 s; the CLI gave up
  at 5 min, the node's log line is the proof).
- 22:26:09 m70s `nvme` unschedulable → pod + both PVCs deleted → new pod Running 22:26:42 with both
  replicas on `/var/lib/longhorn/pm961` → fence lifted and `serve-s3` label removed by 22:26:49
  (about 40 s with `nvme` fenced; two endpoints on both client Services).
- 22:27:05 layout v6: new id `3135ee35b7028947` in zone `m70s` at 140G, old id `b65f7ae93ecb0aff`
  removed, `skip-dead-nodes`; `repair tables` + `repair blocks` at 8 workers / tranquility 0.
- **Converged 23:52 — 85 minutes** (2 h 09 min on 2026-09-12): one live layout version, equal table
  counts on the three nodes, resync queues 38, zero resync errors. The first 20 minutes moved
  1.4 GiB per 5 minutes while the table sync wrote ~45 MB/s of metadata; the block phase then ran
  at ~4–5 GiB per 5 minutes (≈ 15 MiB/s), peak queue 190k blocks. m70s sat at 81–87 % CPU busy.
- 23:53:53 workers back to 1 / 2, pod labelled into the client path (three endpoints).
- Client side while two pods served: S3 p99 0.87–1.58 s. Alerts, all claimed under the window:
  `GarageClusterFlapping`, `GarageZoneDegraded`, `GarageClusterDegraded`, and on m70s
  `NodeMemoryMajorPagesFaults`, `NodeSystemSaturation`, `NodeDiskIOSaturation` (`pm961`).
- `storage:disk_headroom_at_caps_bytes` (the STOR-STD-FITS-AT-CAPS reading): m70s `nvme`
  **−4.9 → +163.9 GiB**; `pm961` 233.7 → 53.7 GiB.

**The fence (23:54, PR #4228).** Disk tag [`garage`](glossary.md): `pm961` and `intel1` carry it
alone (and `intel1` is schedulable again), wk-metal-01 `mx500` carries `bulk` + `garage` while
garage-2 lives there; the six Garage volume CRs carry `spec.diskSelector: [garage]`.
[`scripts/longhorn-tag-disks.sh`](../scripts/longhorn-tag-disks.sh) owns both and is idempotent
(`--dry-run` is a server dry-run); re-run it after any zone rotation — a new volume has no selector
until it does. Still open, for an attended session: the `diskSelector` on `longhorn-local-xfs`
itself (a class REPLACE through the management box) and `allow-empty-disk-selector-volume=false`.

**Leg 3 — garage-2 to the Intel on pve: not run that night; two draft PRs.** Leg 2 converged at 01:52 local,
so the start gate (`garage:disruption_allowed` at 1 for 30 minutes) could not be met before the
plan's 02:00 limit in any case. Building the prerequisites found
steps the plan did not have, which is the plan's stop condition:

- pve's `TerraformProv` role has no `Mapping.Audit` / `Mapping.Use` (nx-02's has) — a privilege
  grant on the hypervisor beside the root-made mapping `wk02-intel0`; the mapping needs
  `subsystem-id=8086:390b`.
- The management box's loop does not apply a VM change; the `hostpci` update is a hand
  `mgmt-tf plan -target=…` + `apply` with wk-02 stopped.
- Talos refuses a `machine.disks` change in the `no_reboot` mode tofu applies; the repo has no
  verb for it (a staged `talosctl patch` and a second stop/start is the proposal, unproven).
- Merging the zone change is itself the rotation's first step: the StatefulSet deletes garage-2 at
  once, and without `partition: 2` it later rolls garage-1 and garage-0 while the new zone is empty.

PR #4229 (wk-02 `hostpci` + `intel0` as a `garage` disk + the node label `homelab.io/garage-disk`)
carries the apply runbook; PR #4230 (the affinity change) carries the safe order. The disk on pve:
`0000:04:00.0`, alone in IOMMU group 47, x4 at 8 GT/s, blank, SMART clean; nothing is mapped or
passed through. garage-2 stayed on wk-metal-01 `mx500` until the next evening (below).

**Leg 3 as run (2026-12-09, attended; 16:20 → 19:50 UTC).** PRs #4229, #4248 and #4230.

- **wk-02 recreated with the disk** through `node-maintenance recreate` (its first live run). The
  apply replaced the VM and then failed at VM start: QEMU refuses the 7600p's MSI-X layout under
  passthrough. Root set `x-msix-relocation=bar2` on VM 8112, the VM started, and the run was
  finished by hand (`recreate-config`, `up`, `untaint` on the box). Proxmox takes that argument
  from root@pam only, so `proxmox.tf` ignores `kvm_arguments` (#4248); the root step and what a
  later recreate of wk-02 looks like are in [`tofu/README.md`](../tofu/README.md) §PCI passthrough.
- **The disk was not blank.** A backup GPT at its end survived while its start held random data;
  Talos read it as partitioned and never formatted it, the kernel created no partition device.
  `blkdiscard -f` from a privileged pod and a reboot: `/var/lib/longhorn/intel0`, xfs, 251 GiB.
  A 4 MiB write/read-back through the passthrough matched.
- **Rotation** (recipe: garage.md step 8, fifth run; order: PR #4230's body). `partition: 2` on
  the StatefulSet survived an ArgoCD refresh. #4230 merged 17:17 → garage-2 Pending, the other two
  pods untouched → claims + pod deleted 17:17:43 → new pod Running on wk-02 at 17:18:05, both
  replicas on `intel0` → out of the client path → layout v7 at 17:18:43 (new id
  `22502b15172e1747` in zone `proxmox`, old id `39495e4eb99d1629` removed, `skip-dead-nodes`),
  `repair tables` + `repair blocks` at 8 workers / tranquility 0.
- **Converged in about 2 h** (85 min on leg 2): one live layout version at 19:09, queues under
  1000 by about 19:20, equal table counts on the three nodes, zero resync errors. Workers back
  to 1 / 2 and the pod labelled in at 19:25; `partition: 0` at 19:31, garage-1 restarted 19:32
  and garage-0 19:37 (the ordinary roll). Afterwards: three zones, `Zone redundancy: maximum`,
  write probe green, the 17 Crossplane Garage resources Ready.
- **What limited it: the metadata phase through the Longhorn v1 engine, not the disk.** While the
  tables synced, `meta-garage-2`'s device took 4.4k–6.7k writes/s at 4.4 KiB and sat at 85–90 %
  busy; the NVMe under it was 9–11 % busy. The block queue fell ~9k per 5 minutes during that
  phase and ~40k per 5 minutes once the layout had one live version. Bytes: 203.3 GB onto the NVMe
  in 150 minutes = 158.6 GB metadata + 44.8 GB data, so Longhorn added none and the ~6× is LMDB
  (one transaction per synced entry, `metadata_fsync = true`). wk-02 (4 vCPU) ran at ~79 % busy;
  the instance-manager pod at 0.9–1.6 cores. The NVMe saw 0.1 flush/s under those synced writes —
  counter evidence for FU-223's fsync question, not a crash test. Metadata volume afterwards:
  2.3 GB (garage-1 2.5 GB, garage-0 11.6 GB).
- **Client side while two pods served:** zero 5xx; S3 p99 peaked at 1.61 s (garage-0) and 2.41 s
  (garage-1). One write-probe run failed (PUT and GET) at 18:22–18:23, from a probe pod on
  hp-01; cause not found. The per-pod availability panel read 98.3 % for an hour: garage-2's own
  `/health` did not answer for the minute its pod was re-created.
- Alerts under the window: `GarageClusterFlapping`, `GarageZoneDegraded`, `GarageClusterDegraded`,
  `GarageDisruptionBlocked`, `KubeStatefulSetUpdateNotRolledOut` (the hold), `NodeRebooted` (wk-02),
  and `RegistryMirrorColdBlobAbandoned` (wk-02 re-pulling its images; no pull failed).
- `storage:disk_headroom_at_caps_bytes`: `intel0` 53.7 GiB (the same as `pm961` and `intel1`);
  wk-metal-01 `mx500` carries `bulk` alone again — garage-2's two volumes are gone from it, and it
  reads −17.3 GiB at caps with its six remaining `bulk` replicas (410 GiB scheduled).

## 2026-12-10 — what writes the worker VM disks (FU-328)

Read-only dig from the second jail (Prometheus, `talosctl cgroups`/`read` of `io.stat`, the dm map on pve/nx-02).
**nx-02 nvme1** (used Micron 2200 256 GB, `nvme-thin`) carries every nx-02 VM; dm-14 = wk-04 = the guest `sda`
byte for byte, ~70 % of the drive. Daily writes: 11-30 848 → 12-04 1005 → 12-08 365 → 12-09 204 → 12-10 182 GB.
At ~1 TB per 1 % wear (55 % at 55.4 TB written) that is ~100–140 d to 80 %; `DiskWearRateHigh`'s 52 d is the
7-day integer slope over the pre-drop days.

**The drop was placement, not a fix.** wk-04's flat ~2–4 MB/s floor ended 2026-12-08 ~21:35Z when the night Garage
move above put ~40 long-running pods on wk-04; the scheduler then sent the short-lived pods to wk-01/wk-02 and the
writes went with them (pve's SN580: ~200–300 → 406–530 GB/day).

**Writers, measured per pod cgroup:**

| Writer | Per run | Runs/day | Where |
|---|---|---|---|
| iac-sentinel(-edge) | 230–780 MB | ~140 | `scripts/iac-sentinel.sh` untars a ~59 MB homelab tree per open PR head into `$TMPDIR` on the node disk, kept to EXIT |
| coordinate-* | ~240 MB | ~260 | `work` `emptyDir: {}` (coordinate-argo.yaml, review-argo.yaml) |
| island-intake | 4–7 GB | 1 | the sitting's toolchain + clones |
| garage probes / upgrade-lease-reader | ~0 / ~1 MB | ~3.6k | not writers (FU-328 item 3's suspicion, measured) |

A finished pod's writes fold into `kubepods/burstable` and vanish from per-pod views — that is the "owned by no pod"
floor. wk-04 since boot (19.4 d): kubepods 7.46 TB, containerd 1.10 TB, kubelet 15 GB, ~1.5 TB kernel.

**containerd's share is image-GC churn, not per-container cost.** Overlayfs: a container start writes ~1–3 MB. The
writes are kubelet deleting images and pulling them back: `imageGCHighThresholdPercent: 60` / `Low: 50` with
`imageMinimumGCAge: 0s` on 81 GB (wk-01/02) and 113 GB (wk-04) `/var`, against a working set of agent-base 4.5 GB
(+2.6 GB second tag), arc-runner 4.2 GB, ert-corpus 8.4 GB. 7 d: 88 image GCs on wk-01 and on wk-04, 61 on wk-02;
wk-04 pulled 30 images of 1–10 GB. Stale pins keep extra 4 GB images resident: agent-base 2026.11.16
(island-intake's hand-moved kustomize line), arc-runner 2026.10.7 (oracle-iac WorkflowTemplates) — belt #4294
(`ImagePinDrift`). Not image-pull churn from imagePullPolicy: wk-04 ~9.4k image checks/day were local hits.

**Fleet** (SMART counter deltas — `deriv()` over restart-split series reads wrong, it gave wk-metal-04 754 GB/day for
a real ~100–140): nx-01 BC711 13 % ~360–490 GB/day (spike `ephemeral-trim-cadence.md`), pve SN580 8 % ~390–420,
m70s Micron 512 8 % ~210–280, the rest under ~150. Only nx-02 is near a horizon.

## 2026-12-14 — nx-02 nvme1 by device and writer (FU-328)

Read-only; Prometheus per-dm `increase(...[1d])` 12-13 15:4xZ → 12-14 15:4xZ, nx-02 `/proc/diskstats` + `qm config`,
Talos cgroup io.stat (since boot 23.3 d + one 60-min delta), cadvisor `device="/dev/sda"`. The tmpfs legs (#4461–#4463)
DID cut each agent-loop pod (~241 → ~168 MB) — the node total hid it.

**nvme1n1 ≈ 273 GB/day:** wk-04 (8114) 226.8 · cp-02 (8102) 36.7 (etcd ≈ 28.6 of it, page writes not WAL) ·
opnsense-nx02 3.4 · opnsense-test 1.1 · ci-runner-02 0.2 · thin metadata 0.8 · unattributed ~4.4. wk-04's Longhorn
iSCSI volumes (prometheus-0 41.7, …) and its SN530 (6.1) are NOT on nvme1 — per-pod cadvisor totals without a
`device` filter over-count by ~65 GB/day.

**wk-04 `sda` by cgroup:** kubepods 73–81 % · containerd (image pull/GC) 3–11 % · kubelet ~1 % · no cgroup ~15 %.
Kubelet `imageMinimumGCAge` reads **2m** live (configz), not 0s; 10 space-triggered GCs, 9 pulls in the day.

**Named pod writers (134 of 226 GB/day):** agent-loop Argo pods ~51 — every pod writes a near-constant ~168 MB, of
which **166 MB is the `var-run-argo` emptyDir (the argoexec v4.1.7 binary copy)**, 461 Argo pods/day on wk-04 (42
measured, ≤76 upper bound); oracle-fleet ert-delta 39.9 (weekly Monday run → ~5.7/day averaged); oracle-fleet
retention prune 18.4/day (5 pods × ~3.7 GB, stale `arc-runner:2026.10.7`; devbox realising into the container layer
is inferred); island-intake sitting 10.7; reviewer-homelab 8.1. A typical (non-Monday) day ≈ 190 GB on `sda`.

**Levers (none applied), by GB/day:** (1) placement — keep the short-lived batch class off wk-04 (~130–190);
(2) the executor copy on tmpfs or fewer, longer pods (~42–76 on wk-04, same on every worker; an override of Argo's
own volume is unverified on v4.1.7); (3) oracle-fleet scratch (~24: current arc-runner pin, ert-delta scratch). The
image-GC leg is ~7–25. Unsure: containerd's daily share (two windows disagree), the prune mechanism, the 76 bound.

## FU-093 tracker history (moved from the tracker item 2026-12-06)

2026-10-22, under the 25 % floor (`LonghornDiskBelowSchedulingFloor`, `LonghornDiskFillingUp`): hp-01 75 % (hg5d = a
Longhorn REBUILD snapshot that merges itself — never clear it; the alert text wrongly blamed the image store, fixed #2895
10-24), wk-metal-01/mx500 72 %, wk-04/`sn530` 76.6 % (+2 %/day) — `mirror-ghcr-data` held 171 GB actual for 23 GB of
filesystem: a 133 GB `markRemoved` snapshot (10-13) sat as volume-head's parent and the weekly mirror GC freed blocks no
trim returned. (a) DONE 2026-10-30 (#3045): weekly `filesystem-trim` RecurringJob + `removeSnapshotsDuringFilesystemTrim`
— first run took Longhorn actual 859→403 GB (mirror-ghcr 199→31 G), every disk ≥57 % free, all Longhorn alerts clear.
Metal fstrim: nx-01 done (#3708).
