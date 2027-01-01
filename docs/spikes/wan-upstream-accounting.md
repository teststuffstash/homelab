# Spike — WAN-upstream accounting: what hits GitHub/PyPI/ghcr/… from where

_FU-205's design pass ([`follow-ups.md`](../follow-ups.md)), 2026-12-12. Origin: the two WAN-limit
incidents of 2026-09-02 — the per-IP git throttle
([`2026-09-02-anonymous-git-throttle-loop-outage.md`](../incidents/2026-09-02-anonymous-git-throttle-loop-outage.md))
and the ghcr pull storm that ADR-121 answered ([`adr.md`](../adr.md)). Status: **no decision yet**;
recommendation and rulings below._

**Grounded in:** [`CONTEXT.md`](../../CONTEXT.md) + [`ARCHITECTURE.md`](../../ARCHITECTURE.md),
the incident above (incl. its 09-03 recurrence section), [`ip-plan.md`](../ip-plan.md) (ADR-088),
[`network-physical.md`](../network-physical.md), [`router-move.md`](../router-move.md),
[`patterns/observability.md`](../patterns/observability.md), [`ci.md`](../ci.md) (the VM runners'
metering), ADR-091/ADR-121 (the mirrors), `ansible/group_vars/opnsense.yml` + the
`opnsense-system` role (NetFlow as code), `tofu/cilium.tf` (Hubble metrics). **No owning doc
covers WAN accounting** — this spike is the first. Prior art: no FU/ADR besides FU-205 matches
`netflow|flowd|insight|vlan|egress account|nftables`; ADR-088 reserves VLAN *address space*
only; the NetFlow comment in `group_vars/opnsense.yml` records the operator's 2026-09-29 note
that a home-vs-platform network split "is not planned now".

## The constraint, restated

**Family traffic must never reach the cluster** (operator, FU-205). The router is the only box
that sees every WAN byte, and it sees the family's bytes on the same interface. OPNsense's
flowd has no source-CIDR filter, so the router cannot export "only homelab flows". Any design
either (a) gives the router a structural filter (an interface carrying only homelab traffic),
(b) keeps router data on the router, or (c) counts somewhere family traffic never passes.

## What exists today — measured 2026-12-12 (read-only)

| Leg | What it sees | Live number |
|---|---|---|
| **OCI mirrors** (`registry-ghcr`, `-docker-io`, `-mcr` jobs; ADR-091) | upstream bytes, hits, misses per mirror | 7 d: ghcr **12.3 GB** pulled upstream, 395 misses / 7,724 hits; docker.io 5.3 GB, 582 / 5,302; mcr 1.9 GB, 10 / 1,210 |
| **nginx caches** (`pypi-cache`, `npm-cache`, `nix-cache`) | nothing — `access_log off`, no exporter (since 2026-12-16: `loki_process_custom_cache_*` metrics, #4628) | **blind** on 12-12 |
| **Hubble DNS** (`dns:query;sourceContext=namespace`) | lookups per name per namespace, only where the namespace's CNP turns on L7 DNS visibility | 1 d: `api.github.com` 93,772 · `github.com` 4,516 · `codeload.github.com` 3,308 · `files.pythonhosted.org` 516 · `ghcr.io`/`pypi.org`/`registry-1.docker.io` **0** (the mirrors' namespaces have no visibility). **12 of 61** namespaces report |
| **`github_rate_limit_remaining`** (github-exporter, FU-084) | the API pools per App installation / PAT | 15 resources × 8 pools = 120 series. Says nothing about the per-IP git throttle |
| **Host node-exporters** | NIC totals only (`ci-runner-node` ×2, `mgmt-node`, `jail-host-node` since #4405, `pve-node` ×2) | not per provider — `pve-node` reads ~600 GB/d tx, almost all of it LAN (Longhorn) |
| **Router NetFlow → Insight** | per LAN source IP × destination IP × port, 5-min to daily buckets | capture `lan,wan`, egress-only on `wan`, v9 to the local collector (`127.0.0.1:2056`) — the code matches the router. The `automation` API identity gets **403** on `diagnostics/networkinsight/*` (it holds only `page-diagnostics-netflow`), so no machine identity can read Insight today |

The physical layer, from [`network-physical.md`](../network-physical.md) (the capture predates the
CARP pair): **one flat L2 domain**, with the core TP-Link 10-port and the office 5-port
**unmanaged**. The only managed switch, the UniFi USW-Lite (`.11`), sits downstream. Each CARP
node has **one LAN NIC** (a virtio NIC on `vmbr0`, [`router-move.md`](../router-move.md)). Big Data's
spare `igb1-3` ports went when that box retired. The jail host `pop-os` is on **wifi**
(`192.168.2.165`), so it shares APs with the family.

Side finding, not FU-205's: `hubble_port_distribution_total` carries **65,683 series** (one per
ephemeral port) and `hubble_drop_total` **82,805**. Both weigh against Prometheus's 85 GB size
cap (`SERVICES.md`). Worth a look by whoever owns Prometheus sizing.

