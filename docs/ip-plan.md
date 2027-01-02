# IP plan — partitioning 192.168.0.0/16

_Decision: [`adr.md`](adr.md) ADR-088 (2026-07-13). Physical topology:
[`network-physical.md`](network-physical.md). Per-service VIP/hostname assignments:
[`/SERVICES.md`](../SERVICES.md). Machine inventory: [`/machines/`](../machines/)._

The whole `192.168.0.0/16` is ours to partition. The historical pattern — one `/24`, first ten
addresses static, everything ad hoc — produced two live ARP collisions (a HAProxy VIP on the
Matchbox LXC's address, another on the Docker host; 2026-07-13). The plan below gives every
address class its own room to grow and one hard rule to prevent that bug class forever.

## The one hard rule

**A virtual IP never lives inside a real-host range, and a real host never lives inside a VIP
range.** Real machines get an inventory entry (`machines/machines.yaml` or a
`opnsense/dnsmasq-dhcp.py` static) *before* they get an address; VIPs come only from the two VIP
blocks below. Before any assignment: `git grep <ip>` + `nmap -sn <candidates>`.

### The control-plane endpoint VIP — `192.168.2.50`, LIVE since 2026-09-22 (ADR-133, FU-243)

**The ruling:** the Kubernetes API endpoint is **`192.168.2.50`**, a single address reserved in
`2.0/24` and assignable to no real host, ever.

The hard rule above bends here because the mechanism leaves no choice, and the ruling is written
so the bug class it prevents still cannot happen. A **Talos shared VIP is not a router alias**: the
control planes campaign for it in **etcd**, and the winner adds the address to its own NIC and
sends a gratuitous ARP. So it is an L2 address that must sit in the CPs' own subnet — `3.0/24`
(router-owned, ADR-088's answer for every other VIP) cannot carry it, because OPNsense is not a
participant in the election, and routing the API through the router would make `kubectl` depend on
the router (at the time a single OPNsense; ADR-133's own "considered").

Two consequences follow, and both are load-bearing:

- **It is a real-host-shaped address held by a real NIC**, so ARP collision is prevented the same
  way a machine's address is: by reservation. `.50` is carved out of the frozen map as its own
  slot, below the node range and above the legacy mix — never in the DHCP pool, never in
  `dnsmasq-dhcp.py`, never in `machines.yaml`.
- **The election needs a quorate etcd.** The VIP is therefore a property of the etcd cluster, not
  of any node: at one member it works and cannot fail over; at two it is *less* available than one
  (quorum 2 of 2); failover is real only at three. This is why ADR-133 orders the VIP onto `cp-01`
  first and then both joins back to back, and why it never rests at two members.

Cleared before assignment (the 2026-09-20 pre-assignment check), per the procedure above: `git grep 192.168.2.50` found nothing and
`nmap -sn 192.168.2.45-70` showed `.50` down (2026-09-20).

### The router LAN is a `/24`, and `.72` was the CARP trial slot (ADR-088 as amended 2026-09-30)

**The ruling (operator, 2026-09-30):** the routers' LAN interface is **`192.168.2.0/24`** — the mask
every host and every DHCP lease (`255.255.255.0`, `opnsense/dnsmasq-dhcp.py`) already uses. Prod's
Big Data was found at `.1/22` (2026-09-29, click-ops residue, never in git): only the router saw
`0.x`–`3.x` as on-link. It kept that `/22` as the fallback until it retired (2026-10-20,
[`router-move.md`](router-move.md) §Status); the CARP pair's nodes
are `/24` from code (`opnsense/test-vm/seed-shape.py` via `scripts/opnsense-router-node.sh`).
Consequence: `3.0/24` is router-local by construction — the HAProxy VIPs sit on the router's `lo0`
and every client reaches them via `.1`, so under CARP only `.1` moves ([`router-move.md`](router-move.md)).

**`192.168.2.72` is reserved as the CARP pair's trial VIP** — the one LAN address the standing
nodes may hold while prod serves (vhid 72; `ansible/router-nodes/group_vars/opnsense.yml`). Like
`.50` it is a VIP in the real-host band by necessity (a CARP address must sit in the interface's
subnet, and `3.x` no longer is); like `.50` it is reserved: never in `machines.yaml`, the DHCP pool
or `dnsmasq-dhcp.py`. Cleared before assignment: `git grep 192.168.2.72` found nothing and
`nmap -sn 192.168.2.69,72-79` showed no host up (2026-09-30; `.69` was taken by the CA-rotation
spike's record). **Retired 2026-10-01** (`state: absent` in `router_carp_vips`, ahead of window 1 —
[`router-move.md`](router-move.md)); the address stays out of `machines.yaml` and the DHCP pool.

## The partition

| Block | CIDR | Size | Purpose |
|---|---|---|---|
| `192.168.0.0/24` | /24 | 254 | **Avoid** — the most common consumer-router default; guest/double-NAT gear collides here. Free in principle, use last. |
| `192.168.1.0/24` | /24 | 254 | **Unallocated** — was the Telia-router subnet; all Telia gear removed with the fibre move (2026), so it's free (same consumer-default caveat as `0.0/24`). Carved: the **isolated test-router LAN** — `opnsense-test`'s LAN on nx-02's port-less `vmbr1` and, separately, the rebuild drill's (`opnsense-drill`) on the port-less `vmbr2` — two segments, so the two `.1`s never meet; never routed from `2.0/24` ([`opnsense-test-vm.md`](opnsense-test-vm.md), FU-297); `.1` is OPNsense's own factory LAN address, so the test box keeps the default shape. |
| `192.168.2.0/24` | /24 | 254 | **Infra LAN (live, frozen map)** — `.1` the router pair's CARP VIP ([`router-move.md`](router-move.md)) · `.2–.49` legacy static/VIP mix (no NEW VIPs here) · **`.50` control-plane endpoint VIP** (reserved, never a real host — ADR-133, ruling above) · `.51–.99` cluster nodes & servers (`.72` = the CARP trial VIP, retired 2026-10-01 — ruling above) · `.100–.245` DHCP pool. |
| `192.168.3.0/24` | /24 | 254 | **Router-owned service VIPs** (OPNsense HAProxy IP aliases). Never a real host, so ARP collision is impossible by construction. Convention: **last octet mirrors the backend's cluster VIP** (`.3.19` → `.40.19`). |
| `192.168.4.0/22` | /22 | 1022 | **IoT VLAN** — the ESP32-per-radiator/valve endgame (“couple hundred, definitely < 1000”). |
| `192.168.8.0/24` | /24 | 254 | **Guest VLAN** (wifi-password → VLAN steering; firewalled off `2.0/24`, `3.0/24`, `32.0/19`). |
| `192.168.9.0/24` | /24 | 254 | **Lab / DMZ VLAN.** |
| `192.168.10.0/24`–`14.0/24` | 5×/24 | — | Future VLANs (one subnet per SSID/segment as the wifi-VLAN plan lands). |
| `192.168.15.0/24` | /24 | 254 | **Management segment (reserved 2026-09-30)** — the BMCs behind the management box's second NIC, on their own switch; static only, no DHCP, never routed from `2.0/24` ([`management-box.md`](management-box.md) §MB4 item 7). Per-host addresses live in `machines.yaml` (`bmc:`), not here. |
| `192.168.16.0/20` | /20 | 4094 | **Physical expansion** — new machine subnets when `2.0/24` fills; carve /24s from the bottom. |
| `192.168.32.0/19` | /19 | 8190 | **Cluster BGP service VIPs** (Cilium LBIPAM, routed — this is where “no upper bound” growth belongs). Contains the live `192.168.40.0/24` pool. Per-stack isolation later = one /24 pool per stack carved from here (composable via the agentstack claim); **not yet** — the single shared `40.0/24` stays until a stack actually needs its own pool/policy. |
| `192.168.64.0/18` | /18 | 16382 | **Routed-virtual overflow** — more BGP pools, VPN client ranges, whatever routes rather than ARPs. Carved: `64.0/24` = WireGuard road-warrior clients (ADR-090; router `.64.1`, peers `.64.10+`). |
| `192.168.128.0/17` | /17 | 32766 | **Unallocated** — half the /16 untouched on purpose. |

## Why the shape

- **Physical vs virtual scale differently.** Physical tops out ~1000 (house fully sensored) and
  each device ARPs on an L2 segment → per-VLAN /24–/22 subnets. Virtual/service IPs are
  *routed* (BGP) or router-owned aliases — no ARP, no L2 constraint → give them the big blocks
  (`/19` + `/18` ≈ 24k addresses) where "thousands of statics" costs nothing.
- **Router-owned VIPs outside the host subnet** (`3.0/24`): OPNsense carries the alias, LAN
  clients reach it via their default gateway — one extra hop through the router that HAProxy
  traffic takes anyway. Validated live with the transcripts VIP (2026-07-13).
- **VLAN plan fits without touching this table:** each new SSID/VLAN takes the next subnet from
  the VLAN blocks; DHCP pool top-half, statics bottom-half, same as `2.0/24` today.
- **Existing `2.0/24` VIPs** (`.2`–`.29`: ha, grafana, prometheus, alertmanager, forgejo,
  garage-s3, argocd, infisical) all migrated to `3.0/24` (FU-071 archived 2026-07-13) — new exposures
  land in `3.0/24` from day one. The haproxy role rebinds on VIP change; stale aliases + Unbound
  overrides need the API cleanup (see `ansible/group_vars/opnsense.yml` header).
- **Per-stack subdomain delegation** (ADR-092): a stack that opts in gets ONE VIP pair for its
  whole `*.<stack>.teststuff.net` — a `3.0/24` HAProxy wildcard-TLS VIP mirroring the stack's
  in-cluster Gateway VIP (`40.x`), and a WILDCARD Unbound override so every `<svc>.<stack>` name
  resolves to it. First: **oracle** `3.22 ↔ 40.22` (40.20/.21/.31 = registry mirrors, ADR-091). New
  names under the subdomain cost **no** new VIP — the in-cluster gateway host-routes them.
  Assigned so far: **oracle** `3.22 ↔ 40.22`, **sleep** `3.26 ↔ 40.26`, **circles** `3.28 ↔ 40.28`, **registry** `3.33 ↔ 40.33` (first-party registry, ADR-121), **homelab** `3.36 ↔ 40.36` (the platform's own delegation, 2026-10-16 — `gateway-specs.homelab` first; Gateway in `argocd/resources/homelab-gateway/`), **idp** `3.37 ↔ 40.37` (declared 2026-12-27; Gateway in idp-iac, ns `idp-system`); plain LB (no HAProxy pair): `40.29` otel-collector OTLP · `40.30` free (the OpenCode usage ingest, deleted with the old proxy, #4822) · `40.32` Loki scoped read door (ADR-118) — per-address truth is `SERVICES.md`, this doc only governs ranges
  (2026-08-04 — `40.10`–`40.27` were all taken, so the mirror convention put circles at `.28`). This is
  the near-term step before a stack graduates to its own `40.0/24`-style pool (the `32.0/19` note).
