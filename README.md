# homelab

Infrastructure-as-code for a home network, built **boot-from-git**: every box is recreatable from
this repo (data is the only exception → S3, bucket-id in git). A Talos Linux Kubernetes cluster
(hybrid Proxmox VMs + bare-metal), with OPNsense managed as code, provisioned via DIY netboot.

- **[`CONTEXT.md`](CONTEXT.md)** — why / the principles behind decisions.
- **[`ARCHITECTURE.md`](ARCHITECTURE.md)** — how it's shaped (planes).
- **[`ROADMAP.md`](ROADMAP.md)** — what / when.
- **[`docs/agents/README.md`](docs/agents/README.md)** — the agent platform: the autonomous
  issue→PR delivery loop. **Start here if you came for the agentic-AI work.**
- **Running on this platform:** [minutark.ee](https://minutark.ee/) — a Riigi Teataja MCP server
  that puts the official text of Estonian law in front of any MCP client (endpoint
  [`mcp.minutark.ee`](https://mcp.minutark.ee/), no account). Built and shipped by the agent loop
  above; every answer carries its citation, validity window and source link.
- **[`docs/runbook.md`](docs/runbook.md)** — operational recipes (start here to *do* things).
- **[`docs/provisioning.md`](docs/provisioning.md)** — onboard a bare-metal node.
  **[`docs/cloudflare.md`](docs/cloudflare.md)** — remote-access design.
- **[`docs/adr.md`](docs/adr.md)** — architecture decision record (what was considered, what was chosen, and why).
- **[`docs/`](docs/README.md)** — service & ops docs index; the [office-plants service](docs/office-plants/README.md) is
  the original reason this lab exists.
- **[`CLAUDE.md`](CLAUDE.md)** — orientation for the AI agent that does most of the work here.

## Topology

<!-- BEGIN GENERATED hosts — do not edit; edit machines/machines.yaml and run `devbox run -- python3 machines/generate.py` -->
| Host | IP | Role |
|---|---|---|
| OPNsense ("Big Data", HP desktop) — RETIRED | 192.168.2.1 | the PREVIOUS router — RETIRED 2026-10-20 (the fallback period ended; its hardware is now `wk-metal-04`, OPNsense disk wiped); `.1` is the CARP pair's VIP (docs/router-move.md §Status). Row kept for `wan_mac` |
| Proxmox `pve` (X99/Xeon, 128GB) | 192.168.2.3 | Hypervisor for the Talos VMs + Matchbox LXC |
| Matchbox LXC (CTID 210) | 192.168.2.30 | PXE provisioning (proxy-DHCP + TFTP + Matchbox) |
| Backup Garage LXC (CTID 220) | 192.168.2.73 | Longhorn backup target — single-node Garage S3 (FU-299) |
| `cp-01` (VM) | 192.168.2.51 | k8s control plane |
| `wk-01` (VM) | 192.168.2.61 | k8s worker |
| `wk-02` (VM) | 192.168.2.62 | k8s worker (left the Longhorn std tier 2026-09-14 — compute, plus one passed-through NVMe `intel0` for Garage only) |
| `wk-03` (VM) | 192.168.2.63 | k8s worker, ephemeral/CI-runner tier (tainted; removable — no Longhorn disks, no kata) |
| `cp-02` (VM on nx-02) | 192.168.2.65 | k8s control plane (ADR-133 — the third CP, second hypervisor) |
| `wk-04` (VM on nx-02) | 192.168.2.64 | k8s worker, untainted batch compute (the second hypervisor's first VM) |
| `thinkcentre` (metal, OUT of the cluster) | 192.168.2.53 | R12 out-of-band management-box PILOT — left cluster duty 2026-09-12, NixOS installed 2026-09-13 (ADR-129); holds main's tofu state + applies since 2026-09-13 (ran the 09-22 fleet Talos rollout) |
| `hp-01` (metal, PXE) | 192.168.2.54 | k8s worker + Longhorn (WoL-capable) |
| `m70s` (Lenovo ThinkCentre M70s SFF, PXE) | 192.168.2.56 | k8s worker + Longhorn (third physical Garage zone — ADR-114) |
| `wk-metal-01` (ThinkPad X240, PXE) | 192.168.2.182 | k8s worker, compute tier (tainted, 8GB) + Longhorn bulk tier + the garage-2 zone — NO rides |
| `wk-metal-02` (ThinkPad X250, OUT of the cluster) | 192.168.2.183 | retired from cluster duty 2026-12-09 — its control-plane seat went to `cp-03` (FU-315); on the shelf |
| `cp-03` (HP EliteBook 830 G6, PXE) | 192.168.2.57 | k8s control plane (ADR-133 — one CP per chassis, laptop battery = a UPS for etcd; replaces wk-metal-02, FU-315) |
| `wk-metal-03` (ThinkPad X260, PXE) | 192.168.2.184 | k8s worker, ephemeral/compute tier (tainted; kata node) |
| `wk-metal-04` (HP desktop "Big Data" i5-2500 24GB, PXE) | 192.168.2.186 | k8s worker, ephemeral/compute tier (tainted; kata node, no AVX2) + Longhorn bulk tier |
| `nx-01` (Nutanix NX-6035-G5 node 1, 2U twin, PXE) | 192.168.2.58 | k8s worker, RIDE/ARC tier (tainted; kata node, EPHEMERAL on NVMe) — Longhorn SCRATCH only (`fast`) |
| `nx-02` (Nutanix NX-6035-G5 node 2, same 2U twin) | 192.168.2.59 | Proxmox hypervisor — the SECOND one (ROADMAP §Hardware strategy); hosts `wk-04` |
| `ci-runner-01` (VM) | 192.168.2.55 | GitHub Actions runner VM — Docker/binfmt builds (ADR-082) |
| `ci-runner-02` (VM on nx-02) | 192.168.2.66 | GitHub Actions runner VM — the second, on the other hypervisor (FU-266) |
| `opnsense-test` (VM on nx-02) | 192.168.2.67 | OPNsense TEST router — validates router-config PRs against a real API; WAN = this IP, LAN = isolated `vmbr1` (FU-297) |
| `opnsense-drill` (VM on nx-02, EPHEMERAL) | 192.168.2.68 | OPNsense REBUILD DRILL — built from nothing, converged with all router code, probed, scored against prod, destroyed; WAN = this IP, LAN = isolated `vmbr2` (FU-297) |
| `opnsense-nx02` (VM on nx-02) | 192.168.2.70 | CARP-pair router NODE (ADR-144) — serves `.1` since window 1 (2026-10-02; the MASTER by skew); LAN = this IP on vmbr0, WAN = vmbr3 over eno2 |
| `opnsense-pve` (VM on pve) | 192.168.2.71 | CARP-pair router NODE (ADR-144) — the BACKUP since window 2 (2026-10-08), WAN leg proven 2026-10-09; LAN = this IP on vmbr0, WAN = vmbr3 over enp6s0 (TG-3468) |
| Droplet (ESP32) | 192.168.2.245 | ESPHome plant-irrigation node |
| pop-os | 192.168.2.165 (wifi) | the Docker host running this jail |
<!-- END GENERATED hosts -->

<!-- BEGIN GENERATED versions — do not edit; edit machines/machines.yaml and run `devbox run -- python3 machines/generate.py` -->
Cluster: **Talos v1.14.1 / Kubernetes v1.36.1**, **Cilium 1.20.4** CNI (kube-proxy-free).
<!-- END GENERATED versions -->

(Host table + version line above are generated from [`machines/machines.yaml`](machines/machines.yaml)
— see [`machines/`](machines/README.md).)

Storage is **Longhorn**. In-cluster Services get LoadBalancer VIPs from `192.168.40.0/24` (Cilium
BGP ↔ OPNsense FRR) and a trusted HTTPS name via OPNsense HAProxy. **The service catalog — what's
running, every endpoint, how to consume it — is [`SERVICES.md`](SERVICES.md)** (Home Assistant,
Grafana/Prometheus, UniFi, Garage S3, Forgejo, ArgoCD, Infisical/ESO, Postgres/CNPG, CI runners, …).

**Remote access:** Home Assistant is reachable from anywhere at `https://ha.teststuff.net` via a
**Cloudflare Tunnel** + client-certificate **mTLS** (the `teststuff.net` zone now lives on Cloudflare;
LAN names stay on local HAProxy). See [`docs/cloudflare.md`](docs/cloudflare.md).

## Use

```bash
devbox shell                                   # toolchain from devbox.json (Nix)
devbox run mgmt-tf -- plan                     # main root plans on the management box (docs/management-box.md)
devbox run nodes                               # kubectl get nodes -o wide
bash scripts/opnsense-playbook.sh ansible/opnsense-haproxy.yml   # OPNsense as code
```

State, `*.tfvars`, `kubeconfig`/`talosconfig`, and secrets are gitignored / kept out of the repo
(secret values live in a KeePass Tier-0 wallet + self-hosted Infisical/ESO — see
[`docs/secrets.md`](docs/secrets.md)). This is a real, running homelab published openly —
infrastructure code shouldn't need security-through-obscurity.

## License

[AGPL-3.0-or-later](LICENSE) — Copyright (C) 2026 Rasmus Soot. Build on it; keep derivatives open.
