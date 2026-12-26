# Spike: what limits nx-01's EPHEMERAL drive, and what to buy for ride hosts

**Status:** VERDICT 2026-12-13 — **keep hourly.** The free-block explanation holds; `fstrim-nx-01`
stays on `"47 * * * *"` ([`fstrim.yaml`](../../argocd/resources/node-fstrim/fstrim.yaml)). The
purchase ranking below stands, with spare area (capacity) first.

**Tracked by:** FU-335 — the same drive's wear, which this spike does not cover.

## The question

nx-01's EPHEMERAL disk (SK hynix BC711 256 GB, 128 MB DRAM, no host memory buffer; image store +
ride scratch for the ARC runners and agent rides) fires `NodeDiskIOSaturation` under CI load. What
is the bottleneck, so the next drive bought for a ride host fixes it?

## What 14 days of node-exporter counters say (2026-11-21 → 12-05, measured)

- **Not flushes.** In the 12-05 20:10–21:15Z episode flushes were 0.06 % of device time; at constant
  write IOPS, 2.6 → 61 flushes/s left latency at 79 → 73 ms. Power-loss protection would remove ~2 ms
  per flush and nothing else here.
- **Not throughput, heat or wear.** The drive drains page-cache dumps (up to 930 MB) at 340–1000 MB/s
  and is idle 80–94 % of the time; 57 °C max; 13 % used.
- **Free blocks the drive does not know about.** Latency rises with GB written **since the last trim**,
  at a constant offered load — and not with GB written within one burst (so not the SLC cache).
  [`scripts/disk-trim-cycle.py`](../../scripts/disk-trim-cycle.py), 2026-11-23 → 12-05, 24 trims:

  | GB since trim | n | MB/s while busy p50 | write latency p50 | offered MB/s p50 |
  |---|---:|---:|---:|---:|
  | 0–25 | 43 | 607 | 25 ms | 25.2 |
  | 25–75 | 79 | 443 | 32 ms | 24.1 |
  | 75–150 | 101 | 383 | 47 ms | 24.7 |
  | 150–300 | 120 | 388 | 51 ms | 22.5 |
  | ≥300 | 204 | 344 | 105 ms | 27.4 |

  Matched load (15–40 MB/s offered): write latency p50 **52 ms**. The second half of a trim cycle was
  slower than the first in 14 of 14 cycles. Before the first trim ever ran (2026-11-22) the same
  load cost ~1 s. The drive writes ~516 GB/day (~2 drive capacities), so a 12 h cycle reaches the
  ≥300 GB regime most days. Reading [inference]: image-layer and scratch churn free filesystem
  blocks the FTL keeps treating as live until a TRIM; on a 256 GB drive the clean pool runs out
  after ~150–300 GB.

## The experiment

Hourly trims keep the drive below ~25–75 GB written-since-trim almost always (~21 GB/h average).
Each trim is cheap (twice-daily runs trimmed 131–219 GB at 440–730 MB/s; latency during a trim
sample 32 ms vs 21 ms outside one).

**Read on or after 2026-12-12** (same command, new window):

```
python3 scripts/disk-trim-cycle.py --instance 192.168.2.58:9100 --device nvme1n1 \
    --start 2026-12-06T00:00:00Z --end 2026-12-12T23:59:00Z
```

**What settles it:**
- Matched-load latency p50 near the 0–75 GB rows (~25–35 ms) and the ≥150 GB rows nearly empty →
  the free-block explanation holds; trim cadence is the fix for this drive, and **spare area
  (capacity) is the purchase property** for ride hosts — not PLP, not DRAM.
- Matched-load latency unchanged (~50 ms) → the explanation is wrong; next measurement is a
  no-trim sustained fio on nx-01's idle 7600p (32k random writes, iodepth 256, ~400 GB, bandwidth
  logged against GB written) to compare drives directly.
- Also read: `NodeDiskIOSaturation` firing time on nx-01 for the week vs the week before.

## Verdict (2026-12-13, read of the 2026-12-06 → 12-12 window)

Same command as above, 168 trims seen:

| GB since trim | n | MB/s while busy p50 | write latency p50 | offered MB/s p50 |
|---|---:|---:|---:|---:|
| 0–25 | 115 | 568 | 27 ms | 25.9 |
| 25–75 | 119 | 531 | 31 ms | 31.6 |
| 75–150 | 30 | 462 | 36 ms | 47.3 |
| 150–300 | 11 | 293 | 65 ms | 70.8 |
| ≥300 | 0 | — | — | — |

- Matched load (15–40 MB/s offered): write latency p50 **28 ms** (n=169), against 52 ms in the
  twice-daily baseline. The ≥150 GB rows hold 11 samples against 324 before. This is the first
  "what settles it" branch: trim cadence fixes this drive, and spare area is the purchase property.
- `NodeDiskIOSaturation` on nx-01 fired 101 minutes in the week to 12-13 against 63 the week before, at
  about the same write volume: 3,838 GB against 3,349 GB, summed from daily
  `increase(node_disk_written_bytes_total{instance="192.168.2.58:9100",device="nvme1n1"}[1d])` (a single
  `[7d]` read gave 704 GB for the earlier week — scrape gaps make it read low). The rise is the trims'
  own busy time: 38 of the 101 firing minutes fall in minutes :44–:59 of the hour, around the `:47`
  trim, against 3 of 63 the week before. Outside that window it is 63 minutes against 60. The alert
  measures device busy time, so an hourly trim adds a short busy spike each hour; latency, the thing
  the trim was for, halved. The trim-time firing is a known consequence of the cadence, not a regression.

## What it means for purchases

For a ride/image host, ranked by the evidence above: (1) capacity / over-provisioning and steady-state
write rate without trim — 512 GB–1 TB, or enterprise drives with real spare area; (2) endurance — these
hosts write 2–3 capacities a day; (3) PLP — no effect on this symptom; (4) DRAM — no signal (the
DRAM-less SN580 on pve behaves best of the loaded drives); (5) peak IOPS — irrelevant (the BC711's
best-in-class QD128 tail predicted nothing). The comparison across drives is thin: no other drive has
taken the BC711's bursts.