## Options

### A — a homelab VLAN as the router's structural filter

Homelab hosts move onto a tagged VLAN. NetFlow then captures that interface only, and the flows
go to an in-cluster collector (goflow2 or similar → Prometheus).

- **Cost: renumbering.** The VLAN is a new subnet, so every homelab host gets a new address and a
  tagged interface. That means Talos static configs on the VMs and metal nodes, the
  `machines.yaml` addresses, the BGP peers, the Talos VIP `.50`, the Proxmox bridges (made
  VLAN-aware on both hypervisors) and Matchbox (proxy-DHCP/PXE needs the same L2 as the booting
  node). ADR-088 rejected renumbering the LAN "for zero function". Accounting alone does not
  change that verdict.
- **The filter is not structural on this hardware.** The unmanaged switches pass tagged frames
  without port membership, so anything on a wire can join the VLAN. The router's per-interface
  capture still attributes correctly, but the VLAN isolates nothing.
- **What NetFlow still cannot tell you:** flows carry destination IPs, not names. GitHub is
  mappable from `GET /meta` (`git`/`api`/`web`/`packages` ranges). PyPI (Fastly) and Docker Hub
  (Cloudflare/AWS) are shared CDNs, and their IPs are not attributable. A flow also counts
  connections and bytes, not HTTP requests. The 09-02 throttle counted **anonymous requests**.
- **Inverse variant (family onto an SSID-VLAN):** ip-plan's reserved wifi-VLAN blocks (`8.0/24`
  guest, `10–14.0/24`). Only the APs and the router change. But wired family devices stay on the
  LAN, so the LAN capture still mixes, and the change reaches every family device.

### B — router data stays router-local

Insight stays where it is, read in the GUI after an incident.

- **Cost: zero.** It is live and in code.
- **Limits:** no join with cluster metrics, no alerting, destination IPs only, and a GUI read
  (not a click-op, since nothing changes, but not a feed either). A **filtered puller** (a new API
  identity with `page-diagnostics-networkinsight` that asks only for homelab source IPs) keeps
  family data off the cluster **by policy, not structure**. The identity can read everything; one
  wrong query moves family rows. That breaks the constraint's spirit and needs an operator ruling.

### C — count at the homelab sources, never at the shared wire (recommended)

Every homelab egress source is enumerable, and none of them carries family traffic. The total
is the sum of four legs.

1. **Cluster pods: Hubble.** Add a connection counter per namespace × destination name beside the
   live DNS metric. Cilium's Hubble `flows-to-world` metric (`sourceContext=namespace`,
   `destinationContext=dns`, `syn-only`) is that shape. **Unverified for Cilium 1.20:** web docs
   are out of reach here, so the settle test below checks it. Names exist only where L7 DNS
   visibility is on (12/61 namespaces, the agent namespaces that make the GitHub volume). Without
   the `ip` fallback the cardinality stays bounded by those egress allowlists. Cost: one line in
   `tofu/cilium.tf`'s `metrics.enabled` and a Cilium rollout (a [declared window](../agents/roles.md)).
2. **The mirrors (the funnel).** The registry legs are live. The three nginx caches need
   upstream accounting: a conditional `access_log` (only `$upstream_cache_status != HIT`, JSON with
   `$upstream_bytes_received`) to stdout. Alloy already ships it to Loki, and Grafana reads it with
   LogQL (`sum by (status) (count_over_time(…))`). No new component. Cost: three configmap edits.
   Because the mirrors are the designed path, the more traffic rides them, the less the other legs
   have to see.
