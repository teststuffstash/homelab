# The router move — Big Data → a from-git VM on nx-02

_Sub-steps 1–3 of [ROADMAP](../ROADMAP.md) §HA model step 2 (the CARP sequence); tracked on
FU-297 ([`follow-ups.md`](follow-ups.md)) — part of that item, not a new one. The proving ground
is the test VM + rebuild drill, [`opnsense-test-vm.md`](opnsense-test-vm.md); the rehearsal of THIS
move is that drill's router shape (§The router rehearsal there). Addresses: [`ip-plan.md`](ip-plan.md)._

**The move:** the router stops being the HP desktop "Big Data" (`em0` WAN, an Intel 4-port card
as LAN) and becomes a VM on `nx-02`, built from git: WAN = nx-02's `eno2` by PCI passthrough,
LAN = a virtio NIC on `vmbr0`. It keeps **`192.168.2.1`** — so the move changes no consumer's
address, and the only things that must come across are the router's **identity**. Big Data stays
cabled and powered off as the fallback for 1–2 weeks, then retires (retired 2026-10-20 — §Status). **Since ADR-144 (2026-09-30)
the move is to a CARP PAIR built beside Big Data** — the nx-02 VM and a `pve` VM (which gets a
single-port x1 NIC for its WAN; Big Data's card never moves), each standing at its own LAN IP
before the window; the identity below is carried onto both.

## What the consumers need — the single-router inventory (2026-09-29)

Every git-tracked reference to the router, sorted by what the move needs from it. Grep method:
`192\.168\.2\.1([^0-9]|$)`, `opnsense-fw`, `opnsense.teststuff.net`, `OPN_HOST`, `OPN_API_*`,
ASN 64512, `wg.teststuff.net`, ddclient — history prose (TICK-LOG, archive, incidents, ADR text)
excluded.

**(A) the service address — nothing to do while the router keeps `.1`.** Gateway + DNS + NTP
everywhere: tofu `var.gateway`/`var.nameservers` (`tofu/variables.tf`; its own copy in
`tofu/provisioning/variables.tf`), DHCP options 3/6 (`opnsense/dnsmasq-dhcp.py`), the box's
networkd + timesyncd (`mgmt/nixos/hosts/mgmt/default.nix`), ESPHome SNTP, the WireGuard clients'
DNS (`group_vars/opnsense.yml`), tuya-egress's NTP redirect, the `unbound-github` probe + its
alert (`argocd/resources/blackbox/blackbox.yaml`), stack-lint's `dig`, the agentstack CNP's
dead `:53` leg. Cilium's BGP peer (`tofu/cilium-bgp.tf` `opnsense_ip`) and the router-id
(`group_vars` `bgp_router_id`, duplicated in the bgp role's defaults) are `.1` too — same
address, same ASN, so the sessions re-form against the new box with no config change.

**(B) the management/API address — nothing to do for this move; everything for CARP.** Its one
home is `ansible/inventory.yml` (`opnsense-fw`'s `ansible_host`): the plays, the FU-013 user
mint, the test VM, the drill's `PROD` and `scripts/wireguard-client.sh` all read it (the last
two since 2026-09-30). Literals that stay, each for a reason: the `OPN_HOST` defaults of
`opnsense/dnsmasq-dhcp.py` + `opnsense/tuya-egress.py` (stdlib-only scripts — the toolchain's
python has no YAML; `OPN_HOST` overrides them); the backup CronJob's `OPNSENSE_ADDR` + its
NetworkPolicy `toCIDR` (`argocd/resources/opnsense-config-backup/` — cluster manifests cannot
read the inventory); and the second guards (`guard.yml`, `opnsense-test-vm.sh`, the drill's own
host check, dnsmasq-dhcp's remap refusal), which are deliberately independent of the inventory
so a wrong inventory cannot aim a harness at prod. While the router is one box at `.1` all of
them stay right. CARP gives each node its own address and makes `.1` a VIP: then these must
become per-node (the inventory grows a host per node; everything else derives from it), the
Cilium peer list gets one entry per node (BGP to a VIP breaks on failover), each node gets its
own router-id, and `CiliumBGPAllSessionsDown` changes meaning with two peers. Since ADR-144 the
inventory half starts at sub-step 2 (each standing node is its own host from day one); the Cilium
peers, router-ids and the alert's meaning land with the CARP trial and the window (sub-steps 2–3).
**At window 1 the prod inventory flips** (ADR-145): `opnsense-fw` leaves `ansible/inventory.yml`
and `ansible/ansible.cfg` loads `router-nodes/inventory.yml` beside it, so a plain
`scripts/opnsense-playbook.sh` run converges each node with its own host vars — never the `.1`
VIP with prod's defaults (router-id `.1`, HAProxy VIPs on `lan`, which would break the live node).
The inventory consumers (the drill's `PROD`, the test VM's guard, `scripts/wireguard-client.sh`)
read the live hosts (no `opnsense_standby: true`) across both files — two since window 2: the
test VM's guard and `wireguard-client.sh` take the first (either node answers the API), the
drill scores against the MASTER (lowest `router_carp_advskew`); the guards also refuse every
node. The literals above stay right: each reaches the router at `.1`, now the CARP VIP.

**(C) identity — must come across, or a consumer breaks.** The next section.

Also physical, not code: `sensor.plug_opnsense_power` (HA `power.yaml`, the dashboard,
`machines.yaml` `plug`/`idle_w`) measures Big Data — meaningless for a VM; retire at sub-step 3.

## The identity the new router carries

| Identity | Consumer that breaks without it | Mechanism | State |
|---|---|---|---|
| Certificates + CAs (17 LE certs, refids intact) + the web GUI's `ssl-certref` | every HAProxy frontend (binds by refid), the GUI name | **carried from the newest FU-013 backup** at seed time (`opnsense/test-vm/seed-shape.py` `trust`) | operator ruling 2026-09-29; rehearsal-proven (below) |
| The registered ACME account + its certificate rows | renewal; a fresh account would re-register (FU-298's 404) and re-issue 17 certs against LE's weekly limit | carried (`acme`) — acme.sh renews on its 60-day clock from there **only once the AcmeClient cron job exists**, and that job is NOT identity: the plugin creates it in `settings/fetchCronIntegration` (a GUI-page call; an API settings write never makes it), so both rebuilt nodes ran with auto-renewal ON and no job — nothing renewed from 09-29 to 2026-10-26 (`LanCertExpiringSoon`, #2927; the acme role now makes the call). A BACKUP cannot order at all (no WAN link behind the gate), so its renewal path is the carry: `scripts/opnsense-cert-carry.sh <master> <backup>` copies each renewed cert+key from the MASTER's trust store onto the BACKUP under the same refid and reconfigures its HAProxy (the acme role skips sign+poll on a BACKUP), run nightly by the management box as the `automation` API user ([`management-box.md`](management-box.md) §Router certificate carry) | same; cron gap found 2026-10-26 |
| API users `backup-puller`, `automation` + their keys; root's API key | the backup CronJob's ESO secret, the box's `OPN_API_*` belts, every playbook | carried (`api-users`: the users with their hashed keys; root's prod key lines appended to the seed's own) — no key is re-minted, so nothing in the wallet/Infisical flips. A user added to the list after the build (prod lacks it, so it is not carried) gets ONE pair on every node from the users play: minted once, installed on the other node ([runbook §OPNsense config backup](runbook.md#opnsense-config-backup--click-detector-fu-013)) | rehearsal-proven (below); the users role then finds each user WITH a key and mints nothing |
| WAN MAC (`em0`, `machines.yaml` `opnsense.wan_mac`) | the ISP lease (and the public IP ddclient publishes) | `spoofmac` on `igb0` | rehearsal-proven (below) |
| WireGuard server keypair | the two client configs | **carried** (`wireguard`: the whole section — operator 2026-09-30 chose (a) over (b) export to the wallet + an import path and (c) re-issue both clients: the key already rides every encrypted backup, and no client is touched; (c) stays the lost-everything fallback, (b) returns with CARP's shared-key question) | rehearsal-proven (below): `wg_handshake` |
| root password | the console / GUI login (the VM's break-glass: nx-02's console) | **the router's own wallet entry `opnsense-root-password`** (operator 2026-09-30 chose it over carrying prod's hash: root becomes rebuildable from the wallet like every other secret) — the seed renders its hash; Big Data keeps its own, so the fallback's login is unchanged | rehearsal-proven (below): `root_password` |
| hostname | the GUI title, syslog | prod reads `OPNsense`; the seed writes one — the cutover seed must write prod's | trivial, at the cutover build |

The carry takes **only identity** — never anything a play owns: the plays converge the rest from
git, and the drill's score says how much of prod that is.

## The cutover — a config flip plus two windows

**The standing nodes** (ADR-144 — this replaces the management-path fork: a temporary
management NIC, a tunnel into an isolated bridge, a permanent management segment). Each node is
built in its final shape and **stands on the real LAN at its own address before the window**:
nx-02's at `192.168.2.70`, pve's at `192.168.2.71` (`/24` — ADR-088 as amended 2026-09-30; Big Data's own
`/22` is click-ops residue it keeps as the fallback). That address is the node's `ansible_host` for good, so the jail
manages it like any host and nothing is re-addressed later. Until the window a standing node must
be **inert** — every address and every outbound act prod owns stays prod's:

- no `.1`, and **none of prod's HAProxy VIP aliases** (`192.168.3.0/24`): a second holder on the
  same LAN is an ARP collision that breaks prod's services. Not even as CARP VIPs — with no other
  CARP speaker a node promotes itself to master and answers ARP;
- DHCP off (dnsmasq), BGP neighbours silent (FRR off or no neighbours), ddclient off;
- **ACME renewal off**: the carried certs would otherwise renew FROM the node — a real LE order and
  a Cloudflare TXT write with prod's token, racing prod's own renewal (the drill refuses at 58 days
  for the same reason; a standing node lives past that);
- its WAN uncabled (it wears `em0`'s MAC — the bootstrap refuses carrier).

**The standby profile** is one knob, `opnsense_standby` (`ansible/group_vars/opnsense.yml`,
default false; a standing node's host_vars set it true, the cutover converges it false), plus
`OPN_DHCP_ENABLE=0` for `opnsense/dnsmasq-dhcp.py`. Per rule: the BGP neighbours stay configured
but **disabled**; the ACME client's global **auto-renewal off**; ddclient **disabled**; dnsmasq
converged but **off**; the HAProxy service VIPs on **`lo0`** instead of `lan`
(`haproxy_vip_interface`), so HAProxy binds and serves but no LAN ARP answers for them. **On a
node `lo0` is permanent, not a standby rule** (ADR-088 as amended: the nodes' LAN is a `/24`, so
`192.168.3.0/24` is router-local — every client reaches it via `.1`, and only `.1` needs CARP;
the inventory pins `haproxy_vip_interface: lo0` per node). Proven 2026-09-30: a `/32` route on the
pve host sending grafana's `3.11` via `.71` → HTTP 200 from the node's HAProxy. The role clears
each address from the other interface, so a flip never leaves two holders. `.1` is the node's seed (its own LAN address), not
the plays. Proof: `scripts/opnsense-drill.sh --router --standby` has one probe per rule (`standby_*`
in the report). CARP is learned on the pair meanwhile with a trial VIP from `192.168.3.0/24` that
prod does not hold (**The CARP trial**, below). The WAN: pve's is a Realtek x1 card (TP-LINK TG-3468, in hand 2026-09-30) —
Linux drives it, bridged on the host (virtio into the VM, never passthrough: FreeBSD's Realtek
driver and the X99 chipset slot's IOMMU grouping both argue against it). **nx-02's `eno2` moves to
the same bridged shape** (operator, 2026-09-30: *"bridged if there is no performance penalty"*), so
the two nodes are identical. Both WANs are 1 GbE (I350, RTL8168), so the bar is NAT'd line rate
through virtio. **Measured 2026-09-30 — no penalty, so nx-02 is bridged:**
`opnsense-drill.sh --router --wan bridged` (2 vCPU, `queues=2`, offloads off as converged) pushed
2988–3256 Mbit/s through NAT → `vtnet2` → the host bridge, 1 and 4 streams both ways — about 3× line
rate — and leased on the spoofed MAC through the bridge (`wan_lease`). Score 0. Web reports agree:
1 Gbit/s over virtio is routine on this CPU class, and passthrough buys CPU headroom, not throughput
(the numbers + sources: [`opnsense-test-vm.md`](opnsense-test-vm.md) §The router rehearsal). Two knobs
that matter: the WAN NIC stays `firewall=0` (Proxmox's `macfilter` would drop the spoofed source
MAC), and OPNsense 26.7's pf SYN cookies must not be `always` on vtnet (opnsense/src#326). pve's
RTL8168 is the part to watch (the r8169 "transmit queue timed out" class on PVE 8). The dark-WAN
guard has the bridged variant (host port carrier 0, enslaved, bridge without an address).

**Building a standing node** (nx-02's first, pve's the same shape). tofu owns the hardware
(`tofu/opnsense-router.tf`: the WAN bridge `vmbr3` = `eno2` alone with no address, and the VM, net0 =
`vmbr0` LAN with a fixed MAC, net1 = `vmbr3` WAN, created stopped) — applied through the box in a
window, since a bridge is a host network change. Then `bash scripts/opnsense-router-node.sh build nx02`:

1. **kill switch** armed on the hypervisor before anything boots — tcpdump on the node's LAN tap,
   inbound only (every frame the VM emits, whatever the source MAC — a CARP address speaks from
   its virtual MAC), waits for one frame that would mean it is not inert (an ARP claiming `.1` or
   a `3.0/24` VIP, a DHCP server reply, a BGP SYN, anything sourced from `.1`/`3.0/24`, an IPv6
   RA — no exemptions: under the `/24` no `3.x` is ever legitimate from a node) and
   `qm stop`s the VM, then latches `onboot 0` so a host reboot does not bring it back (drift
   against tofu's `on_boot = true` — re-enabling is a reviewed apply. That drift also WEDGES the box's
   apply loop: every master plans `on_boot false → true` and is refused, until git declares `false` —
   #2180 did it by hand after the 2026-10-02 trip; moot since windows 1–2 retired both nodes' kill
   switches — `pve_router_live_vmids` in both hypervisors' host_vars); proven by injecting an ARP
   claim for `.1` from the node's MAC (tripped in <1 s). It is the hypervisor's
   `router-killswitch@<vmid>` unit (`ansible/pve-router-killswitch.yml`, the vmid in the host's
   `host_vars`), enabled at every host boot and ordered before `pve-guests`, so it keeps working
   when the LAN does not and stays armed while the node stands; tofu's `on_boot = true` lands in
   the change that lists the vmid;
2. **seed + first boot** — the config importer with the `standing` seed shape (LAN `.70/24`, WAN
   DHCP on `em0`'s MAC, DHCP off, ACME auto-renewal off, a LAN gateway to prod's `.1` for its own
   egress, no interface gateway on LAN so pf adds no `reply-to`) and the identity carried from the
   newest FU-013 backup (`scripts/opnsense-backup-fetch.sh`); root's API keys are exactly prod's;
3. **converge** every router play against `ansible/router-nodes/inventory.yml` with
   `opnsense_standby: true` from the first write (not `opnsense-users`: the users are carried),
   then `dnsmasq-dhcp.py` with `OPN_DHCP_ENABLE=0` and `tuya-egress.py`;
4. **check** (also its own read-only verb) — the inert rules read back over the API (LAN address,
   every HAProxy VIP on `lo0`, BGP neighbours disabled, DHCP off — dnsmasq AND Kea, its HA hook too
   (since 2026-10-08; before that a standby node's Kea went unread) — ddclient/ACME renewal off, the switch
   armed and never tripped) and prod unharmed (`.1` at Big Data's MAC, Unbound answering, a
   HAProxy name serving). Since 2026-11-21 it also asks the node's OWN Unbound (on its LAN
   address), whatever its CARP role: `.1` answering says nothing about a BACKUP whose resolver is
   down — the node that then took `.1` with a full disk (docs/incidents/2026-11-20-nx-02-boot-disk.md).

**Disk size** (2026-11-21). Each node's disk (`size` in `tofu/opnsense-router.tf`) holds 30 days of
logs — OPNsense's default ~31-day keep of `/var/log/filter` (~110 MB/day) plus `/var/log/haproxy` —
and firmware headroom: 32 GB, a thin LV (only used blocks allocate). The 8 GB it was born with
filled to 108 % and Unbound could not start after a cold boot (the incident above); the ruling was
to keep the retention and size the disk for it. Growing `size` is an in-place tofu update; the guest
filesystem (UFS straight on `da0`, label `ufs/OPNsense_Nano`, no partition table) then grows online
with one command on the node: `growfs -y /dev/ufs/OPNsense_Nano`. The belt's disk reading
(`mgmt_router_disk_*`, `MgmtRouterDiskLow` — docs/management-box.md §MB2) is what notices the next fill.

**The CARP trial** (2026-09-30, both nodes standing). `ansible/opnsense-carp.yml` puts one `carp`
VIP per `router_carp_vips` entry (`ansible/router-nodes/group_vars/opnsense.yml` — router nodes
only, so prod, the test VM and the drill run it as a no-op) on each node's LAN, with the node's
`router_carp_advskew` from the inventory: **nx-02 0 = MASTER, pve 100 = BACKUP** (swapped by ADR-145; ROADMAP §HA
step 2). No XMLRPC sync — both get the list from git; the VHID password is the wallet's
`opnsense-carp-password` (env `OPN_CARP_PASSWORD`, exported by `router-node.sh converge`). The trial
VIP is the reserved **`192.168.2.72/24`, vhid 72** (virtual MAC `00:00:5e:00:01:48`; `ip-plan.md`),
the only address the role accepts while a node stands — the first run used `192.168.3.250/22`
until the `/24` ruling made `3.x` router-local. The kill switch captures inbound on the tap: CARP
advertises FROM the virtual MAC, which a source-MAC filter never sees. `check` reads
each VIP's state (MASTER/BACKUP pass; INIT/absent fail).

Measured on the first run (`3.250`, 10 Hz ping from the nx-02 host via prod's `.1`; the mechanics
are the address-independent part — the drills re-measure on `.72`):

| Event | Loss |
|---|---|
| MASTER enters CARP maintenance mode (API `diagnostics/interface/carp_status/maintenance`; demotion 240) | **0 / 193** |
| it leaves maintenance — preempts back | **0 / 193** |
| MASTER VM hard-stopped (`qm stop`, the host-death stand-in) | **2.6 s** (26 probes) — 3 × advbase 1 s |
| the stopped MASTER boots and re-takes | **0** |

So a planned move (firmware, a hypervisor reboot) loses no probe by entering maintenance first, and an
unplanned one costs ~3 s. That is for flows whose states the pair syncs: a connection on a `no-sync` rule (HAProxy's, and
outbound HTTPS — §pfsync, "The two rules are code") is cut by every move of `.1`, planned or not. The window's first step can be the CARP VIP itself — the trial found no
reason to shrink it to a plain address. **Not yet exercised at the trial:** dnsmasq active/passive, and one Cilium peer + one router-id per node
(pfsync: below) — both done since: Kea HA and per-node peers/router-ids (§The two windows). (The HAProxy VIPs need no CARP at all under the `/24` ruling.)

**pfsync** (2026-09-30): the same play sets it on each node — `lan`, unicast to the OTHER node's
inventory address, version **pinned `1400`**, preempt on, no XMLRPC (`synchronize_to_ip` empty).
The pin is deliberate: 26.7 offers a `1500` format the collection cannot select yet, and a pinned
format is what keeps a rolling major on one wire format (both nodes read the same line). Proven:
two TCP sessions to the trial VIP on the MASTER appear on the BACKUP as `ESTABLISHED:ESTABLISHED`;
`check` reads the setting. Whether a *routed* flow survives a failover is the fake-ISP drill's
question (only NAT'd flows through the pair make it meaningful).

**HAProxy's own connections are NOT synced** (2026-10-13, FU-312). Bulk pulls through HAProxy froze
mid-stream (the 8.5 GB ert-corpus roll). pf on the MASTER dropped the client's ACKs as `BAD state`:
the client acknowledged data pf had not recorded the router sending (`ackskew` beyond
±MAXACKWINDOW). The `opnsense-haproxy` role now passes LAN → `192.168.3.0/24` with `nopfsync` and
turns the anti-lockout rule off (it precedes every automation rule and matched the VIPs as
`(self)`). These states cannot survive a failover anyway, since the socket lives in the master's
HAProxy, so not syncing them costs nothing.

*Rechecked the same evening — three corrections.* (1) **The mechanism is real and is in the code.**
FreeBSD 15.1 `sys/netpfil/pf/if_pfsync.c`, `pfsync_in_upd_c`: when a received update is stale in
exactly one direction (`sync == 1`), the `sync < 2` branch still copies the peer's `dst` over the
live state, then `pfsyncs_stale++` and the receiver sends its own copy back. The BACKUP never
processes a packet on these states (`0:0 pkts` on every copy), so the only way it emits an update is
that echo — a MASTER update it deemed stale (two vtnet queues, four pfsync buckets: consecutive
update packets can reorder). The echo lands on the MASTER with `dst.seqlo` behind the data sender's
true edge, and the next ACK from the other side is `BAD state`. (2) **#2532 covers only the client
leg.** Every HAProxy connection has two pf states: `LAN → 192.168.3.x:443` (now `no-sync`, verified
on a fresh connection: rule `7c739348…`, no copy on the BACKUP) and the router-originated
`192.168.2.70 → 192.168.40.x` backend leg, created by the generated `pass out log all` rule and
still synced (the BACKUP holds copies). A 2×16 parallel pod pull raised `stale states` on both
nodes (+33/+47 in 30 s) and the MASTER logged 28 `BAD state` drops with `ackskew=-177590` on
`192.168.2.70:14285 → 192.168.40.33:80` — the router's own ACKs to the registry — coincident with
one more stale update. That is the "stall on a no-sync state": the frozen leg was the other one.
A single sequential client at 5–7 MB/s never triggered it (0/12, counters flat). (3) **The stall
counts measured FU-280, not pf.** With the router out of the path entirely (pods →
`http://192.168.40.33`), the same detector (<20 KB/s for 30 s) tripped 22 of 32; via the router,
51 of 64, with pf dropping packets for ~2 s in one of the two rounds. The registry volume reads at
~8–10 MB/s in 4 MiB IOs with 0.5–8.4 s per read (`longhorn_volume_read_*`, 16:07–16:10Z), so 32
parallel readers starve each other past any 30-s window. The earlier A/B (5/32 vs 0/32, ~8/76 vs
1/48) ran the same shape and is noise-dominated; it cannot measure pfsync's share. Next for the pf
class: `nopfsync` on the router-originated leg too (`pass out` from `(self)`, ahead of the generated
rule). A Talos mirror to `http://192.168.40.33` would remove the pf class but not the slowness.
**Done the same evening (#2535, applied both nodes ~16:50Z):** the `opnsense-haproxy` role's second
rule — `pass out quick on lan proto tcp to 192.168.32.0/19 nopfsync`, after the generated non-quick
pass-out rule — and the same 2×16 pull then ran with `stale`/`state-mismatch` flat on both nodes and
zero `BAD state` lines (28 before). Every HAProxy connection is now unsynced on both legs; the
forwarded and NAT states still sync.
**The NAT states are the remaining leg (read 2026-12-21, not fixed):** the MASTER, then on 26.7.5, dropped pod → GitHub
flows as BAD state in the :00/:30 clone bursts (`state-mismatch` +1,815 in 20 s; `GitFetchStalls` is the detector).
The operator's ruling: detector first, then `no-sync` on the outbound NAT for WAN TCP 443, as code, in a window. Both nodes run
26.7.11p3 since 2026-12-26, so read `state-mismatch` for a few days on that pf before building it (FU-297).
**Read on 26.7.11p3 (2026-12-28, #5613): it still climbs, and the stalls follow the jumps.** `pfctl -si` +
`netstat -s -p pfsync` on both nodes every 10 s, 10:11Z → 20:11Z, opnsense-nx02 MASTER throughout. The MASTER's
`state-mismatch` went 8,619 → 68,134 (+59,515) in three episodes and stayed almost flat outside them (2–14 per hour
from 14:00Z on); the BACKUP's stayed at 236. The two large episodes are pfsync stale-state storms on both nodes; the third is small on both (BACKUP +5,032
stale states). Each stalled clone (`git_fetch_tail_stall` series born, 30-s steps) follows one within minutes:

| Episode (Z) | MASTER `state-mismatch` | MASTER stale states | Largest 10-s sample | Stalls born (Z) |
|---|---|---|---|---|
| 10:40:01 → 10:55:03 | +46,800 | +476,600 | +15,072 at 10:42:32 | 10:42:00, 10:44:30, 10:52:00 |
| 11:00:34 → 11:00:54 | +10,566 | +49,510 | +7,836 at 11:00:44 | 11:02:30 |
| 13:06:57 → 13:07:37 | +1,483 | +2,170 | +653 at 13:07:17 | 13:09:30 |

Three corrections to the 12-21 picture. (1) **The trigger is a burst of GitHub flows, not the clock**: the 09:30Z,
10:00Z and 14:00Z–20:00Z cron bursts were flat (0 to +16) with no stall; the episodes are CI-ride load (at 10:40Z the
port-443 states came mostly from nx-01 and wk-04, to GitHub `140.82.0.0/16` and Fastly `199.232.0.0/16`). (2) **A
stale storm alone drops little**: 12:37Z had +112,000 stale states on the MASTER (+257,000 on the BACKUP) and only
+321 `state-mismatch`, no stall. (3) **Every NAT'd flow is two synced states on the MASTER** — the LAN-in state (the
default LAN allow rule) and the WAN-out NAT state (the generated `route-to` pass-out rule) — so the `no-sync` fix is a
rule for each leg, as #2532 + #2535 were for HAProxy.

**The cause is a known kernel bug, and `no-sync` is a temporary workaround (found 2026-12-29).** FreeBSD PR 298646
(OPNsense [`opnsense/src#327`](https://github.com/opnsense/src/issues/327), open): when `pfsync_in_upd` /
`pfsync_in_upd_c` judge an update stale on one side they still copy the peer's `dst` TCP window, so in a bulk transfer
(the client side still, the server side advancing) the MASTER's `dst.seqlo`/`seqhi` move backwards and pf drops the
flow's packets as `state-mismatch`; a dropped packet never updates the state, so the flow stays wedged. Either node
pushes its own copy back on a stale verdict, whatever its CARP role — the BACKUP's millions of sent updates. The code
is in the running kernel (opnsense/src `stable/26.7`, `if_pfsync.c`: the `if (sync < 2)` copy in both functions); the
fix is freebsd-src `4a97b40` (2026-11-19), `stable/15` `7142ff9` (2026-12-08), not in 26.7.11p3. What makes an update
stale on a quiet LAN is not established (operator reports name virtio multiqueue, opnsense/core#8059; both nodes run 2
queues on `vtnet0`). **Remove the workaround when the fix reaches both nodes** (the issue closed, or the commit in the
running series' `if_pfsync.c` history): empty `opnsense_nosync_rules`; the haproxy role's two `nopfsync` rules (create-if-absent only: delete them by hand on both nodes, then drop the tasks) are
the same bug (FU-297).

**Read 2027-01-01, with the rules in since 12-29 18:36Z:** MASTER `state-mismatch` +628 over the 24 h capture (largest 5-s step 22),
against +59,515 in 10 h on 12-28, at comparable CI-ride load (peak 22.6 MB/s, then 13.9); no stalled clone since (#5613, closed).

**The two rules are code (`opnsense_nosync_rules`, the `opnsense-system` role):** `pass in quick
on lan proto tcp from (lan:network) to ! 192.168.0.0/16 port 443 no-sync` and `pass out quick on wan proto tcp to any
port 443 no-sync`, both after the generated pass-out rules and before the LAN default allow. Every outbound HTTPS
connection from the LAN is in scope, so every move of `.1` (a failover, the converge MASTER step, the firmware MASTER
leg) cuts those: the new master holds no state for them, so a client likely hangs until its own timeout before it
reconnects (not measured on the pair). Local traffic and every other port keep syncing. The role owns the `nosync:`
description prefix — a rule removed from the list is deleted on both nodes at the next converge. To back out, empty the list with the
role kept; a full `git revert` of the role removes its delete task too and leaves both rules live with a clean `--check`
(then: delete the two by hand on both nodes and apply). The WAN rule sets "disable reply-to": OPNsense adds `reply-to` to every WAN rule, and on an
OUT rule that routes the replies back out (test VM: port 443 timed out while port 80 answered; with the field set,
443 answers and its state is the new rule's). Not proven on the test VM: the LAN-in leg under traffic (its LAN is
isolated) and the per-state `no-sync` flag (pfsync does not run there). They reach the pair through the box's
converge (BACKUP, then the MASTER step — `on` since 2026-12-29, its first live pass CONFIRMED the same day on #5646);
the operator moved this fix ahead of FU-298 (a) (#5613).

**WAN follows the master** (2026-09-30). The ISP gives ONE lease to ONE MAC and both nodes wear
Big Data's `em0` MAC, so only the CARP MASTER may be on the WAN — two holders flap the MAC on the
ISP side and split return traffic. The authority is the hypervisor's **WAN gate**,
`router-wangate@<vmid>` (`ansible/pve-router-killswitch.yml`, beside the kill switch): the VM's WAN
NIC (`net1`) has link iff the guest emitted a CARP advert (IP proto 112) on its LAN tap within 3 s
— only a MASTER advertises. The lever is QEMU `set_link` over the VM's QMP socket (ms): to the guest
it is a cable pulled and replugged, and OPNsense's stock link-down/link-up handling does the DHCP.
The WAN tap follows too, and both are forced down the instant a VM's taps appear, so a booting
node has no WAN until it proves MASTER. `check` reads it (gate active, WAN tap up iff MASTER).
A guest-side CARP hook (`rc.syshook.d/carp`) was built first and rejected by the drill: a node
booting as BACKUP re-raised its WAN in boot's later interface setup and took the lease beside the
master, and a hook-driven reconfigure never started dhclient. The gate's hold must exceed the
node's advert interval (`advbase + advskew/256` — nx-02's 1.39 s flapped a 1.5 s hold).

The drill: the operator's cable joins nx-02 `eno2` ↔ pve `enp6s0`, so both `vmbr3`s are one
segment; `router-node.sh fakeisp up` starts a fake ISP in a netns on nx-02 (`opnsense/router-node/
fakeisp.py`: one reserved lease `100.64.0.10` for the shared MAC, a router option — OPNsense's
automatic outbound NAT covers only interfaces with a gateway — and a counter-streaming TCP server
on `100.64.0.1:9000`); `router-node.sh probe <secs>` runs `flowprobe.py` on the pve host with
`100.64.0.1` routed via the trial VIP: one held NAT'd flow + a fresh connect every 0.1 s. The
nodes' default route stays on the LAN throughout (the LAN gateway outranks WAN_DHCP) — which is why a
node going LIVE drops its `LAN_GW` (the carp role, window 1): holding `.1`, that route is itself. Measured:

| Drill | Held NAT'd flow | Fresh connects |
|---|---|---|
| W1 MASTER → maintenance (planned failover) | survived, 6.4 s stall | 2.5 s out |
| W2 leave maintenance (preempt back) | survived, 6.4 s stall | 2.3 s out |
| W3 MASTER `qm stop` (host death) | survived, 13.5 s stall (TCP backoff on ~4 s CARP + link-up + DHCP) | 3.5 s out |
| W3 the stopped MASTER boots + re-takes | survived, 6.4 s stall | 2.8 s out |
| W4 BACKUP reboots | untouched (≤ 0.1 s blips) | — |

In every run the fake ISP saw DHCP only from the node that had just become MASTER (and its
renewals) — never from a booting or standing BACKUP. pfsync carried the NAT state each time (the
held flow never reset). The planned case's ~6 s is OPNsense's ~3 s link-up handling plus the
DHCP exchange; the guest hook's 1.45 s was faster only because it skipped the link cycle — and it
was the design that double-held the lease. A planned move pays it twice (over, and back on
preempt).

**The rolling update** (drill R1, 2026-09-30 — the shape of the 26.7 major: three reboots, ~5 min
on Big Data). pve (MASTER) enters CARP maintenance, is rebooted three times (`qm reboot`, each
waited out), leaves maintenance; the probe held one NAT'd flow throughout. Maintenance mode
**persists across reboots** (the demoted node boots as BACKUP, demotion 240 — once its config is on
disk; the earlier "lost" flag was the durability finding below). Result: failover 0.62 s held-flow
stall / 0.7 s fresh connects out; the three reboots **zero**; failback 3.1 s / 1.5 s. So an update
that costs Big Data minutes of full outage costs the pair a few seconds, twice, with flows kept:
update the BACKUP first, then maintenance → update → leave on the MASTER.

**The belt** (`argocd/resources/pve-metrics/`, group `router-pair`): each WAN gate writes what it
sees to its hypervisor's node_exporter textfile — `router_node_carp_master`, `router_node_wan_link`,
a heartbeat — so the pair is watched from OUTSIDE the guests. `RouterPairMasterCount` (critical,
1 m): masters ≠ 1 — 2 is split-brain, 0 is nobody routing (a failover's ~4 s dip rides under the
`for:`). `RouterWanGateSilent`: a stale heartbeat or fewer than two gates — the count unreadable.
`RouterMasterWanDark` (critical, 2 m): the MASTER's hypervisor has no carrier on its WAN port —
node_exporter's own `node_network_carrier` for `eno2` (nx-02) / `enp6s0` (pve), no gate export.

**The split-brain drill** (2026-09-30, detector first): an ebtables rule on nx-02
(`ebtables -I FORWARD -o tap9170i0 -p IPv4 --ip-proto 112 -j DROP`) cut the adverts into nx-02's
node; it promoted itself within seconds — both gates read MASTER, both WAN links went up, and the
second node took the fake ISP's one lease too: exactly the hazard. `RouterPairMasterCount` went
pending at +38 s and **fired at +1 m 47 s with value 2**; deleting the rule healed it (nx-02 back to
BACKUP, a held flow through the pair untouched) and the alert cleared within 35 s. The belt reaches
the failure on its own — the fix order it names (find the advert path, then maintenance-mode one
node) is the recipe.

**Cold start** (2026-09-30, the host-reboot stand-in): nx-02's node shut down with both its units
stopped, the units started as boot would (`Before=pve-guests`, verified declaratively), then
Proxmox's own `startall` brought up the onboot VM — the gate forced the fresh taps' WAN down
before any advert, the node rejoined as BACKUP, `check` green. A real nx-02 reboot (drain wk-04,
cp-02 down, etcd 2/3) stays an attended window, not an overnight drill.

**Config durability — `sync` after every converge.** The nano image's UFS (soft-updates) lost ~1 min
of config writes to a hard stop (2026-09-30: the kill switch stopped pve's node ~40 s after a
LAN-mask edit and a CARP add; it booted without both). A router that dies right after a change
comes back without it, so `router-node.sh converge` ends with `sync` on the node. The hard-stop
drills must allow for it too.

### The two windows (ADR-145)

The cutover is two windows. The first moves `.1` to **nx-02 alone** but already in the pair's end
shape — `.1` a CARP VIP with one speaker, Kea instead of dnsmasq, BGP peered at the node's own
address — so the second adds pve without any client noticing, and a primary stop proves it.
Mechanism of the BGP half: [`bgp.md`](bgp.md).

**Prep (before window 1, none of it touches prod):**

- **Kea as code** — the successor of `opnsense/dnsmasq-dhcp.py` (same search-then-rebuild shape;
  the Kea API has no upsert): subnet, pool, lease 7200, `option_data_autocollect` **off** with
  routers + DNS = `.1` explicitly (autocollect would hand out the node's own `.70`), domain, the
  static reservations; Kea off under the standby profile. **Done 2026-10-01:**
  [`opnsense/kea-dhcp.py`](../opnsense/kea-dhcp.py) — `OPN_DHCP_SERVER` (default `dnsmasq`,
  defined in `dnsmasq-dhcp.py`, which keeps the LAN data) picks the server, the other converges
  off. Test VM: every field written and read back, in-pool reservations accepted; the plain drill
  with `OPN_DHCP_SERVER=kea` PASSED — Kea leased the reserved MAC its pin and a random MAC from
  the pool, score 31 = exactly the Kea + `dnsmasq/enable` rows. At window 1 the default flips.
- **The Kea HA join drill** — **PASSED 2026-10-01** on two non-prod nodes (a kept drill VM
  `.68` as primary, its probe container leasing; the test VM `.67` joining as standby, extra
  probe NICs on its LAN; both on 26.7.5, `kea-dhcp.py` with `OPN_KEA_HA`):

  | Step | Result |
  |---|---|
  | primary serving alone (HA off) → HA on for both | the joiner synced the primary's leases; both `hot-standby`, the primary owns the scope |
  | a new lease while paired | on the standby within seconds |
  | a client on the standby's LAN, primary alive | no answer — the standby stays silent |
  | primary's Kea stopped | standby serving after **~70–80 s** (heartbeat failure, then the 3rd unacked client — `max-unacked-clients` 2) — new clients wait; leased clients renew long before expiry |
  | primary back | `ready` → `hot-standby` in ~30 s, the leases the standby gave out synced back |
  | lone cold start (partner down, primary restarted) | serving after **~60 s** (`max-response-delay`, hardcoded by OPNsense) |

  Gotchas: the HA peer URL is each node's own address and the listener binds it (`:8001`);
  traffic between the peers must pass **without `reply-to`** — the test boxes' WAN rules needed
  `disablereplyto` (pf otherwise routes the replies via `.1`; on the pair it is the LAN, which has
  no gateway — confirm at window 2); a server still bound to `:67` (dnsmasq) leaves Kea's socket
  failing silently (`DHCPSRV_OPEN_SOCKET_FAIL`, retried) — `OPN_DHCP_SERVER` exists for this. A
  planned window-2 primary stop costs the same ~70–80 s for new clients only.
- **Skews swap** — nx-02 advskew 0 (MASTER), pve 100 (`ansible/router-nodes/inventory.yml`),
  so pve joins as BACKUP instead of preempting. **Done 2026-10-01**, with the per-node router-ids
  (`bgp_router_id` per inventory host) and `.72` retired (`state: absent` in `router_carp_vips` —
  the carp role deletes it; `check` reads it gone); both nodes converged, `check` green, both WAN
  gates dark. **Lesson: retire a CARP VIP on the BACKUP first** (or with both nodes in
  maintenance) — retiring it on the MASTER first promotes the BACKUP: pve went first and nx-02
  held `.72` as MASTER 18:45:52–18:47:57Z, its gate raising the WAN (harmless only because that
  cable went to pve's dark port).
- **Per-node BGP, staged** — router-id per node (the node's LAN address; `bgp_router_id` moves to
  host vars), the Cilium peer change `.1` → `.70` on a branch with its plan read, and the
  per-peer rework of `CiliumBGPAllSessionsDown` ([`bgp.md`](bgp.md) §With the router pair).
- **The attended nx-02 host reboot** — **PASSED 2026-10-01** (window, runbook §Proxmox host
  maintenance: wk-04 + ci-runner-02 + the test VM shut down, cp-02 last — the API stayed ready —
  then a real host reboot, ~3 min to SSH). On the boot: the kill switch at 9.04 s and the WAN gate
  at 9.05 s, `pve-guests` at 29.9 s; the router VM self-started with its WAN tap DOWN (BACKUP) and
  `onboot` still 1; `router-node.sh check nx02` all green, prod unharmed; cp-02 + wk-04 Ready, 13/13,
  targets back to baseline. The cold-start drill's declarative ordering is now observed. Since the
  pair it is one verb, `devbox run host-maint -- down|up nx-02` (runbook §Proxmox host maintenance),
  which runs `carp-maintenance nx02 enter` before the router VM stops when nx-02 holds `.1`.
- **The WAN gate counts ANY CARP advert** (`router-wangate.sh`: `ip proto 112`, every vhid): the
  trial VIP `.72` comes off both nodes, and the fake-ISP cable (nx-02 `eno2` ↔ pve `enp6s0`) comes
  out — else pve, `.72`'s MASTER, raises its WAN beside nx-02 on the shared MAC.

**Window 1 — nx-02 takes `.1`** (Big Data still cabled, powered off at its start). The change set is
one PR, merged IN the window: nx-02 `opnsense_standby: false` with `.1` (vhid 1) in its host
`router_carp_vips`, its kill switch retired (`pve_router_live_vmids`), the prod inventory flip (§(B)
above), `OPN_DHCP_SERVER`'s default → `kea`, and `RouterPairMasterCount` back to `!= 1`.

1. `maint open`; Big Data powered off (its LAN link drops; `.1` is free).
2. Merge the change-set PR; then, **in this order**:
   1. `devbox run -- ansible-playbook ansible/pve-router-killswitch.yml --limit nx-02-host` —
      nx-02's kill switch stopped + disabled, its WAN gate kept. **Before anything converges**: a
      live node emits exactly what the switch trips on, and the trip latches `onboot 0`.
      `router-node.sh converge` refuses a live node whose switch is armed or enabled;
   2. `bash scripts/opnsense-router-node.sh converge nx02` — `.1` as its CARP VIP, Kea on (dnsmasq
      off), BGP neighbours on, ACME renewal and ddclient on, the standing `LAN_GW` deleted (its
      default route would be its own `.1`; WAN_GW takes over once the gate gives it link);
   3. the Cilium peer change applied (`mgmt-tf apply <plan-id>`, re-planned if stale).

   Cabling: ONT → the WAN switch → nx-02's WAN **and Big Data's `em0`** (the gate gives nx-02 link
   as the sole advertiser; a powered-off Big Data emits nothing). pve's node stays inert; its WAN
   may stay on the switch — with no CARP VIP it never advertises, so its gate holds the WAN dark
   (2026-10-02: both node ports on the switch, no frame out of either in 15 s, WAN loss 1/600).
3. Checks: `router-node.sh check nx02` (the LIVE rules — Kea/BGP/ACME/ddclient on, kill switch
   retired, `.1` MASTER at vhid 1's MAC, WAN gate UP) and `check pve` (still inert); WAN lease on
   the spoofed MAC (same public IP → ddclient no-op), BGP 13/13 Established to `.70`, a LAN DHCP
   lease from Kea, Unbound answering, every HAProxy name over TLS, the WireGuard handshake probe,
   the backup CronJob run by hand, the box's belts green.
4. Fallback at any failed check, **in this order** (one MAC, one live WAN): stop nx-02's VM (`qm stop` +
   `onboot 0` — the gate drops its WAN, a host reboot cannot revive it), the Cilium peer back to `.1`, then
   Big Data on — no recabling, it never lost its config. Then revert the change-set PR (the inventory
   points at Big Data again, the DHCP default back to `dnsmasq`) and re-run the kill-switch play.

**Window 2 — pve joins as BACKUP** (no client-visible change):

1. pve's node converged out of standby at advskew 100 — its kill switch retired first (9171 into
   `pve_router_live_vmids`, the play — as nx-02's in window 1); `.1` moves from nx-02's host var
   back to the group `router_carp_vips` for both; its WAN on the WAN switch (the gate keeps it
   dark while BACKUP).
2. Kea HA on, both nodes (nx-02 primary) — `converge` exports the peer set itself once the
   inventory holds two live nodes (`kea_ha_env`; the primary = the lowest advskew); converge
   nx-02 FIRST (a primary with HA on and no partner serves after `max-response-delay`), then pve
   (a standby with no primary would ALSO start serving — two servers). The Cilium peer `.71` added.
3. Checks: CARP MASTER/BACKUP as expected, the lease DB synced, BGP 26/26, the belts green.
4. The proof: nx-02 into CARP maintenance → pve serves `.1`, DHCP, BGP routes, WAN; back out —
   **`scripts/opnsense-router-node.sh carp-maintenance enter|leave|status nx02`**, never the raw API:
   the API verb is a toggle and `enable` does not leave maintenance (the 2026-10-08 incident, below).
   `enter` arms a **dead-man on the node** (FU-308): a sleeper that leaves maintenance by itself after
   `DEADMAN` seconds (default 900) if the demotion is still set, so a proof that cuts the seat's own
   path (the jail rides `.1`) reverts without the seat; a completed `leave` disarms it. Run the proof
   with the seat OFF the path it moves (hotspot + LAN cable) and a probe from outside the cut.

**The 2026-10-02 "standby node served DHCP" trip, explained (2026-10-08).** pve's node had no
DHCP server at all (Kea, dnsmasq, dhcpd all off; no API write that day). Its filter log for
17:13–17:14Z shows it FORWARDING other hosts' LAN frames out of its own LAN port (`pass out
vtnet0`, sources .80/.139/.67/.13/.12 → `.1` and the Loki VIP): a Linux bridge floods every
unknown-destination unicast to every port, QEMU's virtio-net hands the guest frames not addressed
to it, and FreeBSD — its vtnet not in promiscuous mode, so it assumes the NIC filtered — routes
them back out with the node's own MAC. nx-02's real DHCP reply to the mower (a wifi client pve's
bridge had never learned) came back out of 9171 with IP source `.1` and tripped the switch — a
relayed frame, not a served lease. Reproduced with injected unknown-destination frames (5/5
re-emitted), fixed host-side: unicast flooding OFF on the router node's LAN tap (0/5 after; the
node still answers directly addressed traffic), applied by the WAN gate whenever the tap appears
(`router-wangate.sh`). A standby or BACKUP node therefore never sees unicast for MACs the bridge
learned elsewhere; the CARP virtual MAC moves to its tap with its first advert as MASTER. The
kill switch's reading of the event stands — a frame sourced `.1` left the node — and the class is
the hypervisor's flooding, not the node's config.

## Status

- 2026-11-21: **both nodes' disks 8 → 32 GB + a root-filesystem belt** (#3621, after
  [`incidents/2026-11-20-nx-02-boot-disk.md`](incidents/2026-11-20-nx-02-boot-disk.md)) — §Disk size above;
  `MgmtRouterDiskLow`/`MgmtRouterDiskUnread` in [`management-box.md`](management-box.md) §the router firmware
  currency check.
- 2026-11-17: **both nodes converged from master** inside windows (dnsmasq/Kea 0 differences — the
  MASTER's stale wk-metal-04 MAC below is gone); the nightly cert carry runs on the box as `automation`
  (#3526); the firmware currency belt reads both nodes (#3525). What is still owed: FU-297's **Next**.
- 2026-10-27 00:29Z: **the box converged the BACKUP unattended** (#2955, `mode: backup-only`):
  opnsense-pve, dnsmasq-dhcp.py=4 (two reservation descrs), node-local restore armed → cancelled,
  `check pve` ok, CARP unchanged, writes attributed to `automation@192.168.2.53`; MASTER untouched
  (still carries wk-metal-04's old dnsmasq MAC + lacks the descrs until its rolling path / a seat
  `converge nx02`).
- 2026-10-26 night: **the management box converges the BACKUP — built, in shadow** (ADR-152 step 3;
  [`management-box.md`](management-box.md) §Router config converge — the rolling path): the node is read
  live from the pair's CARP state, a node-local config restore (copy + reboot unless confirmed) is
  armed on it before the apply, the security boundary is the policy row's `deny_paths`. hasync's
  XMLRPC config sync is OFF on both nodes (read 2026-10-26) — each node holds its own config, so the
  BACKUP is a real canary. The dnsmasq fallback's wk-metal-04 `hwaddr` (#2758, Kea fixed by hand
  10-20) is now converged on the BACKUP (the jail smoke's accidental base-tree run, same data); the
  MASTER still carries the old MAC until its rolling path (step 3's later part) or a seat converge.

- 2026-10-26: **no cert on the pair had ever renewed** — the AcmeClient cron job was missing on
  both nodes (above), circles.teststuff.net served 7 days from expiry; a BACKUP can never order
  (the WAN gate leaves its WAN without link, so its 400 is structural). Detector `LanCertExpiringSoon`
  (#2927) first, then the role's `fetchCronIntegration` task on the MASTER, then FU-297's cert-carry.
  **Same evening: #2934 landed and was applied to both nodes (cron job + `UpdateCron` set on nx02 and pve),
  circles re-issued on the MASTER, the alert resolved.** The BACKUP's copies were carried live the same night
  (`opnsense-cert-carry.sh nx02 pve`, #2939); scheduling the carry on the box is FU-297's next.

- 2026-09-29 night: the inventory above. Prod, the test VM baseline and the drill all on 26.7.4_1
  (#2128), plain drill score 12 → SystemHealth pinned (#2129). The rehearsal
  (`scripts/opnsense-drill.sh --router`) PASSES with every identity probe green; the numbers are in
  [`opnsense-test-vm.md`](opnsense-test-vm.md) §The router rehearsal.
- 2026-09-30: the WireGuard key carried (`wg_handshake` green), the (B) address read from the
  inventory by every jail-side shell consumer, and the rehearsal's **score 0** — the cutover
  gate's number for this shape.
- 2026-09-30: root = the wallet's `opnsense-root-password` (operator), rehearsal-proven (#2136).
- 2026-09-30: ADR-144 — the CARP pair built beside Big Data, each node standing at its own LAN IP
  (`.70` nx-02, `.71` pve), which closes the management-path fork. **Next:** the standing nx-02
  node, then pve's NIC + node, then the CARP trial.
- 2026-09-30 afternoon: the standby profile, rehearsal-proven (`--router --standby`, every inert
  rule probed). pve's WAN card FITTED: TG-3468 at `06:00.0` (`enp6s0`, `ac:a7:f1:b3:25:95`, x1
  2.5 GT/s, its own IOMMU group), unconfigured. It is the onboard port's chip too, and it took the
  onboard's bus slot; the onboard is pinned `nic0` by MAC (`pve-network-interface-pinning`), so
  `vmbr0` never follows a renumber. **Next:** the standing nx-02 node, the bridged-WAN throughput
  read, then pve's node.
- 2026-09-30 evening: bridged WAN measured (~3 Gbit/s NAT'd, #2140) → nx-02 bridged. **The nx-02
  node STANDS** (#2141): `vmbr3` + VM 9170 applied through the box in a window, `router-node.sh build
  nx02` — seeded, 26.7.5, every play converged standby, `check` green (inert rules + prod unharmed),
  kill switch armed and never tripped. **Next:** `on_boot` + a kill switch that survives an nx-02
  reboot (today: a nohup process, and the VM does not autostart — consistent, but manual after a
  host reboot), then pve's node the same way, then the CARP trial.
- 2026-09-30 night: **the nx-02 node survives a host reboot** — tofu `on_boot = true`, and the kill
  switch is a systemd unit on nx-02 (`router-killswitch@9170`, `ansible/pve-router-killswitch.yml`)
  instead of a nohup process. Trip-tested live: an injected `.1` ARP claim on the tap → tripped
  in <1 s, `onboot` latched 0, VM stopped; restored, re-booted armed without a trip, `check` 11/11
  (a new line reads the reboot survival). **Next:** pve's node (`.71`), then the CARP trial.
- 2026-09-30 night: **pve's node STANDS + inert at `.71`** — the same shape (`tofu/opnsense-router.tf`: `vmbr3` over
  `enp6s0`, VM 9171 at `.71`, MAC `02:00:C0:A8:02:47`; `router-node.sh … pve`); pve is booked
  ~61 of 62.7 GiB with balloon off (resident ~26 GiB) — 2 GiB more is FU-289's class, accepted for
  a 2 GiB router. Applied through the box, `router-node.sh build pve` (seeded, converged standby),
  on_boot flipped, `check pve` 11/11. The kill switch now captures inbound on the tap (CARP's
  virtual MAC), stops before it latches (1.7 s, a gratuitous ARP from INSIDE the node), and exempts
  the trial VIPs. **Next:** the CARP trial.
- 2026-09-30 night: **the CARP trial PASSES** (§The CARP trial above): `3.250` vhid 250 on the pair,
  pve MASTER / nx-02 BACKUP; maintenance-mode failover and preempt back 0 loss at 10 Hz, a hard
  MASTER stop 2.6 s, re-take after boot 0; both `check`s 12/12, no switch tripped. **Next:** pfsync,
  then the window's prep list (HAProxy VIPs as CARP, dnsmasq active/passive, Cilium peers).
- 2026-09-30 late: **`/24` ruling** (operator; ADR-088 amended): the nodes' LAN is a `/24`, the
  HAProxy VIPs stay on `lo0` for good (the "HAProxy VIPs as CARP" prep item is gone), the trial VIP
  moved to the reserved `192.168.2.72` (vhid 72; pve MASTER / nx-02 BACKUP again), the kill switch's
  exemptions removed. Live nodes' LAN mask edited to `/24` in place (a rebuild is refused while the
  fake-ISP cable gives the WANs carrier — correct); both `check`s green. The dark-WAN guard read
  `operstate` and left the WAN ports admin-down — now reads the admin flag. The operator cabled
  nx-02 `eno2` ↔ pve `enp6s0` (1 Gb full) for the fake-ISP drill.
- 2026-09-30 late: **pfsync** on the pair (states replicate MASTER → BACKUP, `check` reads it). Two
  findings on the way: the `lo0` proof above TRIPPED pve's kill switch (its HAProxy answered from
  `3.11` — correct; such a proof runs with the switch disarmed), and the hard stop lost ~1 min of
  unflushed config (→ `sync` at the end of `converge`). pve restored, re-applied, both checks green.
- 2026-09-30 late: **WAN follows the master** — the fake-ISP drill over the operator's cable
  (nx-02 `eno2` ↔ pve `enp6s0`): a hypervisor-side WAN gate (QMP `set_link` keyed on the guest's
  own CARP adverts) after a guest hook failed the boot case; W1–W4 measured (§above), NAT'd flows
  survive every failover, no DHCP ever from a BACKUP.
- 2026-09-30 late: **rolling-update drill R1** (maintenance + 3 reboots, flows kept, seconds of
  disruption) and the pair's **belt** (`RouterPairMasterCount`, `RouterWanGateSilent` from the WAN
  gates' textfile metrics, promtool-fixtured). **Next:** the split-brain drill fires it.
- 2026-09-30 night: **split-brain drill** — `RouterPairMasterCount` fired on the real condition
  (value 2, +1 m 47 s) and cleared on heal; **cold-start drill** (units + `startall`) green. The
  drill list from the operator's 2026-09-30 question is done except the attended host reboot.
  **Left for the window, each an operator call:** DHCP active/passive (dnsmasq has no CARP
  awareness — Kea's HA mode, or a gate-style toggle, is a fork), and Cilium's per-node peers +
  router-ids (a live cluster BGP change that redefines `CiliumBGPAllSessionsDown`).
- 2026-10-02: **WINDOW 1 — nx-02 is the router** (TICK-LOG 2026-10-02 afternoon; meta-state carried
  the pickup). The afternoon's "pve's standby node served DHCP as `.1`" kill-switch trip is the
  finding written above §Status (2026-10-08): a relayed frame, fixed by the tap's `flood off`.
- 2026-10-08 evening: **WINDOW 2 — pve's node joined as CARP BACKUP, WAN cable still out**
  (operator: the join now, the WAN leg when the cable goes in; #2389 flood-off, #2390 change set).
  nx-02 converged first (Kea HA primary), then pve (BACKUP, Kea HA standby, BGP, ddclient, ACME):
  both `check`s green, Kea `hot-standby` on both and in touch, Cilium 13 sessions to each node
  (26 prefixes), `RouterPairMasterCount` 1, pfsync nx-02 → pve. The failover proof (`maintenance`
  on nx-02): pve MASTER in 0.5 s, 1 lost connection of 1152 at 10 Hz, `.1` + Unbound + HAProxy +
  LB VIPs served from pve, DHCP kept leasing from nx-02's Kea (the HA primary, independent of CARP),
  WAN dark as expected. Observed on the way: Kea answers one DISCOVER with TWO offers (it binds
  both `.70` and `.1` on the LAN; clients take one, the other address sits reserved briefly).
- 2026-10-08 19:40Z → 2026-10-09 04:46Z: **INCIDENT — the LAN had no internet for nine hours** ([postmortem](incidents/2026-10-08-carp-maintenance-not-left.md)).
  The proof's "back out" step called `carp_status/enable`, which only re-enables CARP; leaving
  maintenance is the SAME `carp_status/maintenance` verb toggled again (`carp_set_status.php`).
  nx-02 stayed demoted (240), pve kept `.1` with no WAN cable, and the jail's own API path rode
  that `.1`, so the session could neither see nor act until the operator's hotspot. Fix: toggle
  maintenance off → nx-02 MASTER in ~1 s, its WAN gate up, LAN internet back at 04:46:09Z.
  Residue: WAN-dependent alerts fired and cleared within minutes; 4 CI runs stranded in `queued`
  (cancel + rerun); five responder workflows sat in a 4-hour retry backoff holding all five
  `subscription-capacity/claude` slots (`ArgoLockPlaneWedged` fired correctly) — stopped by hand.
  Lesson into code: the `carp-maintenance <node> enter|leave|status` verb reads the demotion
  before acting and verifies the VIP after; the recipe names it, never the raw API. Standing: nx-02's
  WAN gate still runs the pre-flood-off script (a gate restart blips the MASTER's WAN) — it takes
  the new one at its next restart, or in an attended slot.
- 2026-10-09 (window `seat-1791544351-8289`): **WINDOW 2 WAN LEG DONE — the pair is complete.** pve's WAN
  cable in at 11:13Z: 1 Gb/s, the gate held pve dark (carp_master 0, wan_link 0, guest "no carrier", 0
  frames out of the port in 12 s). The failover proof with the FU-308 dead-man (#2399, `DEADMAN=360`):
  `carp-maintenance nx02 enter` 11:27:41Z → pve MASTER + WAN up 11:27:42.9Z, pve pulled the same lease
  (176.46.101.184 on the shared MAC, default via Telia), ~5 s WAN gap seen from the mgmt box, `.1`/Unbound/
  HAProxy uninterrupted, BGP 26 established, `check pve` green while serving; throughput through pve's x1
  Realtek 378/378 Mbit/s (operator speedtest, wired) — the ISP is the ceiling. nx-02's WAN gate restarted
  while BACKUP (flood-off script, kill switch stays retired) — no blip, which is the shape for any future
  gate change. The dead-man fired at 11:33:42Z → nx-02 MASTER + WAN 11:33:43.9Z, pve dark at :46, ~9 s
  gap, pidfile gone: FU-308 drilled. Window closed clean. Standing: `RouterMasterWanDark` (FU-307 → homelab#3711) is now
  unblocked — the gate's carrier export can ride the same BACKUP-side restart. (2026-11-24, homelab#3711:
  built on node_exporter's `node_network_carrier` instead — no gate change and no restart is coming.)
- 2026-10-01: **ADR-145 — two windows, the first in the pair's end shape** (operator). Kea HA
  checked API-complete against core 26.7.5 (reads + source; leases are a local `memfile`, no
  database). The inert drills proved the machinery, not the service layer — the next evidence is
  a real switchover. **Next:** §The two windows' prep list.
- 2026-10-20: Big Data RETIRED — the fallback period is over; its hardware became `wk-metal-04` (#2758), the
  OPNsense disk wiped.
