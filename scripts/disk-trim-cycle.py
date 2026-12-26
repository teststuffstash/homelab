#!/usr/bin/env python3
"""disk-trim-cycle — one disk's write latency against GB written since its last TRIM.

The measurement behind docs/spikes/ephemeral-trim-cadence.md: read node-exporter's counters for
ONE device from Prometheus, find the trims (discarded-sector jumps), and bin the busy samples by
how many GB were written since the last trim. If latency rises across a trim cycle at a constant
offered load, the drive is running out of known-free blocks (FTL garbage collection), and a
shorter trim cadence or more spare area is the fix — not power-loss protection, not DRAM.

  python3 scripts/disk-trim-cycle.py --instance 192.168.2.58:9100 --device nvme1n1 \
      --start 2026-11-23T00:00:00Z --end 2026-12-05T21:00:00Z

Prometheus: $PROMETHEUS (in-cluster) or, by default, the jail's
`devbox run -- kubectl --kubeconfig tofu/kubeconfig get --raw` service proxy. Read-only. Each series is max()-collapsed: a node-exporter pod roll splits a device's counters by `pod`.
"""
import argparse
import datetime as dt
import json
import os
import statistics
import subprocess
import sys
import urllib.parse
import urllib.request

PROXY = "/api/v1/namespaces/monitoring/services/kube-prometheus-stack-prometheus:9090/proxy"
BINS = [(0, 25), (25, 75), (75, 150), (150, 300), (300, 10**9)]


def ts(s: str) -> float:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def query_range(expr: str, start: float, end: float, step: int) -> dict[float, float]:
    path = "/api/v1/query_range?" + urllib.parse.urlencode(
        {"query": expr, "start": f"{start:.0f}", "end": f"{end:.0f}", "step": str(step)})
    if os.environ.get("PROMETHEUS"):
        with urllib.request.urlopen(os.environ["PROMETHEUS"] + path, timeout=120) as r:
            doc = json.load(r)
    else:
        out = subprocess.run(["devbox", "run", "-q", "--", "kubectl", "--kubeconfig", "tofu/kubeconfig",
                              "get", "--raw", PROXY + path], capture_output=True, text=True, check=True).stdout
        doc = json.loads(out)
    if doc.get("status") != "success":
        sys.exit(f"query failed: {expr}: {doc}")
    res = doc["data"]["result"]
    if len(res) != 1:
        sys.exit(f"expected one series, got {len(res)}: {expr}")
    return {float(t): float(v) for t, v in res[0]["values"] if v not in ("NaN", "+Inf", "-Inf")}


def p50(xs):
    return statistics.median(xs) if xs else float("nan")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--instance", required=True)
    ap.add_argument("--device", required=True)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--step", type=int, default=300)
    ap.add_argument("--busy-min", type=float, default=0.02, help="io_time fraction that counts as a busy sample")
    ap.add_argument("--trim-gb", type=float, default=1.0, help="discarded GB in one step that marks a trim")
    a = ap.parse_args()
    s, e, w = ts(a.start), ts(a.end), f"{a.step}s"
    sel = f'instance="{a.instance}",device="{a.device}"'
    written = query_range(f"max(increase(node_disk_written_bytes_total{{{sel}}}[{w}]))", s, e, a.step)
    wtime = query_range(f"max(increase(node_disk_write_time_seconds_total{{{sel}}}[{w}]))", s, e, a.step)
    writes = query_range(f"max(increase(node_disk_writes_completed_total{{{sel}}}[{w}]))", s, e, a.step)
    busy = query_range(f"max(rate(node_disk_io_time_seconds_total{{{sel}}}[{w}]))", s, e, a.step)
    disc = query_range(f"max(increase(node_disk_discarded_sectors_total{{{sel}}}[{w}]) * 512)", s, e, a.step)

    since, trims, rows = None, 0, []
    for t in sorted(written):
        if disc.get(t, 0) / 1e9 >= a.trim_gb:
            since, trims = 0.0, trims + 1
            continue  # the trim's own step is not a steady-state sample
        if since is None:
            continue  # before the first trim in the window: GB-since-trim unknown
        since += written[t] / 1e9
        b, n = busy.get(t, 0), writes.get(t, 0)
        if b < a.busy_min or n <= 0 or t not in wtime:
            continue
        rows.append({"since": since, "lat_ms": wtime[t] / n * 1000,
                     "drain": written[t] / a.step / b / 1e6, "offered": written[t] / a.step / 1e6})
    print(f"{a.instance} {a.device}  {a.start} → {a.end}  step {a.step}s  trims seen: {trims}  busy samples: {len(rows)}")
    print("| GB since trim | n | MB/s while busy p50 | write latency p50 | offered MB/s p50 |")
    print("|---|---:|---:|---:|---:|")
    for lo, hi in BINS:
        r = [x for x in rows if lo <= x["since"] < hi]
        label = f"{lo}–{hi}" if hi < 10**9 else f"≥{lo}"
        print(f"| {label} | {len(r)} | {p50([x['drain'] for x in r]):.0f} | {p50([x['lat_ms'] for x in r]):.0f} ms | {p50([x['offered'] for x in r]):.1f} |")
    m = [x["lat_ms"] for x in rows if 15 <= x["offered"] <= 40]
    print(f"matched load (15–40 MB/s offered): n={len(m)}  write latency p50 {p50(m):.0f} ms")
    return 0


if __name__ == "__main__":
    sys.exit(main())