3. **Off-cluster hosts: nftables counters → node-exporter textfile.** Covers the CI VMs, the
   [management box](../management-box.md) and the jail host.
   - **Sets:** a GitHub set built from `gh api meta` (refreshed daily; authenticated, so not a
     per-IP anonymous hit) and an `other` bucket. CDN-hosted providers are not IP-attributable.
     Instead, route those hosts through the mirrors (the VM runners' dockerd already uses the
     docker.io mirror, [`ci.md`](../ci.md)), so their CDN traffic shows up in leg 2.
   - **Export:** a timer runs `nft -j list counters` into the textfile dir. Both precedents exist:
     the runner cloud-init already writes `ci_runner_seed_info` into
     `/var/lib/prometheus/node-exporter`, and the `pve-node-exporter` role runs textfile timers.
   - **Jail host:** a **claude-jail** change, not a homelab one (`tools/jail-metrics.sh`; its
     node-exporter has no textfile collector yet). It must match **only traffic forwarded from the
     docker bridges**, never the host's own: pop-os is the operator's workstation, and its own
     browsing is personal traffic of the same kind as the family's.
   - **Cost:** one cloud-init block (both runners, rolled through `runner-maint`), one NixOS
     module, one claude-jail PR.
4. **The join: one Grafana dashboard.** Rows are providers. Columns are sources: namespaces (leg
   1), mirrors (leg 2), hosts (leg 3). Beside them sit `github_rate_limit_remaining` per pool and
   the Hubble drops for those names. One recording rule maps destination name → `provider`
   through `label_replace`, so the provider list has one home. It ships with the github-exporter's
   dashboards (`argocd/resources/github-exporter/`).

**What C does not cover:** Talos nodes' own host traffic (factory.talos.dev installer pulls,
`time.cloudflare.com`; image pulls already ride the mirrors), the hypervisors' and LXCs' apt, and
per-request counts (SYNs count connections, and HTTP/2 multiplexes). The per-IP throttle's real
quantity, **anonymous requests**, is visible only at the clone sites. The 09-03 header sweep
removed those structurally, and the incident's open question (does zero anonymous keep the
address clear) is the measure of that.

## Costs at a glance

| | A — homelab VLAN | B — router-local | C — source-side |
|---|---|---|---|
| Family data on the cluster | never, if capture is VLAN-only | never (GUI only), or by policy with a puller | never, by construction |
| Provider attribution | IP-only; CDNs ambiguous | IP-only | by name (DNS, mirror config, GitHub meta) |
| Joins with Hubble + rate limits | yes, after a collector | no | yes |
| Work | renumber the fleet + a collector | none | 1 tofu line, 3 configmaps, 2 host modules, 1 claude-jail PR, 1 dashboard |
| Coverage gap | none for homelab-VLAN hosts | none | host traffic of Talos/PVE/LXCs |

## Recommendation

**C, with B kept as the coverage cross-check.** Source-side counting meets the family
constraint by construction, not by policy. It names providers instead of guessing from CDN IPs,
and it joins with the Hubble and rate-limit series the incidents actually read. It also costs
small PRs, not a renumbering. Insight stays router-local. Its job is to answer "is a homelab
source missing from C?": an operator reads the homelab hosts' GitHub-range totals in the GUI over
one window and compares them with C's sum.

**A is not an accounting decision.** If a homelab VLAN ever lands, it lands for segmentation
(security, the wifi-VLAN plan), and per-interface NetFlow comes free with it. It should not be
built for FU-205. Build order: leg 2 first (cheapest, and it covers the 09-02 ghcr class), then
leg 1, then leg 3, then the dashboard.

## What would settle it

1. **`flows-to-world` exists in Cilium 1.20** with those options: enable it in one PR and see
   `hubble_flows_to_world_total{destination="api.github.com"}` series appear, below ~1k series
   cluster-wide. If it is absent, leg 1 falls back to the DNS metric alone (lookups as the proxy).
2. **Coverage:** one 24 h window, C's GitHub connection sum vs Insight's homelab-source GitHub
   totals (an operator GUI read). Within ~10 % means C is the view. A larger gap names the
   missing source.
3. **Loki volume** of the nginx non-HIT log over a week: an order of the misses count, so
   expected small (registry misses run ~1k/week).

## Operator rulings needed (closed list)

1. **Design:** source-side accounting (C) is FU-205's design, and the homelab VLAN leaves FU-205
   (it stays a segmentation question, unplanned per 2026-09-29). Yes / no.
2. **Insight access:** Insight stays GUI-only, with no API identity granted
   `page-diagnostics-networkinsight`. Yes / or a filtered homelab-source puller is acceptable.
3. **WAN totals:** the router's aggregate WAN interface byte counters (family-inclusive, no
   per-source breakdown) may enter Prometheus as the denominator of "how much of the WAN is
   homelab". Yes / no.
4. **Jail host leg:** the docker-bridge-scoped nftables counters land in the claude-jail repo.
   Yes / no (no means the jail host stays outside the view).
