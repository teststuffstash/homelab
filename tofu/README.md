# `tofu/` — the main cluster root (Talos on Proxmox + bare metal, and the platform substrate)

Provisions the Talos Linux Kubernetes cluster (VMs on the Proxmox hosts `pve` `192.168.2.3` and
`nx-02` `192.168.2.59` + bare-metal workers), installs Cilium as the CNI, exposes services on the LAN via Cilium BGP, and
carries the platform substrate that ArgoCD can't manage for itself (ADR-005): storage, monitoring,
Garage, Forgejo, ArgoCD + its bootstrap seeds. Grew out of ROADMAP.md Phases 1–2.

> **Status: APPLIED & LIVE.** Talos `v1.14.1` / Kubernetes `v1.36.1`, Cilium `1.20.4`
> (kube-proxy-free). Nodes: VMs on **pve** cp-01 `.51` / wk-01 `.61` / wk-02 `.62` / wk-03 `.63`,
> VMs on **nx-02** (the second hypervisor) cp-02 `.65` / wk-04 `.64`, **+ bare-metal**
> cp-03 `.57` (EliteBook 830 G6, a control plane), hp-01 `.54`, nx-01 `.58` (NX-6035-G5 node 1), wk-metal-01 `.182` (X240), wk-metal-02 `.183` (X250),
> wk-metal-03 `.184`, wk-metal-04 `.186` (kata), m70s `.56` (ThinkCentre M70s SFF, third
> physical Garage zone).
> **Longhorn** is the storage; Home Assistant, the **UniFi controller**, and the
> monitoring stack run in-cluster on BGP VIPs (`192.168.40.0/24`). State lives on the management
> box since 2026-09-13 (`docs/management-box.md`) — plan and apply through
> `devbox run mgmt-tf -- plan|apply`, never `tofu -chdir=tofu` from the jail. Always plan and
> review before any `apply`.
>
> Two hypervisors means two provider instances: the default `proxmox` (pve, `proxmox.tf`) and the
> `proxmox.nx02` alias (`nx02.tf`). A node picks between them with `hypervisor` in `var.nodes`;
> everything above the infra layer (`talos.tf`) spans both and never learns which is which.
>
> Bare-metal node onboarding is its own procedure — see `../docs/provisioning.md`.

## Pinned versions

| Thing | Version |
|---|---|
| Talos Linux | `v1.14.1` (Kubernetes `v1.36.1`) |
| Cilium (CNI) | `1.20.4` (`var.cilium_version`) |
| providers | constraints in `versions.tf`, exact versions in `.terraform.lock.hcl` (Renovate-bumped — no copy here) |

Provider hashes are pinned in `.terraform.lock.hcl` (committed, on purpose).

## Layout (why it's split this way)

**Cluster (provider-agnostic)** — reused unchanged in a DR rebuild onto other infra:

- `talos.tf` — Talos machine config, bootstrap, kubeconfig. Patches: install disk
  `/dev/sda`; `cni=none` + `proxy.disabled=true` on control-plane (Cilium owns CNI and
  service routing). (Stateful services are on **Longhorn** now — the old `/var/mnt/*` hostPath
  kubelet `extraMounts` were removed; Longhorn uses `/var/lib/longhorn`.)
- `image.tf` — Talos Image Factory schematic (+ qemu-guest-agent) and the node download.
- `kata.tf` — the `kata` RuntimeClass (the `metal_kata` schematic's runtime half; nodes flagged
  `kata: true` in `machines/machines.yaml`).
- `cilium.tf` — Cilium Helm release. `kubeProxyReplacement=true` via Talos KubePrism
  (`localhost:7445`), `bgpControlPlane.enabled`, Talos-specific cgroup/capabilities,
  `operator.replicas=1`. Recreating the cluster restores the CNI (boot-from-git).
- `cilium-bgp.tf` — service exposure on the LAN. `CiliumLoadBalancerIPPool 192.168.40.0/24`,
  BGP cluster ASN `64513` peering OPNsense ASN `64512` on each router node's own address
  (`.70`/`.71`, never the `.1` CARP VIP — `../docs/bgp.md`); only Services
  labelled `bgp=advertise` are advertised. **OPNsense side is `../ansible/opnsense-bgp.yml`**
  (os-frr) — both ends are code.
