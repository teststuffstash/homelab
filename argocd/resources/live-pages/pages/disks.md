# Disks — every physical drive in the fleet, and how fast it wears

<!-- template-note -->
> **This is the TEMPLATE — it holds no numbers.** The same page with every query answered by
> Prometheus is **`live/disks.md`** at the root of your checkout — the island-intake sitting
> syncs it every 60 s (other pods and jails: not yet, `docs/live-pages.md` §Open); `grep -r` and
> ripgrep both find it. No `live/` directory? Render it yourself with `PROMETHEUS` reachable:
> `python3 argocd/resources/live-pages/render.py --once --out live`.
> Mechanism: [ADR-171](../../../../docs/adr.md), [`docs/live-pages.md`](../../../../docs/live-pages.md).
<!-- /template-note -->

A drive decision — which disk to replace, which box has room, what a node boots from — quotes this
page's rows from `live/disks.md` with that file's render time, never a disk named in a doc (a doc
said nx-02 boots off a spinner long after it held an SSD). Numbers come from the recording rules in
[`disk-inventory.yaml`](../../smartctl-exporter/disk-inventory.yaml), which read the drives' own
SMART data: the smartctl_exporter DaemonSet on every Talos node and the hypervisors' textfile
script on pve and nx-02 ([`prometheusrule.yaml`](../../smartctl-exporter/prometheusrule.yaml) (group `disk-health`) holds
the health alerts over the same metrics). Purchase facts — price, seller, free slots — are not here;
they live in the private hardware register.

Terms on this page:

- **physical disk** — a device smartctl reads, minus the two virtual models it also sees: VM disks
  (`QEMU QEMU HARDDISK`) and Longhorn's iSCSI frontends (`IET VIRTUAL-DISK`). A VM's disk is
  counted once, as the hypervisor's drive it lives on; a drive passed through to a VM (the
  NVMe of wk-02 and of wk-04) is listed under the VM, where smartctl reads it.
- **capacity** — GiB (2^30 bytes): a drive sold as "256 GB" reads 238.5 GiB.
- **% used** — the drive's own NVMe wear indicator (percentage of rated endurance used; it may pass
  100). SATA drives export no standard field and show —; a vendor `SSD_Life_Left` attribute is not
  substituted (it disagrees with this field on the same drive — `DiskWearHigh` in disk-health).
- **written / day** — host writes to the device, averaged over the last 7 days (node_exporter).
- **drive identity** — a row is named by the drive's current `node` and `device`, but the 7-day
  numbers (% gained, written / day) follow the drive by its serial number, so a reboot that renames
  `nvme0` ↔ `nvme1` does not swap or mix two drives' history.

## Requirement index

| Requirement | Phase | Status |
|---|---|---|
| [DISK-INVENTORY](#disk-inventory) | P1 | live, informational |
| [DISK-WEAR-HORIZON](#disk-wear-horizon) | P1 | live — ⚖ target proposed, not ruled |
| [DISK-HEALTH-SIGHTED](#disk-health-sighted) | P1 | live |

## DISK-INVENTORY

Every physical disk, by the node or hypervisor that reads it: model, interface (NVMe / ATA),
capacity and power-on hours. Informational — the list is the requirement: a disk missing here is
a disk nothing watches (`DiskHealthMetricsAbsent` covers a whole exporter going silent, not one
drive).

```promql live id=DISK-INVENTORY by=node,device,model,interface format=bytes,number
capacity: disk:capacity_bytes
power-on hours: disk:power_on_hours
```

## DISK-WEAR-HORIZON

No disk reaches 100 % of its rated endurance within 180 days at the rate it is wearing now. A disk
inside the horizon is a replacement to plan (or a writer to move) — the purchase lead time is
weeks, so the horizon is months. `DiskWearRateHigh` (disk-health) pages at 60 days to 80 %; this
row is the planning view before that.

**days to 100 %** is the earlier of two projections, both shown:

- **by bytes** — the bytes the drive has taken per percent so far (its lifetime bytes written ÷
  % used) × the percent left ÷ this week's written / day. Needs the drive's own bytes-written
  counter: NVMe drives only (SATA has no standard one).
- **by 7 d slope** — the percent left ÷ the percentage points gained per day over the last 7 days.
  `% used` is an integer, so a drive that did not step this week has no slope (—), and one step
  reads as 1 point per week.

Both cap at 36 500 d (100 years: not wearing). A row with no projection has nothing to project from
(SATA, or under 1 % used with no step this week) — that is shown, not guessed.

```promql live id=DISK-WEAR-HORIZON by=node,device,model format=days,number,bytes,number,days,days target="> 180"
days to 100 %: disk:wear_days_to_full
% used: disk:percentage_used
written / day, 7 d: disk:written_bytes:per_day_7d
% gained in 7 d: disk:percentage_used:gain_7d
by bytes: disk:wear_days_to_full:written_basis
by 7 d slope: disk:wear_days_to_full:slope_basis
```

## DISK-HEALTH-SIGHTED

Every error counter the disk-health growth belts read can show a +1. Those belts (`DiskMediaErrorsGrowing`,
`DiskDefectsGrowing`, `DiskCrcErrorsGrowing`) fire on a counter's growth, and Prometheus stores a
sample as a float64, which cannot hold the next integer once a value is at or above 2^53
(9.007e15). A counter that large is ignored by its belt, so a row here is a drive whose errors for
that field are **not watched** — the requirement holds when the list is empty. The record is
`disk:health_counter_unrepresentable` in [`prometheusrule.yaml`](../../smartctl-exporter/prometheusrule.yaml)
(group `disk-health`); `DiskHealthCounterUnrepresentable` announces a drive new to this list once,
for 3 days (matched by serial number, so a renamed device is not new), and this list carries it for
as long as it lasts.

**Next step for a row:** read the counter on the drive itself (the node-pinned probe in
[`docs/runbook.md`](../../../../docs/runbook.md) §Reading a fleet disk's identity and health — its
`nvme smart-log` prints `media_errors`) and compare it with the value below; record which it is in
[`docs/storage-ledger.md`](../../../../docs/storage-ledger.md) §Build (Disk HEALTH metering), where
nx-01's BC711 is. A drive whose own log agrees with a sane count is a
misread by the exporter; one whose log shows the same huge number is the drive's own report.

```promql live id=DISK-HEALTH-SIGHTED by=node,device,field format=number expect=empty
exported value: disk:health_counter_unrepresentable
```