- `homeassistant.tf` — Home Assistant via the kubernetes provider: namespace, **Longhorn** PVC,
  Deployment, and a `LoadBalancer` Service pinned to VIP `192.168.40.10`
  (`lbipam.cilium.io/ips` + `bgp=advertise`).
- `unifi.tf` — UniFi Network Application + MongoDB on Longhorn (replaces the previous Docker controller);
  `LoadBalancer` VIP `192.168.40.12` (mixed TCP/UDP). **Applied & live**; image pinned by digest.
- `longhorn.tf` — Longhorn storage (default StorageClass, replicated) + `longhorn-scratch`,
  replica-1 ride scratch on ride nodes' `scratch`-tagged disks (nx-01's 7600p).
- `metal.tf` — bare-metal Talos workers (PXE/USB-installed, not Proxmox VMs), incl. the
  `HostnameConfig` hostname pinning; see `../docs/provisioning.md`.
- `monitoring.tf` — the namespace, the HA scrape token and the `grafana-admin` Secret the chart
  references; `dashboards/` holds the provisioned Grafana dashboard JSON. **The
  kube-prometheus-stack release itself moved to ArgoCD 2026-08-04** (FU-136,
  `../argocd/platform/kube-prometheus-stack.yaml`) — BGP VIPs `.13`/`.11`/`.14` unchanged.
- *(`metrics-server.tf` is gone — release 1 of the same lever, now
  `../argocd/platform/metrics-server.yaml`.)*
- `argocd.tf` — ArgoCD install + bootstrap secret seeds + the four app-of-apps roots
  (platform, sleep, oracle, circles)
  (`../argocd/README.md`); `infisical/` (sub-root) declares the Infisical project + ESO identity.
- `garage.tf` — Garage's namespace, its two secrets and the S3 VIP Service. **The release moved to
  ArgoCD 2026-08-04** (FU-136), vendored chart at `../argocd/charts/garage/` — outside `tofu/` so
  ArgoCD can read it (`../docs/garage.md`).
- `forgejo.tf` / `forgejo-pg.tf` / `forgejo-runner.tf` — Forgejo's namespace/secrets, the CNPG
  cluster and the Tier-B `act_runner` (`../docs/ci.md`). **The Forgejo release itself moved to
  ArgoCD 2026-08-04** (FU-136, `../argocd/platform/forgejo.yaml`).
- `ci-runner.tf` — the Proxmox VM GitHub Actions runners, one per hypervisor: `ci-runner-01` @ `.2.55` on pve,
  `ci-runner-02` @ `.2.66` on nx-02 (ADR-082, FU-266).
- `outputs.tf` — `talosconfig`, `kubeconfig`, `cluster_endpoint`, service URLs, admin credentials.

**Hardware-specific** — swap these for the DR target; the cluster layer stays put:

- `proxmox.tf` + `providers.tf` — Proxmox VMs and the provider (incl. the SSH block bpg
  needs for disk-image import).

**Inputs** — `variables.tf` / `locals.tf` / `terraform.tfvars.example`. `nodes` is a map
(deterministic `for_each`); keep it sorted by key, IPs must be free / OPNsense-reserved.

## Prerequisite — create a Proxmox API token (Phase 0)

bpg drives the Proxmox API with a token. On the `pve` host:

```bash
# Dedicated, scoped user + token (preferred)
pveum role add TerraformProv -privs "Datastore.Allocate Datastore.AllocateSpace \
  Datastore.AllocateTemplate Datastore.Audit Pool.Allocate Sys.Audit Sys.Console \
  Sys.Modify VM.Allocate VM.Audit VM.Clone VM.Config.CDROM VM.Config.Cloudinit \
  VM.Config.CPU VM.Config.Disk VM.Config.HWType VM.Config.Memory VM.Config.Network \
  VM.Config.Options VM.Migrate VM.Monitor VM.PowerMgmt SDN.Use \
  VM.GuestAgent.Audit Mapping.Audit Mapping.Use"
pveum user add tofu@pve
pveum aclmod / -user tofu@pve -role TerraformProv
pveum user token add tofu@pve provisioner --privsep 0   # prints the secret ONCE
```

Then export it (don't put it in a committed file):

```bash
export TF_VAR_proxmox_api_token='tofu@pve!provisioner=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx'
```

### PCI passthrough — the mapping is a bootstrap step, on purpose

A VM that gets a host PCI device (`hostpci_mapping` in `variables.tf`) needs a **cluster mapping**
declared first. This is not a stylistic choice: Proxmox lets only `root@pam` name a raw PCI address,
and an apply that tried returned `HTTP 500 — only root can set 'hostpci0' config for non-mapped
devices` (2026-09-24). A non-root identity may attach a device only through a mapping.

**The token gets the USE half and not the MODIFY half** (operator ruling, 2026-09-24):
`Mapping.Audit` + `Mapping.Use` are in the role above; **`Mapping.Modify` is deliberately absent.**
With it, the automation identity could map *any* host device into *any* guest — a host-compromise
primitive, and a step change from its otherwise VM-scoped power. Without it, it can attach only what
a human declared here. The cost is this one-time root step per passed-through device, which is the
same deal the role, the user and the SSH seed already take.

On the host that owns the device (nx-02 for the SN530 — read the BDF and the vendor:device id with
`lspci -nnD | grep -i non-volatile`, and the IOMMU group with
`ls /sys/kernel/iommu_groups/*/devices/<bdf>`):

```bash
pvesh create /cluster/mapping/pci --id wk04-sn530 \
  --map "node=nx-02,path=0000:82:00.0,id=15b7:5009,subsystem-id=15b7:5009,iommugroup=15" \
  --description "WD PC SN530 256G (serial 20364B804395) - wk-04 Longhorn bulk disk, FU-280."
```

On pve, for wk-02's Intel 7600p (the garage-2 zone disk, 2026-12-09 — `tofu/variables.tf`, the
wk-02 entry):

```bash
pvesh create /cluster/mapping/pci --id wk02-intel0 \
  --map "node=pve,path=0000:04:00.0,id=8086:f1a6,subsystem-id=8086:390b,iommugroup=47" \
  --description "Intel SSD Pro 7600p 256G (serial BTHH829402EZ256B) - wk-02 Garage zone disk (intel0)."
```

⚠ **wk-02's VM also needs a root-set QEMU argument, and its disk must be wiped once** (both found
at the first passthrough, 2026-12-09):

```bash
qm set 8112 --args "-set device.hostpci0.x-msix-relocation=bar2"   # as root on pve; then `qm start 8112`
```

- The 7600p keeps its MSI-X table and PBA in one page of BAR 0 (`lspci -vvs 04:00.0`: table at
  `0x2000`, PBA at `0x2100`), which QEMU refuses: the start fails with `vfio 0000:04:00.0: failed to
  add PCI capability 0x11 … table & pba overlap`. The argument moves the emulated table to BAR 2.
  Proxmox accepts `args` from root@pam only, so tofu cannot set it; `proxmox.tf` ignores the
  attribute. **A recreate of wk-02 therefore stops at tofu's VM start** (the VM is created, stopped,
  and tainted in state): set the argument, start the VM, finish with
  `node-maintenance -- recreate-config wk-02` and `up wk-02`, then
  `mgmt-tf -- untaint -state=/var/lib/mgmt/state/main/terraform.tfstate 'proxmox_virtual_environment_vm.node["wk-02"]'`
  and a full plan.
- A disk that was partitioned in an earlier life can keep the **backup** GPT at its end after its
  start was overwritten. Talos then reads it as partitioned and never formats it, while the kernel
  (no primary table) creates no partition device: the volume sits `failed`, `open /dev/nvme0n1p1:
  no such file or directory`. Discard the whole device (`blkdiscard -f`) before its first boot in
  a guest, or from a privileged pod on the node followed by a reboot.

⚠ **`subsystem-id` is part of the mapping.** One written without it passes the config write and
fails at VM **start** (found 2026-09-24). Read it with `lspci -nnks <bdf>` (the `Subsystem:` line)
and check the result against a live one: `pvesh get /cluster/mapping/pci --output-format json`.

⚠ **The role's `Mapping.*` half is per HOST.** pve and nx-02 are separate Proxmox installs, each
with its own `TerraformProv`, and the role block above is what a NEW host gets. Read 2026-12-09:
nx-02's role carries `Mapping.Audit` + `Mapping.Use`; pve's, created before any passthrough, did
not. Before the first passthrough on a host, as root there:

```bash
pveum role modify TerraformProv --privs "Mapping.Audit Mapping.Use" --append 1
pveum role list --output-format json | grep -o '{[^}]*TerraformProv[^}]*}'   # both privileges listed
```

⚠ The device must be **alone in its IOMMU group**, or passing it through drags its neighbours with
it. ⚠ `hostpci` is not hot-pluggable: the VM needs a full stop/start, so it rides a
`node-maintenance` window.

> The main root uses a **scoped `tofu@pve!provisioner` token** (`TerraformProv` role, in the
> gitignored `terraform.tfvars`) — rotated off the broad bootstrap `root@pam!tofu` token, which is
> now revoked (FU-004, 2026-07-15). A recovery copy of the token value is in the KeePass wallet
> (`pve-api-token-tofu`); the tfvars tofu reads is the box's `/var/lib/mgmt/main.tfvars` since
> 2026-09-13 (`mgmt/scripts/mgmt-provision-secrets.sh`). The SSH key bpg uses for disk import
> lives outside the repo at `~/.claude/homelab-pve-ssh/` (authorize its `.pub` in pve root's
> `authorized_keys` — the one-time root-of-trust seed; no Proxmox API can inject it).

## Use

```bash
devbox shell                                   # toolchain (tofu/talosctl/kubectl/helm) from ../devbox.json
cp terraform.tfvars.example terraform.tfvars   # edit IPs/specs (must be free IPs)
devbox run tf-validate                         # syntax-only, from the repo root
devbox run mgmt-tf -- plan                     # main root state + creds live on the management box
devbox run mgmt-tf -- apply <plan-id>          # the id the plan printed (.claude/skills/tofu-apply)

# grab credentials (gitignored) — read from the box's state (scripts/client-configs.sh);
# never `tofu output` here: it answers from the frozen pre-migration tofu/terraform.tfstate
devbox run kubeconfig && devbox run talosconfig
devbox run -- kubectl --kubeconfig tofu/kubeconfig get nodes
# convenience: `devbox run k9s` (from repo root) opens k9s on this kubeconfig
```

> First-apply ordering gotcha: enabling `bgpControlPlane` via Helm does **not** auto-register
> the Cilium BGP CRDs, so `cilium-bgp.tf`'s `kubernetes_manifest` resources can fail on a cold
> apply. If so, `kubectl -n kube-system rollout restart deploy/cilium-operator` (registers the
> CRDs) and re-`apply`.

## Secrets

`talos_machine_secrets`, `talosconfig`, `kubeconfig`, and the Proxmox token are secret.
`*.tfstate*`, `*.tfvars`, `kubeconfig`, `talosconfig` are gitignored (never committed). Secret
values live in the KeePass wallet / Infisical (`../docs/secrets.md`, ADR-062) — nothing secret
goes in git.

## Done

- **Phase 1** — 3-node Talos cluster on Proxmox, all `Ready`; Cilium CNI as a Helm release
  (boot-from-git); kube-proxy-free (Talos `proxy.disabled` + Cilium `kubeProxyReplacement`).
- **Service exposure** — Cilium BGP ↔ OPNsense FRR; LoadBalancer VIPs from `192.168.40.0/24`
  routed on the LAN (replaces NodePort/MetalLB). OPNsense side as code in `../ansible/`.
- **Phase 2** — Home Assistant deployed; `http://192.168.40.10:8123`, HTTPS `homeassistant.teststuff.net`
  (LAN HAProxy) and `ha.teststuff.net` (remote, via the Cloudflare root).

## Related roots

- **`../tofu/cloudflare/`** + **`../tofu/cloudflare-token/`** — remote access (Cloudflare Tunnel +
  mTLS, **live**); separate roots/state. See `../docs/cloudflare.md`.
- **`../tofu/provisioning/`** — Matchbox PXE LXC (separate root/state); see `../docs/provisioning.md`.
- **`../tofu/github/`** — GitHub repos, branch-protection rulesets, org Actions secrets, deploy keys (separate root;
  applied outside the jail with an admin PAT — see its README).
- **`../tofu/forgejo/`** — Forgejo orgs, repos and bot users as code, plus the GitHub copy targets (separate
  root; run from the jail with `devbox run forgejo-tofu` — see its README, ADR-173/174).
- **`tofu/infisical/`** — Infisical project + `eso-reader` identity (separate state; `apply.sh`).

## Not included yet (next steps)

- FU-012 — box-scoped credentials. THIS root's state has lived on the management box since 2026-09-13
  (`devbox run mgmt-tf`); the other roots are on encrypted Garage state — `docs/tofu-state.md`.
- FU-013 — Home Assistant `/config` → object-storage (S3) backup (Longhorn covers in-cluster
  replication, not off-cluster DR).
