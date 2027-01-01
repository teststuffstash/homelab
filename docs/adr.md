# Architecture Decision Record (ADR)

A single-page log of the **significant decisions** behind this homelab: what was considered, what
was chosen, and why. Companion to [`CONTEXT.md`](../CONTEXT.md) (the decision *lens*),
[`ROADMAP.md`](../ROADMAP.md) (the *plan*) and [`ARCHITECTURE.md`](../ARCHITECTURE.md) (the *shape*).

Format: lightweight ADRs (one block each). **Status:** Accepted / Superseded / Open. Dates are when
the call was made; most trace to the 2026-05 planning and the 2026-06 build. Decisions are weighed
against the `CONTEXT.md` principles — reproducible-from-git, deterministic diffs, local-first,
open-source/replaceable, budget-conscious, public-by-default.

> Newest decisions are at the bottom of each area. Keep blocks to **one decision** — operational
> detail belongs in `docs/`, and application design belongs in the app's own repo (ADR-004).

**The three rules that keep this file a decision log and not a design archive:**

1. **A block is ≤~20 lines.** It answers *what was chosen, what was rejected, why, what it costs* —
   nothing else. The **design** (mechanism, phases, rollout, gap registers) goes to a doc under
   `docs/` and the block links to it. If you are writing a build order or a phase list, you are
   writing a design doc; give it a file. See the routing table in `CLAUDE.md`.
2. **An accepted block is immutable in substance.** Edit in place only for typos, broken links, and
   details that *clarify* what was already decided. An **Addendum** may add evidence or narrow
   scope; it may never change the Decision line — if the decision moved, that is a **new ADR** and
   the old one gets `Superseded-by`. Two addenda on one block is the signal you should have opened
   a new ADR; three means the design belongs in `docs/`.
3. **`Status: Open` is not a parking space.** An undecided question is a follow-up (`FU-NNN`) or a
   spike (`docs/spikes/`). An Open block is legitimate only while it records *the shape of a
   decision deliberately not yet made* — and it names the trigger that will settle it.

Reversing a **significant, established** decision gets a new ADR with the old marked
`Superseded-by` (e.g. swapping Garage for a MinIO fork, or LAN-only → public).

_Blocks written before these rules (notably ADR-084/092/093/094/096, all >50 lines) are
**grandfathered**: they get split into decision + design doc **when next substantively touched**,
not in a sweep — several describe designs still being built, and churning them mid-build is how
the design and the record drift apart. ADR-096's design home is
[`agents/model-routing.md`](agents/model-routing.md); ADR-093/094's is
[`agents/workflow.md`](agents/workflow.md) + [`agents/merge-path.md`](agents/merge-path.md)._

---

## Platform & IaC

### ADR-001 — Boot-from-git as the governing constraint
**Status:** Accepted (2026-05-24). **Decision:** every box is recreatable from this repo; the only
non-code thing is data (→ S3, bucket-id in git). No click-ops; web UIs are for viewing.
**Considered:** pragmatic "configure-by-hand, document-after" vs strict IaC.
**Why:** principle #1 — git is the single source of truth; hardware/cloud-agnostic recovery (must be
able to `tofu apply` onto AWS EC2 if hardware dies). **Consequences:** anything not expressible as
code gets wrapped (API/IaC) or logged as a temporary exception; constrains every choice below.

### ADR-002 — OpenTofu, not Terraform
**Status:** Accepted (2026-05-24). **Decision:** OpenTofu for all IaC.
**Considered:** Terraform (BSL license) vs OpenTofu (MPL fork).
**Why:** principle #5 — open-source & replaceable, no lock-in. **Consequences:** providers
`bpg/proxmox`, `siderolabs/talos`, `poseidon/matchbox`, `cloudflare/cloudflare`, `hashicorp/{kubernetes,helm,tls}`.

### ADR-003 — GitOps (ArgoCD/Flux) deferred; `tofu apply` for now
**Status:** Superseded-by ADR-005 (2026-06-17). **Decision:** drive the cluster with `tofu apply` (+ a Helm provider)
today; add a GitOps controller later. **Considered:** ArgoCD vs Flux vs tofu-only.
**Why:** solo lab, one source of truth already (git → tofu); a CD controller is overhead until there
are more workloads. **Consequences:** no continuous reconciliation yet; drift is caught by re-plan.

### ADR-005 — GitOps: ArgoCD reconciles the app layer; `tofu` keeps the substrate
**Status:** Accepted (2026-06-17, supersedes ADR-003). **Decision:** **ArgoCD** is live — installed +
seeded by `tofu/argocd.tf`, then an app-of-apps (`argocd/`) reconciles the platform/app layer from git.
Governing rule: **anything ArgoCD needs in order to run cannot be ArgoCD-managed**, so the substrate
(cluster, Cilium, Longhorn, CloudNativePG, Infisical, ESO, ArgoCD itself + their bootstrap secrets)
stays in `tofu`; ArgoCD owns everything downstream. **Source = GitHub for now**, cut over to self-hosted
Forgejo later (follow-up). **Considered:** Flux; ArgoCD sourced from Forgejo at bootstrap (a Forgejo→
Postgres→ArgoCD chicken-and-egg); staying tofu-only (ADR-003). **Why:** enough workloads now (the
secrets stack + real apps) to want continuous reconciliation; the GitHub seed sidesteps the Forgejo
bootstrap paradox while keeping the offline-resilience goal reachable. **Consequences:** sync-waves order
CNPG → Postgres → Infisical → ESO; UI at `argocd.teststuff.net`; bootstrap secrets seeded from KeePass
(ADR-062); Forgejo cutover tracked as FU-007 in `docs/follow-ups.md`. See `argocd/README.md`.

### ADR-004 — Repo topology: homelab is the platform; apps live in their own repos
**Status:** Open / planned (2026-06-13). **Decision:** treat this repo as the **platform** (clusters,
networking, storage, observability, shared services) and build each **application** in its **own repo**
with its own Helm chart and docs; homelab carries only the app's **platform wiring** — its ArgoCD
**Application** manifest + values, and the platform resources it needs (buckets, DB, DNS, OIDC client).
**Considered:** monorepo with apps + service docs inside homelab (the early-work state — feels wrong as
apps grow); fully separate with no homelab footprint (rejected — platform resources must be code here).
**Why:** clean platform/product separation; apps get independent CI/release/versioning; matches the
ArgoCD **app-of-apps** model. Evolves ADR-003 — adopting ArgoCD is the delivery half; until then an app
can be wired via `tofu apply`+Helm against the same chart. **Consequences:** new apps start as their own
repo; homelab gains an `apps/` (ArgoCD Applications) area when ArgoCD lands; **service-implementation
docs leave homelab for their app repos** (so the sleep-tracking build doc lives in its app repo, ADR-045).

### ADR-074 — Platform resources are app-owned (apps provision their own buckets/keys/DBs)
**Status:** Accepted (2026-06-14; supersedes part of ADR-045). **Decision:** the platform provides a
**capability** (the Garage store, later Postgres, an OIDC issuer, …) plus a thin **admin seam**; each
**app declares the instances it needs — buckets, keys, grants, databases — from its own repo** (ADR-004)
and consumes the generated secret in its own namespace. homelab creates **no** app buckets and holds
**no** app keys. **Considered:** homelab centrally owning every app's buckets/keys (the earlier ADR-045
position — rejected: every new app needs a homelab PR, app repos aren't self-contained, contradicts the
per-app-repo model). **Why:** clean platform/product separation; apps get independent lifecycle; matches
the app-of-apps direction. **Consequences:** the platform must expose a provisioning seam (admin API +
token); cross-app sharing is **bucket-owner-grants-consumer** (e.g. snore-recorder grants the
sleep-tracking ingester read on `sleep-snore`). Reusable how-to: `docs/patterns/app-owned-resources.md`;
mechanism: ADR-075.

### ADR-075 — App resource-provisioning mechanism: app-repo tofu now, Crossplane later
**Status:** Superseded-by ADR-076 (2026-06-17). **Decision:** apps provision their Garage resources from their own
repo's **tofu** using the **`jkossis/garage`** provider (Terraform registry), reaching the admin API via
a `kubectl` port-forward (`infra/apply.sh`). **Considered / deferred:** a **Crossplane Garage provider**
for app-declared CRs reconciled in-cluster (the steady state once a control plane lands) — but the only
native one (`kikokikok`) is **too immature** to trust with key material (1★, AI-scaffolded, stale); the
likely bridge is Crossplane **`provider-terraform`** wrapping the same `jkossis` module. **Why:** no
control plane yet ("tofu now, ArgoCD later", ADR-003); build-time trust (runs only during apply) beats a
standing in-cluster controller holding admin creds. **Consequences:** each app carries `infra/` (tofu +
a port-forward wrapper); keys land in the app's local state (SOPS+age before public, ADR-061). Migrating
to Crossplane is a re-point at the same provider.

### ADR-076 — App resource provisioning: Crossplane provider-terraform (the "later" landed)
**Status:** Accepted (2026-06-17, supersedes ADR-075); for STACKS superseded-in-part by ADR-169 (2026-11-25: the Composition writes their Terraform). **Decision:** now that ArgoCD is live (ADR-005),
app Garage resources are reconciled **in-cluster** by **Crossplane `provider-terraform`**
(`xpkg.crossplane.io/crossplane-contrib/provider-terraform`) wrapping the same `jkossis/garage` module —
declared as a `Workspace` CR in the **app's own repo** (ADR-074) and synced by ArgoCD. The Garage admin
credential reaches the provider pod via **ESO** (Infisical → `garage-admin` secret → pod env), so the
standing controller never holds a git-borne secret; TF state is a kubernetes-backend secret in
`crossplane-system`. **Considered:** keeping app-repo tofu (ADR-075 — manual `apply.sh`, no continuous
reconciliation); a native Garage Crossplane provider (still too immature, ADR-075). **Why:** GitOps
reconciliation + drift-correction for app resources, the steady state ADR-075 deferred. **Consequences:**
the generated key lands in a connection `Secret` and is **published to Infisical by the Workspace
itself** (the Infisical TF provider in provider-terraform, authed by the `crossplane-tf-writer` UA
identity) — **not** via ESO PushSecret, because the ESO Infisical provider is **read-only**
(`ClusterSecretStore` capabilities = `ReadOnly`). In-cluster consumers read that key back via an ESO
`ExternalSecret`; **offline devices read their secrets from Infisical at provision time** (written as
plaintext `mode 600` files on the device — no sops, ADR-062), since ESO can't reach them. Apps with
**pre-existing data** (sleep-tracking) **adopt** their resources via config-driven
`import` blocks + `deletionPolicy: Orphan` (never recreate); their key secrets are published to Infisical
from the old state instead. Per-app-repo needs an ArgoCD repo credential. Migrated 2026-06-17:
snore-recorder (`sleep-snore`, created fresh) and sleep-tracking (`sleep-band`/`sleep-db`, adopted).

### ADR-173 — Forgejo repos as code: a `tofu/forgejo` root, and GitHub copies by push into plain repos (2026-12-11)
**Status:** Accepted (operator, 2026-12-11).
**Decision:** the Forgejo repo list lives in git as a separate OpenTofu root,
[`tofu/forgejo/`](../tofu/forgejo/README.md) (svalabs/forgejo provider, encrypted Garage state, run
from the jail by `devbox run forgejo-tofu`). It holds the Forgejo-only repos and, in org
`teststuffstash-mirror`, one empty private repo with Actions off per GitHub `teststuffstash` repo. A
separate push job (`argocd/resources/github-mirror/`) copies GitHub content into those repos.
**Considered:** Forgejo pull-mirrors declared through the provider (rejected: Forgejo 15 has no API
to change a pull-mirror's stored source credential, so a mirror of a private repo carries a token
that cannot be rotated); Crossplane
provider-forgejo (rejected: two months old, one maintainer); gitea-mirror (rejected: state in a UI
plus SQLite, the same unrotatable PAT); the Gitea terraform providers (rejected: they target Gitea's
API, the svalabs provider is CI-tested against Forgejo 15 and 17).
**Why:** a plain repo plus a push keeps the GitHub credential in one place the sync job owns and can
rotate; the root gives the private Forgejo-only repos the same "the list is in git" property the
GitHub ones have in `tofu/github/`.
**Consequences:** the mirror-target list is parsed from `tofu/github`'s own declarations plus a short list of
undeclared org repos, so a scaffolded repo needs no second edit. The names this public repo does
not publish (the Forgejo-only repos, the undeclared and the retired GitHub repos) are a data file in
the private Forgejo repo `teststuff/homelab-private`, fetched at plan time; editing it is described
in [`tofu/forgejo/README.md`](../tofu/forgejo/README.md) §The private list. The provider cannot import an
organization, so `teststuff` and `idp` stay unmanaged. Actions secrets stay out of tofu
(`scripts/github-secrets-sync.sh`). The frozen `sleep-lab` pull-mirrors and their org were deleted 2026-12-11, after the first sync.

---
### ADR-174 — Forgejo access by identity: the operator's keys declared, a bot user per scoped jail, no stored tokens (2026-12-11)
**Status:** Accepted (operator, 2026-12-11).
**Decision:** every Forgejo credential is declared or minted by code. The operator identity keeps
its SSH and GPG keys, now resources in `tofu/forgejo`. Everything else is a bot: one restricted user
per scoped jail (`jail-<scope>`) and per service, a collaborator on exactly its declared repos.
Scripts and jails hold no stored API token: a script mints one per run, a jail launcher mints one
per launch and revokes it on exit. Boundary rule: a scoped jail's Forgejo credential reaches only
its declared repos; only the mono jail holds the operator identity. Mechanism and verbs:
[`secrets.md`](secrets.md) §Forgejo access, [`tofu/forgejo/README.md`](../tofu/forgejo/README.md).
**Considered:** one deploy key per repo (rejected: git only, no API for pull requests or Actions;
one key per repo and a private half to store per jail); a token of the owner identity per jail, as
the GitHub stack PATs are (rejected: a Forgejo token's scope is per area, not per repo, so it would
reach every repo the owner has); a stored bot token per jail in the wallet (rejected: a value to
rotate and to copy to the host, where launch-minting stores nothing); teams (rejected: the provider
has no team-to-repo resource and user-owned repos have no teams).
**Why:** Forgejo is a system we run, so the minting doctrine admits no hand-made credential on it;
a bot user is the only way to get per-repo reach for an API token.
**Consequences:** a `write` grant also reaches what the repo's CI holds (a pushed workflow reads
its Actions secrets) — stated in `secrets.md`, not closed here. Bot commits are unsigned in v1. Which bot reaches which repo is private data
(`jail_access`, `bot_access` in `teststuff/homelab-private`). The launchers call
`scripts/forgejo-jail-token.sh`; whoever can read the chart admin's Secret can mint for any scope,
which is the host and the mono jail only. The owner's long-lived tokens are retired as their
consumers move.

### ADR-175 — The gateway's store moves to Postgres; it runs two replicas (2026-12-13)
**Status:** Accepted (operator, 2026-12-13 — ordered as Goal #4465). Amends [ADR-139](#adr-139--the-egress-proxys-shape-the-git-broker-leaves-the-gateway-becomes-its-own-project-ha-waits-for-a-measured-store-2026-09-21)'s
"single-replica on SQLite" and executes its deferred HA step (FU-271).
**Decision:** the agent-gateway's store is a CloudNativePG cluster, `agent-gateway-pg` in `agent-egress`;
SQLite stays as the second backend of one store interface (tests, jail runs, the fail-open). Two replicas,
rolling update: shared state read from the store at decision time, one leader (a Postgres advisory lock) runs
the background loops, the store fences the codex refresh, a pod drains on shutdown. Pins and measurements:
[Goal #4465](https://github.com/teststuffstash/homelab/issues/4465).
**Considered:** Postgres plus Valkey as a faster session store (rejected: ~3 store calls of ~1 ms per request
against a 2.1 s p10 LLM latency — a second failover system buys nothing measurable); Valkey alone (rejected:
the ledger is relational, and the rotated codex refresh token must survive a crash); one replica with a
graceful drain only (kept as the first child, but a node drain still waits for the volume, and every FU-270
stack sits behind one pod); status quo.
**Why:** a restart loses almost no state — it cuts the requests in flight, and a node drain waits ~20 s for
the ReadWriteOnce volume; the caps are counted in the store, so what blocks a second replica is a file only
one node can mount (not ADR-139's "in-process limiters double every cap").
**Consequences:** depends on `agent-gateway-pg`; under a Postgres URI no fail-open to memory at start (two
replicas each counting alone would double every cap) — a pod stays unready through a store outage at start, a
running one serves admitted sessions from its cache. A fourth platform cluster joins the three on m70s/hp-01;
the PVC stays 14 days after the switch as the rollback.

---

## Compute, OS & provisioning

### ADR-010 — Kubernetes on Talos Linux
**Status:** Accepted (2026-05-24). **Decision:** Talos as the node OS for the cluster.
**Considered:** k3s/RKE2 on Rocky/Ubuntu (the original work-migration direction was Rocky+Rancher);
full-OS + kubeadm; Harvester.
**Why:** immutable, API-driven (no SSH/shell), config-as-data — fits boot-from-git and reproducibility;
runs equally on Proxmox VMs, bare metal, and AWS EC2 (DR story). **Consequences:** mindset shift
(everything via `talosctl`); machine-config + Image Factory schematics replace cloud-init.

### ADR-011 — Hybrid topology: Proxmox + Talos VMs **and** bare-metal Talos
**Status:** Accepted (2026-05-24). **Decision:** powerful box (X99 Xeon) runs Proxmox hosting Talos
VMs; modest boxes run bare-metal Talos; all one cluster.
**Considered:** all-VM (waste metal), all-bare-metal (no instant-reset sandbox), Harvester HCI.
**Why:** Proxmox = "IPMI for VMs" (console+power for virtual), snapshot=reset sandbox; metal = the real
target and cheap to add. **Harvester ruled out** — single-node gives no HA/live-migration and wants
~32 GB/8-core just to test (built for 3-node HCI). **Consequences:** two node "shapes"; keep
hardware assumptions in swappable node modules (`proxmox.tf`/`metal.tf`) so the cluster layer stays portable.

### ADR-012 — Provisioning: Matchbox per-MAC PXE, disk-by-default / install-on-flag
**Status:** Accepted (2026-05-24, built 2026-06). **Decision:** a per-MAC table (Matchbox) decides
each box's role; boxes boot local disk by default and only PXE-install when their MAC is flagged.
**Considered:** MAAS (heavy), Sidero **Metal** (deprecated) / **Omni** (SaaS/BUSL), manual USB only.
**Why:** lightweight, DIY, local-first, has an OpenTofu provider; disk-by-default avoids reinstall
loops; central forced wipe = flip a flag + power-cycle. **Omni** kept as the managed escape hatch if
DIY gets painful. **Consequences:** Matchbox runs on a Proxmox **LXC** (out-of-cluster, survives
`tofu destroy`); a separate proxy-DHCP/TFTP on the LXC (OPNsense's dnsmasq won't emit the bootfile).
Some boxes still need a one-time USB/BIOS visit (ThinkCentre) — the argument for vPro/AMT boxes.

### ADR-013 — Remote power/management without IPMI: WoL + smart plugs (+ future AMT)
**Status:** Accepted (2026-05-24). **Decision:** power-cycle via Wake-on-LAN (power-on) and Home
Assistant smart plugs (hard cycle); prefer Intel vPro/AMT mini-PCs for *new* fleet boxes.
**Considered:** buying IPMI/BMC servers. **Why:** principle #8 — budget-conscious, secondhand x86 has
no IPMI. **Consequences:** AMT is a powerful plane → must be strong-password'd, LAN-only, patched.

### ADR-014 — Talos upgrades: a nocloud VM needs the nocloud installer (amended 2026-09-18 — the hazard is the IMAGE, not the VM)
**Status:** Accepted (2026-06). **Decision:** add Talos extensions by baking them into the VM **image**
(`image.tf` schematic) and recreating; **never** `talosctl upgrade` a Proxmox *nocloud* VM. Metal
nodes upgrade in place fine. **Considered:** in-place upgrade everywhere (simpler).
**Why:** a nocloud VM reboot after upgrade loses its cloud-init static IP/hostname and rejoins as a
ghost. **Consequences:** VM extension changes are `tofu apply -replace`; documented as a hard safety rule.
**Amended 2026-09-18 (probed, wk-03): the hazard is the INSTALLER IMAGE, not the VM.** `talosctl
upgrade --image ghcr.io/siderolabs/installer:<v>` (the generic image — and talosctl's default when
`--image` is omitted) flips the node to `platform: metal`, so the nocloud datasource is never read
again: wk-03 rejoined as `talos-24w-v8j` on a DHCP address. The machine config SURVIVED (node
labels carried over), so this was never a wiped STATE partition, which is what the 2026-06 evidence
was assumed to mean. Re-running the upgrade with the platform-correct
`factory.talos.dev/nocloud-installer/<schematic>:<v>` restored `platform: nocloud`, the hostname and
the static IP **in place** — no recreate. **The rule becomes: a nocloud VM upgrades in place like
metal, provided the installer matches (platform, schematic, version); never the generic image, never
a schematic the node does not declare** (a plain-schematic upgrade stripped iscsi-tools from a
`longhorn = true` VM the same day). Extension changes still recreate — the image is the declaration.
Recipe: [`provisioning.md`](provisioning.md) §Upgrading a node's Talos. Relates FU-076, FU-253.
**For VMs, that last sentence is superseded by [ADR-138](#adr-138--a-vms-disk-image-is-a-birth-seed-the-running-substrate-is-installimage-moved-in-place-2026-09-21)**
(2026-09-21): the disk image is a birth seed with `ignore_changes`, so an extension change plans
nothing at all — it is delivered by the same in-place upgrade (a schematic is one of the three axes
the installer must match), and a deliberate rebuild is a planned `-replace`. Metal is unchanged.

---

## Networking

### ADR-020 — CNI: Cilium, kube-proxy-free
**Status:** Accepted (2026-05-24). **Decision:** Cilium 1.19 as the CNI, replacing kube-proxy (eBPF).
**Considered:** Calico, Flannel. **Why:** eBPF datapath, native BGP control plane (see ADR-021),
modern standard (principle #5). **Consequences:** Cilium owns LB IPAM + BGP.

### ADR-021 — Service exposure: Cilium BGP ↔ OPNsense FRR (not MetalLB)
**Status:** Accepted (2026-05-24). **Decision:** Cilium advertises LoadBalancer VIPs from a dedicated
`192.168.40.0/24` over BGP to OPNsense (FRR); cluster ASN 64513 ↔ router 64512. Only Services labelled
`bgp=advertise` are advertised. **Considered:** MetalLB (L2/ARP), Calico-BGP.
**Why:** the router actually learns the routes (natively routable from LAN/VPN, no ARP tricks/speaker
pods); both ends as code (CiliumBGP* CRDs + O-X-L `frr_bgp_*` Ansible). **Consequences:** L2
auto-discovery does **not** cross the L3/BGP boundary; LB IPs come from a separate block (no LAN IP scarcity). Mechanism: [`bgp.md`](bgp.md).

### ADR-022 — Router as code: OPNsense via the `oxlorg.opnsense` Ansible collection
**Status:** Accepted (2026-05). **Decision:** manage OPNsense (BGP, ACME, HAProxy, Unbound) as code
with the O-X-L collection, run through `scripts/opnsense-playbook.sh`. **Considered:** pfSense, manual GUI.
**Why:** no click-ops (principle #3); OPNsense has the API + an Ansible collection. **Consequences:**
the collection **pin must track the os-frr/OPNsense version** (currently `26.1.11` for os-frr 1.52 /
OPNsense 26.1); the generic `raw` module needs `action: post` for mutations; `unbound_host` needs a
reconfigure handler. (The legacy pfSense config backup + the `rocky/`/`netboot.xyz/` dirs were deleted for publish.)

### ADR-023 — LAN DHCP: dnsmasq, not ISC dhcpd
**Status:** Accepted (2026-06). **Decision:** LAN DHCP via OPNsense dnsmasq, rebuilt idempotently by
`opnsense/dnsmasq-dhcp.py`; dnsmasq is DHCP-only (`port=0`) so Unbound keeps `:53`.
**Considered:** keep ISC dhcpd. **Why:** ISC has no settings API → can't be driven as code.
**Consequences:** PXE proxy-DHCP is separate (on the Matchbox LXC); ISC must be disabled in the UI
once (no API) for reboot-safety. **Superseded at the router cutover by ADR-145** (Kea on the router pair).

---

## Storage

### ADR-030 — Distributed storage: Longhorn (not Ceph/Rook, not hostPath)
**Status:** Accepted (2026-06). **Decision:** Longhorn as the default StorageClass (replica=2, zone
soft-anti-affinity); all stateful services moved off node-pinned hostPath onto Longhorn PVCs.
**Considered:** **Ceph/Rook**, hostPath/local-path-provisioner, NFS.
**Why:** **Ceph is the heavyweight HA target but wants ≥3 nodes and real resources** — deferred to the
future 3-node Proxmox HA build (see ROADMAP "HA model"). Longhorn is light, k8s-native, replicates on a
small heterogeneous fleet, and removes the single-node-disk SPOF that hostPath had. NFS rejected for the
SQLite recorder. **Consequences:** HA + Prometheus TSDB are now replicated (no SPOF). Longhorn disks
must live under `/var/lib/longhorn`; a `longhorn-fast` (replica=1, node-local) tier uses the
ThinkCentre's Optane for scratch. Ceph remains the likely choice **when** the 3-node cluster exists.

### ADR-031 — Self-hosted S3 object store: Garage (not MinIO)
**Status:** Accepted (2026-06-13). **Decision:** run **Garage** (Deuxfleurs) as the in-cluster
S3-compatible object store, introduced as the convergence point for the sleep-tracking pipeline
(ADR-045); candidate to later also serve the Longhorn/HA backups currently sent to external S3/B2.
**Considered:** **MinIO** (rejected — community edition went maintenance-mode and had console/features
gutted in 2025; fresh forks e.g. OpenMaxIO too unproven for personal data); **SeaweedFS** (more
features — filer, tiering — but more moving parts; the fallback if scale grows); **Ceph/Rook RGW**
(deferred with Ceph itself to the 3-node HA build, ADR-030); external **AWS S3 / Backblaze B2**
(third-party custody of private data). **Why:** single Rust binary, light on the heterogeneous fleet,
S3 `Put/GetObject` is all the pipeline needs, actively developed, deployable via Helm under ADR-003.
Self-hosting keeps private data on-infra (vs the external S3 used only for backups). **Consequences:**
auth is **per-bucket access keys** (read/write/owner), **not** AWS-style prefix IAM — isolation is by
**separate buckets**. Obeys "data is the only non-code thing → bucket-id in git": layout/config is
code, the bytes are data. Deploy/access/ops live in **`docs/garage.md`**. Follow-on decisions split
out: access model → **ADR-073**, who owns buckets → **ADR-074**, provisioning mechanism → **ADR-075**.

### ADR-073 — Garage access model: LAN-only
**Status:** Accepted (2026-06-14). **Decision:** expose the Garage S3 API **on the LAN only** —
in-cluster consumers use the ClusterIP Service; LAN clients use `s3.teststuff.net` (OPNsense HAProxy →
BGP VIP 192.168.40.16, valid Let's Encrypt cert). Admin (3903) + RPC (3901) stay cluster-internal.
**Considered:** a **Cloudflare tunnel** (rejected — its 100 MB body cap blocks bulk/backup objects,
and the only off-LAN writer, the phone's Gadgetbridge export, runs on home WiFi); a **public
LoadBalancer** (rejected — exposes the home IP + an always-on S3 port for no gain). **Why:** every real
consumer is in-cluster or on-LAN, so keep the attack surface at zero — consistent with "only HA is
public" (ADR-050/051). **Consequences:** off-LAN access would be a deliberate future decision;
endpoints/VIP/HAProxy detail in `docs/garage.md`.

---

## Services

### ADR-040 — Home Assistant: HA **Container** on k8s, greenfield
**Status:** Accepted (2026-05-24). **Decision:** run the HA Container image as a Deployment with a real
PV; rebuild config greenfield (no migration). **Considered:** HAOS/Supervised (no add-on supervisor in
k8s), migrating the old instance. **Why:** design for k8s from the start, no migration baggage;
add-ons become their own workloads (Mosquitto, Zigbee2MQTT, ESPHome). **Consequences:** config kept in
git (`homeassistant/ha-config/`), applied imperatively (`kubectl cp` + restart); recorder = SQLite on a
Longhorn PVC (external Postgres an option later).

### ADR-041 — HA radios: network-attached coordinator (not USB passthrough)
**Status:** Open / planned (2026-05-24). **Decision:** use a networked Zigbee/Z-Wave coordinator (e.g.
SLZB-06) so the HA pod isn't pinned to the node with the USB stick. **Considered:** USB passthrough +
`hostNetwork`. **Why:** lets HA schedule anywhere. **Consequences:** coordinator hardware still to buy;
until then HA has no local radios (ESPHome-over-WiFi devices like the Droplet work today).

### ADR-042 — Monitoring: kube-prometheus-stack, scrape **only** Home Assistant
**Status:** Accepted (2026-06-02). **Decision:** Prometheus/Grafana/Alertmanager in-cluster; Prometheus
scrapes a single target — HA's `/api/prometheus`. **Considered:** scraping each ESP device; a cloud
monitoring SaaS. **Why:** devices already push state into HA over the persistent native API → zero added
WiFi traffic, no double-scrape, every future HA entity is monitored for free. **Consequences:**
Alertmanager webhooks back into HA for notifications; one scrape token; needs the `monitoring` ns
labelled PodSecurity=privileged (node-exporter host access).

### ADR-043 — UniFi controller: in-cluster Network Application (not UniFi OS Server)
**Status:** Accepted (2026-06). **Decision:** run linuxserver `unifi-network-application` + Mongo on
Longhorn in-cluster (VIP `192.168.40.12`); APs adopt via the inform host `ubiquiti.teststuff.net`.
**Considered:** UniFi OS Server, keeping the previous Docker-based controller.
**Why:** the previous controller host was retired; **UniFi OS Server needs privileged/systemd-PID1 and won't run on Talos**.
**Consequences:** image pinned by digest; devices re-inform on reboot; no UniFi-OS features.

### ADR-044 — Compute tiering: laptops tainted "ephemeral"
**Status:** Accepted (2026-06). **Decision:** ThinkPad metal nodes (wk-metal-01/02) carry an
`homelab.io/ephemeral` taint so Longhorn/stateful workloads avoid them; they're the compute/burst tier.
**Considered:** treat all nodes equally. **Why:** laptops are far more power-efficient (measured ~64%
better perf/W, see `docs/power-measurements.md`) but come and go / hold no replicas. **Consequences:**
stateful data stays on the desktop/SFF storage nodes (wk-02, thinkcentre, hp-01).

### ADR-045 — Sleep-tracking: first application on the per-app-repo model
**Status:** Accepted (2026-06-13; build pending). **Decision:** build sleep-tracking as a standalone
**app in its own repo** (ADR-004); homelab holds only its **platform wiring** — a Postgres instance,
the ArgoCD Application + values, and a future OIDC client (ADR-055). The app **owns its Garage
buckets/keys** (`sleep-band`, plus a cross-read on snore-recorder's `sleep-snore`) per **ADR-074**,
declared from its repo. **Why:** first exercise of the platform/app split — it proves the
app-owned-resources pattern (ADR-074/075) end-to-end. **Consequences:** the app **design** (data
sources, the nightly ingester → Postgres, audience-split presentation) lives in the **sleep-tracking
repo** (`docs/ARCHITECTURE.md`), not here; the "Others" presentation is gated on the IDP (ADR-055/072).
Garage store = ADR-031.

### ADR-046 — Postgres platform service: CloudNativePG
**Status:** Accepted (2026-06-17). **Decision:** **CloudNativePG** (operator) provides Postgres as a
platform service — one HA `Cluster` CR per consumer, in the consumer's namespace. First consumers:
**Infisical** (ADR-062), **sleep-tracking** (ADR-045), and Forgejo (on cutover). **Considered:** the
chart-bundled (bitnami) Postgres per app, the Zalando operator, an external managed DB. **Why:**
k8s-native, declarative HA + failover + backups; it was the lynchpin that unblocked Infisical, Forgejo-
for-real, and sleep-tracking at once. **Consequences:** when `tofu` must build a connection string, the
app role password is **supplied** (a basic-auth secret referenced by `bootstrap.initdb`) rather than
operator-generated, so the string always matches; Postgres is now **LIVE** in `SERVICES.md` (sleep-
tracking's DB steps are unblocked). In-cluster app↔DB uses `sslmode=disable` (CNPG self-signed cert;
traffic is pod-to-pod).

---

## Remote access, DNS & edge security

### ADR-050 — Remote access transport: Cloudflare Tunnel
**Status:** Accepted (2026-06). **Decision:** reach Home Assistant from anywhere via a Cloudflare Tunnel
(`cloudflared`, outbound-only, in-cluster). **Considered:** WAN port-forward, WireGuard/Tailscale.
**Why:** no port-forward, hides the home WAN IP, works behind CGNAT/dynamic IP; aligns with the planned
public-tier edge. Trade-off vs WireGuard: TLS terminates at the CF edge (a conscious SaaS exception at
the public edge, principle-noted and replaceable). **Consequences:** `ha.teststuff.net` only; LAN names
stay on local HAProxy. The HA companion app's External URL must be `ha.teststuff.net`.

### ADR-051 — Remote access auth: client-certificate **mTLS** at the WAF (not Cloudflare Access)
**Status:** Accepted (2026-06; corrects an earlier wrong call). **Decision:** enforce client-cert mTLS
via **Application-Security / SSL Client Certificates** + a WAF custom rule
(`not cf.tls_client_auth.cert_verified` → block), on top of HA's own login.
**Considered:** **Cloudflare Access mTLS** (Zero-Trust) — found to be **Enterprise-only**; HA-login-only
(weaker). **Why:** Access mTLS isn't on this plan, but **app-security mTLS works on the Free zone plan**;
the phone presents a `.p12` at the TLS handshake so the **companion app keeps working** (no interactive
login to choke on). **Consequences:** managed-CA client cert + per-host mTLS + WAF rule, all in
`tofu/cloudflare/`. (Earlier notes claiming mTLS was impossible / needing `Access:*` token scopes are superseded.)

### ADR-052 — DNS authority: `teststuff.net` moved Route53 → Cloudflare; ACME follows
**Status:** Accepted (2026-06). **Decision:** repoint the registrar NS to Cloudflare; the old Route53
hosted zone is orphaned (pending deletion). OPNsense ACME DNS-01 switched Route53 → **Cloudflare**.
**Considered:** keep DNS on Route53 and only tunnel. **Why:** one DNS control plane at the edge we're
already using; needed for the tunnel hostname + edge features. **Consequences:** **renewals break if ACME
isn't swapped** (LE queries the authoritative NS = Cloudflare) — so `opnsense-acme.yml` now uses
`dns_cf`; a scoped `homelab-acme-dns` token (Zone:Read+DNS:Edit) lives on OPNsense. Orphaned Route53
zone `ZCGRPARGVE3CW` still to be deleted (`docs/cloudflare.md`).

### ADR-053 — Cloudflare as code: OpenTofu official provider (not Crossplane); scoped per-job tokens
**Status:** Accepted (2026-06). **Decision:** manage Cloudflare with the official `cloudflare/cloudflare`
OpenTofu provider (pinned **v5**); mint **scoped, per-job API tokens** as code (`tofu/cloudflare-token/`),
never one god-token. **Considered:** Crossplane CF providers (community/Upbound, lag on Zero-Trust/Tunnel);
the Global API Key. **Why:** official provider tracks Tunnel/ZT; least-privilege RBAC (principle-aligned).
**Consequences:** a privilege boundary — the write token is minted once with an admin token *outside the
jail*; the agent only ever holds the scoped token. Provider **v5 renamed resources** (object-form tunnel
config, no `.cname`, `dns_record.content`) — verified against the Docs MCP, not model memory.

### ADR-054 — Reproducible client-cert packaging
**Status:** Accepted (2026-06). **Decision:** key+CSR from the pinned `hashicorp/tls` provider, signed by
Cloudflare's **managed CA**; openssl only wraps the PKCS#12, **pinned via devbox** with **explicit
algorithms** (`scripts/make-client-p12.sh`). **Considered:** ad-hoc system `openssl` with default
algorithms. **Why:** openssl defaults drift across versions and have silently broken mTLS imports
(RC2/3DES→AES, MAC alg); reproducibility + explicitness (user feedback). **Consequences:** never
interactive openssl; emit a `.der` for diffing certs on asn1js (a `.p12` isn't byte-reproducible).

### ADR-055 — Custom OIDC IDP for "Others" (planned)
**Status:** Open / planned (2026-06-13). **Decision:** stand up a **custom, self-hosted OIDC IDP** to
authenticate **Others** — non-homelab people granted read-only access to specific apps (e.g. the sleep
dashboard, ADR-072) — kept separate from my own admin access (mTLS, ADR-051). **Considered:** off-the-
shelf IDPs (Authentik, Keycloak, Zitadel, Authelia) vs a **custom build** — chose custom to fit the
intended users' familiar login methods; per-app passwords / magic-links rejected (stopgap, don't scale).
**Why:** one revocable, least-privilege login plane for externally-shared apps, instead of asking non-
technical people for `.p12` client certs (ADR-051) they can't install. **Consequences:** a new public-
tier component; shared apps become OIDC clients; ties into the not-yet-built public tier + Cilium
NetworkPolicy isolation. Design is tracked out-of-repo in the private business repo; built when the
first externally-shared app (the sleep "Others" page) needs it.

---

## Cloud accounts & secrets

### ADR-060 — AWS auth: IAM Identity Center SSO only (no static admin keys)
**Status:** Accepted (2026-06). **Decision:** humans use `aws sso login` (profile `rasmus`, 12 h tokens);
no root, no static admin keys. The headless jail uses a **scoped read-only** key (`homelab-aws-audit`).
**Considered:** root user, long-lived IAM access keys. **Why:** least-privilege, no long-lived god-creds.
**Consequences:** scripts must fail with an `aws sso login` hint, never prompt for static keys.

### ADR-061 — Secrets: out-of-repo creds now; SOPS+age before public
**Status:** Superseded-by ADR-062 (2026-06-17). **Decision:** all credentials live outside git under
`~/.claude/` today; anything that must live in git will be SOPS+age-encrypted before publishing.
**Considered:** sealed-secrets, Vault, plaintext. **Why:** repo is public-by-default (principle #9);
SOPS+age is simple and git-native. **Consequences:** tofu state,
`*.tfvars`, `kubeconfig`, `talosconfig` gitignored. _Update:_ **SOPS+age was ultimately NOT adopted
anywhere** (ADR-062) — in-cluster secrets use Infisical+ESO, bootstrap uses KeePass, and the offline
`snore-recorder` device reads its secrets from Infisical at provision time (plaintext `mode 600` on the
device; `sops-nix` was dropped — the age key would sit on the same card as the ciphertext, so it bought
nothing). The "no plaintext secrets *in git*" rule still holds; the gitignore guards stand.

### ADR-062 — Secrets platform: KeePass (Tier-0) + Infisical + ESO
**Status:** Accepted (2026-06-17, refines ADR-061). **Decision:** three tiers (full how-to:
[`docs/secrets.md`](secrets.md)) — **(0)** root/bootstrap creds the cluster can't decrypt for itself
live in a **KeePass** wallet (out-of-repo, seeded to `tofu` via `scripts/keepass-env.sh`); **(1·2)**
every in-cluster secret lives in **self-hosted Infisical** (on CloudNativePG, ADR-046) and is delivered
to workloads by the **External Secrets Operator** (`ExternalSecret` → namespace `Secret`); the offline
`snore-recorder` device (which ESO can't reach) **reads its secrets from Infisical at provision time** and
stores them as plaintext `mode 600` files on the SD card. **SOPS+age is not used at all** — on the device
`sops-nix` gave no at-rest benefit (the age key lives on the same card as the ciphertext).
**Considered:** SOPS-everywhere (ADR-061 — ArgoCD needs a decrypt plugin, no rotation/UI, and the team-
sharing benefit is moot solo); **sealed-secrets** (lightest, but no UI/rotation/audit); **Vault/OpenBao**
(heavier than wanted); **keeenv/KeePass-as-the-backend** (no ESO provider — kept as the human Tier-0
layer instead). **Why:** an ESO backend was needed regardless; Infisical **self-hosts** (principle),
adds rotation/audit/UI, and lets ArgoCD stay dumb (just syncs `ExternalSecret`s, no SOPS plugin).
**Consequences:** Infisical bootstrapped via the chart's `autoBootstrap` (admin creds in KeePass, signups
then disabled); its project + read-only `eso-reader` machine identity are created declaratively by
`tofu/infisical/` (Infisical TF provider, authing with the non-expiring instance-admin token — the one
bootstrap seam); add an app secret = `devbox run infisical-secret` + an `ExternalSecret`. Crossplane
(ADR-075) is no longer needed to deliver secrets.

---

## Agent platform

Full design + trust model + the worked sleep-tracker example: [`agents/`](agents/README.md). These
records are intentionally thin; the narrative lives in the design doc.

### ADR-077 — Agent runtime: Goose (leaning), wrapped by agent-sandbox
**Status:** Proposed (2026-06-25, leaning Goose). **Decision:** the per-task coding/triage agents run
**Goose** recipes (model as a config knob via `claude-or`/OpenRouter, MCP-native, subagents, sandbox
mode, vendor-neutral under the Linux Foundation). The agent itself is boot-from-git: the recipe is the
reproducible spec (`<app>/.agents/*.yaml`), only the model key is out-of-repo. **Considered:** Claude
Code + Docker jail (Anthropic-locked); opencode (model-agnostic, no jail); raw Hermes; **Omnigent** as a
meta-harness *above* harnesses (deferred — adopt only if governing multiple harnesses becomes real, see
ADR-081 for the one Omnigent pattern we do take). **Consequences:** still evaluating in practice; the
recipe format is portable enough that the runtime can change without rewriting the pipeline.

### ADR-078 — Isolation layer: agent-sandbox (k8s-native), not a mesh
**Status:** Accepted (2026-06-25). **Decision:** ephemeral agents run in
[agent-sandbox](https://github.com/kubernetes-sigs/agent-sandbox) pods — a CRD-driven, recreatable
sandbox-per-task that fits boot-from-git; snapshot/restore is treated as pure cache (a dead sandbox is
re-dispatched, never resurrected). **Considered:** Omnigent's own Omnibox sandbox (overlaps; we keep
agent-sandbox as the substrate and borrow only Omnigent's egress-proxy idea); Istio/service-mesh
(rejected — heavy, and it doesn't do the hard part, ADR-081). **Consequences:** the durable artifact is
always the git branch / S3 object the task produced, not the pod.

### ADR-079 — Write policy: agents propose, GitOps applies (strict-PR)
**Status:** Accepted (2026-06-25). **Decision:** an agent's only "write" is *open a PR / push a branch*;
ArgoCD + Tofu reconcile. No imperative `kubectl apply` / `tofu apply` from an agent, except a narrow
allow-list of runbook ops that genuinely can't be expressed in git. Master is protected (branch
protection + required checks); token scope is the belt, the protection rule the suspenders.
**Considered:** letting an in-cluster agent apply directly (rejected — violates boot-from-git / no
click-ops, and makes blast radius unreviewable). **Consequences:** every agent change is a reviewable
diff; the in-cluster MCP agent is read + propose, not a generic `kubectl` passthrough.

### ADR-080 — State model: durable git/S3 is truth; context/vectors/snapshots are cache
**Status:** Accepted (2026-06-25; candidate to graduate into `CONTEXT.md`). **Decision:** the source of
truth for any agent work is durable, auditable state — **git + S3** — not conversation history, vector
stores, or sandbox snapshots, which are all disposable cache rebuildable from the durable layer. Applies
to memory too (markdown facts are durable; a vector index is cache). **Considered:** Memory-OS-style
DB/vector memory as primary (rejected as primary — opaque, un-`git diff`-able, conflicts with
reviewability; fine as a cache layer). **Consequences:** re-dispatch beats resurrect; three independent
sources converged on this (Memory-OS Layer-1, agent-sandbox state, the local-LLM "structured world
state" pattern).

### ADR-081 — Per-job identity: minted short-lived creds + Cilium egress + injection proxy
**Status:** Accepted (2026-06-25). **Decision:** no long-lived secrets in agent pods. LLM keys = a
master/provisioning key in **Infisical** mints a budget-capped, short-lived runtime key per job (the cap
is the spend guardrail). GitHub = a dedicated **"agents" GitHub App** (private key in Infisical) mints
**~1h installation tokens** scoped to specific repos+permissions per job — no hand-made per-repo PATs.
Egress = **Cilium `toFQDNs`/L7 policy** (the pod can reach only the proxy) **+ a small auth-injecting
forward proxy** that holds the minted creds and adds the headers, so the agent never sees them (the one
Omnigent pattern adopted). **Considered:** Istio EnvoyFilter header injection (rejected — drags in a
mesh to do what a ~50-line proxy does); static PATs (rejected — long-lived, hand-managed).
**Consequences:** one egress proxy is where all secrets are injected; ghcr **push** stays a classic PAT
(CI's credential, not the agent's).

### ADR-082 — CI runners: Tofu'd Proxmox VMs running ephemeral k3d
**Status:** Accepted (2026-06-25). **Decision:** the full-stack confidence gate
(`devbox run test-integration`: k3d + Garage + ingester + Grafana + Playwright) runs on **self-hosted
GitHub Actions runners that are Tofu-defined Proxmox VMs**, which create+destroy the k3d stack per PR.
The VM is infrastructure/cattle (recreatable from git); the *environment-under-test* is ephemeral — so
an always-on runner does not violate "only production is long-running." **Considered:** DinD on the slim
in-cluster ARC pods (rejected for now — needs privileged, which we avoid); off-cluster pop-os only (the
`build-image` precedent, but not declarative/owned); a dedicated CI cluster with autoscaling privileged
ARC (deferred — revisit only if parallel PR volume outgrows a VM). **Consequences:** new `tofu/`
resource + a GitHub self-hosted-runner registration; same harness gates both agent PRs and
Renovate/Dependabot bumps.

### ADR-083 — Packaging in-cluster workloads: raw manifests over Helm for simple components
**Status:** Accepted (2026-06-29). **Decision:** deploy **simple, single-component** workloads as **raw
Kubernetes manifests** (ArgoCD-synced under `argocd/resources/<svc>/`), and reserve **Helm** for charts
that **encapsulate real multi-component complexity we'd otherwise reinvent**. First applied to the
logging stack — **Loki (single-binary) + Alloy DaemonSet** are raw manifests, not the `grafana/loki` /
`grafana/alloy` charts; the **nix pull-through cache** (nginx) is likewise raw; **kube-prometheus-stack**
stays Helm. This is **orthogonal to "minimize tofu"** — raw-via-ArgoCD and Helm-via-ArgoCD are both
GitOps/no-tofu; the axis here is abstraction-vs-control, not the deploy tool.

**Pros (why raw here):** (1) **determinism** — we write the component's *real* config (Loki's
`config.yaml`) instead of guessing how chart `values` template into it, which matters when every
deploy→debug cycle is a live-cluster round-trip; (2) **small surface** — single-binary Loki + a
DaemonSet is ~4 files, vs the chart's gateway / canary / results-cache / ServiceMonitors /
multi-Deployment machinery we'd only disable; (3) **stabler schema** — component config keys churn less
than chart `values` schemas across releases; (4) **clean GitOps diffs** — what's in git is what runs, no
templating layer to reason through.

**Cons (what we accept):** (1) **we own the config across upgrades** — Renovate bumps the *image* but
won't migrate a deprecated key or `schema_config`; the chart maintainers would; (2) **we forgo
maintained operational defaults** — tuned probes, the canary self-monitor, query caching; (3) it's only
sound **because** we picked single-binary Loki — for SimpleScalable/distributed, the chart's component
wiring earns its keep. Note the `grafana/loki` chart's `loki.structuredConfig` *can* hold raw config
too, so "config control" isn't exclusively a raw benefit — this was a judgment call, not a clean win.

**Considered:** the `grafana/loki` + `grafana/alloy` charts (rejected for this simple deployment per
above); Helm with `structuredConfig` (the viable fallback). **Consequences:** raw manifests are the
default for simple custom services; if a Loki upgrade ever turns config-maintenance painful, switching to
the chart while keeping our exact config via `structuredConfig` is a small, contained, **reversible**
change. Rule of thumb: **Helm when the chart saves you from reinventing complexity; raw when the chart
is more abstraction than value.**

### ADR-084 — Three-layer repo topology + automated deploy for app stacks (sleep-iac)
**Status:** Accepted (2026-07-04). **Decision:** an app stack is split into **three layers**: (1) **app
repos** (sleep-tracking, snore-recorder) — code + chart only; on an app-relevant master push they
build+publish an image + OCI chart to ghcr; platform-agnostic (they know nothing about homelab). (2) a
**per-stack `-iac` repo** (`sleep-iac`, public) — the stack's *deploy truth*: the ArgoCD app-of-apps
(child Applications, `project: sleep`) + Helm values + the apps' infra CRs (Garage Workspaces, ESO,
`OpenRouterKey`). (3) **homelab** — the platform: operators, the stack's AppProject + namespaces, and ONE
root Application pointing at the `-iac` repo. Refines ADR-004/ADR-074 (the app still *owns* its
resources, but the declarations live in the stack's iac repo, not the app repo). Executes **FU-025**.

**The chart is the deployable unit; IaC pins ONE number.** A deploy builds the image AND packages the
chart at a single version `2026.<m>.<d>-g<sha>` (commit-date CalVer + short git sha; the sha rides as a
SemVer *prerelease* because OCI Helm requires a valid SemVer — a bare sha is illegal, and `+build` isn't
a legal OCI tag char). `chart version == appVersion == image tag`, and the chart defaults `image.tag` to
`.Chart.AppVersion`, so **`sleep-iac` sets only the chart `targetRevision`** — the image tag never
appears in IaC. Versioning is **CalVer+sha, not SemVer**: no human version decision per change, and **no
Renovate for our own artifacts** (a git-sha doesn't order, so Renovate can't drive it; it stays in its
lane — app deps, platform charts).

**Deploy is automated + CI-gated, no review.** The app repo's `deploy` workflow opens an **auto-merging**
version-bump PR in the `-iac` repo (fixed `deploy/<app>` branch ⇒ one open PR; concurrency
cancel-in-progress + a monotonic ancestor guard ⇒ no older-sha regression). The `-iac` repo gates on **CI
only** (`require_approval=false`) — a mechanical bump doesn't warrant an LLM/human review — so GitHub
auto-merges on ci-green. ArgoCD then syncs **near-instantly**: the merge's master push fires an
in-cluster `sync.yaml` that POSTs a push event to ArgoCD's native `/api/webhook`, so argocd-server stays
LAN-only (the runner reaches it, GitHub never does) instead of waiting up to ~3 min for the reconcile
poll. Workflows build artifacts via **devbox** (pinned tools; the slim ARC runner lacks helm/gh/xz);
only auth/push use provided actions.

**Sharp operational lesson (verified live):** a GitHub App's **`Integration` ruleset bypass does NOT
waive the "required approvals" pull_request rule on a *merge*** — only `OrganizationAdmin` does. So
"give the deploy bot a bypass actor" can't make its PR auto-merge past a review requirement (it stays
`REVIEW_REQUIRED`). The fix is to **drop the approval requirement** (let CI be the gate) or add a
distinct approver — not a bypass.

**Considered:** keeping the stack in-repo (homelab `argocd/sleep/`, the pre-FU-025 state) — rejected:
couples app deploy to the platform and leaves the release→deploy path manual + drifty (`Chart.yaml` vs a
`v*` tag vs ArgoCD `targetRevision`). Manual `v*` SemVer releases — rejected: a version decision per
change + lockstep chart/image bumps in IaC. Renovate driving the pin — rejected (git-sha unorderable; we
don't want Renovate touching our artifacts). A coordinator step that deploys — **superseded**: the deploy
workflow does it, so the coordinator never touches homelab (step 7a is a no-op). For instant sync: a
GitHub-delivered webhook (needs public exposure of the LAN-only argocd-server) and just lowering
`timeout.reconciliation` (not instant) — both rejected for the in-cluster webhook nudge.

**Consequences:** app repos are pure artifact producers (platform-agnostic); a deploy is a reviewable
one-line PR that's usually fully automatic; homelab behaves like a real platform (AWS/Civo), tightening
the FU-039 direction. A cross-repo deploy needs a scoped `homelab-deploy` GitHub App (contents+PR on the
`-iac` repo) whose key is a sleep-tracking-only Actions secret. sha-tagged images accumulate in ghcr → a
scheduled cleanup workflow (GitHub has no packages-retention API, so *not* tofu). Post-deploy
health/rollback is deferred (**FU-044**, in-cluster off ArgoCD events); the coordinator's context becomes
per-stack (**FU-045**). Full design + runbook: [`sleep-iac.md`](sleep-iac.md).

### ADR-085 — Agents framework & platform services published as Crossplane XRDs; stacks own their policy
**Status:** Open (direction set 2026-07-05; first cut built + ran live; **AgentStack XRD BUILT 2026-07-12,
oracle on a claim — FU-048, `docs/agents/agentstack.md`; FU-049 service XRDs still open**). **Decision (direction):** homelab is a *platform*, not the
owner of each stack's agent config — it **publishes** its capabilities as Crossplane XRDs and stacks
self-serve. (1) An **`AgentStack` XRD + Composition** renders a stack's control plane (coordinator
gate/CronJob + review-reflex + RBAC + secret wiring = the MECHANISM); each stack's `-iac` repo declares
`kind: AgentStack` with its repos, model tiers, tools, git workflow and review rubric (the POLICY). The
framework *code* lives in homelab and is packaged for consumption; a stack writes a **claim**, not
machinery. (2) **Platform-service XRDs** (S3/Postgres/…) become the discovery **source of truth**,
superseding hand-maintained [`SERVICES.md`](../SERVICES.md) — discovery is a cluster query and the human
catalog is generated from the XRDs. **Considered:** keep the agents framework homelab-owned + per-stack
config files (rejected — every stack would copy scripts + config drifts; doesn't scale past ~2 stacks);
keep `SERVICES.md` as the catalog (rejected long-term — untyped, not discoverable, hand-curated).
**Why:** the boot-from-git / platform-as-API lens (ADR-084, FU-025/FU-039) — mechanism=platform,
policy=stack. **First cut (homelab-side stand-in):** `agents/stacks.json` + `agents/coordinator-scan.sh`
+ `coordinator-session.sh --stack`, with one `stacks_json()` swap-point → `kubectl get agentstacks`.
**Consequences:** a new stack = a claim in its `-iac` repo, not a homelab change; build-time service
discovery without cluster creds may still want a generated static catalog (open). Tracked: **FU-048**
(AgentStack XRD), **FU-049** (service XRDs vs SERVICES.md), **FU-045/FU-050** (per-stack coordinator +
gate). Design: [`agents/platform-and-stacks.md`](agents/platform-and-stacks.md).

### ADR-086 — Coordinator write tier W1: spec gap-flags on open agent PR branches
**Status:** Accepted (2026-07-10, operator-directed). **Decision:** the coordinator gains its first
DIRECT-write capability (FU-059 tier W1): during a merge-forward arbitration it commits **⚑ gap
flags into `specs/`** — on the requirement the shortfall violates — **pushed to the open agent PR
branch only**, so the flag merges WITH the code that carries the gap and the fixing PR deletes it.
`git log` on the spec file becomes the audit trail of every known shortfall and its resolution.
**Scope is the whole point:** W1 = spec gap-flag lines on open agent PR branches. Never master
directly, never code, never `.agents/`/CI — those stay label/comment/merge-only (ADR-079) or
human-gated. Order matters operationally: flag FIRST, then dispatch the re-review
(dismiss-stale-on-push would void an approval landed before the flag). **Considered:** GitHub
issues as the arbitration record (rejected — issues are ephemeral work pointers with no audit
value; an auditor must never dig through closed issues to learn why code is the way it is);
homelab `follow-ups.md` (rejected for product requirements — one file does not scale to thousands
of per-requirement records; it stays the PLATFORM loose-ends tracker); a separate KNOWN-GAPS.md
(rejected — the flag belongs AT the requirement it qualifies, or it rots). **Why:** the specs are
already "always master" with incompleteness rendered (oracle-fleet rule 10: 🚧 WIP = spec ahead of
code); ⚑ gap is its dual (code behind spec). The coordinator token already held `contents:write` —
this ADR is the missing POLICY, not a permission change. **Consequences:** W2+ (coordinator
pushing fixes/seeds directly) remains undesigned and needs its own ADR; the reviewer treats a
⚑-flagged shortfall as already-arbitrated (no re-litigation); FU-059 narrows to the W2+ question.

### ADR-087 — FU-018 credential injection: opaque refs + egress proxy (LLM) and a git-cred broker (GitHub)
**Status:** Accepted (2026-07-10; staged rollout, opt-in first). **Decision:** worker pods stop
holding real credentials; both credential classes resolve at the egress boundary, per leg:
**(A) OpenRouter** — the operator labels session Secrets (`openrouter.teststuff.net/session-key`),
the launcher sets `OPENROUTER_API_KEY` to an opaque reference `ref:<ns>/<secret>` (worthless
outside the cluster), and the egress proxy resolves ref→key via the K8s API (honoring ONLY
labeled session secrets — the label check stops the proxy being a generic secret oracle), caches
~60s (revocation latency), and injects the real key into the upstream Authorization header. Proxy
RBAC = get-secrets Role per PROJECT namespace (rendered from stacks.json; the AgentStack XRD owns
it later), never cluster-wide. **(B) GitHub** — git speaks TLS directly to github.com, so header
injection can't work; instead a `git-cred-broker` (agent-egress, ConfigMap-python like the proxy)
mints a fresh ~1h installation token per request via the `agents-github-app` key (Infisical→ESO),
scoped to the single requested repo (allowlist = stacks.json), reachable only from worker pods
(NetworkPolicy, the FU-020 counterpart); the agent-base credential helper / gh wrapper call it at
use time — freshly minted per operation ⇒ run duration becomes unbounded by token TTL, retiring
the FU-064b volume-mount interim. **Rollout:** `AGENT_CRED_INJECT=1` opt-in per dispatch →
acceptance rounds on the live oracle queue → default-on → drop the env/mount fallbacks with
FU-020's deny-all. **Considered:** TLS-intercepting proxy for github.com (rejected — MITM CA in
every pod, brittle); pod ServiceAccount tokens as caller identity for the broker (deferred to v2 —
NetworkPolicy + single-repo scoping bounds v1 blast radius); dual-writing session keys into
agent-egress (rejected — two sources of truth). **Why:** three TTL/credential walls in one day of
measured runs (TICK-LOG meta-2); FU-066's subscription token must NEVER sit in a worker pod.
**Consequences:** the proxy becomes stateful-ish (secret cache) and RBAC-bearing; reviewer/
coordinator keep their ESO tokens (scope = workers first); FU-064b marked interim-superseded once
default-on; FU-066 unblocks after acceptance.

---

## Open / undecided

### ADR-071 — Presence detection for presence-gated watering: source + privacy boundary undecided
**Status:** Open (2026-06). **Decision:** none yet. The office-plants service wants to water only when
**nobody is home** (phone-on-WiFi presence). Two open questions: **(a) source** — UniFi controller
(true AP association state; leaning) vs OPNsense (DHCP/ARP — unreliable for presence); **(b) shape** —
because neither can scope a token to *just* a home/away boolean, the privacy-preserving design is a
small **detector service** that reads presence with a least-privilege read-only credential, reduces it
to a **single boolean**, and **writes only that** to Home Assistant (never a queryable endpoint/metric;
no other cluster service learns presence). Likely the lab's **first custom-code service**. Full writeup:
[`office-plants/README.md` §8](office-plants/README.md#8-next-steps). **Consequences:** when built, this
gets its own service doc + an ADR supersede; may warrant a Cilium NetworkPolicy isolating the detector + HA.

### ADR-072 — Access for "Others" to read-only personal dashboards
**Status:** Open (2026-06-13; direction set, IDP pending). **Decision:** read-only, phone-first
dashboards (ADR-045) must be reachable by **Others** — non-technical, external, with no homelab
accounts. Auth direction: a **self-hosted OIDC IDP** (ADR-055); the minimal web page becomes an OIDC
client and Others log in there. This sidesteps the current edge, where the only public hostname is
`ha.teststuff.net` via Cloudflare Tunnel (ADR-050) gated by **client-cert mTLS** (ADR-051) that an
external person can't present. Exposure = a **non-mTLS public-tier hostname** fronting the OIDC-gated
page. **Considered:** mTLS for Others (rejected — can't ask a non-technical person to install a `.p12`);
magic-link / signed-URL (workable stopgap before the IDP); **static HTML/PDF export** shared by link
(smallest surface; fine for v1 before any live exposure); Grafana public snapshot (rejected — Grafana-
flavoured + a live surface). **Why pending:** the IDP (ADR-055) and public tier aren't built. **Consequences:**
until then, sharing is a **static export** (v1) or manual; when live, the page + IDP get a Cilium
NetworkPolicy and an ADR supersede.

### ADR-070 — Local caching tier (images / nix / apt): images leg resolved → ADR-091
**Status:** Superseded for images (2026-07-14, ADR-091); nix leg resolved 2026-06; **apt leg
still open** (no pain yet). **Original decision (images/apt):** none — leaning to an
out-of-cluster, always-on LAN box running **Zot or Harbor** as a pull-through image cache
(consumed via Talos `registries.mirrors`), plus maybe apt-cacher-ng. **Considered:** Harbor,
Zot, `distribution/registry`, Spegel (in-cluster P2P), Squid (rejected). _Update:_ the **nix** leg
landed differently than the original "out-of-cluster" lean — an **in-cluster** pull-through cache
(nginx on a Longhorn PVC, ADR-083, `argocd/resources/nix-cache/`), acceptable because losing it on
a cluster wipe only costs a re-fill and its main consumer (agent pods) lives in-cluster anyway.
_The images leg followed the same shape_ (ADR-091: in-cluster `registry:3` pair, `registry-cache`
ns) — the out-of-cluster lean and the Harbor/zot weight both dropped.

---

_When a decision here changes, update the block (mark **Superseded** and add the new one) rather than
deleting history — the record is the point._

### ADR-088 — 192.168.0.0/16 partitioned by address class; VIPs never share a range with real hosts
**Status:** Accepted (2026-07-13, operator-directed). **Decision:** the full RFC1918 `/16` is
partitioned by *address class*, not chronology — the table lives in [`ip-plan.md`](ip-plan.md).
Load-bearing choices: `192.168.2.0/24` stays as-is (frozen map, no renumbering); **router-owned
HAProxy VIPs get their own `192.168.3.0/24`** where a real host may never exist (OPNsense carries
the alias, clients route via the gateway — validated live with the transcripts VIP; last octet
mirrors the backend cluster VIP); **cluster/BGP service space is `192.168.32.0/19`** (contains the
live `40.0/24` LBIPAM pool; per-stack /24 pools carved from it *when a stack actually needs
isolation* — not yet); IoT gets a `/22` (ESP32-per-actuator endgame < 1000 devices), wifi-VLAN
segments get per-VLAN /24s, `128.0/17` stays unallocated. **The rule that outlives the table:**
virtual IPs only from VIP blocks, real hosts only with an inventory entry first, `git grep` +
`nmap` before assigning. **Considered:** renumbering the LAN to a /20 (rejected — touches every
static host/Talos config for zero function); per-stack LB pools now (rejected — reserve the space,
defer the mechanism until a stack needs its own pool/policy). **Why:** VIPs interleaved with real
hosts produced two live ARP-shadowing collisions (transcripts VIP on the Matchbox LXC, infisical
VIP on the Docker host — 2026-07-13); physical scale is bounded (~10³, ARP/L2) while virtual scale
is not (routed), so they get differently-sized homes. **Consequences:** legacy `2.0/24` VIPs
migrate to `3.0/24` opportunistically (FU-071); new exposures land in `3.0/24`/`32.0/19` from day
one; the wifi-password→VLAN plan slots into the reserved VLAN blocks without touching the table.
**Amended 2026-09-30 (operator — the CARP pair, ADR-144):** the router LAN is a **`/24`**, as every
host and DHCP lease already is — Big Data's `.1/22` (click-ops residue, found 2026-09-29) is not
carried to the pair. So `3.0/24` stays router-local: HAProxy VIPs on the router's `lo0`, reached via
`.1`; under CARP only `.1` moves (considered: keep `/22` and make every HAProxy VIP a CARP VIP —
16 more failover addresses for nothing a `/24` client uses). `192.168.2.72` is reserved as the
pair's CARP trial VIP ([`ip-plan.md`](ip-plan.md)).

### ADR-089 — Storage tiers with quota-as-contract: consumers get caps, the platform keeps promises
**Status:** Accepted (2026-07-13, operator-directed). **Decision:** Longhorn splits into three
tag-fenced tiers — **std** (the original small always-on disks; the DEFAULT class is fenced to
them via `persistence.defaultDiskSelector`), **bulk** (`longhorn-bulk`: wk-metal-01's 500G MX500
+ wk-02's 240G-grown virtual disk, 2 replicas across those zones), **fast** (Optane, unchanged) —
and capacity becomes a **claim-side contract**: the AgentStack claim's `spec.repos[].storage`
caps render as a per-namespace ResourceQuota (per-StorageClass `requests.storage`), and every
`garage_bucket` states `max_size`. The ADR-084 lens: consumers never think about disks — they
read the advertised tier ceilings (SERVICES.md), ask via their claim, and an over-cap PVC/PUT
fails fast with a legible error at CREATE time instead of wedging unschedulable in Longhorn.
The platform's side of the contract: over-provisioning stays 100% and granted caps stay within
real scheduling headroom (max − reserved − scheduled — NOT free bytes, the 2026-07-13 lesson).
**The fence is load-bearing:** Longhorn schedules onto the EMPTIEST disk and empty-selector
volumes match any disk, so an unfenced 450G bulk disk would attract every std replica — onto a
tainted, wipe-on-PXE, possibly-powered-off laptop. Longhorn system components tolerate the
`homelab.io/ephemeral` taint (replicas live there; app pods still can't). **Considered:** buying
disks (nothing spare); onboarding the second laptop (kept as the next increment); growing only
wk-02 (single-zone bulk = no redundancy). **Why:** the 150G Garage ask against a pool whose
every disk had 2–9G scheduling headroom; the MX500 was already racked and idle. **Consequences:**
bulk ≈150Gi grantable at 2 replicas (wk-02-side headroom bounds it); std stays tight (~10Gi new)
until more always-on disks join; wipe/power-off of wk-metal-01 degrades bulk volumes until
rebuild — acceptable by tier definition, alert via Longhorn robustness metrics; disk tags +
bulk-disk registration are node-CR patches (`scripts/longhorn-tag-disks.sh`), not tofu.
**Addendum (2026-08-07): three bulk zones, wk-02 moves to `std`, and the quota finally exists.**
`wk-metal-04` (477.6G, tainted kata node, onboarded two weeks *after* this ADR and never
revisited) joins **bulk** with 150Gi reserved — larger than wk-metal-01's 100Gi because
`/var/lib/longhorn` shares the Talos EPHEMERAL partition with the containerd+kata image store, and
wk-metal-01's image store measured **137.5G**, more than its whole reservation; the kubelet's
`nodefs` floor evicts PODS, so losing that race takes rides down. With a third bulk zone, **wk-02
leaves bulk for `std`** — its third tier change, each earlier one correct about the problem in
front of it (dual-tag → it won every placement, #94; bulk-only → std fell to two zones, hp-01 hit
105% and a 2Gi transcripts PVC could not place, #98). **Consequences:** bulk has **no always-on
member** — Garage's only two copies live on tainted wipe-on-PXE nodes. Accepted as an *upgrade*:
they are two independent physical disks in two independent boxes, whereas wk-02's disk is a thin
volume on a single consumer NVMe shared with three VMs, on a pool measured at **99.14%** the same
day (`storage-ledger.md` §"A third sum"). *Always-on ≠ durable.* Also: the `std` fence turned out
to apply only to PVCs created after it (14 legacy volumes had an empty `diskSelector`, one of them
Garage's metadata sitting on the bulk laptop) — backfilled; and **`spec.repos[].storage` had never
been set by any claim**, so the quota-as-contract half of this ADR was decorative until now.
**Addendum (2026-07-16, FU-081):** a fourth tier `longhorn-scratch` — replica=1 on the bulk
disks, for per-ride throwaway volumes (the docker-mode dind `/var/lib/docker` ephemeral BLOCK
PVC). Same fence, no redundancy by definition: losing the replica kills a ride that dies with
it anyway. Claim knob: `storage.scratch`.

### ADR-090 — Full-LAN remote access: WireGuard on OPNsense (road-warrior), not Cloudflare Zero-Trust
**Status:** Accepted (2026-07-14). **Decision:** "work from the summer home like at home" = a
WireGuard instance ON the router (OPNsense core), road-warrior peers (laptop + phone only), split
tunnel routing `192.168.0.0/16` with Unbound as client DNS — so LAN names, HAProxy VIPs and the
BGP service VIPs (`32.0/19`, natively routable per ADR-046) all work exactly as at home. All as
code: `ansible/opnsense-wireguard.yml` (instance, peers, WAN + wireguard-group firewall rules via
the firewall-automation API, Unbound ACL), peers listed pubkey-only in `group_vars`.
**Considered:** Cloudflare WARP→Tunnel private network (rejected: every packet to the own house
hairpins through the CF edge, proprietary client + Zero-Trust enrollment, and the useful knobs
were already found Enterprise-gated in ADR-051 — violates local-first for the *private* tier);
Tailscale/Headscale (rejected: NAT-traversal SaaS/extra coordination service solves a problem we
verified we don't have). **Why:** the WAN IP is genuinely public (WAN iface IP == egress IP,
checked 2026-07-14 — **no CGNAT**), the router is already config-as-code, and ADR-050 scoped the
Tunnel as the *per-app public* edge with WireGuard explicitly "replaceable" for the private tier.
**Consequences:** `192.168.64.0/24` carved from the routed-virtual overflow block (ip-plan);
server privkey generated on and never leaves the router; peer privkeys only in wallet + device
(`scripts/wireguard-client.sh` renders configs/QR); endpoint `wg.teststuff.net` is a DNS-only
record whose *content* is out-of-band (dynamic Telia lease → FU-075: static-IP fee vs ddclient);
LAN-side Noise handshake E2E-verified (`scripts/wireguard-handshake-probe.py`); from-outside
verification pending (phone on LTE). Port 51820/udp — Telia's port filtering (53/25) doesn't touch it.

### ADR-091 — OCI pull-through mirrors: in-cluster registry:3 pair, not Harbor/zot
**Status:** Accepted (2026-07-14). Resolves the **images leg of ADR-070** (the nix leg's
precedent applied). **Decision:** pull-through OCI mirrors as an in-cluster platform service
(`registry-cache` ns, `argocd/resources/registry-cache/`, raw manifests per ADR-083): **one
`registry:3` (distribution) instance per upstream** — `mirror-docker-io` and `mirror-ghcr` —
because proxy mode is single-upstream by design. Cache PVCs on **longhorn-bulk** (re-warmable;
TTL-evicted, `REGISTRY_PROXY_TTL=168h`), **BGP LoadBalancer VIPs** `192.168.40.20/.21` — routed
VIPs are reachable from kata microVM guests where ClusterIPs black-hole (FU-072), and the same
stable IPs serve off-cluster consumers (ci-runner-01, laptops). Consumers wired at birth:
docker-mode agent rides (dind `registry-mirrors`, `agents/agent-session.sh`) and the
`REGISTRY_MIRROR_DOCKER_IO`/`REGISTRY_MIRROR_GHCR` env contract for k3d/kind CI-gate scripts;
the agentstack egress Composition **dropped the docker.io FQDNs** the same day (mirror down ⇒
pulls drop loudly and `AgentWorkerEgressDropped` names it — no silent internet fallback, that's
the point). **Considered:** **Harbor** (multi-upstream proxy projects, UI, Trivy scanning,
quotas, replication — rejected: core+portal+jobservice+registry+redis+postgres for what nginx-
grade simplicity covers, and its real added value serves *first-party hosting*, which ghcr owns
by decision (CI two-tier, ADR-082); revisit only if SLSA Phase-3 self-hosting moves artifacts
in-house); **zot** (single CNCF binary, but its sync extension is periodic/config-heavy where
dist's proxy mode is the purpose-built primitive); **Spegel** (P2P re-serving of node-cached
images — complements node pulls someday, useless for inner-docker/VM consumers or cold pulls);
**out-of-cluster box** (ADR-070's original lean — dropped like the nix leg: losing an in-cluster
cache costs a re-fill, and no new always-on host). **Consequences:** docker.io CI-gate pulls are
LAN-speed (alpine cold 2s / warm 1s from a kata ride, E2E 2026-07-14); dockerd's
`registry-mirrors` is Hub-only so dind's own ghcr pulls (k3d-proxy/tools) keep the `ghcr.io`
FQDN until gate configs route ghcr per-tool; **Talos node-level `machine.registries.mirrors`,
ci-runner-01 and ARC wiring all shipped** (FU-073, archived 2026-07-26 — this line understated it
for weeks). Gotcha for every future
VIP-consuming netpol: pod→LB-VIP flows are policy-evaluated **post-DNAT against the backend
identity** (Hubble-verified, even from kata) — allow with `toEndpoints`, not a VIP CIDR.
_Update 2026-08-30 (FU-196 v0):_ `mirror-ghcr` gains **optional upstream credentials**
(classic PAT `read:packages`, ESO-delivered, minted by `scripts/ghcr-mirror-pat-bootstrap.sh`)
— the original "anonymous works for all we consume" premise broke when the private oracle
corpus (~6GB) landed: Talos nodes already route ghcr through the mirror, but private pulls
fell back to ghcr directly (a 429 storm degraded the oracle-fleet#274 bring-up; a pod move
during a ghcr outage would degrade serving). **Accepted consequence:** packages the credential
can read become LAN-readable unauthenticated through the cache — scope it with a machine user
granted per-package read (the mint script prints both routes). ghcr TTL 168h→720h (corpus-class
re-pulls cost what a wipe costs). Policy-retention ("keep 2 latest prod releases") remains
inexpressible in a pull-through cache — that is FU-196 v1 (hosted registry), not this update.
_Update 2026-09-20 (homelab#1739):_ neither mirror bounds its own upstream fetch — no
`REGISTRY_PROXY_*` timeout is set against `REGISTRY_PROXY_REMOTEURL` on either Deployment — and a
**tag** pull (not a digest) always revalidates live against the real upstream on every request
(distribution's proxy mode never serves a tag manifest from cache alone; only digest-addressed
pulls are). Measured on `mirror-docker-io` via its own `registry_http_request_duration_seconds`:
manifest-HEAD sits at a ~1s p99 floor ALL day regardless of traffic (that's the live round-trip,
not load), and blob-GET p99 randomly spikes to 9–52s against a normal 0.2–0.9s baseline. Three
master `ci` reds on 2026-09-16 were exactly this: `crossplane composition render`'s fixed 3m
budget blew on an ordinary docker.io slowdown reached through a floating tag. Fix shipped as
digest pins on the specific consumers (#1779, #1796), not a mirror change — pulling by digest is
already this platform's convention everywhere else and sidesteps the revalidation entirely with
no risk to the homelab#116 GC design (digest-addressed content is exactly what that design
already assumes). **Any other floating-tag consumer of either mirror carries the same latent
exposure** — FU-255 is the audit.

### ADR-092 — Per-stack subdomain delegation: `*.<stack>.teststuff.net` → an in-cluster gateway
**Status:** Accepted (2026-07-15). Executes the **HTTPS-names leg of FU-039** (the "homelab as
AWS/Civo" self-service gap). **Problem:** every LAN HTTPS name is a *platform* change — one cert +
one `192.168.3.0/24` VIP + an HAProxy server/backend/frontend + an Unbound A-record, all hand-listed
in `ansible/group_vars/opnsense.yml`, applied by an operator, with a manual cert-sign in between. A
stack (e.g. **oracle**) cannot add a hostname without a homelab PR. A **wildcard cert is necessary
but not sufficient** to fix this: the cert is the cheapest part; the friction is the per-name
VIP/HAProxy/DNS. **Decision:** push per-name host-routing **into the cluster**. Homelab wires an
opted-in stack **once** — a `*.<stack>.teststuff.net` wildcard cert (LE DNS-01/Cloudflare, the
`homelab-acme-dns` token already has zone-wide DNS-write), one `3.0/24` VIP, one *dumb* wildcard-TLS
HAProxy frontend whose default backend is the stack's in-cluster **Cilium Gateway API** gateway, and
one **wildcard** Unbound override (`*.<stack>` → the VIP; hostname `*` API-verified 2026-07-15). The
stack then owns every hostname under its subdomain via **HTTPRoutes in its own `-iac` repo** — adding
`specs.oracle`, `api.oracle`, … is a PR there, **zero homelab change**. This slots into the ADR-084
three-layer topology (platform wires the wildcard + GatewayClass; the stack's `-iac` repo owns the
Gateway + HTTPRoutes; the app repo stays platform-agnostic) and the ADR-085 mechanism/policy split.

**TLS terminates at OPNsense HAProxy** with the wildcard cert (no cert-manager): HAProxy forwards
plain HTTP to the gateway's `:80` listener; the gateway host-routes by the preserved `Host`. **Opt-in:
** a stack that exposes no LAN service wires nothing (`stack_gateways` empty). Enabling it is still a
thin homelab PR *once per stack* (not per name) — the ADR-085 XRD path (make opt-in a stack-`iac`
claim) is the later trajectory, not this change. **First consumer — oracle:** the spec site moves
`oracle-specs.teststuff.net` → `specs.oracle.teststuff.net`, served through the gateway; an HTTPRoute
`URLRewrite` rewrites the `Host` back to `oracle-specs.teststuff.net` so the **Garage bucket alias
stays `oracle-specs`** (no destroy/recreate, no re-publish, no oracle-fleet change) — Garage still
sees `alias == Host`, honouring the garage.md convention where it matters (at the origin). The
cross-namespace ref (oracle-fleet HTTPRoute → `garage-s3` Service in ns garage) is granted by a
platform-owned **ReferenceGrant** in ns garage. VIPs: gateway cluster VIP **40.22** (40.20/.21 =
registry mirrors, ADR-091) ↔ HAProxy **3.22**; bgp advertisement keys off the Service label
`bgp=advertise`, carried via the Gateway's `spec.infrastructure.labels`. Folds in **FU-078** (the
opnsense-acme role now signs + polls a fresh cert to `statusCode==200` before HAProxy binds it — the
wildcard is issued through that same role, so the fix de-risks the rollout).

**Prerequisites (live):** Gateway API **v1.4.1** standard CRDs (`argocd/platform/gateway-api-crds.yaml`,
GitOps) installed **before** flipping `gatewayAPI.enabled=true` in `tofu/cilium.tf` (needs
`kubeProxyReplacement=true`, already set) — a live-cluster CNI reconcile, plan-and-review first.
The CRD app uses the **experimental** channel: we don't use TLS passthrough (TLS ends at HAProxy),
but Cilium 1.19's gateway controller *watches* `TLSRoute` and errors if that CRD is absent (verified
live), and flipping `gatewayAPI` needs a cilium-operator restart to load the config. **Considered:** wildcard cert
with routing still central (rejected — nicer naming but no self-service, each name still edits
homelab); in-cluster **cert-manager** termination (rejected for now — a new moving part; the existing
OPNsense ACME path already issues the wildcard; revisit only for public exposure); an ingress-nginx
controller (rejected — Cilium already the CNI, Gateway API is native, no second dataplane); renaming
the Garage bucket to `specs.oracle` (rejected — cross-repo churn + destroy/recreate + re-publish for
no gain over the `Host` rewrite). **Consequences:** a stack's browser surfaces become self-service
(the FU-039 direction, now real for HTTPS names); the platform gains Gateway API as a reusable
capability (any stack, and future in-cluster L7 routing); one more live cutover with the documented
`3.0/24` VIP-flush caveat (a `vip_settings/reconfigure` black-holes all `40.x` VIPs ~25 min — recovery
is a real FRR stop→start). Open verification carried into rollout: Cilium propagating
`infrastructure.labels` to the gateway Service (else the VIP won't BGP-advertise) and `URLRewrite`
hostname support. Full design + rollout: [`follow-ups.md`](follow-ups.md) FU-039; runbook recipe
"delegate a stack subdomain".

### ADR-093 — Argo Workflows + Events as the platform orchestration engine; agent-loop first
**Status:** Accepted (2026-07-17). This
is the "**open homelab ADR**" the oracle-fleet `ING-RT-STEP-CONTRACTS` spec defers its step engine
to, and it discharges **FU-026** (graduate the coordinator off the hand-driven CronJob+bash
substrate onto a durable engine). Operator also confirmed the FU-080 **`<stack>-agents`** namespace
direction (agent loop in `<stack>-agents`, ingestion DAGs in the stack workload ns). **Problem:** two independent consumers need the *same* thing — a
platform-provided step/orchestration engine with scheduling, cross-run retries, event-triggering,
and observability — and the platform has none, so both would otherwise hand-roll it. (1) The **agent
loop**: today's reflexes are k8s **CronJobs** in ns `agent-coordinator` (`review`/`coordinator`/
`model-scout`/`ledger`), `*/5` **blind polling** — the review reflex lists PRs across ~9 repos via
`gh pr list --json` (GraphQL) every tick whether or not there's work, which both adds up-to-5-min
latency and burned the coordinator-git installation's 5000/hr GraphQL pool to 9 during a manual
over-fire (FU-084 incident, 2026-07-17). (2) **Stack production DAGs** (oracle ingestion): the spec
already designs ingestion as `snapshot → parse → build → publish` + a scheduled `delta` job +
a quarterly `reconcile`, with **container-per-step, artifacts handed off via Garage/S3 (never shared
disk), each step idempotent and re-runnable** — and `ING-RT-STEP-CONTRACTS` *forbids* the app repo
from writing "orchestration, monitoring, or download-plumbing frameworks." So the platform MUST
supply the engine.

**Decision:** adopt **Argo Workflows + Argo Events** as THE platform orchestration engine (ArgoCD
apps under `argocd/platform/`, ADR-083 packaging discipline; **Garage as the S3 artifact
repository**, reusing the store we already run). Argo's native model — container-per-step, S3
artifact passing, idempotent re-runnable steps, CronWorkflow scheduling, Sensor event-triggering —
is a near-drop-in for the ingestion contract, and the reflex loop maps onto CronWorkflow + Sensor
with the **LLM judgment living *inside* steps** (the coordinator/reviewer run as pod steps; Argo owns
*when/retry/observe/trigger*, never the LLM's decisions — Argo is a scheduler+DAG, not Temporal-style
durable-execution of the model's reasoning).

**Rollout is agent-loop-FIRST, phased** (operator call 2026-07-17, reversing the drafter's
oracle-first lean): oracle ingestion is **unbuilt** (only `snapshot` is spec'd; parse/build/publish
deferred) and its first step is a **42GB download** — the worst possible first-attempt/retry loop for
a platform bring-up (two unknowns at once, slowest feedback). The agent loop is the **most mature,
cheapest-to-iterate** workload, and Argo Events is the direct fix for the FU-084 poll/GraphQL pain.
- **Phase 1 — agent loop** (validates the CONTROL PLANE: Workflows + Events + EventBus + CronWorkflow
  + Sensor + pod-steps). First target = **review-reflex → CronWorkflow + Events Sensor**: the worker's
  `agent-finalize` POSTs an **in-cluster** "PR green, review it" event to the EventBus when it opens
  an armed green PR → a Sensor fires the review WorkflowTemplate — the ADR-084 `sync.yaml` deploy-
  webhook trick, generalized (event-driven, near-instant, and the reflex lists PRs only on a real
  event instead of blindly every 5 min). The `*/5` cron stays as a thin **calendar-EventSource
  backstop** for anything the edge missed. Then coordinator/scout/ledger port as trivial CronWorkflows.
- **Phase 2 — ingestion** (when oracle builds it): the snapshot/delta/reconcile DAGs on the by-then-
  boring Argo, which is where the **artifact-passing path** (Garage as artifact repo, resume-from-
  completed-parts, big-file handoff) gets validated. Phase 1 deliberately does NOT exercise that path
  — do not declare "Argo proven" and skip artifact validation when ingestion lands.

**Safety / rollback:** the reflexes are **idempotent + level-triggered**, so the Argo CronWorkflow runs
**alongside** the existing CronJob during bring-up (idempotency keys `(issue, base-sha, round)` + the
K-cap dedup double-dispatch), and a botched Argo path flips back to the CronJob in one `kubectl` — no
window where a broken migration stalls the platform. The EventBus (NATS JetStream StatefulSet) and both
controllers get **resource requests** at birth (FU-082 discipline — a stateful bus must never be
BestEffort). Per-namespace `workflow-controller` RBAC is rendered by the **AgentStack Composition**,
dovetailing FU-080's `<stack>-agents` namespace direction (ingestion DAGs run in the stack workload ns,
the agent loop in `<stack>-agents`).

**Considered:** **Temporal** — heavier (its own datastore + frontend/history/matching/worker services)
and its model is SDK code-workflows, a poor fit to the container-per-step-with-S3-handoff contract that
is Argo's native shape; rejected on weight + fit + it isn't declarative-YAML-from-git the way a
CronWorkflow is. **Bespoke CRD + controller** — lightest to run, heaviest to build/maintain, reinvents
scheduling/retry/observability/UI Argo ships; rejected as exactly the wheel-reinvention FU-026 exists to
avoid. **Stay on CronJob/Job + bash glue** — fine for today's trivial reflexes, but ING-RT-STEP-CONTRACTS
forbids the app repo from carrying orchestration, so hand-rolling per-stack CronJob-chain glue (S3
handoff + retry bookkeeping + per-step metrics) builds a bespoke orchestrator AND leaves FU-026 to build
a *second* one — two substrates, a costlier double-migration later; rejected on "reinvent twice."
**oracle-ingestion as the first consumer** — rejected (see rollout: unbuilt + 42GB). **GitHub-delivered
webhook** as the review event source — rejected: argo-server/event webhook is LAN-only and GitHub can't
reach in (same reason ADR-084 POSTs from an in-cluster runner); the worker POSTs the event locally.

**Consequences:** a new **stateful** platform dependency (JetStream EventBus) — operational surface +
upgrades + the requests above; mitigated by parallel-run rollback. FU-026 is discharged by Phase 1 and
the ingestion "open ADR" is resolved even though ingestion builds later. The review reflex drops from
blind `*/5` GraphQL polling to event-driven, cutting both latency and the GraphQL burn behind FU-084
(pairs with FU-084's rate-limit *alerting* — the metric watches it, this removes the biggest burner).
Argo's Prometheus metrics (workflow/step duration, phase, retries) land in the existing kube-prometheus
stack and the argo-server UI gives DAG/step visibility "for free"; the **agent-domain** metrics (cost,
model-health ledger, transcripts, the PR-state stall detector) stay on the github-exporter/pushgateway/
OTLP rails — Argo adds *orchestration* observability, it does **not** replace the domain layer, and both
keep feeding the shared Grafana (don't fragment observability into the per-stack namespaces — run the
*compute* per-namespace, keep the *metrics/transcripts* centralized, labelled by stack). Relates
**FU-026** (discharged), **FU-050** (coordinator reflex ports here), **FU-080** (per-namespace RBAC),
**FU-084** (the incident motivating the edge-trigger), **ADR-084** (the in-cluster-webhook precedent),
**ADR-085** (mechanism/policy split — Argo is platform mechanism, the WorkflowTemplates/DAGs are stack
policy), and oracle-fleet `specs/ingestion` `ING-RT-STEP-CONTRACTS`. Weighed against CONTEXT: declarative
from git (CronWorkflow/WorkflowTemplate/Sensor YAML, GitOps-synced ✓), open-source/replaceable (Argo is
CNCF; the artifact repo is our own Garage ✓), local-first (no orchestration SaaS ✓), budget-conscious
(self-hosted, reuses Garage; the cost is the sized EventBus footprint ✓).

### ADR-094 — Item-scoped coordinator dispatch: the scan schedules, the LLM judges
**Status:** Proposed (2026-07-17; drafted at operator direction after the FU-080/FU-085 review and
the oracle-stack parallelism stress-test — accept on operator read-through). **Problem:** the
coordinator is the last scope-scoped LLM role. `coordinator-scan.sh` computes the actionable set
deterministically, then **discards item identity** and spawns a whole-stack tick whose TICK_PROMPT
says "pick the single highest-priority item" — selection, a scheduling concern with no judgment
content, is delegated to the LLM. Downstream symptoms: one action per tick; lane parallelism
throttled at cron cadence; "per-track coordinators" would be scope-partitioning re-invented a
third time (global → per-stack FU-080 → per-track TRACKS seed); and every real constraint the
oracle stress-test surfaced — the TRACKS ≤1-open-PR-per-lane rule, repo dispatchability
(context-only `oracle-iac`, the deliberate FU-052-frame exclusion), the shared subscription-session
ceiling (found by dying on it, 2026-07-12), inter-issue dependencies living as prose the tick must
"learn by reading bodies carefully" — is carried as prompt text instead of enforceable code. The
**reviewer is the counter-model**: a deterministic predicate decides *what/when*,
`reviewer-session.sh <repo> <PR>` judges *one item* — which is why the review path parallelized and
edge-triggered trivially and needed no per-stack/per-track story. The platform's history is one
long migration of decisions out of the LLM (FU-045 wake gate, FU-080 whether-per-stack, ADR-093
"Argo owns when/retry/observe/trigger, never the LLM's decisions"); item selection is the last one
still inside.

**Decision:** invert the hot path. (1) **The scan emits work units** — each existing predicate
clause IS an action class: `(repo, item, clause)`, clause ∈ queued-dispatch | C4/C5 re-dispatch |
changes-requested round | un-armed major | merge-conflict | arbitrate. (2) **The coordinator
session gains an item mode** (`coordinator-session.sh --item`): seeded with exactly one unit,
prompt = "reconcile THIS item; if it is no longer actionable on re-read, exit clean" — doorbell
semantics at item level, idempotent under at-least-once delivery. Triage (issue self-containment +
platform facts), budget sizing, and exception arbitration stay inside the item session — judgment
*about one item* was always the coordinator's real value. (3) **Every scheduling constraint
becomes a scan predicate** — dispatch a unit iff: lane free (`track/*` labels, ≤1 unit in flight
per lane — the track label is the human-declared independence assertion, so the scheduler needs no
judgment) ∧ deps closed (`Depends-on:` body lines, FU-087) ∧ repo dispatchable (the AgentStack
claim carries a fixer block — context-only repos become a visible predicate, not an implicit
clone-but-can't-work state) ∧ capacity available (FU-088: global subscription-session semaphore +
OpenRouter credit gate). (4) **Board-level judgment survives as a rare janitor tick** (~daily,
report-only: direction-change sweeps, orphan classes, cross-PR smells) — deliberately not the hot
path. (5) **Parallelism is a latent property, not the goal**: the current chassis-track backlog is
serial by shape (shared files), so the near-term payoff is constraints-as-code; throughput arrives
free when the backlog's shape allows it.

**Considered:** multi-dispatch TICK_PROMPT ("reconcile every actionable item, ≤1 per free lane") —
prompt-level parallelism that keeps selection in the LLM and its constraints as drift-prone prose;
rejected, and explicitly *skipped* as an interim (the item mode obsoletes it). **Per-track
coordinator sessions** (the TRACKS seed) — dissolves into "the item executor filtered by lane".
**GitHub Projects / native sub-issues as the dependency source** — extra GraphQL surface, cross-repo
edges into context-only repos, and the scan must read ONE canonical greppable source; native
relations stay an optional UI mirror. **Keeping the free-choice tick for safety-net breadth** —
retained, demoted to the janitor cadence.

**Consequences:** the scan becomes the single point of liveness — a clause bug silently starves an
item class where a browsing LLM might have noticed; the mitigations already exist and stay (the
level-triggered cron sweep, report-only orphan/`⏳ queued-blocked` lines, the `agent/error`
breaker, the exporter stall detector). Item-parallel sessions multiply concurrent subscription
burn — the FU-088 semaphore is a **prerequisite** for lifting WIP above 1. FU-080's remaining leg
loses all scheduling semantics (pure isolation: identity, RBAC, creds ref-rail, namespace).
FU-085 compounds: an event is already item-shaped, so the edge path submits an item unit directly
and the cron sweep emits only the units the edge missed. Builds: **FU-086** (units + item mode),
**FU-087** (`Depends-on`), **FU-088** (capacity semaphores). Relates FU-045/FU-050/FU-052/FU-080/
FU-085, ADR-093, oracle-fleet `specs/TRACKS.md`.

### ADR-095 — ghcr pushes happen only in Actions; in-cluster workloads never hold GitHub credentials

**Accepted 2026-07-24.** Found via the corpus pipeline: its publish step assembled the OCI
archive in-cluster and needed a registry credential to push. Structural facts: fine-grained PATs
cannot carry the packages scope; an in-cluster pusher therefore needs a broad classic PAT
(`write:packages` = the whole org's packages) parked in a workload namespace, manually rotated —
while every Actions workflow has repo-scoped, auto-rotated `packages: write` via `GITHUB_TOKEN`
for free (the rail ADR-084 deploys and every platform image already ride).

**Decision:** the boundary is the plane, not the credential. In-cluster steps build artifacts
**into Garage by reference** and stop; thin *release* workflows on the ARC runner (LAN to
Garage) fetch, digest-verify, and promote to ghcr with `GITHUB_TOKEN`. Release workflows read
Garage with an EXISTING stack reader key delivered as repo Actions secrets — set imperatively
from the cluster-minted connection secret (the value's source of truth stays the cluster;
tofu/github would give it a second home — docs/github-setup.md §ghcr has the rotation recipe).
First instance: oracle-fleet `release-corpus.yaml` (fleet hosts it, not oracle-iac: the
`GITHUB_TOKEN` package grant is repo-scoped and the artifact's contract lives in fleet's spec —
producer = iac policy, promoter = the repo that owns the package). Relates ADR-082, ADR-084,
ING-RT-PUBLISH.

### ADR-096 — The egress proxy becomes the model/billing router (FU-095: decision API + budgeter)

**Accepted 2026-07-27.** Model choice is a static per-stack chain (`agents/stacks.json`) walked by
the LLM coordinator over `AGENT_STRIKE` issue comments; capacity is three scattered gates (proxy
`/anthropic-limit`, `subscription-latch.sh` kubectl semaphore, `agent-session.sh` credit floor);
strikes/provider-health have no queryable store; per-project OpenRouter headroom is invisible; and
there is no cross-rail move ("subscription ≥80% deferred + OpenRouter budget available → route
there"). The FU-095 buy-vs-build survey settled BUILD: external gateways (LiteLLM/Portkey) would
un-solve the proxy's subscription gate + cred/pin injection; per-prompt routers can't read our
ledger.

**Decision:** evolve the ADR-081 egress proxy (`argocd/resources/openrouter-proxy/`, ns
`agent-egress`) into the router — it already carries every dollar of both rails, holds the
subscription window state, resolves `ref:` creds (ADR-087), computes provider pins, and observes
provider failures passively in the data plane. It gains: **(1)** a launcher-called decision API
(`POST /route` — never the LLM, ADR-094; the launcher passes the chain it knows, the router
filters/orders it against strikes + provider health + class policy + capacity, and answers either a
dispatch {rail, model, pin, cap} or an **explicit typed defer** {zero-capacity | subscription-limited
| openrouter-budget-exhausted | credit-floor | chain-exhausted, retry_after}; only chain-exhausted
escalates — M1 doctrine); **(2)** a durable store — sqlite3 (stdlib) on a 1Gi Longhorn PVC
(`strikes`, `provider_events`, `rotation`, `run_reports`, `decisions`, `budget_anchors`,
`latch_state` — the 429 latch survives restarts; `:memory:` fail-open fallback, an empty DB never
blocks dispatch); **(3)** budgeter authority — the FU-088 gate absorbed, FU-109 per-consumer tiers
(`dispatch` 0.90 / `heavy` 0.80), the semaphore moved server-side, and per-project OpenRouter
headroom read live from `GET /api/v1/auth/key` (probed 2026-07-27: `limit`, `limit_reset: weekly`,
`limit_remaining`, `usage_weekly`) via the standing `<project>-openrouter` key refs. Budget policy
stays claim-owned: **`project.budgetUSD` becomes the mandatory AgentStack ceiling** (= optional
fixer + reviewer + coordinator sub-budgets; the standing key's limit enforces the ceiling at
OpenRouter, the router enforces role splits from its `run_reports` attribution). Class policy
(`model-classes.json`, router-owned in the kustomize dir): audit/research get reasoning tier +
dual-model + the `openrouter/fusion` chain head (M6), reviewers get `min_tier ≥ author`
(decorrelation), coding keeps the worker bar. Cross-rail v1 is chain-entry eligibility for
harness-flexible roles (a `claude/*` entry needs a clear tiered subscription verdict; an OpenRouter
entry needs project headroom + credit floor); claude-harness OAuth sessions stay subscription-only.
Rollout: observe-only → shadow (`AGENT_ROUTER=shadow`, ≥1 week) → authoritative for workers
(coordinator stops passing `--model`; explicit `--model` still wins; `/route` unreachable falls
back to today's static chain + latch).

**Considered:** a separate control-plane service (duplicates subscription/pin/cred state the proxy
already holds); LiteLLM/Portkey/OpenRouter presets (the FU-095 survey — gateway mechanics or
click-ops); CNPG for the store (needs psycopg → breaks the stdlib/stock-image ConfigMap-script
pattern); router reads stacks.json itself (rejected: launcher passes the chain — keeps
cluster-wins claim semantics in one consumer); scraping a rotation ranking (probed 2026-07-27:
**no rankings API exists** — `order=top-weekly` is ignored by `/api/v1/models`, frontend paths
serve the app shell → the rotation is a git-curated `rotation_fallback` list fed by the scout
digest, staleness-alerted).

**Consequences:** the proxy becomes single-replica stateful (`strategy: Recreate`, ~10–20s
data-plane blackout per script roll — launchers already fail-open/retry). Two strike stores during
transition (GitHub comments stay the human/audit trail, one write path dual-writes). The router
owns billing/subscription knowledge: decisions/deferrals/budget gauges on `/metrics`, a new
`agent-router` dashboard, alerts RouterZeroCapacity + OpenRouterProjectBudgetLow +
RouterRotationStale + RouterDbEphemeral (capacity states `triage: none`). Builds FU-095(a),
absorbs FU-109. Relates ADR-081, ADR-087, ADR-094, FU-057, FU-088 (archived), model-routing.md
(§M8 = the router).

**Addendum (same day, operator direction):** cost knowledge is GROUND TRUTH, not estimates —
the data plane harvests each forwarded completion's generation id and a daemon thread fetches
`GET /api/v1/generation?id=` with the same session key (probed: `total_cost` = the billed
figure, `provider_name`/`model` = what actually SERVED — the M5 attribution — and
`native_tokens_cached` measures the real cache hit behind the pin math's h=0.8). Rows land in
`generations` (90d); series `router_generation_cost_usd_total{model,provider}` +
`router_observed_cache_hit{model}`. The account-wide `/api/v1/activity` API is management-key
-only — rejected (the proxy holds no management credential by design). And the /route ordering
rule within a class: **effective-cheapest wins with a small jitter band** (uniform pick among
candidates within ~15% of the cheapest — exploration keeps evidence accruing across near-priced
models; `model-classes.json` `selection`).

**Addendum 2 (same day): market pricing + the MCP rankings feed.** The pin's price basis is now
the **market effective price** — the model page's "Effective Pricing" data
(`GET /api/frontend/v1/stats/effective-pricing?permaslug=<dated>`, found 2026-07-27: per-provider
30d traffic-weighted `effectiveInputPrice` + REAL `cacheHitRate` + token share; the dated
permaslug rides in every `/endpoints` entry's `name`). `compute_pin` (proxy) and
`pinned_provider(market=)` (estimate_budget.py — twins kept in step) price each provider by its
market row when one exists, list-blend at h=0.8 otherwise; pins report `basis: market|list`
(verified live: deepseek-v4-flash pin flipped to DeepSeek @ $0.033/M measured, 78% real cache
rate). This supersedes the assumed-h blend as primary and is the /route class-ordering price
source (harvested generations validate it; registry blend = cold-start fallback). **Rotation
un-dead:** OpenRouter's DOCUMENTED MCP server (`mcp.openrouter.ai/mcp`) accepts a standard API
key (probed — no OAuth dance) and `list-daily-model-rankings` returns daily model popularity by
token volume — the router pulls it dailyish via `ROUTER_ACCOUNT_REF` into the rotation store
(source `openrouter-daily-rankings`, top-30), superseding the git-curated `rotation_fallback` as
primary (the fallback list stays as the belt). Also noted for P3: OpenRouter's `pareto-router`
request plugin (`price_source: weighted_avg`, server-side Pareto frontier over coding models) —
a candidate serverside twin of our class ordering, parked until API manageability is clear.

**Addendum 3 (2026-07-31, operator session — the #48/#71 saga postmortem fed back).** Querying the
live router store (`provider_events`: 1753 observations over the exact saga window 2026-07-27
18:57 → 07-29 07:43 UTC) turned "provider reliability" from abstraction into evidence and surfaced
one net-new mechanism the design lacked.

**The evidence (per-model outcome over the window):** `deepseek-v4-flash` 100% ok (n=545),
`tencent/hy3` 100% (n=111), `ling-3.0-flash:free` **97%** (n=207) — versus `laguna-s-2.1:free`
33% ok / **53% 401** (n=263) and `laguna-s-2.1` **paid 19% ok / 81% 429** (n=607). Two rulings:
**(1) free-vs-paid is the wrong axis** — a *free* model (`ling:free`, 97%) beat a *paid* one
(`laguna` paid, 19%); laguna is a bad **provider** at both tiers, wearing 401 (free) or 429 (paid).
Health + `/route` ordering key on observed **`(model, provider)` reliability, tier-agnostic**; the
`:free` string is never itself a demotion. Free models stay in-chain **deliberately, as cheap
instability canaries** (they flush infra bugs paid models mask) — `rotation.canary_verdict` is fed
from these aggregates, and a canary is only cheap if it fails in *seconds* (see the breaker below).
**(2) Passive `provider_events` is the PRIMARY health substrate, not `/report` strikes** — it
captured all 142 401s (140 = laguna:free) that the `/report` path **missed** (the `strikes` table
is empty: r2's `agent-finalize` crashed on `env: python3: not found`, so the finalize-dependent
write never ran). `/report` stays the audit twin.

**Net-new leg — the in-flight 4XX circuit-breaker (the router had none).** The 140 laguna:free
401s were ONE ride's goose continuation loop hammering a hopeless auth failure for ~20 min; the
proxy *observed* every one but never *acted*. New leg: the proxy counts 4XX per `(session, model)`
(it already holds the data) and at a **class-scoped threshold — auth (401/403) ~3-5, generic 4xx
~10; 429 → fail-over/back-off, never session-abort** — (a) **stops forwarding** (spares the
provider the other ~130 calls; also the "haywire agent spams OpenRouter" guard) and (b) emits
**`circuit-open`** for that session into the store.

**The killer is NOT the router (ADR-094 boundary) — reuse FU-021's watchdog, retuned.** FU-021
(archived 2026-07-12) already built the in-pod **storm watchdog** (agent-runtime#8/#11) +
`GOOSE_MAX_TURNS=200` belt for exactly this — but its trigger is ~200 turns / "200 auth failures in
21s", so the 140-401 storm ran *under* the bar. **Line item (agent-runtime): drop the watchdog
trigger ~200 → ~10 and drive it off the proxy's `circuit-open` signal** (the source-of-truth 4XX
count) rather than its own coarse in-pod counter. Proven killer, ~20× tighter, no pod-delete RBAC
added to the egress plane.

**Why NOT "rewrite the Nth 401 as a 500" (the tempting single-mechanism):** FU-021's root cause is
explicit — goose's storm is its *final-output continuation loop* and **no error class stops it**
(812× on a bad key); a 500-rewrite just becomes a 500-storm. A terminal-status rewrite only helps
harnesses that honor status classes — the **Anthropic SDK / claude harness** treats 400/401/403 as
non-retryable (fail-fast) but 500 as *retryable* (so 500 is the wrong pick there too). So a
status-rewrite is a **per-harness belt** (claude/opencode: a 4xx-non-429 at the circuit point;
goose: none), verified by a small probe matrix — never the primary kill.

**Also into the health model:** per-`(model, provider)` **429 backoff distinct from the account
429-latch** (FU-088) — laguna paid's 81% per-model 429 slipped straight through the
subscription-account-wide latch; a model at 81% 429 must be demoted by `/route` regardless of the
account latch. Rehab is **per-class TTL** — 401 sticky/long (an eligibility fact, not transient),
429 honors `retry-after`, generic 4xx medium. All of this builds under the **FU-095 router leg**
(the `/route` decision endpoint stays the gating build); the FU-021 watchdog retune is the one
out-of-band actionable (agent-runtime).

**Addendum 4 (2026-08-02): P3–P5 shipped, plus the cooldown/recovery leg (the end-state
resilience).** `POST /route` is live: class resolve (explicit > `label_map` > `role_defaults`),
candidates = the launcher-passed chain or — when none — **rotation-fed (P5)**: the
`model_tiers` universe ∩ daily-rankings order, broken canaries excluded, class `chain_head`
first; filters = claim `deny` + task-scoped strikes + cooldowns + class rails; within the
OpenRouter rail the **effective-cheapest wins with the 15% jitter pick** (price = the pin's
`eff_in`, market basis; free = $0 so free-first falls out of ordering, never a special case);
capacity gates per rail (tier verdict + semaphore / key headroom) yield **typed defers with
`retry_after_s`** — only `chain-exhausted` (deny/strike residue) escalates. Launcher seam (P4):
`agent-session.sh` consults /route before harness derivation — `AGENT_ROUTER=shadow` (default:
log + record, dispatch unchanged — the soak that gates the flip), `authoritative` (decision
replaces the model; explicit `--model` wins; a defer aborts the dispatch), `off`. **Net-new —
model cooldowns, the temporary-blacklist/recovery loop the operator specified** ("free model
429s → blacklisted temporarily → comes back → picked again"): ≥`min_events` in `window_s` with
≥`bad_share` non-2xx trips a hold (reason = dominant class: `429-burst`/`auth-burst`/`5xx-burst`;
per-class TTL split from addendum 3 = an open dial, v1 escalates uniformly), `base_s` doubling
per consecutive trip to `max_s`; **any 2xx clears + resets the streak**; an expired hold is
half-open — eligible again, cheapest ordering re-picks it, natural traffic is the probe
(`half_open` flagged in the decision). Cooldowns key on OUR passive events only: probed
2026-08-02, `/endpoints` now serves `uptime_last_5m`/`_1d`, but laguna measured 99.9–100%
upstream while our account saw 81% 429 / 53% 401 — upstream uptime is OpenRouter's routing
view, blind to per-account/tier limits; it stays the PIN layer's outage filter, never the
cooldown signal. (The OpenRouter frontend benchmarks endpoint is session-cookie-gated — API
key 401s — so the M8 capability prior starts as a curated snapshot; model-routing §M8.)
Surfaces: `router_decisions_total`, `router_cooldowns_active`, cooldowns + decisions in
`/router-status`. Verified: 11-check jail sim of the full
429→cooldown→paid-fallback→half-open-re-pick→2xx-clear→escalated-re-trip cycle through the
real data plane; live entry = the sleep free-first chain test (claim reorder, same date).

**Amended by [ADR-139](#adr-139--the-egress-proxys-shape-the-git-broker-leaves-the-gateway-becomes-its-own-project-ha-waits-for-a-measured-store-2026-09-21) (2026-09-21):** the single-replica `Recreate` consequence
stands for the router, not for everything behind it — the git credential broker leaves; and the
"launchers already fail-open/retry" line was false for the git path (oracle-fleet#679-r2).

### ADR-097 — Dispatch parallelism keys on declared footprints, not track labels

**Accepted 2026-08-03.** Closes FU-086 knob 3's design question. **Decision:** per-repo worker
parallelism is bounded by **footprint intersection**: every agent issue declares its expected
write surface as a machine-readable `Touches:` body line (paths/globs), authored ONCE at issue
creation by the authoring LLM (FU-090 contract, [issue-authoring.md](agents/issue-authoring.md));
the deterministic scan holds a queued unit iff its declared footprint intersects any in-progress
issue's footprint ([workflow.md](agents/workflow.md) §Footprint hold). **An undeclared footprint
is exclusive** — it conflicts with everything, preserving WIP=1 semantics for legacy issues; the
scan raises `AGENT_WIP_LIMIT` per extra dispatch, capped repo-wide alongside the ≤3-open-PR
updater-churn bound (oracle-fleet TRACKS rule 1). `track/*` labels demote to reporting decor;
the TRACKS path table becomes documentation of ownership norms, not the scheduler's input.
**Considered:** per-lane label counting (the original knob 3 — rejected: hand-maintained
ownership tables drift, conflicts aren't always path-shaped, and oracle already granted lane
parallelism 2026-07-10 that the binary hold ignored); LLM-computed conflict sets at dispatch
time (rejected: ADR-094's line — scheduling stays deterministic prose-free bash; a per-tick
judgment re-opens the issue-96 burn class and downgrades miscounts from wasted-session to
same-lane double-dispatch); optimistic dispatch + arbitration (rejected: rebase churn is
O(open PRs × merges), priced by TRACKS rule 1). **Consequences:** ordering (native blockedBy,
FU-111) ∧ conflicts (footprints) ∧ burn (FU-088 semaphore) are all deterministic at dispatch;
judgment happens once, at authoring, where it is reviewable. A worker escaping its declared
footprint is the residual risk — the reviewer flags escapes (belt, FU-086). Builds: FU-086.

**Addendum — `agents/replay/**` exempt (2026-08-18, the FU-167/FU-168 joint call, operator-ruled).**
The replay tree is stripped from footprint semantics on both sides: declared entries under it
create no intersection holds, and changed paths under it are never `Touches:` escapes (one
predicate — `fp_replay_exempt`, `agents/footprint.sh` — consumed by the scan hold and by
`touches-check.sh`, which the scan and the reviewer both source). **Why:** the ADR-103 ratchet
COMPELS a replay touch on every clause PR, so requiring its declaration was ceremony — it
manufactured the unsatisfiable-footprint class (homelab#270/PR#275) and a governance block on a
compelled edit (PR#547), against zero real replay conflicts measured over 41 PRs. Content safety
stays with the review rubric's worlds-are-extraordinary rule, the ratchet itself, and git blame.
**Considered:** per-family disjoint declarations (FU-167 move 5 still lands, for dedup/ownership
— but the ceremony would remain); an authoring-side lint enforcing the clause-file↔replay pairing
(unnecessary once nothing needs declaring — deliberately NOT built).
**Addendum 2 — the sibling compelled classes (2026-08-19, homelab#601, seat ruling under the
same rationale):** the exemption widens to the two OTHER files the gates themselves compel a
clause PR to touch — top-level `agents/*-test.sh`/`*-replay.sh` suite pins (a moved extracted
block compels the suite edit) and `docs/agents/*-fsm.{yaml,md}` (the model's `replay:`
declarations plus the regenerated view merge-path-lint reds when stale). Evidence: PR#599's
ride was compelled outside its `Touches:` by exactly these two, one day after the first
addendum. Depth-guarded — nested suite scripts (`agents/coordinator/*-test.sh`) and non-fsm
docs stay ordinary declared surfaces. One predicate (`fp_replay_exempt`), both consumers.
**Addendum 3 — source-side REPLAY sentinels, content-keyed (2026-08-26, homelab#944, seat
ruling under the same rationale):** the fourth compelled class cannot be path-keyed — the
harness extractor is sentinel-only, so pinning a block of ANY script compels planting
`# >>>REPLAY:<name>>>>`/`# <<<REPLAY:<name><<<` markers in that script, and a path class
(`agents/*.sh`) would exempt real edits to the workers' own governors. So this class is
CONTENT-verified: `sentinel_only_paths` (`touches-check.sh`) classifies from the PR diff —
a file qualifies iff its entire +/- delta is marker comments — and `touches_check` skips
qualifying files (reviewer-side only; callers without diff access stay strict). Evidence:
PR#941's 4-comment-line escape blocked a round the ratchet itself had compelled, resolved
only by per-issue `Touches:` amendment ceremony. **Considered:** declaration-side rule
("a governance-path pin must declare the file at authoring") — rejected as the same ceremony
addendum 1 dissolved, invisible until a round is already blocked. Residual (accepted, same
disposition as addenda 1–2): a marker-shaped line inside a heredoc/string is content — the
rubric's ordinary diff read is the guard.

### ADR-098 — Recipe validity is a platform gate, not a stack CI check

**Accepted 2026-08-04.** **Decision:** `.agents/*.yaml` recipes are parse-checked **platform-side**
by `agents/recipe-lint.sh`, called at the three points the platform already owns: `agent-session.sh`
before pod create (FATAL on a broken recipe; a break introduced by the env-card splice degrades to
dispatching un-carded rather than wedging the loop), `stack-lint` REPO-06 (sweep every stack's
recipes), and `new-stack.sh` at donor-copy time. No stack repo gains a check. The linter is
deliberately dependency-free — it uses `yq`/PyYAML when present, else a block-scalar-aware scanner
for the fatal shapes (missing colon-space, tab indentation) — because the launcher also runs inside
the agent-coordinator image, which has python3 but neither parser (probed 2026-08-04).
**Considered:** a required CI check in each stack repo (rejected: a platform contract billed to
every product repo's pipeline, and it fires after the money is spent, not before); a `check-yaml`
pre-commit hook in the donor `.pre-commit-config.yaml` (rejected as the gate, still welcome as
decor: hooks are per-clone opt-in and absent exactly where these files are written — a scripted
donor copy and agent pods committing from containers); teaching goose to fail earlier (not ours).
**Consequences:** a third recurrence of the class costs one loud launcher line and zero dollars
instead of a dead ride per arm. The residual risk is scanner false-positives where no real parser
exists; it flags only `key:<nonspace>` outside block scalars, and all 12 live recipes pass both
paths. Triggered by the sleep-tracking→circles inheritance (sleep-tracking#114, FU-126 fan-out).

### ADR-099 — The responder's daily LLM budget is binding and fails closed

**Accepted 2026-08-06.** **Decision:** the responder lane gets a hard ceiling on **spawned triage
sessions per UTC day** (`agents/responder-budget.sh`, `RESPONDER_DAILY_MAX=12`), checked before any
per-alert work and again before each spawn, with **no exemption for any alert**. It replaces
FU-113(c)'s cap, which gated on `N_TODAY >= 12 AND INC_SEEN == 0` and so blocked only a *new*
incident once twelve were spent — repeats of an already-seen incident were unbounded **by
construction**. The count is DERIVED from date-keyed ledger entries (a spawned triage writes
`fp-<fp> = "<date>|<incident>"`), so there is no counter to reset at midnight and no state to race.
The latch **fails CLOSED**: an unreadable ledger blocks triage. **Considered:** failing open, as
`subscription-latch.sh` does (rejected — that latch guards a limit the proxy enforces anyway, so
failing open costs one doomed spawn; nothing else enforces THIS budget, so failing open restores
the unbounded burn it exists to stop); keeping the per-incident cap and merely raising it (rejected
— the escape hatch, not the number, was the defect); rate-limiting at the Sensor (rejected — it
bounds arrival, not spend, and a slow storm still drains the day).
**Consequences:** alerts can now go **deliberately untriaged**, which is a state the platform must
be able to see — hence the pushed gauges and the `ResponderTriageBudgetExhausted` alert (labelled
`triage: none`, or it would spend a session reporting that sessions are not being spent). ⚠ That
alert is **`severity: warning`, not `info`**: `info` is silently suppressed cluster-wide by
kube-prometheus-stack's stock `InfoInhibitor` inhibit_rule, so the first cut fired in Prometheus
and was dispatched to nothing. An unroutable alert is worse than no alert — it looks like cover.
Blocked alerts still fire and still route to Home Assistant; only automated investigation stops,
and each blocked alert is recorded with a `budget-<date>` marker so a deliberate stop stays
distinguishable from a dropped event in `meta-alert-crosscheck.sh`. The ceiling's VALUE is now
measured in sessions rather than incidents and is unvalidated at that meaning — FU-149 soaks it.
Triggered by homelab#111 taking three sessions in 33 minutes during the GitHub Actions outage.

### ADR-100 — Merge is the gate: path-tiered CODEOWNERS, un-gating only by owner→rule replacement

**Accepted 2026-08-04, corrected 2026-08-07 (recorded 2026-08-07 — backfill; the dated decision
trail lived only in FU-068/FU-142, both archived and due to expire).** **Decision:** homelab runs
`require_approval + require_code_owner_review` with a **path-tiered CODEOWNERS** (tier 3 governance
/ tier 2 out-of-band-applied / tier 1 merge-is-deploy, temporarily owned pending the IAC-G04
sentinel). A gated path is un-gated **only by replacing the owner with a rule that is stricter than
the review it stands in for** (`pin-only-lint` in required `ci`; real edits take the operator path,
direct to master, where the check does not run). **Correction (2026-08-07):** the deny line is
*"does it take effect before a human approves?"*, **not** *"is it governance"* — the loop runs from
`master`, so authoring `agents/**`/`policy/**`/`tofu/github/**` on a branch is a **proposal**; only
`.github/**`, `.agents/**`, `devbox.json|lock` + CI-invoked `scripts/**` take effect pre-merge, and
they alone stay agent-untouchable. Fixers therefore author freely at 2am and the codeowner reads a
DIFF in the morning (prose was the wrong deliverable — #99). **Considered:** dropping owners
outright (rejected — no gate at all on merge-is-deploy paths); human-gating everything (rejected —
one-line pins sat blocked on the operator, #104/#105/#113); denying at *dispatch* instead of merge
(rejected by the correction — authoring is not effect, and a queued diff is the deliverable).
**Consequences:** mechanical lanes auto-merge behind regexes a human cannot be talked past;
CODEOWNERS carve-outs each carry their lint; tier-1 ownership is a scaffold that MUST fall when
IAC-G04 enforces on homelab; queue-time denial anywhere (e.g. the fix-debounce lane) may use only
the ❌ table. Doctrine + tier table: `docs/agents/iac-lane.md` §"The platform lane"; enforcement:
`CODEOWNERS`, `scripts/pin-only-lint.sh`, `tofu/github/repo_rulesets.tf`.
**Consequence (2026-11-22, homelab#3680):** `policy/**` and `CODEOWNERS` joined the ❌ table (`ci`
reads `policy/` from the branch; governance-lint reds a worker PR on either) — and the table is one
line, governance-lint's `GOVERNANCE=`, which `classify_touches` reads.

**Addendum (2026-09-25, design sitting — the `.github/workflows` pin carve-out, homelab#1990).
Decision:** `.github/workflows/*.y(a)ml` is un-owned by owner→rule replacement: a PR may change
only `uses: <owner>/<repo>@<sha> # <tag>` lines, removed/added lines pair by `<owner>/<repo>`,
`teststuffstash/*` refs never change (they float at `@master`), and every added SHA must equal the
commit the tag names upstream (`git/ref/tags` → annotated deref; unresolvable = FAIL) — the third
shape in `pin-only-lint`, self-tested by `pin-only-lint-test`. **Considered:** keeping the owner
(rejected — a human cannot read a SHA; the read was theatre and every Renovate pin parked);
dropping the owner without a rule (rejected — this ADR's doctrine). **Why:** the rule verifies the
one thing the review could not. **Consequences:** rollout agent-coordinator → openrouter-operator
→ agent-runtime → homelab via the `pin-only.reusable.yml` caller at `@master`; rollback is a revert
of a pin, itself a pin change that passes the same lint — no bypass credential exists anywhere in
the chain; real workflow edits stay operator-direct to master.

### ADR-101 — Public ingress as a platform XRD: zone classes, per-claim tunnels, credential-armed

**Status:** Accepted (operator direction 2026-08-08). **Decision:** public HTTP exposure is a
Crossplane claim (`PublicRoute`), not per-stack Cloudflare access: the composition (provider-
terraform, ADR-076) owns zone/account constants, sane defaults, the Cloudflare deprecation
lifecycle, credentials, and edge observability (cloudflare-exporter); a claim owns hostname +
backend contract only, valid solely inside its namespace's delegated subtree. Zones come in two
classes — product zones (one stack owns the whole zone) and platform zones (platform owns;
stacks are subtree tenants; cross-tenancy = a `delegations:` consent line in the OWNER's IaC).
Each claim gets its OWN tunnel + cloudflared (no shared-singleton config contention). The
capability arms only when the operator stores the scoped write token (CLOUDFLARE_INGRESS_WRITE)
— rendering works unarmed, Cloudflare stays untouched. **Considered:** per-stack CF tokens
(rejected: zone tokens are CF's finest grain — no subtree enforcement, shared blast radius);
Business-plan partial DNS (deferred: SLA-triggered, priced in the private plan); hand-managed
tofu per hostname (the ha one-off — becomes consumer #2 and retires). **Why:** the XRD is the
privilege boundary (Garage-bucket precedent), giving Enterprise-grade delegation semantics on
the Free plan. **Consequences:** zone-phase rulesets (cache, api-no-challenge Skip) cannot be
per-claim (one entrypoint ruleset per phase per zone) — the aggregation design is the named
open leg, decided no earlier than the second consumer; mechanism doc: docs/cloudflare.md.

### ADR-102 — Goals are the unit of autonomy: funded, production-terminated, self-reverting

**Status:** Accepted (operator design session 2026-08-09; validated retroactively against circles
#17→#29 and oracle-fleet goal-174). **Decision:** every dispatchable agent issue belongs to a
goal, and every goal carries one machine-parsed budget — no budget-unbound issues, ever. The
assembly merge is a MIDPOINT: the goal enters post-launch, keeps shipping to production at its
own pace (sprouts park in the goal's post-launch sub-issue, fixed in waves or singly, drawing
the same budget), and terminates only on a verdict: VALIDATED (production KPIs / operator
verdict-in-lieu green), REVERTED (idea refuted — the goal rolls back its own changes and closes
successfully-refuted; descendants die with it), or ABANDONED (budget out). Verdict authority is
per-stack: machine-KPI on the absorbable tier (oracle first), human elsewhere (IdP always).
Cross-goal movement mid-flight is PULL-only (`goal/donatable` transfers nothing until the
recipient pulls with a charter citation; one hop, then human); batch re-homing is legal only at
the close sweep. Harvest self-queue is legal only inside an open funded goal and dies with it.
**Considered:** always-inert sprouts behind FU-090 (rejected: puts the operator back per-issue);
close-time disposition ceremony at merge (rejected: merge is not the end — #17 was machine-ruled
"met" 100 min before the operator refuted it); per-issue budgets (rejected: bounds nothing
aggregate). **Why:** the #17→#29 supersession already executed this lifecycle by hand; goal-174's
19-sprout tree grew 3 generations post-close because nothing owned it. **Consequences:** the
squash boundary is the revert unit; goal-review clause renamed assembly-complete; IL-G04 and the
goal-half of FU-090 superseded; design detail: docs/agents/issue-authoring.md §Goal container.

### ADR-107 — Chainless everywhere: one harness, N subscription rails, every role routed

**Status:** Charter accepted (operator, 2026-08-13 — the subscription-autopsy session; build not
started). **Decision (3) Superseded-by ADR-112** (2026-08-23 — the one-harness monoculture is
reversed; decisions 1–2, 4–5 stand). **Decision:** (1) static model chains are DELETED, `routerMode: authoritative` becomes
the only mode; (2) every role (coordinator/reviewer/responder/retro/prober) wires to `/route` —
doctrine moves to git-owned class policy, never hardcoded models; (3) ONE harness (the claude
CLI) serves every rail — rail/model materialize as proxy-side base-URL/credential/model
translation, dispatch never pre-computes a harness, goose/opencode demote to experiment cells;
(4) **OpenCode Go joins as the second subscription rail** and §M11's ladder generalizes to
most-available-subscription-first over per-rail binding-window headroom, with a **capacity
doorbell** ringing `/coordinate` on window reset; (5) the AgentStack claim stops naming models
and names constraints (`rails`, `classPolicy`, per-rail budgets) — `claudeTier`/`guardrail`/
per-role model knobs deprecated. **Considered:** a three-segment model string
(`claude/anthropic/haiku`) — rejected for FU-127's structured form; keeping M12's degrade as a
special case — folds into the ladder; per-subagent billing in-process — impossible, hence the
shim/proxy split point. **Why:** 7d window at 87% with the router unable to steer 95% of the
pool; PR#407 (23 days of haiku rides silently on opus) priced fused semantics. **Consequences:**
preconditions + knob ledger + build order in
[`agents/chainless-redesign.md`](agents/chainless-redesign.md); the jail shim
(`scripts/claude-model-shim.py`) is the rail-split prototype the proxy inherits.

### ADR-109 — `agent-fix` means SUITABILITY; operator intent is never machinery state

**Status:** Accepted (2026-08-17, operator ruling in the design-agents sitting that followed PR#475).
**Decision:** `agent-fix` = *suitability*, its original meaning — "machine-doable; the loop MAY
be given this" — one bit, no timing, no ownership claim. `agent/queued` is the only release
valve (dispatch already requires both, so no dispatch machinery changes). `agent-fix` without an
`agent/*` state is ordinary **backlog**, not an anomaly: report surfaces render it as an
aggregate (count + oldest age), never a per-issue nag (the #405/PR#475 ⏸ clause re-words to
this). Every surface that AUTO-applies the label must have a named queue-decider (responder →
fix-debounce; goal checkpoint → budget-gated mint); the human surface deliberately has none.
**Considered and rejected:** a parking label / claim-level park for operator intent ("no new
oracle Goals until platform dogfoods v1.2") — intent gates only *operator* actions (Goal launch
is structurally human-only already), so encoding it as machinery state (`coordinator.enabled:
false`, a `parked` label) would falsify live state; it lives as a meta-state row **with an
explicit un-park trigger** (the A″ park rule). Also rejected: overloading `agent/blocked` —
that label stays strictly "technically blocked, a human must SOLVE something".
**Why:** four readers had four meanings (opt-in table / "adoption ends triage" / responder
diagnosis / ¬agent-fix as jail-lane marker) and no owning doc; oracle-fleet's backlog used the
original semantics while PR#475's clause reported it as a gap.
**Consequences:** semantics table + author/auto-apply/queue-decider inventory land in
`docs/agents/issue-authoring.md` §Label semantics (the owning doc); the chainless charter's
corpus-batch filter stops keying jail-lane on ¬agent-fix; `devbox run board` (the who-acts
operator view, platform pilot) renders backlog as aggregates and lists only human-actionable
classes.

### ADR-110 — The maintenance session: the codeowner gate is the corpus-loaded SESSION, not the per-PR tap (amended 2026-12-23 — a family slice replaces the corpus)

**Decision** (operator, 2026-08-18, the board-clearing session that proved the shape): for the
MAINTENANCE stream — no single Goal, reacting to alerts/board items — the human codeowner gate
is executed by the **operator-started, corpus-loaded jail session**: the seat reads every
master-bound edit with the design-agents corpus as context, merges when nothing
operator-significant surfaces, and escalates only the big. The Goal lane keeps its own
checkpoint model (corpus at decompose/assembly); this is its sibling for goalless streams.
**The invariant that does NOT move:** the platform (cluster identities) can never approve or
merge — CODEOWNERS/rulesets unchanged; the seat's authority derives from the human STARTING the
session (jail == human, the 2026-08-05 ruling extended from labels to merges for this stream).
**Escalation rubric:** operator contributes on the BIG — design forks, new machinery,
governance/gate changes, budget semantics, new credentials/egress, anything irreversible or
ADR-shaped. The seat lands the SMALL — alert-born fixes, thresholds/annotations, doc currency,
scaffold-tier manifests, fixture/lint upkeep — where "a bit wonky for a couple of days" is
explicitly acceptable: the alert belts are the net and rework-later is the plan.
**Considered:** per-PR human taps (measured 2026-08-18: ~12 taps in one day with "nothing
meaningful to add" — the seat had already done every read); seat auto-approve as a standing
grant divorced from session context — rejected, the corpus load at session start is what makes
the read a codeowner read. **Supersedes the per-PR reading** of the 2026-08-08 "gate stays
human" ruling; the gate stays human — the human's unit changed from tap to session.
**Consequences:** worker+bot review stays the decorrelated first gate; the seat is
verdict-writer AND merge-executor in-session; CLAUDE.md §How changes land gains the
maintenance-session paragraph in the G01-flip session (unparked same day); double-review
(subagent → seat → bot) unchanged for seat-authored work.

**Amended 2026-12-23 (operator): the read's context is a family SLICE, not the corpus.** The
design-agents corpus is operator-typed only since 2026-09-27 and read per island since
2026-10-26, so no session the seat starts on its own can meet the corpus condition, and parked
`agents/**` PRs went back to per-PR operator reads. For machine PRs under `agents/**` the gate is
now executed through the [`codeowner-read`](../.claude/skills/codeowner-read/SKILL.md) skill: an
Opus reader subagent loads one family's read map once and reads each parked PR of that family
against it; the seat approves the small and escalates the big by the rubric above. What does
NOT move: cluster identities approve and merge nothing, the authority is the operator-started
session, and a path with no family file stays the operator's read. **Considered:** keeping the
corpus condition (it no longer loads); a standing approval with no read (rejected above, still
rejected — the slice read is what makes it a codeowner read); un-owning `agents/**` (the
[census](spikes/codeowner-catches.md) found every outage-class catch there).

### ADR-111 — The merge-path updater moves in-cluster; "GitHub-hosted by design" is superseded

**Status:** Accepted (operator, 2026-08-21 — the #698 hosted-minutes design session; build =
stint S7, homelab#741). **Decision:** the `update-pr-branch` machinery (MP-T02/MP-T06) leaves
GitHub-hosted Actions: a platform-owned script run by a `*/15` Argo CronWorkflow backstop in
`agent-coordinator` + an exporter edge (`maybe_dispatch_behind` riding the ONE poller's walk),
credentialed by an `updater-git` ESO ExternalSecret minted from the `homelab-merge` App. The
per-repo callers + the reusable workflow are deleted; `MERGE_GH_APP_*` leaves the org Actions
secrets — the CI-plane exposure the dedicated App existed to contain closes with it.
**Why:** measured (2026-08-21 census): 91–96% of updater runs were the GitHub cron backstop —
~4,800 min/mo across 4 private repos at the 1-min billing floor, over the whole 3,000 quota with
zero PR traffic (#72, #698, two cycles); GitHub delivered `*/15` as ~25–35 min effective; and the
hosted-independence property was per-LEG only — CI (ARC) and review are cluster-resident, so a
cluster outage stalls the merge path regardless, and updater-current-but-unmergeable buys nothing.
**Considered:** caller migration onto the reusable (no cost change — triggers are caller-owned);
a free central sweeper in public homelab (rejected: a hand-maintained repo matrix in operator-only
`.github/` — a new two-readers surface, stack logic in the wrong home); ARC caller migration
(rejected 2026-08-20, stands — this is the reflex plane, not the ARC pool). **Consequences:** the
adRise action retires and MP-T02 becomes an executed-replay clause; the exporter gains a seventh
dispatcher (cron backstop + `GithubExporterDown/Stale` are the belts); the cron carries the
CRON-SERVICED detector from day one; FU-183's pro-rated burn alert becomes a true anomaly
detector. Supersedes the hosted-by-design line in `workflow.md` §Triggers + `merge-path.md`.

### ADR-112 — Harness support is a matrix: claude AND opencode full-support; harness is a cell axis

**Status:** Accepted (operator ruling, 2026-08-23 — the G-A fan-out pilot sitting). Supersedes
ADR-107 decision (3). **Decision:** the "one harness" wording fused two senses and is replaced.
*Sense A — full-support harness*: runs in every role/reflex and serves every rail (both
subscriptions, OpenRouter, free tiers). *Sense B — the dispatch-time pick* for a given ride.
**claude AND opencode both reach sense-A full support** (claude first — the beefiest
subscription lives there and it still lacks the in-cluster OpenRouter leg; opencode is PROMOTED
from experiment-cell to first-party: recipe support, headless permissions, full-id `-m`). The
monoculture reading is retired — **harness is a CELL AXIS, not a constant**: the scout canaries
every candidate across ALL THREE harnesses and a model's verdict is the cell VECTOR, never one
harness's failure; failed cells retry on a backoff ladder (~1h/2h) before a verdict sticks —
free-tier transients are not verdicts. **Considered:** filing this as an ADR-107 addendum —
rejected by this file's own rule 2 (a decision reversal is a new ADR, never an addendum).
**Why:** `stealth/ox-alpha` (2026-08-23) — goose 400-storm, bare-id opencode mis-resolved to a
default model, prefixed opencode drove tools fine: three harness paths, three outcomes, one
model; the 2026-08-10..17 all-`failed` canary rows are the same single-cell blindness.
**Consequences:** FU-095(b)'s cells become the standing evidence surface rather than a demoted
experiment; build = G-A children (the proxy anthropic→OpenRouter translation leg; opencode
first-party plumbing) + homelab#778 (scout 3-harness cells + retry ladder); design home
[`agents/chainless-redesign.md`](agents/chainless-redesign.md) decision 3.

### ADR-113 — Bash is glue, logic is Python: shellcheck gates the glue; no wholesale rewrite

**Status:** Accepted (operator ruling, 2026-08-24 — the shell audit after PR#862's refuted
diagnosis). **Decision:** the two-language pattern already in the tree becomes the rule —
orchestration/exec glue (dispatch, reflexes, launchers) stays bash; a component holding
decision logic (parsers, rankers, budget/policy math) is authored in Python from birth; logic
that grew inside glue extracts to Python at touch time, fix-density paced, never big-bang
(ADR-103's migration rule). ShellCheck (`-S warning`) becomes a required `ci` step over the
glue (FU-185). **Considered:** wholesale Go/Python rewrite of the orchestrators — rejected:
the 233 replay fixtures compose bash blocks by sentinel (the ratchet is bash-native and is the
platform's strongest safety investment), the glue's whole job is exec-ing `gh`/`kubectl`/
`claude` so a subprocess rewrite keeps the exec-boundary hazards while paying full rewrite
risk, and the measured defect record is ~80% domain-class (language-agnostic). Status quo —
rejected: the shell-language class (~13 recorded ids) is disproportionately the SILENT kind
(exit-0 deaths, fail-open, masked exits), and SC2318 names the exact `local`-expansion bug
that killed every model-scout tick for six days (#854/#862). **Why:** measured, not tasted —
at ~2,800-line scripts a human can no longer hold bash while LLMs can, and the lint is what
holds them. **Consequences:** FU-185 wires the gate + burns the ~8 standing warnings; the
inline shell in `responder-argo.yaml`/`fix-debounce-argo.yaml` is the first extraction
candidate at its next touch; "which language" is a review-rubric question for new components.

### ADR-108 — Observability stays out of routing-critical paths; meters push, critical paths never pull Prometheus

**Status:** Accepted (2026-08-13, operator ruling on homelab#438).
**Decision:** two halves. (1) The jail's Go-rail usage meters ITSELF (shared `gometer` module,
one home beside the proxy) and PUSHES rows to a token-gated ingest listener on a separate
proxy port/VIP — the jail never routes traffic through, or depends on, the cluster: **the jail
must be able to fix the cluster, so nothing in its toolchain may require it.** (2) The general
principle behind rejecting the Pushgateway alternative: **Prometheus is observability, not a
routing input — no dispatch/latch/routing-critical path may pull from it.** If metrics ever
must become routing-critical, that is a SEPARATE Prometheus carrying business-critical series
only, with its own tighter SLA and access model — never the observability instance.
**Considered:** routing jail Go traffic through the cluster proxy (rejected — inverts the
jail→cluster dependency); Pushgateway + PromQL windows for the latch (rejected — moves window
arithmetic into range queries and puts the observability Prometheus in the /opencode-limit
accuracy path).
**Why:** the first console reconciliation (2026-08-13) showed the cluster meter seeing 12% of
account usage; the fix must not weaken the jail's recovery-seat role. The existing
`CREDIT_METRICS_URL` leg (homelab#180) is the tolerated boundary case: a soft capacity hint
with a fail-open degrade, not window accounting — new designs don't get to cite it.
**Consequences:** chunk G (homelab#438) builds the module split + ingest; the ledger sqlite
stays the single window authority; operator console usage stays unmetered by declared practice
(operator: paid rides go through claude-go; the opencode TUI is for free-model play only).

**Addendum (2026-12-26, homelab#5565):** the receiver of half (1), the old proxy's ingest listener and window ledger, retires with the old proxy (operator rulings on homelab#4746 and homelab#4822), so from this change the jail's shim meters nothing and pushes nothing. This narrows the scope of half (1) to a meter that exists. Its rule is unchanged: the jail's toolchain depends on nothing in the cluster, and a meter of the jail's usage pushes its rows and is never a route. Half (2) stands.

### ADR-106 — Goal lane v1.2: single-mode feature goals, origin lineage, the findings store, a demoted fence, a freed mutex

**Status:** Accepted (operator design session 2026-08-12 — the A3 sitting; evidence =
[`spikes/goal-lane-v1.1-fu165-pilot.md`](spikes/goal-lane-v1.1-fu165-pilot.md), priced by the
objective function: codeowner-touch count first). **Decision:** (1) a Goal is FEATURE-shaped
only — children merge into `goal/**`, ONE assembly PR = the one codeowner tax; per-child-to-
master work is NOT a Goal (ordinary queued issues) and the v1.1 master-lane variant is RETIRED
— the operator: the shape was the defect, "I could have held all the features back and merged
them once and nothing bad would have happened". (2) Sprouts parent to their ORIGINATING issue
(native derivation — the budget walk and close sweep are transitive; the bucket returns to
ADR-102's original role: post-assembly strays only). (3) One typed FINDINGS STORE per goal
(machine comment; harvest APPENDS, never mints; count-keyed `dispositioned-through:` marker) +
CHECKPOINT sessions (reasoning tier) on N≥5 new entries / a child-set completing / a budget
fraction / pre-verdict; per-closure goal-review demotes to a deterministic burn-down append.
(4) `Touches:` demotes to metadata (dispatch ordering, the static ❌/pin-only intersections,
coupling docs); declared ≤~20-line folds allowed; governance enforcement becomes a MECHANICAL
lint (worker-authored diff ∩ governance paths incl. `.agents/**` = red). (5) Concurrency:
doorbell fixed-name collapse + the `coordinator-scan` mutex scoped to the deterministic phase;
ADR-094 item-scoping untouched; re-measure before more. (6) Goals are STACK-scoped — the claim's
repo list incl. `-iac`, sibling-repo doorbells, `Production-leg:` verified in-tree through the
deploy. **Considered:** dual feature/wave modes (rejected — post-launch already accommodates
ship-then-fix; adding a mode adds complexity for a shape that should not recur); N-unit dispatch
and the worker rail move (deferred/rejected — spike + model-routing §M12). **Why:** the v1.1
measurements — 2-vs-5 generations, 52/52 worker-authored inflow, 21 rulings/46 mints, the fence
7× against with zero conflicts, 3,550-vs-605-minute dispatcher famine — each read against
codeowner economics. **Consequences:** ADR-102's bucket text is fully correct again; the
IL-T15/T17 master-lane disposition simplifies away; the ADR-097 footprint HOLD and the #270
replay coupling retire (conflicts route via the updater/MP-T06 as measured); FU-090's gauge =
the exporter's existing walk over now-native depth; build items = Bucket A4/A2 then the next
Goal's children; doc homes: issue-authoring.md, model-routing-history.md §M10, workflow.md.

### ADR-103 — The platform develops itself like a stack: replay-gated clauses, human-only timelines, weekly self-KPIs

**Status:** Accepted (operator 2026-08-09, from the 2-day failure census + recurrence audit).
**Decision:** three standing rules. (1) A changed coordinator clause, prompt-assembly path, or
reflex ships only with an EXECUTED replay (recorded API state in → expected dispatch/label/
comment out), enforced by a ratchet lint keyed on the FSM's new `replay:` fields — new/changed
transitions red without one; backfill follows fix-density, not big-bang. (2) Issue timelines are
for humans: machine residue (state-fp markers, run-stats, dispatch/deferral notices) moves to
check-runs/commit statuses/S3/Prometheus; bar = a new PR shows the review verdict plus at most
ONE machine comment. (3) The Monday retro scores two platform KPIs weekly — bucket-A (platform-
logic) incident count and jail $/day-equivalent — and proposes the next gate; sustained non-fall
is the trigger to revisit label-carried loop state (AgentStack CR status instead).
**Considered:** more durable prose warnings (rejected by the recurrence data: every prose-warned
class recurred; every executable gate held); big-bang FSM spec-first (rejected: POC-first stands
— replay a seam when its fix stream shows the shape stopped moving). **Why:** 14 of 31 failure
events in 2 days were platform-logic; ~2/3 of timeline comments are process residue; the four
existing exemplars (state-fp replay, responder harness, rail-degrade replay, prompt-transport
lint) each ended their class. **Consequences:** clause work slows slightly and stays fixed;
the debounce's comment-store moves last (load-bearing, replay-first); mechanism docs:
docs/agents/workflow.md (replay ratchet), observability-and-retro.md (channels); the weekly KPI
spec lives in docs/agents/retros/BRIEF.md (pointer fixed 2026-08-10 — it never lived in
observability-and-retro.md).
**Addendum (2026-09-08, homelab#1489 — the pin-vacuity gate's unit is the PR):** rule 1's
pin-vacuity gate (homelab#1107) asserts that the PR carries **at least one** changed fixture that
reds on the base tree; changed fixtures that pass on base beside it are reported (`::notice`),
never a verdict. **Considered:** the per-fixture quantifier as shipped (every changed fixture
must red) plus carve-outs per non-pin reason — rejected: four false-positive faces in six days
(#1215/#1225/#1489), each an operator-direct governance commit, and PR#1468 deadlocked 26 CI
cycles on a `parts:` edit that was neither droppable nor a pin; a `vacuity-exempt:` fixture key —
rejected: a free-text opt-out on an authoring surface (ADR-122: subtract readers, do not add
one). **Why:** #1107 asked whether a PR's pin reproduces its bug; per-fixture asked whether every
fixture touch is a pin, which no honest clause PR can promise (composition edits, header
cross-references, restored coverage, absence twins). **Consequences:** the comment-only
carve-out (#1215) is deleted — a comment-only fixture touch beside a clause change reds again
(the #1028 cosmetic-edit hole it had reopened); escape (b) of the routing rule generalizes to
"one real pin in the PR", escape (a) survives only for PRs with no observable clause change; the
rubric's per-fixture vacuous-pin bullet stays the human-side read; the gate's self-pin still
awaits its extraction into a script (#1224's territory).

### ADR-104 — Research routing: deterministic slot draws on curated pools; resilience from shape, not rules

**Status:** Accepted (operator design session 2026-08-10, from the circles run + scout digest #234).
**Decision:** (1) `/route` gains a deterministic draw form — `class` (selects a curated pool) +
`slot` (index into its ranking) + `jitter: false`; response carries the pool version; same inputs
→ same model (idempotent relaunch). (2) Pools are CURATED weekly by the scout (ranked,
family-deduped, disjoint bands by convention: regular/premium/ultra/instrument) — never computed
in the request path; diversity is a curation property. (3) The research process carries NO
enforcement machinery — no roster validation, exclusion invariants, or retry protocol:
over-provision (ask for 7, need 5) + visible provenance (arm tables, chips) are the resilience,
because research is operator-driven with a human at every judgment point. (4) The scout canary is
a RAIL probe (cheap rung-1 for every pool entrant); capability eligibility comes from the
benchmark feed, never from riding research-sized tasks.
**Considered:** a mission-aware router (step/roster/exclude server-side) — rejected, leaks
roles.md internals into the mechanism layer; N independent jittered `/route` calls — rejected,
non-reproducible and diversity-blind (converges on one cheap band).
**Why:** fan-out needs N diverse models, not one best; experiments need reproducibility (jitter
is exploration budget for volume dispatch, corruption inside a ~13-call mission); enforcement
belongs to autonomous lanes, visibility to operator lanes.
**Consequences:** scout v3 (FU-161) + draw verb/pools (FU-162); `research-fanout.sh` becomes the
first consumer (the circles flash/pro roster slip is the draw-over-hand-pick evidence); process
doc `docs/agents/research-and-specs.md`; mission budget deliberately unsettled until the idp run
(FU-126).

### ADR-105 — Jail skills: a gap ledger + batched transcript retro, not self-editing skills

**Status:** Accepted (2026-08-11, operator design session).
**Decision:** skill shortcomings are FU-shaped sightings in `.claude/skills/GAPS.md` — file on
sighting, extend with a date on re-sighting, ≥2 dates = a class → promotion moves the rule into
the skill with dated provenance (operator-gated) and closes the entry in the same commit.
Detection is batched: the `skill-retro` skill (the jail twin of the cluster retro,
`docs/agents/observability-and-retro.md` §B2) sweeps dialogue-only slices of FINISHED jail
transcripts (`scripts/skill-retro-scan.sh` + `render-transcript.py --dialogue`); every skill
opens with a GAPS glance-step (delivery). Contract: `.claude/skills/README.md`.
**Considered:** per-skill log files (fragments cross-skill classes — the dead-probe class spans
three skills); a trailing "improve this skill" line in every skill (N copies of one fact, fires
at peak confidence); Stop/SessionEnd hook injection (Stop = every turn, wrong timing; SessionEnd
cannot reach the model); correction-time logging alone (attribution is a second-order reflection
— unreliable).
**Why:** transcripts record everything with zero session cooperation; hindsight makes
attribution easy; the corpus view is where classes emerge; single-sighting codification is the
G05 failure mode (contracts emerge from patterns).
**Consequences:** GAPS.md is public (dialogue-level facts only); TICK-LOG keeps narrative; skill
doctrine changes stay operator-gated except plain factual wrongness.

### ADR-115 — Provider selection prices the JOB: Exacto delegated for cheap classes, an overhead-cost pin for priced ones

**Status:** Accepted (2026-08-26, the 0731 intake session — evidence in model-routing-history.md §M14).

**Decision.** Provider choice is priced per successful JOB, not per token:
`expected_cost = eff_price × tokens + p(fail | provider, model) × C_overhead`, where C_overhead
is the measured downstream cost of a failed ride (strike + re-dispatch + coordinator session +
review rounds). Consequences, per class (`provider_policy` in model-classes.json — git POLICY):
**cheap coding classes DELEGATE to OpenRouter's Auto Exacto** (drop our `provider.order` pin so
upstream's tool-call-quality ordering runs — at flash prices the failure term dominates any
price delta we could optimize); **priced classes (research/audit/weave) keep OUR pin, upgraded**
(§M14 pin-v2: 15% band + serving-quality tie-break, benchmark provider-floor, live
tool-call-error floor, (model, provider) pair-cooldowns — the #783 legs).

**Considered.** Exacto-only (rejected: a price doubling is real money on the priced tiers, and
experiments need deterministic provider arms); pin-v2-only (rejected: reverse-engineers at n=dozens
a signal upstream measures at n=millions and maintains for us — the outsource-staleness lens);
status quo (rejected on the day's evidence: the quality-blind pin chose an fp4 serving over the
top-quality first-party serving to save $0.0012/M while provider tool-call error rates on ONE
model span 0.2%→40% and our strikes carry no provider).

**Why.** The 0731 read: the M4 pin structurally samples the mid/bottom of the serving-quality
distribution (Relace/OpenInference/DeepInfra; DeepSeek first-party never ridden), a 39.6%
tool-error provider (DigitalOcean) sat pin-eligible at 99.6% uptime, and the elite tier
(Fireworks 0.23%) costs ~3× on prices where 3× ≈ cents/month against ride-deaths that cost
coordinator sessions.

**Consequences.** The scout canary rides its class's provider policy (representativeness = same
policy, not same provider); `@provider_slot`/`@slug` arms (built, PR#963) stay the experiment
instrument; the tool-call-error-rate feed becomes alerting + pin input, never blind trust;
0731's re-admission to model_tiers rides the §M14 matrix run. Build pointer: FU-186.

### ADR-114 — Garage rf=3 across physical zones; engines replicate, Longhorn stores singles

**Status:** Accepted (2026-08-24, operator design session over the garagehq real-world/layout
docs; deadline-bound — oracle serves production ~2026-08-31).
**Decision:** replicated data engines stop stacking on replicated storage. Garage moves to
`replication_factor = 3`, one instance per physical zone (`wk-metal-01`, `wk-metal-04`,
`proxmox`/wk-02 as the interim third — a disk added to hp-01 replaces it later via
`layout assign` + rebalance), each on **node-local XFS** (not Longhorn; ext4 inode limits bite
at loki/ert object counts), zones = `topology.kubernetes.io/zone` from `machines.yaml` (new
`zone` field: physical box = zone, every pve-pool VM = `proxmox`). LMDB stays (upstream:
recommended for rf ≥ 2; corruption recoverable from peers) with `metadata_fsync = true` + 6h
native snapshots kept. CNPG gets the same treatment: replica-1 storage + **required**
zone anti-affinity (soft anti-affinity healed forgejo-pg into two instances on one VM,
then both instances in one failure domain, 2026-08-24). Backup shrinks to the
logical-deletion class (Garage has no S3 versioning): an in-cluster CronJob syncs objects to a
std-tier Longhorn PVC, alerting via pushgateway; offsite stays parked (FU-137).
**Considered:** rf=3 on Longhorn (6 copies, zones opaque to Garage); SQLite engine (the
single-node mitigation — moot at rf=3); keep rf=1 + belts only (availability gap remains — the
2026-08-24 incident cost 70 min of platform S3 on one VM freeze).
**Why:** the real failure domain is the pve thin pool, not a node — placement must encode it;
Garage's whole recovery doc assumes rf ≥ 2; capacity fits by reclaiming Garage's own 150Gi×2
Longhorn footprint from the same metal disks.
**Consequences:** layout ops get a version-disciplined script (apply-once-per-version, single
RPC host); `docs/garage.md` §Target architecture carries the mechanism; FU-137 tracks
delivery; SERVICES.md unchanged (endpoints stay).
**Addendum (2026-09-06): metadata reclamation is a CONSEQUENCE of rf ≥ 2 — rotation, not
compaction.** LMDB never returns pages to the filesystem, and its only compaction
(`mdb_env_copy2(MDB_CP_COMPACT)`, what `garage meta snapshot` calls) writes a **new** file — so
reclamation is always copy-then-swap, which at rf=1 means stopping the store. **Zero-downtime
reclamation is therefore impossible at rf=1 by construction, whatever the automation.** At
rf ≥ 2 the decision above already names the primitive — corruption on one node becomes `delete +
garage repair tables` (resync from peers), not an incident — and a *deliberate* delete is the
same operation: drop one zone's metadata, let it resync from the other two, move on. Quorum
(2/3) serves throughout and the rebuilt env is fresh, so leaked pages go by construction; you
never compact, you discard. This ADR framed that as incident recovery — running it as a
**scheduled, condition-triggered maintenance loop** is the new part, and it needs three things
this decision does not carry: (a) a **measured** full-table resync cost (nothing in the corpus
has one; the 2026-08-24 incident's ~20.3 KB/object figure is the S3-API restore path, not a
Merkle sync, and does not transfer); (b) a trigger off `GarageDiskFillingUp` rather than a cron,
so cadence follows whatever churn the workload produces; (c) a health gate that refuses to
rotate while another zone is degraded or resyncing. **Not armed while the third zone is
`proxmox`/wk-02** — rotating metadata against a thin-pool VM that has hit 100% four times
reopens the 2026-08-24 class, so the third PHYSICAL zone (`storage-ledger.md` §Requirements,
class *need*) gates it. Standing intent recorded with it: **metadata maintenance must be
unattended** (operator, 2026-09-06) — which is what makes that disk a purchase, not a
preference. What forced it: on 2026-09-06 the live LMDB was **25.36 GB against a 3.95 GB
compacted snapshot of the same data** — 84% of the meta volume leaked pages, ratcheting
~2.6 GB/day while real metadata grew ~50 MB/day. Mechanism: `docs/garage.md` §Metadata
reclamation. FU-137 carries delivery.
**Amendment (2026-09-07, operator ruling): what stands here is `replication_factor = 3` across
physical zones, and that STORAGE IS NOT THE REPLICATION LAYER. The backing is no longer this
ADR's to decide.** "Node-local XFS — Longhorn drops out of the Garage data path entirely" was
over-specified: "engines replicate, storage stores singles" is satisfied by any **replica-1**
volume (three replica-1 classes already run here), and the ext4-inode argument was against a
*filesystem*, not against Longhorn — a StorageClass takes `fsType: xfs`. Measured 2026-09-07 and
taken on maintainability grounds, Garage runs on **Longhorn replica-1**. Placement is now a
per-workload, measured call recorded in [`storage-ledger.md`](storage-ledger.md), with the
mechanism in [`garage.md`](garage.md) §Target architecture — **do not read the storage sentences
above as current.**

### ADR-116 — FU ids are stable coordinates: provenance refs never scrub (the name-anchor ruling)

**Status:** Accepted (2026-08-26, operator ruling input in the S5 stint — homelab#981; the
2026-08-25 docs-cleanup measured the problem: 29 expired archive entries whose living refs are
overwhelmingly provenance names, FU-088 ×51, FU-069 ×26, FU-057 ×20).
**Decision:** an `FU-NNN` string in living code/docs is by default a **provenance name** — a
stable coordinate in the never-reused id namespace — legal forever, surviving the archive
entry's expiry. Only **TODO-shaped** references must resolve to open work, and the mechanized
shapes are exactly two: `FU: FU-NNN` (FSM gap-register disposition cells) and `Tracked by`
lines. `follow-ups-lint` enforces it: DANGLING now fires only at/past the tracker's Next-free
counter (a typo'd id that never existed); TODO-RETIRED (fail) / TODO-ARCHIVED (warn) police the
two forward-pointing shapes.
**Considered:** scrub-all-on-expiry (the prior convention — measured as mass destruction of
design provenance for zero drift protection); colon-form comments as a third TODO shape
(measured ambiguous: `# FU-085: this run may have opened…` is provenance, not a TODO); heading
renames per doc (rot addressed separately — the §-code convention, S5 #982).
**Why:** one-ID-namespace + deletability (../teststuff specs-for-agentic-delivery.md): a name
that cannot be reused cannot dangle semantically; only forward pointers can lie.
**Consequences:** archive expiry becomes a cheap mechanical sweep (29 deleted in the ADR's own
PR); `git log -S FU-NNN` stays the deep record; the residual risk — a genuine TODO written as a
bare colon comment outliving its id — is accepted and left to cleanup-pass judgment.

### ADR-117 — Referenced doc sections carry stable §-code heading anchors (the M-code convention generalized)

**Status:** Accepted (2026-08-26, operator ruling input in the S5 stint — homelab#982; the
sibling of ADR-116, which rules the FU-id half of the same rot problem).
**Decision:** a doc section that other docs or code reference gets a stable CODE as its heading
prefix (`### M14. …`; list-structured sections use a bolded lead, `- **L0b — …`), never reused
and never renamed; the reference writes `§<CODE>`. `docs-graph-lint` check #4 enforces it
two-way — ANCHOR-UNRESOLVED (a §-ref with no living definition) and ANCHOR-AMBIGUOUS (a code
defined twice) — in SHADOW (warn-only) until a clean-run record flips it, the check-#3 arc.
The `§` sigil is the opt-in: only §-referenced codes are checked, and only the doc-heat-hot
set grows codes — cold docs are never coerced.
**Considered:** prose section-name refs (the status quo — they rot silently on heading edits
and no lint can see them); markdown slug anchors (`#the-section-name` — rot identically, and
GitHub's slugs are derived, not stable); blanket-coding every heading (ceremony on cold docs
nobody references — rejected per the doc-heat rule).
**Why:** ids grep, headings rot — M-codes/FSM-ids/FU-ids never dangled while prose §-refs did;
the same one-namespace property ADR-116 leans on (a never-reused name cannot dangle
semantically, only forward pointers can lie).
**Consequences:** referenced sections accrete codes at touch time (no big-bang renaming);
report-local codes (retro F-codes, fixer-context L-layers) stay legal un-sigiled; a future
§-ref to a reused code surfaces as ANCHOR-AMBIGUOUS and forces the rename the convention
demands.

### ADR-118 — Loki multi-tenancy is the data model; an RBAC-authorizing proxy is the enforcement
**Status:** Accepted (2026-08-27). **Decision:** give per-tenant log reads a **two-part** mechanism —
`auth_enabled: true` on Loki with **tenant == namespace** (Alloy stamps the tenant from the pod's `namespace` label — no mapping table; ⚠ correction
#1009: the relabel-rule form written here silently no-ops (`__`-prefixed labels drop before
`loki.write`) — shipped as `stage.tenant`, see loki-tenancy.md §Why tenant == namespace), plus **kube-rbac-proxy**
in front doing TokenReview → SubjectAccessReview with the SAR's namespace rewritten from
`X-Scope-OrgID`. Scoping is then ordinary RBAC: a RoleBinding for `loki-tenant-reader` in ns `<n>`
IS "may read tenant `<n>`". First and only consumer: the **oracle stack jail's workbench SA**.
Design, rollout order and the tightening path: [`loki-tenancy.md`](loki-tenancy.md).
**Considered:** tenancy ALONE (rejected — `auth_enabled` does not authenticate, it *requires and
trusts* the header, so direct reach still reads any tenant); a query-rewriting endpoint on the
egress proxy WITHOUT tenancy (rejected — a security-critical LogQL parser kept correct forever over
co-mingled chunks, where one bug is full disclosure; it is bespoke there only because that proxy
also injects credentials, which a read gate never does); tenant == STACK (rejected — needs a
namespace→stack map inside Alloy, a second reader of the claims beside `stacks_json()`, and the SAR
rewrite splits per header OCCURRENCE not per delimiter, so Loki's `a|b|c` syntax cannot be
authorized in one call anyway); Traefik ForwardAuth / Gateway API `ext_authz` / oauth2-proxy / a
mesh (rejected — a second ingress controller, not first-class in Cilium, needs the PLANNED IdP, and
standing "no Istio" respectively); exposing Loki itself on a VIP (rejected — unauthenticated, and
WireGuard clients see VIPs, so that publishes all cluster logs to every device on the network).
**Why:** the binary today is nothing-or-everything, and the platform already asserts a "LogQL
access" capability (homelab#541's kmsg carve-out) that nothing provides. Tenancy also brings
per-tenant ingest limits — the homelab#811 containment that did not exist — and per-tenant
retention. kube-rbac-proxy is adopted with its alpha/non-sigs status recorded rather than glossed:
the trade bought is declarative RBAC over code, and its failure mode is "jail log reads stop".
**Consequences:** rollout is three ordered steps and step 1 must NOT be exposed (a proxy in front of
a single-tenant Loki authorizes one tenant and serves all — the one state worse than nothing);
in-cluster reach stays unscoped by design, so the door is bypassable from inside until Loki binds
to localhost and Alloy's writes get their own gate; a second consumer stack turns the hand-written
grants into an AgentStack claim knob (mechanism = platform, policy = stack).

### ADR-119 — Stack→platform communication: the claim is the API; demand travels as intents, escalation files direct (2026-08-30)

**Decision (three parts).** (1) *Doctrine*: a Goal is stack-scoped; code write never crosses
stacks; cross-stack need travels as claim-contract fields requested through the
capability-request lane, plus native `blockedBy` edges for sequencing. (2) *The lane*: a stack
files an issue in its OWN repo labeled `platform-request` with an intent-level `Capability:`
fingerprint (an outcome on a surface — `public-edge.abuse-fairness` — never a vendor/mechanism
name: mechanism knowledge is the platform's, ADR-085 drawn through the request grammar); the
homelab board groups by fingerprint (the ≥2-stacks generalization gate becomes a count);
approval is PULL-only with a disposition comment always (rejection included). A capability whose
honest consumer answer is always "yes" (security, performance) is a DEFAULT of its profile,
never requestable. (3) *Escalation*: a stack-lane judgment terminal that diagnoses a
cross-boundary cause FILES direct on homelab — dedup-first, inert, evidence-grammar (the filing
contract in the coordinator brief) — plus a cross-repo `blockedBy` edge from the stuck stack
issue, so un-park rides the existing FU-087 dependency gate. The stack names the boundary
crossing; the platform's own intake names the lane (mechanical vs agents-machinery).
**Considered:** mechanism-named fingerprints (systematically miss normal-consumer demand — the
WAF case); destination labels on stack repos (passive state on repos the platform deliberately
does not sweep — needs a new cross-stack reader); stack-side platform-component classification
(the same knowledge asymmetry as the fingerprints). **Why:** three scars in one week —
proposals hand-routed as gitignored uploads; sleep#133's arbitrate ruled "infra, not logic"
with nowhere to route; #1038 reached the platform only via the fleet rule's ≥2 gate and its
un-park was manual. **Consequences:** mechanism = platform-and-stacks.md §Cross-stack demand &
escalation; filing contract = agents/coordinator/README.md; label via the claim taxonomy.
Damage ceiling: filed-inert (breaker #1) + dedup + rate cap; gate-the-merge unchanged. Honest
limit: the lane cannot carry unknown-unknowns — profile defaults for the yes/yes class and the
FU-049 catalog carry those.

### ADR-120 — The global coordinate surface is the switchboard: a Sensor-edge resolver, its cron retired (2026-08-31)

**Decision.** With all four stacks graduated, the global coordinate machinery is rebranded to
what it actually does: the **switchboard** — the `/coordinate` Sensor's global trigger + a
`switchboard` WorkflowTemplate whose run resolves repo-dumb rings to their stack's doorbell
(FU-144) and fans capacity transitions out fleet-wide (issue#779), then exits before any GitHub
listing (`coordinator-scan.sh --switchboard`). It holds no mutex and no subscription semaphore.
The `coordinator-reflex` global cron and `devbox run coordinate-now` are RETIRED; the per-stack
`coordinate-<stack>` crons are the level-triggered failure detector. An ungraduated stack
therefore has NO scan path until its claim flips `loop.perStack`/`graduated` — the switchboard
warns loudly per ring. The shared `/coordinate` webhook path is deliberately unchanged (payloads
route; renaming the wire would break every emitter for no stack-facing clarity).
**Considered:** keep-as-is (92% of global runs were full board sweeps that dispatched nothing —
homelab#994, worsened by #974's 1Gi cap); scan-side early exit alone (kills the waste but keeps
the "coordinator" name that misroutes stack sessions — the FU-163 stale-by-addition collision);
Sensor-side loop_ns filter (Argo data-filter validation risk = the FU-085 lost-edge class;
optional follow-on). **Why:** measured — 110/119 junk runs (2026-08-26), 18/18 no-op cron ticks
over 3h (2026-08-31), cron fan-out structurally forbidden, per-stack crons already carry the
backstop duty. **Consequences:** coordinate-argo.yaml + the scan's switchboard terminal
(replay: `doorbell/switchboard-*` ×4); reflexes-argo.yaml + devbox.json operator-direct
(eae8c51f); closes homelab#994; glossary row `switchboard`.

### ADR-121 — First-party artifacts: a push-mode registry on Garage, ghcr demoted to CI images (2026-09-02)

**Decision.** A first-party **push-mode** OCI registry — `registry:3` on the **Garage S3 driver**
(bucket `registry`, 20Gi cap, platform-owned Workspace — the loki shape), ns `registry`,
`argocd/resources/registry/`. **Anonymous LAN pull, authenticated push** (operator ruling
2026-09-02): an nginx front applies basic auth to every method except GET/HEAD — distribution
cannot express per-method auth. Exposure is the standard pair (`registry.teststuff.net`,
HAProxy `3.33` ↔ LB `40.33`, LE cert) so containerd trusts it with **zero node config** — no
insecure-registry anywhere (operator constraint). First consumer: the oracle `ert-corpus`
(6.4GB/release, built in-cluster, staged on Garage) — release dual-pushes ghcr + here, the
oracle-iac pin flips to this name; ghcr keeps CI/base images (ADR-082 unchanged).
**Considered:** stay on ghcr + mirror creds (FU-196 v0 — LIVE, but every cold pull is a WAN
roll: 429 storms oracle-fleet#274, mid-stream PROTOCOL_ERROR kills + a poisoned mirror commit
#1282, a NodeSystemSaturation page per pull — 6GB out + 6GB×N back over WAN for bytes built
50cm from their consumers); Harbor/zot (re-rejected per ADR-091 — this IS the reserved
"first-party hosting moves in-house" revisit, and one distribution instance still covers it);
Longhorn PVC backend (bulk tier 88% committed; corpus is data → S3, CONTEXT.md #1);
Forgejo's package registry (couples a trial-status forge to the serving path).
**Consequences:** corpus pulls never leave the LAN; the #1282 concurrent-cold-pull poison
window closes for this class (push at release = born warm); retention is REQUIRED before the
weekly delta cadence un-suspends — **FU-203** (tag-aware prune; the policy a pull-through
could never express). Push cred: Infisical `REGISTRY_PUSH_{HTPASSWD,TOKEN}`; the Actions repo
secret is an operator console step (secrets.md §Minting doctrine item 2). FU-196 tracks the
consumer cutover.
**Amended 2026-09-24 (operator, FU-280): the backend is a filesystem volume, not Garage S3.**
The "Longhorn PVC" rejection above rested on `bulk` at 88% committed and on "corpus is data → S3".
The first no longer binds (two SN530s joined `bulk`); the second misread what the principle
protects. What decided it was measured contention: during a push, Garage's other tenants saw a
9.5× p99 and the PDB was closed 90.6% of the time. The 2× commit peak turned out to cost no disk.
Now: `registry-fs` + 150Gi `registry-data` behind the unchanged Service/VIP/hostname. The S3
Deployment + bucket stay until the soak ends, as the rollback (a selector flip).
[`spikes/registry-filesystem-backend.md`](spikes/registry-filesystem-backend.md).

### ADR-122 — Issue authoring is dumb, the container disposes: filing is inert, a tree member has a disposition, the walk retires (2026-09-03)

**Status:** Accepted (operator direction 2026-09-03, the design-agents sitting after the G-G
assembly; build = the re-headed S8, ROADMAP work map). **Decision:** (1) **Filing is inert, no
exceptions.** No reader queues an issue from its shape; the bare-tree-member walk (#1153 →
PR#1242) retires. Queueing under a Goal happens only at the two authoring moments ADR-106 names
(decompose, checkpoint mint) or by a human applying `agent/queued`. (2) **One release valve.**
`agent/queued` means go; `agent-fix` leaves the author's surface as a dispatch precondition
(it stays ADR-109's backlog marker). Class (`fix`/`build`/`goal`) stays author-declared, as a
field, not a label. (3) **One machine block, one parser.** The line-anchored body grammars (13
today; `Touches:` is parsed in 9 files) collapse into a single front-matter block read by one
shared Python function every consumer calls (ADR-113); `Origin:` joins it. (4) **Lineage is
dumb, disposition is the container's.** A filing binds to its origin issue at ANY door without
judging scope (rule 8's mint-to-origin stands; `Origin:` makes a later move free). A tree
member carries a disposition — `undispositioned` | `adopted` | `deferred` — written only by the
container's checkpoint/closeout act. An undispositioned member WAKES the checkpoint (a finding
in the tree, trigger (a)'s shape) and never blocks it; the completion predicate counts
adopted-open members only; `deferred` keeps lineage, leaves scope, and the container may move
it — the `post-launch:` title exception (#933) dissolves into this state. **Considered:** one
more authoring rule + a goal-lint clause (the pattern of the last five fixes — rules 7–9,
goal-lint, the walk, the Touches lint — each ADDED a reader; #1338 was authored correctly and
still went wrong, so no linter helps); a `goal/deferred` label applied by the filer (rejected:
the filer is the wrong actor); provenance-only filing with no tree binding (rejected same
sitting: the container knows its rules better than the filer). **Why:** measured 2026-09-03 —
13 body grammars, 23 machine-meaningful labels, 6 comment markers, 2 edge kinds, a 159-line
consumer card, and ≥4 readers that MUTATE author state. A Fable-class seat authored #1338
correctly; the walk re-queued it 86s later, cost a ride and a false SOLVE row; #1334 the same
morning, twice (#1249); #1315's undispositioned binding held G-G's assembly ~10.5h because
trigger (b) counts every open member; #390 half-minted on #175 with no reader. The sum of
individually-right readers is unauthorable — the A5/doorbell shape. **Consequences:** the walk
deletion is hotfix-class (one scan block + a replay row) and may land before the stint;
(2)–(4) are S8's new head (issue-authoring.md §lineage contract rule 9, version row v1.4);
ADR-109's "dispatch requires both" and ADR-106 (3)'s bucket-by-title are superseded in part;
v1.3.1 delta 3 (`Origin:` + typed defer/release) is subsumed; IL-T17's bucket exclusion becomes
an ordinary disposition. Not changed: the fingerprint-debounce faces (FU-199) and the router
defects (#1342) — separate classes, replayed 2026-09-03 and untouched by these rules.

### ADR-123 — Operational paths are non-public by default: the edge blocks them on every PublicRoute; the health contract is the platform's to evolve (2026-09-03)

**Status:** Accepted (operator direction 2026-09-03, at the oracle-iac#532 pre-merge read; build =
FU-206). **Decision:** (1) A PublicRoute serves the claim's backend to the internet, but the
backend's **operational paths** — `/metrics`, `/healthz` and their kin — are non-public by
default: the composition blocks them at the edge for EVERY claim, both profiles, as one more rule
in the claim's `http_request_firewall_custom` ruleset (a structured 403, never a challenge); a
claim that genuinely wants one public opts in per path. Enforcement is edge-side, never an
app-side IP allow-list: the LAN scrape/probe path stays open and the app carries no knowledge of
its own exposure. (2) The health endpoint's CONTRACT is the platform's and will evolve: today
`/healthz` answers the kubelet ("am I ready"); multi-origin service (ROADMAP §HA model rung 3 —
Cloudflare LB, home primary + Civo failover) needs an answer that RANKS origins ("am I better
than the other datacenter"), which a single app cannot know — that contract is designed
platform-side when rung 3 is built, and no app's `/healthz` shape is public API until then.
**Considered:** app-side allow-lists (rejected: every app re-implements exposure knowledge, and
the LAN route is the same Deployment); a claim field only (rejected: ADR-119's always-yes class
— an honest consumer never wants `/metrics` public); waiting for the ≥2-consumers rule
(overridden: security-shaped, the default is the safe side, the opt-in is the escape). **Why:**
the first api-profile claim (oracle-iac#532) would have served the gateway's Prometheus exposition
to the internet — the gateway answers `/metrics`/`/healthz` before auth by design and the tunnel
forwards the whole hostname. **Consequences:** composition change (FU-206); on the platform zone
the same phase is the ha mTLS entry point, so teststuff.net claims get it only with zone-phase
aggregation (FU-039's leg); the health-contract leg is a rung-3 design item, named here.
**Amended 2026-09-17 at the build (FU-206), on two facts the ruling did not have:** (a) a zone
admits exactly ONE ruleset per phase and a second create fails with 20217 (observed live, not
just expected), so the edge rule can only ever serve the single claim per zone that owns
`http_request_firewall_custom` — it is not a per-claim mechanism; (b) `block` with a custom
response is not entitled in that phase on the Free plan, so the body is Cloudflare's 403 page,
not the structured JSON decided above. The default therefore gains a SECOND, contention-free leg
that carries it on every claim and every zone: the claim's own tunnel config refuses the
operational paths at the connector (`http_status:403` on a path-matched ingress rule ahead of
the backend rule). The edge rule stays where it can be rendered — it keeps the traffic off the
home connection — and becomes profile-agnostic when aggregation lands. Both properties the
decision actually rests on are unchanged: enforcement is platform-side, and the LAN scrape/probe
path never traverses either leg. Details in [`cloudflare.md`](cloudflare.md) §PublicRoute.

### ADR-124 — The public request map is rendered per app from two machine-readable maps, never hand-merged (2026-09-03)

**Status:** Accepted (operator direction 2026-09-03, after the oracle-iac#532 read; phase 1 built
same day). **Decision:** the end-to-end request path of a publicly served app — Cloudflare's
limits and configuration, the platform's tunnel/network, the app's own guards — is documented as
ONE picture per app, **rendered** from two maps in one row schema: the platform publishes its
stages per profile plus the LAN path plus **contract rows** (what it assumes of the app) in
`docs/patterns/request-flow/platform.yaml`; each app publishes its stages (one row per guard, each
pointing at its spec id) in its own repo; `scripts/request-flow-render.py` merges by `seq`,
marks unfulfilled contract rows as GAPS (`--strict` fails), and stamps both inputs' content hashes
as provenance. Values are pointers to where a knob lives, never restated numbers. Pattern doc:
`docs/patterns/public-request-flow.md`. **Considered:** one hand-written flow doc in homelab
(rejected: the app half is the stack's and changes without a homelab PR — and oracle is one of N
apps); one per app repo including the platform rows (rejected: N copies of the platform half, each
stale on the next composition change); a prose seams list in a review (rejected: that is how the
five seams of 2026-09-03 stayed invisible until a design read). **Why:** the edge/app split is
exactly where the bugs land — five seams (preflight, global origin mode, three rejection grammars,
DDoS L7 outside the Skip, the Skip dropping the managed WAF) surfaced only when the stages were
laid in order; a table with a GAP cell is a lint, a paragraph is not. Same lens as
`machines/generate.py` (tables from one YAML) and ADR-085's generated catalog. **Consequences:**
phase 1 = hand-written platform map + renderer + self-test (CI); phase 2 = the platform rows
published on the PublicRoute XR status so the app renders against what is live (cloudflare.md
completion table). Stacks own their map + rendered picture; the oracle example in-tree is a
template, not the oracle's record.

### ADR-125 — The serialization unit is (repo, base): the reviewer pick, the updater pick and the scan's clause walk run per lane (2026-09-05)

**Status:** Accepted (operator direction 2026-08-26 — the #829 reframe, TICK-LOG same day; drafted
at the S8 head sitting 2026-09-05; build = homelab#1422, stint #1418). **Decision:** (1) the review
reflex picks the oldest reviewable PR per **(repo, base)**, not per repo; (2) the updater's main leg
updates one armed+BEHIND PR per (repo, base) per pass; (3) the scan's clause priority walk runs per
lane, and a WITHIN-lane aging predicate escalates a unit that has lost N consecutive passes — the
count derived from GitHub state (the unit's dispatch marker + timestamps), never held in-process;
(4) caps stay per-base (homelab#849, FU-199's cap split), the subscription semaphore stays the
fleet-wide ceiling, and the assembly PR rides the master lane (base = master). **Considered:** the
priority-list tweak alone (#829's original ask — fixes within-lane starvation only, and would be
reshaped by this); a native merge queue (rejected again: Enterprise-only on private repos, and a
split process); per-lane semaphores (rejected: the semaphore protects the subscription pool, not a
lane — per-lane slots would let lanes starve the review safety net). **Why:** the serializer
exists to avoid the merge→behind→dismiss-approval chain, which only runs between PRs sharing a
base; a repo-level boundary serialized master-lane and goal-lane work that cannot invalidate each
other — goal #278's 361 starved minutes, the v1.1 dispatcher-bound queue, #818's decompose losing
~45 min to a changes-requested stream (2026-08-23). It is also the enabler for theme branches
(ADR-126): N themes per Goal are N lanes. Bound recorded at the reframe: the win is ~2× and
goal-time only. **Consequences:** three serializers change (reflex, updater, scan) with replay rows
per lane; MP-T02/MP-T03 guards re-anchor; per-lane famine gauges (a `base` label on
`agent_item_class`, cron-woken counted per lane) make the parallelism measurable before the dogfood
Goal; #829 closes with the build. Mechanism home: `docs/agents/merge-path.md` §Why
update-before-review.

### ADR-126 — Theme-branch decomposition: on a deploy-to-test stack the Goal's batching unit is a THEME, adopted behind the wave-2 gate (2026-09-05)

**Status:** Accepted as design (operator direction 2026-08-23, banked → refined 2026-09-01 from the
#1162 manual pilot → promoted at the S8 head sitting). **Build HELD** on the v1.3.1 adoption gate
(homelab#1423). **Decision:** on a stack where merge is deploy (homelab = its own `-iac`) a Goal
batches by **theme** — the largest change one is willing to deploy-and-soak as one roll: a level-2
theme issue (direct child of the Goal, unqueued container) owns `goal/<goal-n>-<theme>`; level-3
children carry `Base:` onto it and flow bot-gated; the theme assembly is an ordinary
`goal/<n>-<theme> → master` PR with `Fixes #<level-2>` (no `Assembly-for:`, IL-T18 untouched);
themes build only on master, ordered by native blockedBy between level-2s; a theme earns a branch
at ≥2 children sharing a surface, singletons go straight to master; minor sprouts theme by default
and the master lane is hotfix-class only (the 2026-08-31 drainage ruling, clause 1); membership =
`Touches` ⊆ the theme's fix-surface with the pin-surface allowance + live-deliverable +
servable-lane clauses; theme FORMATION is the goal-checkpoint's (deterministic nomination via the
footprint predicate, judged membership, mint + branch + re-base + queue under the Goal's own
authorization), opt-in per Goal. **Considered:** flat per-child-to-master (G-A: five gate reads in
one session — the Goal degenerates into a stint); one `goal/**` assembly (defers the live soak the
acceptance is made of); the 2026-08-31 banked alternative, batch-queue + serial parks (re-opens
only if wave 2's overrun comes from NEW defect classes). **Why:** the #1162 pilot measured the tax —
2 owned merge reads + 1 verdict for 13 landed children vs a ~9-park counterfactual — and its ~4:1
intervention overrun decomposed into one-time pilot costs and orthogonal loop defects
(FU-199/200/201), since landed; the codeowner stops being load-bearing for loop throughput.
**Consequences:** Goal card rule 2 softens (a themed Goal legitimately declares `Base: master`);
the rule-7 depth guard re-keys for level-3; the per-branch master-refresh hop is documented;
adoption gate = wave 2 reading ≤5 interventions / 0 out-of-sitting summonses / 1 owned read —
the build waits for it; the dogfood is the first post-S8 platform Goal, outside the stint;
`Origin:` + the typed defer/release are ADR-122's (subsumed). Design home:
`docs/agents/issue-authoring.md` §Theme-branch decomposition.

### ADR-127 — No container, no Follow-ups: the reviewer defers only into an open epic; elsewhere in-diff findings block, comprehensively; the round caps rise 3→5 (2026-09-11)

**Status:** Accepted (operator direction 2026-09-11, from the codeowner-queue audit + retro r3
F1/F2). **Decision:** (1) the reviewer's `Follow-ups:` channel exists ONLY where a harvest has a
destination — a goal-lane PR or an OPEN epic ancestor (Goal, stint, theme, post-launch bucket,
retro batch; `epic-container-walk`, a closed container is none). With no container every in-diff
finding past the harvest bar is BLOCKING (the maturity bias decides severity only inside a
container), out-of-diff work on worker-authorable paths blocks as well — the coordinator widens
the issue's `Touches` before the fix round so the same PR absorbs it (amended 2026-09-11, same
sitting: the first cut left it as a comment the codeowner would have filed by hand) — only
operator-only paths stay an `Operator-lane (no container):` comment, and nothing is harvested. (2) A `CHANGES_REQUESTED` enumerates EVERY blocking finding in one review
(re-scan the whole diff); a HUMAN's request on a worker PR is a directive — the coordinator
dispatches the fix round, never rules it follow-up-class; the reviewer verifies each ask at head.
(3) Logic rounds 3→5 (brief, env card, model-routing), `RED_ROUNDS_MAX` 3→5, the reflex's per-issue
verdict breaker 8→12. **Considered:** keep harvesting into standalone inert issues (status quo: 8
parked PRs, 7 in-diff follow-ups, 0 harvested, 0 🌱 triaged since 08-31); a master-lane container
per repo to absorb strays (one more reader on a surface ADR-122 measured unauthorable); keep the cap
and count waivers (retro r3 F2) — rejected: the loop should run to clean, not park. **Why:** on the
master lane a deferred in-diff finding costs a whole extra cycle and a codeowner read of a PR with
known defects (rubric §In-diff findings BLOCK, 2026-08-12) while a harvested sprout has no decider
(ADR-122 (1); #1451 sat three days inert); the goal lane keeps its economics because its container
folds. **Consequences:** the depth rule is skipped on `none` (the no-container rule subsumes it);
pre-prod stack rubrics' "each follow-up becomes its own issue" sentence is stale on the master lane
(retire at next touch); a stale human `CHANGES_REQUESTED` under a newer bot approval still draws ONE
coordinator ride that writes `blocked-on: human` — a deterministic scan hold + board row is NOT
built, re-open on the second such ride; the cap raise re-tunes, it does not relax, the 2026-09-01
"caps remain the loop control" ruling. Homes: `agents/reviewer-session.sh`, replay
`reviewer-epic-container`, `docs/agents/issue-authoring.md` §The sprout index rung 2.


### ADR-128 — Trial week: the human codeowner gate narrows to the governance core; the rest merges on CI + bot review (2026-09-11 → 2026-09-18)

**Status:** Accepted as a TRIAL (operator, 2026-09-11: "lets do it for a trial week, we can always
go back in history with git"). **Decision:** for one week homelab's CODEOWNERS owns only
`agents/**`, `policy/**`, `tofu/github/**` and the governance dotdirs (`.github/`, `.agents/`,
`.claude/`, `scripts/`, `CODEOWNERS`); the operator's runtime repo keeps `* @RasmusSoot`.
`docs/**`, `argocd/platform/**`, `tofu/*.tf`, `tofu/cloudflare/**`, `ansible/**`, `opnsense/**`,
`machines/**` merge on CI + the reviewer bot; the rubric's tier paragraph makes the bot's read the
gate there (a contradicting doc line or a pruning Application edit is BLOCKING). **Considered:**
keep the whole tiered gate (the census: 273 human reads, 38 findings, 6 outage-class — all under
`agents/**` or the operator's code; 8 doc-currency one-liners; ~6.7 reads/day); free everything
(rejected: the six outage-class catches); replace owners with rules first (ADR-100's principle —
deferred: no rule exists yet for `docs/` currency or `argocd/platform` prunes, and the operator
chose to measure before building one). **Why:** operator-minutes are the platform's first cost
(chainless-redesign.md cost-rethink 5); the census says the reads outside the governance core
buy one-line fixes a post-merge quickfix delivers cheaper. **Consequences:** the un-comment lines
sit in CODEOWNERS for a one-commit revert; `argocd/platform/**` deploys on merge with `prune:
true` — the IAC-G04 sentinel, bot review and the alert belts are the net for the week; the re-read
on 2026-09-18 compares catches, incidents and quickfix count against the census baseline
(docs/spikes/codeowner-catches.md) and either reverts by git or promotes the narrowing (then
ADR-100's owner→rule replacement is the next act, not a wider trial). Tracker: FU-233.


### ADR-129 — The management box runs NixOS, installed once from a stick, updated by a git pull it can undo by itself (2026-09-12)

**Status:** Accepted (operator, 2026-09-12, across the R12 design sitting). **Decision:** the R12
out-of-band applier runs **NixOS** from a flake in this repo (`mgmt/nixos/`), installed **once from a
USB stick** via `disko` + `nixos-anywhere` (the stick carries only an SSH-able installer; the
config comes from git). Its **system closure** is pinned by `mgmt/nixos/flake.lock`; its **toolchain**
(`tofu`, `talosctl`, `ansible`) is NOT in that closure — it rides the repo's existing
`devbox.lock`, so the jail and the box hold one pin. Updates are a **git pull by the box**, on a
timer, from a reviewed ref; the cluster may poke it but holds no credential into it. A **local**
post-update probe rolls the generation back on failure. **Considered:** *Debian/Ubuntu + Ansible*
— matches existing practice, rejected because `apt` is not atomic and this is the one box whose
recovery is manual; *Flatcar/FCOS* — better built-in A/B rollback, rejected on fit (read-only root
means the tooling runs in containers, and the update cadence is the channel's, not our pin's);
*netboot NixOS* — rejected outright (no local generations, and it makes the recovery root depend
on Matchbox + dnsmasq + the LAN to boot); *PXE for the install* — deferred, not rejected. The
reasoning for each is [`management-box.md`](management-box.md) §OS and install, not restated here. **Why:** the box must be LIVE independently but need
not be FRESH independently (operator) — so a remote updater is fine and a remote *rollback* is
not; generations are the only self-update shape that needs no second machine, which is the
spike's own criterion. **Consequences:** a tofu bump's canary is `plan`, never a first `apply` (a
newer binary may write state an older one cannot read — assumed, unverified for our pin);
**kernel-class bumps need hands on the pilot**, because boot counting is systemd-boot's and the
box ships `bootMode = "bios"` pending a firmware read; the `mgmt/nixos/` tree is a new surface with no
CI gate yet; SSH authorized keys become declarative config (rotation a two-commit diff); the host key and every other credential are wallet data placed as root-only files outside the store, never in the flake.
Mechanism, phases and the probe set: [`management-box.md`](management-box.md). Tracker: FU-097
(which surfaces it may reconcile — still the gate), FU-012 (state + creds move here).
**Amended 2026-09-14 (operator, from the 2026-09-13 night design thread): the box follows
`master`, not a reviewed ref.** The original "from a reviewed ref" became an operator-advanced
`mgmt-release` branch that was never created in two days, while the box already had the three
things an ArgoCD-shaped updater needs — pull, a gate, a local rollback. The human gate moves to
where it already was: the `/mgmt/nixos/` CODEOWNERS row (plus `scripts/` and `policy/`, owned through
the ADR-128 trial), so every file the box executes from its checkout is a human read at merge;
the ref was a second promotion of reviewed commits, not safety. Activation stays deliberate —
`mgmt-pull` re-activates the closure only when `mgmt/nixos/` changed since the last activated
revision, and every fetch carries the App token (#1637). **Considered:** keep `mgmt-release` and
advance it by hand (rejected: a promotion step with no second reviewer, and the box's whole point
is fewer operator touches); a cluster-pushed update (rejected as before — an inbound credential to
a trust anchor). The `mgmt-pull` timer is armed with this amendment.

### ADR-130 — One GitHub App per writing role, and every required status context pinned to its poster (2026-09-13)

**Status:** Accepted (operator, 2026-09-13). **Decision:** an identity that WRITES to the GitHub
surface (approves, posts a status, authors, merges) is its own App, named by the role — a machine
policy verdict never wears the approver's name. The `iac-sentinel` status (and the planned
`management-sentinel` one) move from the reviewer App's token to a new **`homelab-sentinel`** App;
every required status context in `tofu/github/repo_rulesets.tf` gains the `integration_id` of the
App that posts it. **Considered:** *keep reusing the reviewer token* — rejected: attribution on
GitHub is the identity, never the role, so "who did what" blurs; one key serving two roles rotates
and revokes for both; and an UNPINNED required context is satisfiable by any token with statuses
write, so every extra consumer of the reviewer token widens the set that can forge the gate.
*Labels or body markers instead of identities* — rejected: forgeable, and invisible where GitHub's
own semantics key on identity (self-approval, CODEOWNERS, bypass actors). **Why:** the doctrine's
"one consumer, one token" applied one level up — the ruleset gate is only as strong as the set of
identities that can post its context. **Consequences:** one console mint per writing role (the
sanctioned manual class, `secrets.md` §Minting doctrine) + a `github-apps.yaml` row; the cutover
order matters (App live → `sentinel-git` Secret → argo wiring → pin → drop `statuses:write` from
the reviewer). ⚖ NOT decided here: coordinator identity is role × STACK (the one cross-repo
writer) — parked with the operator's platform-request / handoff experiments. Tracker: FU-236.

### ADR-131 — The management sentinel: a PR's `tofu plan` runs on the management box, behind an input allowlist, and only the verdict leaves (2026-09-13)

**Status:** Accepted (operator shape 2026-09-13; written this sitting). **Decision:** homelab PR
heads get a required **`management-sentinel`** commit status — the tofu lane's L1 (the plan IS the
rendered diff). The evaluation runs **on the management box**, the one seat that holds the state and
the credentials by design (FU-012), in an ephemeral worktree of the PR head, read-only (`plan`,
`--check`), and **two-stage**: stage 1 is sentinel-shaped — PR tree as data, rules from master — an
**input allowlist policy file** names what a PR may change inside a root before anything executes;
stage 2 plans with providers from master's lockfile out of a local mirror. The cluster's sentinel
workflow **pokes** (a payload-ignored doorbell — no credential into the box), a box timer is the
level backstop, and the box re-lists open heads itself. **Only the verdict leaves**: the status plus
a comment of changed addresses and counts under the `homelab-sentinel` identity (ADR-130); plan
output never does. Heads touching no box-held surface get their success from the in-cluster sentinel
run, so a box outage gates only what the box alone can judge. **Considered:** *plan in CI* — the
runner is the semi-trusted plane and runs the PR's own workflow code (iac-lane §L0b); *plan in the
iac-sentinel workflow* — puts state + creds inside the cone the box exists to escape (tofu-state.md
cone table); *static analysis only, no plan* — catches nothing the reviewer cannot read, and misses
plausible-HCL-wrong-effect; *plan without an allowlist* — the sentinel runs BEFORE review on
worker-authored heads, so a head is hostile by assumption; *verdict via the cluster* — the box's
exit path is unbuilt and it has egress anyway. **Why:** unlike the iac-sentinel, `tofu plan`
EXECUTES PR-chosen provider binaries and data sources with the root's credentials, so "PR content is
never executed" cannot hold — the allowlist is what buys the tamper-proof property back. A plan is
read-only, so this precedes phase B and is not gated by FU-097's table (which rules who APPLIES).
**Consequences:** the box gets its first daily job and becomes a merge wait for root-touching PRs; the
allowlist joins the `policy/` codeowner class and is read from master, so it lands FIRST as its own
change (the exceptions ordering rule); the sentinel gets its own credential set, read-only where the
provider allows, and the App key sits in two stores (one identity, two seats); a compromised head
still reads the whole state — the residual the allowlist bounds, not removes. Design:
[`management-box.md`](management-box.md) §MB3. Tracker: FU-237.
**Amended 2026-09-16 (operator):** a stage-1 refusal stays a hard `failure` — no author-based
relaxation (bot-vs-human considered, rejected as a second gate), no non-blocking verdict class. The
escape hatch the policy already named gets its mechanism instead: a human who has read the diff
orders the plan (`mgmt-human-plan`), the verdict posts marked as a human plan with the overridden
rules named, and a full human apply of master advances the apply loop's baseline. §MB3 "When the box refuses".
**Amended 2026-09-27 (operator, S9 #1988):** one RULE-shaped exception to the stage-1 deny — the
`provider-pin` shape (`admit_shapes` in the policy, `mgmt_provider_pin_shape`): a `.terraform.lock.hcl`
/ `versions.tf` diff that changes only version / constraint / hash lines with every provider source
unchanged is admitted and planned; the box downloads only from sources master already trusts, tofu
verifies the zip against the head's hash and the registry's signature, and a pin head whose plan is
NOT empty fails the context — the one thing a human reads. Six Renovate provider PRs planned +0 ~0 -0
under human orders on 2026-09-27; the human added nothing. Not an author-based relaxation (the diff
shape is judged, not who wrote it). The Renovate half — the terraform manager moving to the mechanical
`automerge` lane, roots the box does not plan (`foreign_roots`) excluded from the manager — is a
separate operator-direct edit of `.github/renovate-global.json` (`docs/renovate.md`).
**Amended 2026-10-04 (S9 #1988, the kubernetes 3 read on #2047):** a provider pin is in IAC-G09's
REVERSIBLE class only if its lockfile revert stays a revert after the box applies under it — so a
pin head must also keep every stored schema/identity version (PR#2205), and the "plan empty" rule
reads RELATIVE to master's own pending plan (a pin adds nothing to it), which is what lets the
`tofu-provider-revert` chain's revert merge while master is refused on the errored apply. The chain
reverts on `MgmtApplyErroredOnNewProvider` (PR#2206) — a correlation, by design: the revert is the
safe, cheap probe. Arming provider MAJORS waits for its drill. §MB3.
**Amended 2026-10-04 (operator, the #2191 read):** a second rule-shaped plan exception beside
"master's own pending plan" — the **default backfill** (`admit_plan_shapes` in the policy,
`mgmt_plan_default_backfill`): the changes a pin adds are in-place updates whose only differences
are null→value attributes under an object, nothing known-after-apply, no replace — what a provider
that adds an attribute with a static default plans against existing state. cloudflare 5.26.0's
`include_shadow_metadata` did exactly that on six dns records and its changelog never mentioned it:
the plan, not the release notes, is the evidence, and this shape is read deterministically rather
than by a reviewer (the supply-chain-gate rule, ADR-143's spirit). Attribute names reach the
comment, never values. Considered: routing every non-empty pin plan to the migration lens — kept as
the fallback for what this shape does not admit, not built yet. Majors armed the same day (ADR-141).

### ADR-132 — The management box reconciles master: the ArgoCD model for tofu AND metal (end state, 2026-09-16)

**Status:** Accepted as the end state (operator, 2026-09-16); mechanism spike-gated. **Decision:** master is
the desired state for the tofu roots and for the metal fleet's *install* (schematic, disk layout, role), and
the management box is the controller: it DIFFS declared vs live per node (install-time included — the class
`tofu plan` cannot see, nx-01 2026-09-16), renders that impact on the PR before merge, and SYNCS nodes
declared `reconcile: auto` one at a time (WIP 1, a fleet floor, one attempt then parked with an alert). The
protections live before merge (sentinel, reviewer, codeowner); operation state — windows, PXE flags — is the
controller's and is never a commit. A human-ordered verb over ssh is the canary of the path, not the design.
**Considered:** the human-ordered verb as the end state (rejected: the seat stays the applier); Flux
tofu-controller / Burrito in the cluster (state + creds inside the cone FU-012 emptied); Atlantis on the box
(imports the mechanism the DIY ruling wanted understood); hand-rolled forever (today's ceiling: every behaviour
is another fail-closed bash loop). **Why:** a merged change that deploys nothing is the deploy-paths gap
(FU-051/FU-097); the sentinel's plan is blind to install drift by construction. **Consequences:** the diff belt
first (FU-235); the impact line in the sentinel verdict; `reconcile:` per node in `machines/machines.yaml`
(control planes, hypervisors, router: `manual` until ADR-133's CPs and a CARP pair exist); transient PXE flags
leave git (FU-244); the controller substrate — a single-node k3s on the box as a Nix closure — is decided by
the spike (FU-242), not here; BMC duty splits reconciler (lifecycle, `reconcile: auto` nodes only) / human
(hypervisor + recovery) on one inventory; the box's second NIC is the management-network bridge (ADR-013 to
amend when the BMCs move). Design: [`management-box.md`](management-box.md) §MB4.

### ADR-133 — Three control planes before router HA: a Talos shared VIP endpoint, one CP per chassis (2026-09-16)

**Status:** Accepted (operator); executes AFTER the box program of ADR-132. **Decision:** promote to three
control planes — `cp-01` (pve VM), one laptop (`wk-metal-03`), one VM on `nx-02` — behind a **Talos shared L2
VIP** as `cluster_endpoint`; the single OPNsense stays; the CARP pair and Proxmox HA remain the ROADMAP's later
layers. Order: VIP on cp-01 first (a runtime machine-config apply, no pve maintenance); the laptop reinstalled
to maintenance; the VM created; both joins back to back — **never rest at two etcd members**. nx-02 is not
CP-production-ready until its drives are in. **Considered:** a HAProxy VIP on the router (with one OPNsense it
makes the API — and the recovery path — depend on the router; the L2 VIP keeps kubectl alive with the router
down); CARP first (rewrites every service VIP + both BGP peers — the riskier move, and safer AFTER three CPs);
both Nutanix nodes as CPs (one backplane, one PSU pair); waiting for the laptop's RAM (8 GB carries a
workload-free CP; the two hypervisors resize in minutes). **Why:** cp-01 dying and pve maintenance taking the
API with it are the failures that hurt most; the Nutanix twin pays the ride-pool bill the ROADMAP charged the
promotion. **Consequences:** an ip-plan ruling for an L2 VIP address (`.2–.49` admits no NEW VIPs) — FU-243;
the CP placement rule (one per chassis; never nx-01 while nx-02 hosts one) into `machines/generate.py`;
`wk-metal-03` leaves the ephemeral tier (kata pool unchanged — it never carried the label, FU-235); external
kubectl pins to the VIP owner while KubePrism spreads in-cluster API load — verify it is on; ROADMAP §HA
re-phased. Tracker: FU-243.
**The endpoint step is superseded by [ADR-136](#adr-136--freeze-the-serviceaccount-issuer-in-git-the-api-endpoint-then-moves-freely-2026-09-20)**
(2026-09-20): the cutover as ordered here 401s every ServiceAccount token — freeze the issuer first, flip last.
**Amended 2026-09-20 (operator):** the laptop CP is **`wk-metal-02`** (X250), not `wk-metal-03`. Why: its 128 GB
SSD is the fleet's tightest ride disk (two resident 10 GB corpus image volumes put it over the 60 % imageGC
ceiling — homelab#1807) and ample for a workload-free CP, while `wk-metal-03`'s 256 GB stays a ride node. Either
laptop costs the kata pool one node (live pool is 4 — the "unchanged" above was the FU-235 drift talking). What
moves OFF `wk-metal-02` before its reinstall: the large-ARC-runner preference (`arc-runners-large.yaml` — to
`wk-metal-03`, the other laptop with no Garage zone), the legacy `ephemeral_tier` label set + Forgejo runner
(`tofu/forgejo-runner.tf`), and the `arc` flag lands on `wk-metal-03`. etcd fsync latency on its SanDisk SATA
SSD is unmeasured — measure before the join.

### ADR-134 — The stack owns its definition of done: `merged-closeout` reads `<mainRepo>/.agents/closeout.md` (2026-09-20)

**Status:** Accepted (operator, via the oracle handoff). **Decision:** the `merged-closeout` play reads
`<mainRepo>/.agents/closeout.md` when present and applies it as the stack's definition of done — location is the
whole contract, content is stack policy (the `.agents/review.md` / `<class>.yaml` / `probe.md` shape). It is read
from the coordinator pod's **default-branch clone only** (merged, codeowner-gated text) and it **tightens only**:
it may say what verifies an item, hold an issue open, name a label for the flip; breakers, harvest rules and
rule #6 outrank it. Platform-side regardless of the file: **a live / post-deploy acceptance item is never satisfied
from a PR-local reproduction** — it waits, the issue stays OPEN at `agent/done` (a quiet scan state: every C6
candidate set requires a non-terminal label), and the closing comment names it. **Considered:** a platform
hold-label constant (one stack's word in the platform); a claim knob (`closeout.holdLabel` — a schema field per
policy nuance, and the XRD cannot carry "which paths are corpus-side"); nothing, i.e. prose judgment per session
(oracle-fleet#637 vs #644: same fix class, 16 minutes apart, opposite outcomes). **Why:** the brief already
hard-codes one per-repo-class definition of done (`-iac` = reconciled-and-healthy, IAC-G03); the next is the
same kind of rule with stack content — policy = stack, mechanism = platform (ADR-085). **Consequences:** the
play layer is unreplayed by design, so the guard is the two IL-T09 brief anchors; the coordinator holds no stack
MCP, so "verify live" mostly resolves to "leave open" until a stack closes by its own release machinery
(oracle-fleet#655); the `-iac` paragraph stays in the brief (it is platform-universal, not one stack's).

### ADR-135 — `fixer.imageVolumes`: a ride mounts the stack's published data read-only, digest-pinned and probed (2026-09-20)

**Status:** Accepted (operator: "if the canary comes back good, implement it"; canary + numbers on homelab#1807).
**Decision:** the FU-096 devbox-cache mount becomes a claim knob — `repos[].fixer.imageVolumes[] {name, reference,
mountPath}` — read by the LAUNCHER off the claim (the `fixer.docker` read; the Composition renders only the loop
CNP's registry-host leg). Three fences, enforced in the XRD pattern AND again in the launcher: references are
**digest-pinned** and **allow-listed** (`registry.teststuff.net/…`, `ghcr.io/teststuffstash/…`); `mountPath` lives
under `/corpus|/data|/mnt`; and **probe-then-mount** — a manifest not anonymously served degrades loudly to an
unmounted ride whose env card says so. Always-mount when declared (no per-issue switch). Worker rides only in v1.
**Considered:** a Datasette/SQL door via `egress.ownServices` (answers counting, never "run my branch against the
real database"); a Longhorn ROX PVC (crosses the ride's namespace boundary; 10 GB of rebuildable data on replicated
storage); opt-in per issue (argued from a 24-min cold pull that was the seat host's wifi — wired nodes pull at
87–110 MB/s, 3m21s cold for 10.5 GB); tags instead of digests (a moving mount under a running fleet, and
`pullPolicy: Always` registry traffic per ride). **Why:** oracle-fleet#658 shipped a ranking fix proven on a 2-row
fixture that fails at 17 M rows — nothing in a ride's reach had the real corpus. **Consequences:** node disk carries
two resident versions around a roll under the 60/50 imageGC — the reason `wk-metal-02` (126 GB) leaves the ride
pool (ADR-133 amendment) and `wk-03` wants a resize; N nodes pulling a fresh digest hairpin through the router's
HAProxy — stagger if it ever shows; a refused entry's text is prompt input and is sanitised before it reaches a
log or a card; loop-home pods (reviewer/coordinator) are the next step, not this one.

### ADR-136 — Freeze the ServiceAccount issuer in git; the API endpoint then moves freely (2026-09-20)

**Status:** Accepted (operator); rehearsed on a disposable lab control plane before the live apply.
**Decision:** `cluster.apiServer.extraArgs` pins `service-account-issuer` AND `api-audiences` to their
CURRENT value (`https://192.168.2.51:6443`) on every control plane, so Talos stops deriving them from
`cluster_endpoint` — after which ADR-133's cutover to the VIP is token-neutral. Order: **pin → the two
joins → the endpoint flip at three members**, each in a declared window. **Considered:** a *dual-issuer
transition* (kube-apiserver accepts `--service-account-issuer` repeated, but Talos `extraArgs` is a string
map — a list is rejected outright, probed live 2026-09-20 — and the flag is a repeatable array upstream, so
a comma-joined value reads as ONE issuer: not expressible); a *planned token rotation* (the 09-20 outage on
purpose — every existing token 401s and recovery is recreating every pod holding one — bought for a
cosmetically coherent string); *flipping at a cluster rebuild* (correct, indefinite); *pointing only the
kubeconfig at the VIP* (FU-259's divergence: clients on an endpoint the cluster does not declare).
**Why:** nothing here consumes the issuer — zero `kubernetes.io/service-account-token` Secrets, no
OIDC/JWKS/custom-audience consumer, in-cluster API traffic already rides KubePrism — so only its STABILITY
had value. Freezing also de-fuses `first_cp_key = sort(keys(local.controlplane))[0]`: a VM control plane
named before `cp-01` would otherwise move the issuer, reproducing the outage as a side effect of adding a
control plane. **Consequences:** the issuer names `.51` for this cluster's lifetime — changing it later
needs a rebuild or a planned rotation; the pin costs one apiserver restart on cp-01 (fallout: FU-258,
FU-260), while the endpoint flip afterwards restarts nothing (measured in the lab); client configs
re-render after the flip (FU-259). Mechanism + evidence: [`controlplane-ha.md`](controlplane-ha.md).
Tracker: FU-243.

### ADR-137 — Control planes are role-named `cp-NN`; workers keep ad-hoc names (2026-09-21)

**Status:** Accepted (operator, 2026-09-21). **Decision:** a **control plane** carries a role name,
`cp-NN`, with a single fleet-wide index and no chassis class in it — VM or metal, `cp-01`, `cp-02`,
`cp-03`, … **Workers keep whatever name fits** (`wk-01`, `hp-01`, `m70s`, `wk-metal-03`, `nx-01`):
ad-hoc, as they already are. Role is read from `machines/machines.yaml` and the node labels; for a
worker the name promises nothing. **Considered:** *chassis-naming everything* (names are pinned at
install, roles churn — but it hides the one role worth spotting instantly); *role-prefixing workers
too* (a tier move then costs a wipe-and-reinstall, and this fleet moves tiers monthly — wk-02 left
Longhorn, wk-metal-01 left kata, wk-metal-03 took `arc`, all in September); *ruling the name opaque
and renaming nothing* (cheapest, but leaves a control plane reading `wk-` in etcd membership, BGP
peer lists, alert labels and every incident timeline). **Why:** control-plane identity is read under
pressure and by machines — `etcdctl member list`, `kubectl get nodes -l node-role…/control-plane`,
BGP neighbours, the recovery recipes — while worker names are read at leisure; the naming rule
should buy precision exactly where it is scarce and cost nothing where it is not (operator: "control
plane names are more important than the worker tier"). **Consequences:** `wk-metal-02` is misnamed
and becomes **`cp-03`** — at its NEXT reinstall for any other reason, never as its own outage, since
the hostname is pinned at install (`HostnameConfig`, provider #296) and changing it on a running
node ghosts it and drops etcd to two members (FU-262 carries the checklist); the CP index is
fleet-wide, so the next control plane is `cp-04` whether it is a VM or a laptop; nothing else
renames. Tracker: FU-262.

### ADR-138 — A VM's disk image is a birth seed; the running substrate is `install.image`, moved in place (2026-09-21)

**Status:** Accepted (operator, 2026-09-21 — "POC both changes together"), landing behind
[FU-235](follow-ups.md)'s declared-vs-live diff. **Decision:** `disk.file_id` on the Proxmox VMs
carries `ignore_changes`, so it means only *what a NEW VM boots the first time*; the version a node
actually runs is declared by `machine.install.image` (now set for VMs too, FU-253) and moved by
`node-maintenance.sh upgrade` / `cp-upgrade` **in place**, exactly as metal already works.
**Considered:** *accept the recreate* — the pure cattle reading, and what the declaration used to
force: two control-plane VMs destroyed and rebuilt to change a patch version, with etcd member
churn, `-exclude`-shaped applies and the FU-248 landmine in the way; *a per-VM `seed_version`
knob* — keeps `plan` honest with no `ignore_changes`, at the price of a second version field per VM
that rots the first time someone forgets it (the `pin_hostname` failure mode); *status quo* —
upgrade in place and let the declaration lie, which is what FU-254 says nothing detects. **Why:**
the attribute was asked to mean two things at once. It is a *creation* input the provider treats as
a *live* one, so the model disagreed with [ADR-014](#adr-014--talos-upgrades-a-nocloud-vm-needs-the-nocloud-installer-amended-2026-09-18--the-hazard-is-the-image-not-the-vm)
as amended — which says a nocloud VM upgrades in place given a platform-, schematic- and
version-correct installer, proven on a disposable nx-02 VM 2026-09-19. One upgrade model for the
whole fleet is also one less thing to get wrong at 2 a.m. **Consequences:** `plan` stops seeing a
SCHEMATIC change on a live VM (both axes live in that one string) — the detector is
`mgmt_node_drift{axis="schematic"}`, which is why the diff landed first; a deliberate rebuild is a
planned `-replace` read before it runs; ADR-014's "extension changes are `tofu apply -replace`"
consequence is superseded for VMs. Tracker: FU-263, FU-253.

### ADR-139 — The egress proxy's shape: the git broker leaves, the gateway becomes its own project, HA waits for a measured store (2026-09-21)

**Status:** Accepted (operator, 2026-09-21 — after oracle-fleet#679-r2 died cloning mid-roll).
Amends [ADR-096](#adr-096--the-egress-proxy-becomes-the-modelbilling-router-fu-095-decision-api--budgeter)'s
single-replica consequence. **Decision:** three steps, in order. **(1)** The git credential broker
(`/git-token`, `/loop-git-token`) leaves `openrouter-proxy` for its own stateless Deployment, ≥2
replicas, with the Secret-read RBAC it needs — the LLM path loses that grant. **(2)** FU-127's
structured `{rail, harness, model, routing}` claim form lands before any repo split, so
`model_id.py` stops being shared code. **(3)** The rest — the LLM rails plus the ADR-096 router —
becomes its own image-producing repo named **`agent-gateway`** (services are named by role,
exporters by the system they read), deployed by pinned image so the FU-044 revert class covers it;
`model-classes.json` stays homelab config, mounted; a compat Service keeps
`openrouter-proxy.agent-egress` resolving until consumers move. It stays single-replica on SQLite.
**Deferred, not decided — gateway HA** (FU-271): in-process limiters double every cap at 2
replicas, so a session store plus a durable store are picked after a per-request measurement.
**Considered:** splitting the LLM passthrough from the router (every request meters into router
state — 21 Go-usage call sites — so a split is a hop plus distributed state per call); CNPG and 2
replicas now (unmeasured on the hot path; the limiters make 2 replicas wrong regardless);
extracting before FU-127 (a byte-identical `model_id.py` in two repos trades one coupling for
two); status quo. **Why:** the broker is the failure that bit — stateless, 3 of
the proxy's 57 commits since June, yet down ~30 s on every roll, and a ride cloning in that window
gets an empty password. And the coupling is low: 30 of 44 proxy-code commits touched nothing else,
most co-changes are additive, so extraction costs a second PR on ~1 change in 4 and buys rolls
decoupled from homelab merges (the 09-21 roll was a comment edit), the revert class, and backend
freedom — measurement: [change-hotspots §2026-09-21](spikes/change-hotspots.md).
**Consequences:** agent-runtime#144's broker retry stays as defense in depth; the renames sit in
the glossary's pending list. Tracker: FU-269 (broker), FU-127 (structured ids), FU-270 (gateway
project), FU-271 (HA measurement).
**Amended 2026-12-13 ([ADR-175](#adr-175--the-gateways-store-moves-to-postgres-it-runs-two-replicas-2026-12-13)):** the store moves to Postgres and the gateway runs two replicas — the HA step deferred above.
**Amended 2026-10-16 (P2 ruling, [context-and-autonomy.md](spikes/context-and-autonomy.md) §plan):** step
(3) executed as an in-monorepo island (`gateway/`, own build/specs/tests, image CI in this repo —
homelab#2606), not a separate repo, and in PARALLEL to the untouched proxy rather than as a move; the
"blocked on FU-127/FU-269" ordering fell away with it (nothing left the repo).

### ADR-140 — A service's "may I lose a member now" lives in its own PodDisruptionBudget; maintenance verbs stay generic (2026-09-22)

**Status:** Accepted (operator, 2026-09-22). Narrows how [ADR-132](#adr-132--the-management-box-reconciles-master-the-argocd-model-for-tofu-and-metal-end-state-2026-09-16)'s
fleet floor is enforced. **Decision:** when a service must not lose a member right now, it says
so in its PodDisruptionBudget, driven by a signal the service owns. The node-maintenance verbs
only drain (PDB-respecting). They refuse up front when a budget spanning several nodes is already
at 0, and they turn a drain that does not complete into a refusal (exit 2, uncordoned, retried),
never a park. The first instance is Garage: a recording rule `garage:disruption_allowed` (cluster
healthy AND resync backlog ≤ 1000, 10-minute hysteresis) is copied onto the `garage` PDB by a
per-minute CronJob, fail closed. **Considered:** the gate inside `node-maintenance.sh` (#1880; the
script learns every service's internals, and only this script's drains are protected); a
backlog-aware readiness probe (after a rejoin all three peers carry backlogs at once, which would
have emptied the S3 Service); a static `maxUnavailable: 1` (pod-Ready is connectivity, the same
blind spot `cluster_healthy` has). **Why:** the 2026-09-22 rollout took a second zone down on a
4.5–6.2k-block resync backlog while every generic check was green. The knowledge of when that is
safe belongs to the service, and a PDB is the one place every drain already reads.
**Consequences:** fail closed needs an override. It is an expiring PDB annotation, or
`kubectl drain --disable-eviction` for a single drain. There are two belts (closed 2h, open
against the signal). Design and override: [garage.md §Voluntary disruption](garage.md#voluntary-disruption--may-a-zone-go-now-2026-09-22).
**Amended 2026-09-28 (operator, the #2037 class):** the PDB is also the third leg of the shape a
platform Deployment needs before Renovate may ARM its image bumps. A **stateless** platform
Deployment (the forgejo runner first: registration is per pod, the volumes are emptyDirs) carries
`replicas = 2`, a `RollingUpdate` with `max_unavailable = 0` / `max_surge = 1`, and a PDB with
`minAvailable = 1`; a bump is then a readiness-gated roll the management box applies unattended,
and the lane may arm it once the class row on #1988 is complete (a rollout-stuck detector proven
by a bad-tag drill in a window, the tofu image-line shape in the deploy-revert lane's reversible
predicate, an alert-driven trigger). An **RWO singleton** (Home Assistant, UniFi, its Mongo —
`Recreate` by necessity, one PVC) never gets this shape: its image bumps stay on the human lane
or take their restart inside a [declared window](glossary.md) (the responder term). Considered:
arming the singleton bumps too with the roll as the only gate (rejected — a `Recreate` roll IS the
outage, and a bad tag on Home Assistant has no second replica to hide behind); keeping the runner
at one replica and accepting the blip (rejected — the operator's cost function is minutes, and a
parked bump costs a read each time). Live: `tofu/forgejo-runner.tf`,
`policy/mgmt/plan-input.yaml` `apply_addresses.main` (`kubernetes_pod_disruption_budget_v1.*`).

### ADR-141 — GitHub Actions majors merge on their own: blast class picks the lane, semver picks the lens, the revert chain is the second gate (2026-09-27)

**Decision:** a Renovate major on the `github-actions` manager is ARMED at creation
(`.github/renovate-global.json`, the rule after the major catch-all) and keeps `major`: the review
reflex reviews armed non-`automerge` PRs, so the reviewer's migration lens (upstream notes, known
issues, runner compatibility) is the merge gate — its APPROVED satisfies the one-review rule as a
distinct identity — and CI on the bumped head is the runner-compat proof (a `pull_request` workflow
runs the PR's own file). Workflows CI cannot exercise (push-only: `build-image`, deploy jobs) are
gated AFTER the merge by the FU-1990 chain (`deploy-revert-argo.yaml`): `GithubWorkflowRunFailed`
on master → the pin-only merge is reverted as an `automerge`+`dependencies` PR (labels landed in
PR#2002 — before it the revert PR sat BLOCKED on the one-review rule) the renovate-approve reflex
approves; the revert body names the reverted versions on a `reverted-pins:` line, and
`scripts/pin-only-lint.sh` check (e), inside every platform repo's required `ci`, refuses an added
SHA named there for 30 days — so the re-proposed version stays red until Renovate moves it to a newer
release (a reflex close could never fire on a lens-reviewed PR, which carries no `automerge` label).
Actions bumps are grouped per repo per wave and ride `rebaseWhen: behind-base-branch` (Renovate keeps
and re-extracts its own branch; the updater leaves untouched Renovate PRs alone). CODEOWNERS un-owns
`/.github/workflows/`
per repo only once `pin-only-lint`'s third shape runs in that repo's required `ci` (ADR-100's
owner→rule replacement) and the rollback drill has passed. **Considered:** keep majors human-gated
(rejected — the operator's time is the cost function, and 13 Actions majors sat parked across the
platform repos with nothing a human could add to green CI); drop `major` from Actions majors and
ride the mechanical `automerge` lane (rejected — that skips the lens; semver still says "major");
a separate reviewer role for majors (rejected — roles.md 10:1, the lens lives on the existing
reviewer). **Consequences:** "no PR is ever both armed and `major`" is replaced by "the arm, never
the label, decides the owner" (`coordinator-scan.sh` keys on `autoMergeRequest == null`, the reflex
on the arm); the reviewer prompt is lane-aware; runtime-in-prod and substrate majors stay un-armed
until their rows are complete (#1988); a bad Actions major costs one failed master run + one revert,
never operator minutes. Stint S9 (homelab#1985), originals #1988/#1990; docs: `docs/renovate.md`
§"The automerge vs review split", `docs/designs/fu-1990-workflow-pin-revert.md`.
**Amended 2026-09-27 (operator, same day):** majors ungrouped, non-majors grouped — and a GitHub
Actions major is NOT a "major major" until evidence says so: every lens review of an Actions major
this week (agent-coordinator#14, allure-behavior-snippets#18–#21) found only N/A. So Actions bumps of
EVERY type ride the grouped mechanical lane (`automerge` label, the reflex approves, CI + the
FU-1990 revert chain are the gate and the evidence collector); a dependency GRADUATES to an
ungrouped, `major`-labelled, lens-reviewed PR the first time it produces evidence a human should
care — a merged `revert-wf-*` PR naming it, a red major PR, or a review asking for an in-PR
adaptation or filing a follow-up — one `matchPackageNames` line in `.github/renovate-global.json`
(operator-direct). Grouping is a trade-off taken only where nothing is reasoned about: a grouped
revert is coarse (one bad pin holds N good ones red) and a grouped lens ride has no partial
verdict, which is why graduated majors are one PR per dependency. The drill (agent-coordinator#20
→ revert #21, 2026-09-27) proved the lane and found two chain defects on the way (PR#2005 the token
mint, PR#2006 the candidate query).
**Amended 2026-09-28 (operator: "until it automerges without a human and rolls back if there is a
problem" — the #2037 class):** blast class picks the lane for the terraform docker-image class
too. An image tag Renovate's terraform manager rewrites on a `kubernetes_deployment` in `tofu/`
is ARMED at every update type: non-majors on the terraform `automerge` rule, majors armed and
keeping `major` (the lens reviews, its APPROVED completes the merge — the Actions pattern). The
second gate is the `tofu-image-revert` chain (`docs/designs/fu-1990-workflow-pin-revert.md`
Part 3): `KubeDeploymentRolloutStuck` on the rolled Deployment → the image-line-only merge that
declares it is reverted as an `automerge`+`dependencies` PR, `reverted-images:` recorded,
`pin-only-lint` check (f) refuses the re-proposal for 30 days, the box applies the revert.
Precondition per Deployment: the ADR-140 shape (2 replicas, zero-unavailable rollout, PDB), so
the old pods serve throughout a stuck roll; an RWO singleton never enters this lane. Considered:
a human read of every image bump (rejected — the operator's time; #2037 sat a day for a tag
change); reverting on `KubePodCrashLooping` too (rejected for now — a crash loop inside a
readiness-gated roll IS a stuck rollout, one detector is enough until evidence says otherwise).
**Amended 2026-10-04 (operator, S9 #1988):** terraform PROVIDER majors are ARMED the same way
(`major` kept, no `automerge` label, the lens's APPROVED completes the merge) — the gate (ADR-131 as
amended 2026-10-04: empty plan relative to master's own pending plan, no stored schema/identity
version raised), the detector (`MgmtApplyErroredOnNewProvider`) and the `tofu-provider-revert`
chain were all built and drilled first (#2205/#2206/#2207, drill #2209). A non-empty or errored plan
stays red and never auto-merges, so the in-PR-adaptation class (#2046) keeps its human by
construction. Residual, accepted: a bump that plans empty, applies clean and is still wrong later —
the lens's upstream read is the only defence, as for Actions and Deployment images.
**Amended 2026-10-06 (operator, second-jail read of #2260 — gap register G17):** the weekly `devbox-update`
lock-bump gate (`scripts/devbox-update.sh`) flagged only the leading integer, so a same-major DOWNGRADE
(openssl 3.6.0 → 3.5.8: nixpkgs re-pointed the default alias to the 3.5 LTS, NixOS/nixpkgs#564262) and
compatibility-line moves (python3 3.12 → 3.14, opentofu 1.12 → 1.13) rode the mechanical bump unread. The
gate learns both (a numeric-tuple downgrade check + a per-package `major.minor` list) and writes them as a
SECOND body section; **the PR stays armed — the ruling is "rely on the lens"**, whose lock-bump read covers
the whole move list, not the flagged tool. Un-arming is earned per class exactly as for Actions majors
above: the first time the lens finds a downgrade or line move that mattered, that class joins the `major`
gate. Same read, a Renovate semantic now written down: a GROUPED branch arms only when EVERY member has
`automerge: true` (labels are the union) — every version-set rule must give every member its lane (G15:
#2295 was born un-armed; #2335 fixed the two groups; `devbox run renovate-lane-lint` runs Renovate itself
over the checkout and asserts one lane per computed branch before a config change lands).
**Amended 2026-10-06, later (operator): PACKAGING-ONLY chart majors merge on the lens alone.** A chart major
whose embedded app version does not move (kube-prometheus-stack 89 and 90 both shipped prometheus-operator
v0.93.1; the chart cuts a major per subchart major or default change) is a `major` by semver only. When the
lens's verdict states the appVersion delta from the chart index (the ADR-149 (5) read) as UNCHANGED, the
major handoff ARMS the PR instead of parking it `major/awaiting-human`, and the lens's APPROVED completes
the merge — the terraform-provider-major shape. An appVersion that moves keeps the human lane until the
chart has a lease (ADR-150) or a receiver (ADR-149). Mechanism: a structured verdict line the handoff
reads, never a label a human sets; build = stint S9.

### ADR-142 — Trial: `scripts/` leaves the codeowner gate and the worker deny set; the reviewer's gate-change lens is the gate (2026-09-28)
**Status:** Accepted as a TRIAL (operator, 2026-09-28: "remove codeowner from scripts and all the
worker gates, I can always revert"); re-read **2026-10-05** (a week) and **2026-10-28** (a month).
**Decision:** `scripts/**` is un-owned in CODEOWNERS and leaves every worker gate — except
`mgmt/scripts/**` and the three box-executed verbs
(`scripts/{node-maintenance,maintenance-window,controlplane-upgrade}.sh`): the management box runs
them from master and stays out of the trial. In their place: the **gate-change lens**
(`agents/lenses/gate-change.md`, BLOCKING, selected on any `scripts/` diff in a repo whose default
branch carries the report script) and the **gate-drift report** (`scripts/gate-drift.sh`, a
non-failing `ci` step run from the BASE commit): (A) master's version of each changed gate × the
PR's content, (B) master's version of each changed test × the PR's scripts, each beside the PR's own
run. **Considered:** keep the gate (143 of 146 `scripts/` commits in a month were seat-authored: the
author read itself under the sole-codeowner waiver); un-own without a replacement (ADR-100's
doctrine forbids it); run gates from the base ref as the enforced gate (rejected for now — a PR that
changes a rule could never pass its own new rule; kept as the report's evidence instead). **Why:**
ADR-100 un-gates only by owner→rule replacement; the self-gating hazard is what the rule must cover,
and the report replays exactly the edit the PR could hide behind. **Consequences:** drills (seat
subagents, issue says one thing, PR does another) against a throwaway `goal/**` base before trusting
it; the re-reads count gate-change PRs, lens verdicts, DIFFERS lines and any weakened gate found
after merge. Revert = restore `/scripts/` in CODEOWNERS + `scripts/` in GOVERNANCE (the ❌ table rows
follow). Tracker: FU-293; lane table: [`agents/iac-lane.md`](agents/iac-lane.md) §The platform lane.

### ADR-143 — Third-party JS runs with no permissions; a lockfile's intake is judged statically before anything runs (2026-09-29)
**Status:** Accepted (operator, 2026-09-29: "only structural fixes … a vulnerability analyzer should find these").
**Decision:** (1) `scripts/mermaid-lint` leaves npm: the parser runs under **Deno with zero
permissions** (`deno run --frozen`, markdown piped on stdin by the shell wrapper — no env, fs, net,
subprocess, FFI), deps in `deno.json` + `deno.lock` with `minimumDependencyAge: P7D`; Renovate's
`deno` manager proposes. (2) **`lock-intake-lint`** (`scripts/lock-intake-lint.py`, `ci`, PR-only):
the (package, version) pairs a PR's lockfile diff adds — transitive included — fail on an OSV
record (incl. `MAL-`), a publish time under 7 days, or install-time code; fail-closed on unknown
lockfile types and unreachable sources. (3) A red intake **waits for upstream** — never a local
pin/override. **Considered:** keep npm + an `overrides` pin (#2032's fix — rots, and the finding
depended on an LLM reviewer noticing); pnpm (install-script allowlist + resolver age, but runtime
code still sees everything); a compose sidecar for the jail (sub-agent clones, no socket-free
trigger); nixpkgs `mermaid-cli` (Chromium, full access); Rust/Go reimplementations (no GitHub
parity; merman is alpha); a scheduled master scan (deferred: Dependabot / Dependency-Track + SBOM
are the org-wide candidates). **Why:** Renovate's `osvVulnerabilityAlerts` is direct-deps-only on the
base branch and its cooldown covers the bumped dep only — the lodash-es@4.17.23 intake under mermaid
12 was invisible to both; a Shai-Hulud-class package executes where credentials live (the jail,
CI's dind), so the defence must decide before execution and the executor must hold nothing.
**Consequences:** the linter runs anywhere (jail, CI, sub-agent clones) with no placement rules;
Renovate's mermaid 12 PR re-proposes on `deno.json` and stays red until upstream clears it (FU-294).

### ADR-144 — The CARP pair is built beside Big Data: two symmetric router VMs, each managed at its own LAN IP (2026-09-30)
**Status:** Accepted (operator, 2026-09-30: "bring forward CARP + pve box opnsense … temporarily 3
opnsense boxes — big data + 2 fallbacks"; "go with 4"; a 1 GbE x1 card for pve instead of Big Data's
4-port). **Decision:** (1) both router VMs — on nx-02 and on pve — are built NOW, beside the live
Big Data, which keeps `.1` until the cutover window; CARP is learned on the pair with a trial VIP from
`192.168.3.0/24` (ADR-088) while nothing depends on it. (2) The nodes are symmetric: WAN + LAN only.
pve gains a single-port x1 NIC; Big Data's Intel card never moves. (3) Each node is managed at its
own LAN IP — **`192.168.2.70` (nx-02) and `192.168.2.71` (pve)**, ip-plan's servers band — which is
its `ansible_host` (one inventory host per node); `.1` is only ever a client address (the CARP VIP
from the cutover on). (4) Root is the routers' own wallet entry `opnsense-root-password`.
**Considered:** ROADMAP's sequence (nx-02 alone → Big Data dark → its card to pve → CARP: a
no-fallback gap, and CARP learned inside live windows); a temporary management NIC + LAN re-address
in the window; a tunnel into an isolated bridge (tooling, and every tool one typo from `.1` = prod);
a permanent management segment (nx-02 has no third port; the new switches are unmanaged); carrying
prod's root hash. **Why:** while Big Data serves, both nodes are experiments — the riskiest step
(every VIP and both BGP peers move) gets rehearsed without windows, and the move gains two fallbacks
instead of none; the per-node address is the end state's own, so nothing is re-addressed later.
**Consequences:** only the router holding `.1` may have a cabled WAN (every node spoofs `em0`'s MAC;
the bootstrap refuses carrier); an idle node must be inert on the LAN (no `.1`, DHCP off); pfsync
rides the LAN, unauthenticated (no third port) — accepted; nx-02 carries a standing VM beside the
drills. Design: [`router-move.md`](router-move.md); ROADMAP §HA step 2 amended.

### ADR-145 — The router cutover is two windows, and the first one already runs the pair's mechanisms: Kea DHCP, per-node BGP, `.1` as a CARP VIP (2026-10-01)
**Status:** Accepted (operator, 2026-10-01: "bite the bullet and try a switchover to nx-02"; "we do Kea
anyway on single node? So that once the single node is up I can then add the secondary and shut off
primary without anyone noticing"). **Decision:** (1) window 1 moves `.1` to the **nx-02 node alone** —
as a CARP VIP with one speaker, not a plain address; (2) that node serves DHCP from **Kea** (OPNsense
core, `memfile` leases — no database), HA off; dnsmasq DHCP retires (supersedes ADR-023's server);
(3) BGP is **per-node from window 1**: Cilium peers `.70`, FRR's router-id is the node's own address —
never the VIP; (4) window 2 adds pve as the BACKUP (Kea hot-standby HA on, Cilium peer `.71`), with
no client-visible change, and a primary stop then proves it. **Considered:** both nodes at once (Kea
HA + per-node BGP first exercised with real clients in the same window); dnsmasq on one node first,
Kea at the pair (a DHCP migration in the second window); a dnsmasq on/off toggle driven by CARP
state (the guest-side CARP hook was already rejected by the WAN-follows-master drill); peering the
standing nodes ahead of the window (contradicts the inert profile — the kill switch trips on a
BGP SYN-ACK). **Why:** the inert drills proved the pair's machinery but cannot prove the service
layer; a single-node switchover is the next real evidence, and doing it in the end-state shape
makes the second node purely additive. Kea HA is API-complete (verified 2026-10-01 against core
26.7.5: peers, `this_server_name`, control agent, subnets, reservations). **Consequences:** nx-02 is
MASTER (advskew 0) and pve joins at 100 — the inventory's skews swap; lease sync is plaintext HTTP
on `:8001` between the nodes' own LAN IPs (like pfsync — accepted); `CiliumBGPAllSessionsDown`
becomes per-peer. Plan: [`router-move.md`](router-move.md) §The two windows; ROADMAP §HA step 2 amended.

### ADR-146 — Every stack runs its own retro; it escalates platform faults as ADR-119 filings; the platform retro stops deep-diving stack repos (2026-10-02, accepted 2026-10-04)
**Status:** Accepted (operator, 2026-10-04, wording read on #2172). Mechanism:
[observability-and-retro.md](agents/observability-and-retro.md) §B2 "Stack series".
**Decision:** (1) EVERY stack runs its own retro by default — the same `retro-session` workflow with
`stack=<name>`, in the stack's fixer namespace on its own worker token, bundle scoped to the claim's
repos, its own weekly slot; the knob is an opt-out, and the guard's event floor is what makes
default-on safe. (2) Context = the platform brief template rendered for the stack + what the stack
repo gives every ride (CLAUDE.md, `.agents/`); a stack may replace the brief wholesale with its own
`.agents/retro.md` — only the placeholders and the report contract stay the platform's. The brief
asks for attribution with evidence (platform cause vs the stack's own; unseen-from-the-stack =
platform), nothing more prescriptive. (3) A platform cause is a finding targeting homelab with
`Origin:` = the stack item; filing is the acceptance act's — inert, dedup by the canonical check,
plus the cross-repo `blockedBy` edge; board intake, or INTO a covering platform Goal (ADR-122 (4)).
(4) The platform series keeps the fleet-wide population counters and narrows its deep-dive set to
the platform claim's repos.
**Considered:** two overlapping retros with a cross-dedup rule (a judge nobody can author); dedup at
a container checkpoint (rejected 2026-10-02); a platform-only retro (r4–r6 could not attribute;
"unreachable" was #2171); an attribution rubric and an enumerated signal list (both go stale).
**Why:** oracle-fleet#780 split 12 rounds into causes only the stack can see and three platform ones
(#2162, agent-runtime#162, #2168). **Consequences:** §B2 point 2 amended (escalate, never fix);
build = FU-058's next; #2167 is the duplicate-close gate defect; oracle first, hand-fired after
platform r7.
### ADR-147 — Every CNPG Cluster is backed up by default: the Barman Cloud plugin, wired at admission, one bucket per namespace (2026-10-03)
**Status:** Accepted (operator, 2026-10-03: "some backups by default for everybody makes sense…
I need something for the 'oops the Longhorn upgrade broke everything'"). **Decision:** (1) CNPG
backups ride the **Barman Cloud plugin** (CNPG-I) into the backup Garage outside Longhorn (FU-299's
target), with **cert-manager** installed only as the plugin's mTLS issuer; (2) a native
**MutatingAdmissionPolicy** wires every Cluster in a store-holding namespace to that namespace's
`ObjectStore` — the consumer declares nothing, `homelab.io/pg-backup: disabled` opts out; (3) **one
bucket + key per namespace**; (4) a daily platform CronJob takes a base backup of every Cluster and
FAILS on any uncovered one — the same job is `devbox run pg-backup-now`, the pre-upgrade restore point.
**Considered:** in-tree `barmanObjectStore` (spike-proven against Garage, but CNPG 1.29 warns it is
"completely removed in 1.30.0" — one minor away); Longhorn block backups of the CNPG volumes (2 MiB
amplification, ~full every day, crash-consistent, and two copies of every database); a backup line
in each consumer's manifest (stacks would have to opt in; the platform's three never were); one
shared bucket (any tenant's key would read Infisical's database); Kyverno for the mutation (a new
engine; the native API is v1 on Kubernetes 1.36). **Why:** physical base backups + WAL restore a
whole cluster in about a minute (spike: 200k rows, identical checksum, 62 s), consistent by
construction; the default reaches stack clusters without touching their repos. **Consequences:**
the namespace list lives in three places (policy, `store-<ns>.yaml`, the bucket list) — the job's
UNCOVERED verdict is the belt; a cluster restored by `recovery` is not auto-wired (its own name's WAL
is already in the store); retention `14d`, cadence daily, no knobs yet. **Amended same day (rollout):** a RUNNING cluster
is wired only by the explicit `pg-backup-wire` verb (an apply-time wire deadlocks the switchover,
~10 min write outage on two clusters), and backups target the primary (a standby backup was not
restorable). Mechanism + restore: [`postgres.md`](postgres.md) §Backups.

### ADR-148 — Every alert declares `triage: none|now|dig`; the responder narrows to `now`, a grouped deep dig takes the rest (2026-10-03)
**Status:** Accepted (operator, 2026-10-03, after the responder audit). **Decision:** (1) every alert
rule carries `triage: none|now|dig` (meanings: [`patterns/observability.md`](patterns/observability.md)
§3); ours and stacks' at the rule site, the stock kube-prometheus-stack rules through an
alert-relabel map (`kube-prometheus-stack-triage.yaml`, fill-if-empty), `prometheus-rules-lint`
holding both; (2) the per-fingerprint responder takes `triage="now"` only; (3) `dig` alerts go to a
scheduled, GROUPED deep dig (standing ≥ N h or recurring, not explained by an FU/issue/meta-state,
grouped by onset and host) whose output is a seat finding plus a PR only where the bot can merge.
**Considered:** re-enabling the #1733 responder (the replay: the 12/day budget binds either way, and
its sessions go to standing conditions it can only restate); severity as the filter (27 days: 13
critical episodes, ~2 useful, and the best real-time catch — the nx-01 kata handler — was a warning);
a per-alert static allow-list (value is per firing, not per name: AgentErrorFlagged was noise four
times and a real CI break once); per-group chart labels (the groups are mixed). **Why:** the audit's
three wins were all standing alerts the seat had seen for days, each needing 20–50 tool calls.
**Consequences:** the route, `meta-alert-crosscheck.sh` and `responder-behaviour-test` §routing move
together in the next step; the dig needs in-cluster Loki reads, which triggers `loki-tenancy.md`
§Tightening; stack responders inherit the label. Evidence: [`spikes/responder-week-audit.md`](spikes/responder-week-audit.md)
§2026-10-03. Tracked: FU-249.

### ADR-149 — argo-workflows chart majors merge on their own; the revert actor leaves Argo's cone (2026-10-05)
**Status:** Accepted (operator, 2026-10-05, after the seat's read of PR#2254). **Decision:** (1) argo-workflows
chart majors are ARMED the ADR-141 way — `major` kept, no `automerge` label, the lens's APPROVED completes
the merge — once the chain below has passed a drill; (2) the post-deploy verdict is `ArgoControllerSilent`
(agent-coordinator completes no workflow for 30 m, fails closed, `triage: now`, #2269); (3) the revert actor
is **`chart-revert`**, an in-cluster webhook receiver (a Deployment in `agent-coordinator`, fed by an
Alertmanager route) — NOT the `deploy-revert` Sensor, which runs ON Argo Workflows and dies with the
controller it would revert (the dependency-cone rule, `dependency-upgrades.md` §4); (4) pin-only = only
`targetRevision:` and comment lines of `argocd/platform/argo-workflows.yaml` changed; the revert PR's
`reverted-charts: <chart>@<version>` line is `pin-only-lint` check (h)'s 30-day refusal memory; (5) the
lens reads **appVersion from the chart index** — chart semver is not app semver: chart 1.0.24→1.1.1 (#2238,
`deps-review`, no lens) was the app major 4.0→4.1 and the trigger of the FU-304 apiserver kill, while #2254
(two lens rounds) moved the app 4.1.0→4.1.4. **Considered:** the management box as actor (rejected — no
PR-writing credential; an App widening is operator-only); a GitHub Actions workflow on ARC (rejected —
`schedule` lag 1–5 h without a webhook trigger); keeping the human merge (rejected — operator minutes:
#2254 sat 9 h for a comment rewrite); extending the Argo Sensor (rejected — inside its own cone). **Why:**
the change itself is a 2-s sync plus a CRD hook Job; the risk is a controller that runs but processes
nothing, which only a heartbeat sees and only an actor outside Argo can answer. **Consequences:** with
`crds.keep: true` a chart revert does not downgrade CRDs — safe while the app delta stays inside a minor,
so an app-major is the lens's CHANGES_REQUESTED, never an auto-merge; a CRD-carrying chart sync is a
control-plane memory event (FU-304, GOMEMLIMIT); the receiver is chart-agnostic but argo-workflows is its
only consumer until a second chart earns the same evidence. Design: [`designs/fu-1990-workflow-pin-revert.md`](designs/fu-1990-workflow-pin-revert.md)
§Part 4. Tracked: [`dependency-upgrades.md`](dependency-upgrades.md) §Last proven end to end (the `chart-revert` row).
**Amended 2026-10-06 (ADR-150):** the "management box as actor — rejected, no PR-writing credential" line is
REVERSED for one class: the box becomes the revert actor for ⚓ upgrade LEASES (commit-confirm on a
deadline), never for alerts — `homelab-sentinel` gains `contents: write` + `pull_requests: write` on homelab
only (the one operator click). `chart-revert` keeps argo-workflows; its `TARGETS` never gains
kube-prometheus-stack, the chart that is its own detector cone (ADR-150 (7)).

### ADR-150 — The upgrade lease: an upgrade whose cone holds its own detector is confirmed or reverted by the management box on a deadline (2026-10-06)
**Status:** Accepted (operator, 2026-10-06 — the second-jail read of the kube-prometheus-stack worked case,
[`dependency-upgrades.md`](dependency-upgrades.md) §Worked case; written into the doc the same day, #2340).
**Decision:** (1) an upgrade whose dependency cone contains the detector that would judge it
(kube-prometheus-stack IS Prometheus + Alertmanager; a node-by-node substrate rollout) is judged by
COMMIT-CONFIRM, never by an alert: the actor DECLARES the upgrade with a deadline, VERIFIES and DELETES the
declaration, and the management box REVERTS whatever is still declared past its deadline. (2) The record
is the **⚓ upgrade lease** (glossary): one per in-flight upgrade, a sibling of the `responder-window`
ConfigMap on the read path the apply loop already uses (FU-300); identity = subject (chart file or node
set) + commit sha + from/to version; ONE decisive field, `expected-end`; `started` is the record's own
`creationTimestamp`; `max-end` = `started` + a per-subject cap that renewals may never pass. (3) Arm = the
Application's **PreSync** hook creates the lease when the sync STARTS — the cluster's clock, so ArgoCD's
git-poll lag and the box's tick are outside the window; no sync, no lease, no revert. Confirm = the
**PostSync** hook runs the subject's REAL checks (for kube-prometheus-stack: Prometheus + Alertmanager
`/-/ready`, rule-evaluation failures at zero, `Watchdog` present in the Alertmanager API, operator Ready,
the CRDs' `operator.prometheus.io/version` equal to the operator image) and deletes the lease; ArgoCD
`Healthy` is not the check; the hook's image never depends on the component it verifies. A node-by-node
rollout renews `expected-end` per node, never past `max-end`. (4) The box's 5-min loop (the sentinel/apply
cadence) opens ONE pin-only revert PR per expired lease through the reflex lane — `automerge` +
`dependencies`, the `reverted-charts:` line for pin-only-lint's 30-day memory — never a direct push.
(5) Credential: `homelab-sentinel` gains `contents: write` + `pull_requests: write` on homelab only — the
ONE operator click, **approved by the operator 2026-10-06** (the FU-098 flow: the `docs/github-apps.yaml`
declaration PRs first, the click accepts it, `GithubAppPermissionDrift` confirms); ADR-149's "no PR-writing
credential" premise is reversed (amended there). (6) A
declared window HOLDS the apply loop and NEVER the lease timer: a confirmed upgrade must not revert after
a window closes, an unconfirmed one must revert whether or not a seat has one open; a window arms
nothing. (7) Scope: kube-prometheus-stack first; the shape is generic (any chart major, any node rollout);
`chart-revert` (ADR-149) stays for argo-workflows until evidence picks one actor.
**Considered:** a `Watchdog`-absence trigger at the chart-revert receiver (rejected — an absence read
cannot tell a bad bump from a full disk; a dead-man fires on every outage, and the box would then have to
diagnose); three annotations — started / expected-end / confirmed (rejected — `started` is the record's
own timestamp and "confirmed" is the deletion: one field decides); the box deriving the arm from its own
master read (rejected — the deadline must run on the cluster's sync clock, and a merge ArgoCD never syncs
must not revert; the box doc's standing rule that nothing in the cluster pushes to the box still holds —
the box READS the lease); a direct master push by the box (rejected — it bypasses the lane's checks).
**Why:** the box is outside every cluster cone and needs no understanding of what an upgrade is; an expired
lease has exactly one meaning, "not confirmed", which is what makes a dumb box safe. **Consequences:** the
box is a revert actor for leases only; a healthy roll that outlasts `expected-end` reverts — fix that
subject's deadline, never the box; the first chart to ride it waits on ADR-151 (its CRDs have no owner);
a lease revert never downgrades CRDs (ADR-149's consequence holds). Design + fields:
[`dependency-upgrades.md`](dependency-upgrades.md) §4 Rollout, §Worked case. Build: stint S9 (#1985).

### ADR-151 — The prometheus-operator CRDs get an owner: upstream's `prometheus-operator-crds` chart as its own Application, grouped with the stack chart (2026-10-06)
**Status:** Accepted by direction (operator, 2026-10-06 — "do the ADRs" after the worked-case read; the
2026-08-04 deferral of ArgoCD-managed CRDs in `argocd/platform/kube-prometheus-stack.yaml` is superseded
for this chart; reversible — a second Application with prune disabled). **Decision:** the ten
`monitoring.coreos.com` CRDs — installed ONCE by Helm on 2026-06-02 at operator v0.91.0, owned by nobody
since (`skipCrds: true`; Helm never upgrades `crds/`; no ArgoCD tracking id) — become a second ArgoCD
Application on upstream's `prometheus-operator-crds` chart (one chart major per operator minor: 29.0.0 =
v0.91.0, 32.0.1 = v0.94.1), `ServerSideApply=true` (the CRDs exceed the client-side annotation limit),
`Delete=false` + prune off on the CRDs so a prune can never take the cone down, a sync wave before the
stack chart; ONE Renovate group with the stack chart (the G11/G13 version-set shape) so chart and CRDs move
in one PR, asserted by `renovate-lane-lint`. The stack Application keeps `skipCrds: true`.
**Considered:** `skipCrds: false` on the stack chart (rejected — Helm's `crds/` is install-only, and Argo
would own the CRDs inside the Application whose prune the 2026-08-04 header warned about); leaving them
unmanaged (rejected — #2256 would run operator v0.94.1 against v0.91.0 CRDs, drift widening one operator
minor per chart major, which the lens read as "additive-only" without knowing that nobody applies them).
**Why:** a chart whose sibling artifact has no deploy edge cannot leave the human lane whatever its other
columns say — the register's class-level ✅ hid it (G16). **Consequences:** the first CRD sync is the
FU-304 control-plane memory event (GOMEMLIMIT absorbed +0.6 GiB for argo's hook) — windowed; a detector
comparing the CRDs' `operator.prometheus.io/version` with the running operator image is the belt (a small
exporter or the box belt); #2256 (91.x) waits for this; the kps lease (ADR-150) rides the stack chart, not
the CRD app — a CRD revert never downgrades. Tracked: G16 in
[`dependency-upgrades.md`](dependency-upgrades.md); build: stint S9 (#1985).

### ADR-152 — One update process: the upgrade lease is every class's in-flight record, the management box is the single applier outside ArgoCD, and the router joins with four named differences (2026-10-11)
**Status:** Accepted (operator, 2026-10-11 — closes the 2026-10-10 convergence spike: waves 0–1 done, the
decided forks recorded here, the program in `ROADMAP.md` §Deploy paths, the spike deleted). **Decision:**
every update — the Renovate lanes, the substrate, router config and firmware, Matchbox — is one pass
through propose → prove → gate → apply → confirm → revert; the ⚓ [upgrade lease](glossary.md) (ADR-150) is
the ONE record of an update in flight for every class the box applies, the [management box](management-box.md)
is the ONE applier outside ArgoCD, and the register in [`dependency-upgrades.md`](dependency-upgrades.md)
answers for every class, the non-Renovate ones included (9, 14, 15, 16). The router differs in exactly four
ways: **(1)** firmware is a SERIES in git, never a point — the bootstrap converges on the mirror's head
(#2501), latest inside a series, no Renovate (operator 2026-09-29; `opnsense-test-vm.md` §The official
update path); **(2)** its revert is LOCAL to the target — a node-local config-revision restore armed before
the apply with the box lease as the outer timer, a VM snapshot for firmware — because the box's PR path and
its Prometheus read ride the router it would change; **(3)** its canary is the BACKUP node under real load
(`carp-maintenance enter` + the FU-308 dead-man; soak = evidence, never wall time); **(4)** the security
boundary stays human (WAN firewall, port forwards, WireGuard, ACME/DNS creds — a path policy). ONE box-run
infrastructure lease at a time. Proxmox hosts stay attended until FU-306 + compute HA.
**Considered:** a new owning doc (rejected — lane detail is the register's, box mechanics are
`management-box.md`'s; an ADR is a pointer); leaving it in the spike (rejected — decided things do not live
in a spike); a per-build firmware pin (cannot be installed); the box re-converging the previous revision as
the router revert (depends on the box's path being intact); BACKUP-only forever (the BACKUP is the canary,
not the scope). **Why:** each side had built the half the other lacked (proposer + revert vs canary + test
surface), and both conditions that kept the router human were met on 2026-10-09. **Consequences:** the
program (ROADMAP §Deploy paths) carries the open forks — firmware majors box-run after one attended drill
(no major before 27.1), the test-VM verdict required once box-posted, the firmware currency belt. Record only.

### ADR-153 — Renovate owns its PRs' currency: `rebaseWhen: behind-base-branch` is the org default, the updater touches an untouched Renovate PR only when it is merge-ready (2026-10-12)
**Status:** Accepted (operator, 2026-10-12 — after the sleep-tracking#185 read: one updater merge onto an
approved-but-red Renovate PR made it "Edited/Blocked", after which Renovate could neither rebase it on
conflict nor autoclose it once #188 superseded it — a zombie no lane could move). **Decision:** the org
default in `.github/renovate-global.json` is `rebaseWhen: behind-base-branch` (it was ADR-141's two grouped
Actions rules' alone); the in-cluster updater (`agents/update-pr-branch.sh`) and the scan's FU-124 nudge
leave every UNTOUCHED Renovate PR to Renovate, except a MERGE-READY one — armed + approved + green, currency
the only gap — which the updater takes. A branch a worker has pushed to stays the updater's (Renovate has
let go). Mechanism and effects: [`renovate.md`](renovate.md) §Coordinator × Renovate PRs. **Considered:**
the ruling without the exception (rejected — every Renovate PR takes one currency step before merging,
measured 0.98–1.06 updater merges per PR over 14 days, so the fast path's 0.1–0.4 h medians would wait on
Renovate's 6-h cron); hourly Renovate (unneeded with the exception; stays an option); a scan repair that
closes an "Autoclosing Skipped" PR (treats the symptom). **Why:** approvals survive Renovate's rebases
(#2488: one approval across three) and a rebase costs CI only, so Renovate's ownership is cheap; the
exception keeps the measured fast path. ~~The zombie needs a PR that cannot merge, which the exception never
touches~~ — wrong (amended 2026-10-24): a fast-path update that misses (master moves again, or it pulls a red
in — homelab#2754, sleep-tracking#203) leaves the updater's merge commit, so the updater now hands such a PR
back through Renovate's rebase box (#2881; mechanism in [`renovate.md`](renovate.md)). **Consequences:** a lingering Renovate PR on a busy repo gets at most 4 rebases a day instead of up
to 21 updater merges; if Renovate's workflow is down, untouched PRs sit BEHIND with no updater belt (FU-046's
proof-of-flight carried the adapted-branch path on #191 the same day); the scan's rebase-box repair and the
merge-conflict Renovate clause become retirable once a quiet week shows them idle.

### ADR-154 — The platform repos' CODEOWNERS narrow to the governance core; a dep-guard mix with un-owned paths gets the shape test, not a refusal (2026-10-13)
**Status:** Accepted (operator, 2026-10-13: "homelab repo has had a lot of work regarding rules so
codeowner is no longer a blocker, now the other platform repos are blocking" — openrouter-operator#90
sat REVIEW_REQUIRED with the reviewer's APPROVED at head and CI green on the 3.15 interpreter).
**Decision:** [ADR-128](#adr-128--trial-week-the-human-codeowner-gate-narrows-to-the-governance-core-the-rest-merges-on-ci--bot-review-2026-09-11--2026-09-18)'s
shape, promoted by FU-233, extends to openrouter-operator (#92), agent-runtime (#172) and
agent-coordinator (#26): owned = `/.github/` (minus the pin-only-lint'd `workflows/`), `/.agents/`,
`/CODEOWNERS`, and `/scripts/` where the repo's checks live without the ADR-142 lens (agent-runtime's
`scripts/` stays un-owned as it was); `src/`, `coordinator/`, `chart/`, the Dockerfiles and the root
`devbox.json` merge on CI + the reviewer bot. The dep files keep `deps-pin-guard` as their replacement
owner, and the guard's classifier no longer needs a `*` catch-all: a PR mixing guarded files with
UN-owned paths runs the pin-shape test (the other paths ride their own gate) instead of being refused
(openrouter-operator#83's fileset rule); an OWNED path still hands the whole read to the code owner.
**Considered:** keep the whole-repo gates (rejected — every PR there parked on the operator, the
cost ADR-128 measured); drop `require_code_owner_review` (rejected — the flag is what makes the
owned paths a gate at all); keep refusing the mixed shape (rejected — with src/ un-owned the mix is a
worker adapting a bump, #90's lock-refresh + Dockerfile, and the refusal re-parks it). **Why:**
operator-minutes first; the gate's remaining reads buy what the rubric + CI already read. **Known
cost, accepted:** the census ([codeowner-catches](spikes/codeowner-catches.md)) found 4 `src/`
catches in 10 human reads on openrouter-operator, 2 outage-class (#55, #65). **Consequences:** a
structural dep edit (new package, a tool table — #90's own mypy line) still parks, now on the
operator's admin merge, since no owned route remains; porting `scripts/gate-drift.sh` is the
un-gating path for `scripts/`; revert = `git revert` per repo. Proof: the next Renovate PR on each
repo merging unattended (dependency-upgrades.md §Last proven).

### ADR-155 — The specs reviewer is a second App identity, and the island repo requires two approvals (2026-10-16)
**Status:** Accepted (operator, 2026-10-16: "wire up a new review identity and any gateway specs
change requires 2 approvals — one old reviewer and then the new evidence/specs reviewer").
**Decision:** the specs reviewer ([specs-reviewer.md](agents/specs-reviewer.md), lens
`agents/lenses/specs.md`) runs under its OWN GitHub App, `homelab-specs-reviewer`
(`docs/github-apps.yaml`), dispatched by its own level-triggered CronWorkflow in `agent-coordinator`
(the [ADR-130](#adr-130--the-policy-verdict-gets-its-own-identity-2026-09-13) sentinel shape, not a
second pass inside `reviewer-session.sh`), AFTER the code reviewer's live APPROVED at head. The
island repo's master ruleset requires **2 approving reviews** (`required_approvals` in
`tofu/github/variables.tf`); the count is repo-wide because a pull_request rule cannot be
path-scoped, so on a PR with no `**/specs/**` path the identity approves mechanically, no LLM.
Its LLM session is admitted through the agent-gateway `POST /sessions` seam — the first consumer
(FU-270 dogfood). **Considered:** the same App with verdict supersession (rejected — one identity
can never make the count 2, and a later CHANGES_REQUESTED silently overwrites the code verdict,
the two gates become unreadable in the review list); a required status check instead of an
approval (rejected — the operator asked for approvals; a status would need a third poster and
puts the specs verdict outside the review timeline); the codeowner flag on `gateway/specs/`
(rejected — §Direction 2 moves that read OFF the operator). **Why:** two gates need two names,
and iac-lane.md's capability bound holds — this identity reads what the code reviewer cannot
weigh (rows vs intent, evidence at head), on a deliberately small surface. **Consequences:**
every homelab PR now waits ≤ one tick for a second bot approval; the goal/** twin stays at 1;
a dead specs-review plane stalls homelab merges (the exit contract + a missing-approval alert
are the belts); adoption by another island = install the App + `required_approvals = 2` there.
**Amended 2026-11-01 (oracle handoff, goal oracle-fleet#950): the goal/** twin carries the SAME
count as master.** At 1, every specs-touching child (#967/#968/#973) merged into `goal/950-…`
1–2 min before its specs verdict — the code approval alone satisfied the twin and auto-merge
fired — so the assembly PR (#977) absorbed the whole specs gate as one oversized pack (four
rounds, a partial read). The "serialise the fan-out" reason was written for the human codeowner
read the 2026-08-06 split kept off the children; this gate is a bot tick (edge-rung after the
code approval, mechanical on a child with no specs path). `tofu/github/repo_rulesets.tf`
(`required_approval_goal` reads `required_approvals`); the apply is the operator's (admin token).

### ADR-156 — One portable spec/evidence process, homed in allure-behavior-snippets; one reviewer runs two briefs (2026-10-16)
**Status:** Accepted (operator, 2026-10-16: "every repo gets the same tests/evidence/requirements
process otherwise it does not work").
**Decision:** the spec rules, conventions § Prime rule, the rows brief, the evidence brief,
`touched-rules.py` and the context-pack builder live ONCE, versioned in `allure-behavior-snippets`;
every repo pins it, and oracle-fleet's `docs/process/` and `gateway/specs/README.md` §Rules become
pointers. The specs reviewer ([ADR-155](#adr-155--the-specs-reviewer-is-a-second-app-identity-and-the-island-repo-requires-two-approvals-2026-10-16))
runs BOTH briefs in one session and posts one review with a worker-facing finding contract. Design
and order: [specs-reviewer.md §The portable process](agents/specs-reviewer.md#the-portable-process-adr-156-2026-10-16).
**Considered:** two briefs on two identities (rejected: another App and ruleset per repo, no better
inputs); two independent reviewer sessions (rejected: ~77k vs ~57k tokens on oracle's 11-rule pack,
and every disagreement costs a worker round nobody arbitrates); one merged brief (rejected: the two
responsibilities cannot be maintained or evaluated apart); oracle-fleet or homelab as the home
(rejected: two pins, or the platform owning a stack's process).
**Why:** a process that differs per repo is two processes, and the evidence side cannot be judged
from one summary line per test.
**Consequences:** homelab's gateway tests move to Allure; dispatch widens from "touches a specs
path" to "touches a rule"; cheap helper subagents wait for measured data and a gateway per-session
helper tier; oracle-fleet's codeowner gate is untouched; the table-shape checklist stays advisory,
marked as a candidate under operator iteration.

### ADR-157 — One `pr-open` on every stack: the only way a worker opens a PR, and it runs the repo's one declared gate (2026-10-29)
**Status:** Accepted (operator, 2026-10-29: "lets unify. I dont want the mixups and have either
agents run nothing at all or run it twice … pr-open everywhere").
**Decision:** `agents/pr-open.sh` is the single home; the launcher writes it into every recipe ride
as `pr-open` on PATH. It refuses an unreferenced body, an uncommitted tree or an unpushed HEAD, runs
`devbox run pr-gate` (each repo declares that one script — its `ci` or `diff-ci`), stamps a green
HEAD + tree so a second call does not re-run it, runs the repo's optional `scripts/pr-open-check`
body hook, then `gh pr create` with an explicit base and head. Recipes and the card name no gate
command. Mechanism: [workflow.md §Gate A](agents/workflow.md#two-gates-not-one).
**Considered:** baking it into the agent-runtime image (rejected: every change waits on an image
release and a pin bump); detecting `diff-ci` else `ci` (rejected: the gate choice would live in a
heuristic, not in the repo); making oracle's acceptance-block check mandatory everywhere (rejected:
every stack's issue shape would change; it stays oracle's hook); goose `retry.checks` (rejected: it
runs after the push and restarts the agent without the failure).
**Why:** a gate named in prose is run never or twice; one script that both gates and opens the PR
leaves exactly one path.
**Consequences:** a repo without `pr-gate` cannot open worker PRs (refusal, by design), so every
recipe repo gains the script before the launcher change lands; `retry:` blocks leave the recipes;
oracle-fleet's own `scripts/pr-open.sh` retires and its checker moves behind the hook.

### ADR-158 — Stack test pins of platform components run within one minor AHEAD of prod, never behind (2026-10-31)
**Status:** Superseded-by ADR-166 (2026-11-21: the version window became a time offset). Was Accepted
(operator, 2026-10-31: stacks bump first and fix their dashboards/logic before the platform bump;
the platform bump never waits for a stack).
**Decision:** a stack's kind/e2e pin of a platform component (Grafana, Postgres fixtures, …) sits in
the window prod ≤ pin ≤ prod + 1 minor, in each product's own versioning; patches free, never a
major ahead. Stacks' Renovate proposes, the migration lens gates, the platform lane never holds.
Mechanism: [dependency-upgrades.md §Version SETS](dependency-upgrades.md#version-sets--what-must-move-together-operator-ruling-2026-09-27-owner-2014)
(the platform-component row); stack side: [kind-ci.md rule 9](patterns/kind-ci.md#platform-component-pins).
**Considered:** test MUST equal prod (sleep-tracking#184 — rejected: #211 sat blocked 9 days behind
kps's cooldown, and the rule had already slipped unnoticed at 13.2.5); unbounded ahead (rejected:
the #176 failure mirrored — tests bless panel options prod lacks); 2–3 minors (deferred: start at 1,
relax on evidence).
**Why:** a window ahead lets the stack migrate before prod moves without coupling the platform's
upgrade cadence to any stack; one minor bounds how much untested-in-prod surface a test can bless.
**Consequences:** sleep-tracking's equality comment is replaced by a pointer to the rule;
oracle-fleet's e2e Grafana/Postgres pins (behind prod) are queued for the bump plus Renovate over
its test manifests.

### ADR-159 — ARC runner memory: a static limit per runner class, no resize controller (2026-11-02)
**Status:** Accepted (operator, 2026-11-01 the static classes; 2026-11-02 the resize-controller
question closed on them).
**Decision:** every ARC runner pod carries a static memory limit set by its class — `normal`
(runner 3Gi + dind 1Gi) and `large` (12Gi request == limit, nx-01, max 2); self-sizing tools read
`memory.max` for their budget. No controller budgets nx-01's spare memory onto CI pods, and rides
get no reserve or PriorityClass until a pending ride is observed. Mechanism, harvest and numbers:
[`spikes/arc-runner-memory-budget.md`](spikes/arc-runner-memory-budget.md).
**Considered:** option A, a controller patching `pods/resize` after binding (spiked PR#2185, the
mechanism holds — rejected: the 20-day CI harvest shows every recurring job but oracle-fleet `ci`
under 2.7 GiB, and that one grows to fill whatever host it lands on — a speed class, not a need;
nx-01's 12 free DIMM slots retire the spare-memory question more cheaply than machinery); option
B, kata runners sized by their limits (rejected: the job sees base + limits so `-n auto` still
over-sizes, a memory kill reads `Error` not `OOMKilled`, an 8 GB laptop yields ~2.6 GiB); moving
CI off the 8 GB nodes (the recurring pressure FU-218 existed to refute — the suite fits once
workers are bounded, oracle-fleet#783).
**Why:** an unlimited runner thrashed wk-metal-03 NotReady for ~4 h (#3107) without a single OOM
kill; a limit the job can read is the budget, and overlapping big jobs happen 0.9 % of the time.
**Consequences:** oracle-fleet `ci` rides `large`; a coincident ride + CI peak leaves a pod Pending
until capacity frees (visible via `CiDispatchStalled`), accepted as rare; the lever if pending
rides appear is a PriorityClass ranking rides above retryable CI. FU-218 archived; the spike is
the record.

### ADR-160 — A stack island's intake facts live in the stack repo; the platform owns only the launch mechanics (2026-11-07)
**Status:** Accepted (operator, 2026-11-07, on oracle's request to be the second intake island).
**Decision:** island intake keeps ONE rules home (`gateway/intake.md`). A STACK island's facts, read
set and unit split (oracle-fleet: its tracks and `docs/process/read-map.yaml`) live in the stack repo
and are the stack seat's to maintain. Only the general mechanics are platform machinery: when an
intake sitting launches, its selector source, the outcome grammar. Platform islands keep
`docs/intake/<island>.md`. Mechanism and open questions:
[`spikes/island-intake.md`](spikes/island-intake.md) §Open questions 5.
**Considered:** a homelab `docs/intake/oracle.md` (rejected: oracle's tracks concept predates and
outruns homelab's island split, so a homelab copy would be the stale one).
**Why:** one home per fact. The stack owns the knowledge of its own units; the platform owns when a
sitting starts.
**Consequences:** the oracle seat writes its facts and read-unit rule in oracle-fleet. Homelab's
selector and launcher gain a stack-island source when the first stack sitting is wired (FU-320). The
island/track terms overlap and need rework; that rework is not this ADR.

### ADR-161 — Every rebuildable cache gets oversized storage, an automatic limit, and a sizing signal (2026-11-08)
**Status:** Accepted (operator, 2026-11-08, after #3216). **Decision:** a rebuildable cache (ADR-080)
carries all three from the day it exists: **(1)** storage sized to a multiple of its measured working
set, **(2)** an automatic limit that runs unattended and bounds the cache whatever the workload does,
and **(3)** a signal when that limit fires regularly. Growing the storage is always the first response;
a limit that fires regularly means grow again, never tighten it. Application per cache:
[`storage-ledger.md`](storage-ledger.md) §Rebuildable caches.
**Considered:** growing alone (rejected: headroom sets how rarely cleanup runs, it does not replace it;
ci-runner-01's disk went from 33 to 17 GB free baseline in two weeks with nothing to stop it); a tight
limit on undersized storage (rejected: each cleanup costs a day of slow builds while the cache
re-warms, homelab#116); replacing long-lived hosts on a schedule instead (rejected: a replace is an
attended CI-capacity window, FU-306, and it discards the whole warm cache).
**Why:** the limits that exist were each added after a failure, one surface at a time, and the rule
was only ever written down for the registry mirrors. Surfaces where the runtime offers no default
limit (plain dockerd, single-user nix) were left with none.
**Consequences:** a new cache's PR states all three or says why one does not apply. The `ci-runner`
VMs and `nix-cache` are brought into line by their own PRs; the remaining gaps are listed in the
ledger section.

### ADR-162 — A dead workflow run is retried by the scan; a ride that changes nothing ends on a human (2026-11-10)
**Status:** Accepted (operator, 2026-11-10, after homelab#3233/#3237 sat armed a day with no actor).
**Decision:** the merge path gets a floor that is keyed on *what did not happen*, under the
per-state lanes: **(1)** the deterministic scan re-runs a workflow run at an armed PR's head that
**died rather than failed** — a concluded run in which no step failed — or, for a `startup_failure`
(which GitHub will not re-run), re-fires its `labeled` event; at most three times per head, one event line each (**CI infra-death retry**); **(2)** an
`unarmed-major` ride whose dispatch marker is a day old over an unchanged state fingerprint is read
as "changed nothing" and the PR gets `agent/arbitrate` (**no-op terminal**); **(3)** that unit names
its class (`bump-class=`) to the session; **(4)** an armed `automerge` bump with no activity for a
day is **stale** and gets that unit's ride, red or not. Mechanism: [`agents/merge-path.md`](agents/merge-path.md)
§Dead runs and no-op rides.
**Considered:** one more state→owner row per stall (rejected: #1896, FU-046, G12b are that series,
and each new flake shape is a state nobody listed); moving the mechanical approve into the review
reflex (rejected for now: it fixes one event reader, the retry covers every lost event); blind
re-runs of every red (rejected: a failed step is a verdict, and a re-run re-arms the `ci-red`
fingerprint — it buys rides, not merges); a stale ride over EVERY armed PR (rejected for now: a worker's or the seat's
armed PR already has `ci-red` / `changes-requested` / the reflex / a codeowner park as its owner, and
a second ride on it is a collision; the mechanical lane has no such owner and no legitimate slow state).
**Why:** approval and checks are event-fired, so one lost GitHub event parks an armed PR for good,
and every such park landed on the operator. A death is distinguishable from a red without a model.
**Consequences:** a run that keeps dying is reported as EXHAUSTED — the runner or the workflow is the
subject, never the diff. A flaky *step* on a mechanical bump reaches the stale ride after a day, not sooner. A
stale armed `deps-review`, worker or seat PR is still its own lane's; widen (4) on evidence, per class.

### ADR-163 — Island intake may close and rewrite issues under the operator's login, weighted by age (2026-11-11)
**Status:** Accepted (operator, 2026-11-11: "if I don't like it I can always push to master").
**Decision:** an [island intake](glossary.md) sitting may close, fold and rewrite an issue filed
under the operator's login, weighted by age: old and stale, a free hand on the evidence; recent,
light editing only, and a would-be close is `seat` — except an input the `goal` outcome absorbed, which
closes at any age with a pointer to its Goal (2026-12-10: its body is untouched). Any other human's issue stays `seat`. Every such
write is reversible from the comment and edit history. Re-reading the waits an earlier ruling left
(`agent/blocked`, `intake: seat`) is part of the sitting. Mechanism:
[`gateway/intake.md`](../islands/intake/rules/intake.md) §Hard limits and procedure step R; evidence:
[`spikes/island-intake.md`](spikes/island-intake.md) §Run 3.
**Considered:** keeping "never close a human-filed issue" (rejected: 18 of 28 gateway issues are
under the operator's login but nearly all were written by jail sessions, so most of the pile could
only end as `seat`, and seat rulings then sat for weeks); a separate author marker for
session-filed issues (rejected for now: a new reader).
**Why:** the author field does not say who wrote the text, and age is the available signal for how
much the operator still holds an issue's wording. A wait is a claim about one fact, and nothing
re-tested it: 3 of 4 rulings a fresh read changed were re-reads of earlier waits.
**Consequences:** the sitting's token closes and edits issues it previously only commented on. The
daily cron reads the issue pile and its waits (FU-320). A wrong close is undone by reopening.

### ADR-164 — Island intake asks the operator only for a closed list; everything else it decides and production corrects (2026-11-19)
**Status:** Accepted (operator, 2026-11-19).
**Decision:** an [island intake](glossary.md) sitting parks an item on the operator (`intake: seat`,
`blocked-on: human`) only for an entry of a closed list — access or money the island does not hold,
an attended or irreversible act, direction (a Goal over the ceiling, what the island is for),
another owner's gate, a ruling the tracker records as pending on that question, and the ADR-163
whose-issue limits. With no entry, intake pins the cheaper-to-reverse option ⚖ and queues; the
island's alerts, the deep dig, the escape read and prober rides correct a wrong pin. "Ruling" means
the operator's recorded answer, whatever session typed it under the operator's login. Mechanism:
[`gateway/intake.md`](../islands/intake/rules/intake.md) §The procedure step 3; each island's instances are its
facts' `Operator-only` lines ([`intake/`](intake/)).
**Considered:** the open-ended "a human fact is missing" trigger (rejected: a read of ten gateway
waits found six decidable from what intake already reads); drafting the list and waiting for
evidence before adopting it (rejected: the build needs the data that adopting it produces).
**Why:** a wrong queue costs one ride and is caught by the feedback the island already runs; a
wrong park costs operator time and nothing re-tests it.
**Consequences:** fewer `seat` outcomes; more queued items, some of them wrong and undone by the
loop. A re-read whose wait maps to no entry, or whose `blocked-on: issue=|pr=` target closed, is
decided afresh. The literal `intake: seat` and every receipt key stay as they are.

### ADR-165 — The responder may start a stack's fixed WorkflowTemplate the alert names; the admission guard is the boundary (2026-11-21)
**Status:** Accepted (operator, 2026-11-21).
**Decision:** the responder's "no kubectl mutations" breaker gets ONE exception: when the alert names a
stack's fixed WorkflowTemplate as its remedy, the triage session may start it — a Workflow whose spec
is only `workflowTemplateRef: {name: <template>}`, no arguments. The template decides and refuses on its
own; the responder only starts it. The boundary is admission, not the brief: the
`workflow-template-start-guard` ValidatingAdmissionPolicy admits, per (namespace, starter), only the
granted templates in that shape (`agents/coordinator/kargo-prod-diagnose-argo.yaml`), on the
responder's own ServiceAccount (`agents/coordinator/rbac.yaml` §responder). First grant:
`oracle-fleet/prod-step-back` (oracle-iac#1193, oracle-fleet#1095).
**Considered:** the #818 graduation dial (rejected for now: it renders core-group verbs only, binds
`agentstack-loop` rather than the responder's SA, and has no consumer — the larger build); keeping
step-back a human act (rejected: the stack ruled a fixed, refusing workflow for it).
**Why:** a start of a fixed, refusing template carries no authority the template's own SA does not
already bound, and the guard makes any other shape fail at the apiserver whatever the session writes.
**Consequences:** a new stack template = one guard entry + one Role, written by the platform. Written
so the dial can absorb it later as its first non-core entry. The responder's report names the started
Workflow.

### ADR-166 — Stack test pins lead prod by TIME, not version distance: platform minors/majors wait 14 days, stacks 7 (2026-11-21)
**Status:** Accepted (operator, 2026-11-21). Supersedes ADR-158.
**Decision:** on homelab (where prod's pins live) a minor or major waits 14 days in Renovate, a
week past the stacks' 7; patches wait 7 on both sides, security fixes none. A stack's test pin of a
platform component is never behind prod and has no upper cap — stable releases only. Versions are
compared only in the unit every packaging agrees on, the product's own compatibility unit
(Postgres: major; Garage, Grafana, Prometheus: minor); each test keeps its own packaging (a raw
image, a nix package). The platform warns and polls nobody before a bump: the offset is the notice.
Mechanism: [dependency-upgrades.md §Version SETS](dependency-upgrades.md#version-sets--what-must-move-together-operator-ruling-2026-09-27-owner-2014).
**Considered:** ADR-158's prod ≤ pin ≤ prod + 1 minor (rejected: prod jumps more than one version —
Garage 2.3 → 2.5 in one PR, #3344 — and the "ahead" pin ends behind where prod lands); the test
runs prod's exact artifact (rejected: the CNPG operand needs the operator, nixpkgs names majors
only); stacks with no cooldown for the most lead (rejected: the Trivy Docker Hub images were
overwritten for ~3.5 days in 2026-03 and stack CI is what that payload robs); the offset on
patches too (rejected: no lead needed, it only delays fixes).
**Why:** time lines up across Docker, nix and chart sources where version numbers don't; however
far prod jumps, it lands on a version every stack has run for a week.
**Consequences:** the migration lens drops its window check and keeps "behind prod" and
"pre-release" refusals. Manual platform lanes (a Postgres `imageName` major, a Garage attended
minor, Cilium) are floored by the offset, never faster. Docker has no release time Renovate can
use, so the platform runs its own first-seen clock ([renovate.md §The image
clock](renovate.md#the-image-clock)); a prod pin absent from git gives the stacks nothing to read
(Postgres, FU-323). Revisit: shrink to 10 days if stacks routinely land the bump within a few.

**Amended 2026-12-27 (operator): cluster substrate is exempt from the 14-day offset.** Talos,
Kubernetes and Cilium (dependency class 6) wait the global 7-day cooldown, not 14: the offset buys
stacks time to run a platform component in their own test clusters, and no stack runs Talos or
Cilium there, nor in practice pins the Kubernetes version. The Consequences line naming Cilium
among the manual lanes floored by the offset is superseded for class 6. No Renovate manager reads
the substrate pins today; the rule that exempts these packages lands with the class-6 proposer
(FU-319, homelab#1988). First consumer: `MgmtSubstrateBehind`'s clock
([management-box.md](management-box.md) §MB2).

### ADR-167 — Jail clusters: a jail's kind/k3d gate runs in a throwaway kata+dind pod on nx-01, never on the jail host (2026-11-22)
**Status:** Proposed (2026-11-22; cap, priority and egress are defaults for the operator to confirm).
**Decision:** a jail session or its subagent that needs a Docker daemon runs `scripts/jail-cluster.sh`:
one pod per run in namespace `jail-clusters` — a kata microVM pinned to nx-01 with the docker-mode
ride's dind sidecar (extracted from `agents/agent-session.sh`, one home) and an agent-base runner. The
verb ships the working tree in, runs the gate there, copies evidence out and deletes the pod. Bounds:
a ResourceQuota cap of 2 pods, a PriorityClass below every workload that never preempts, a mandatory
admission policy (kata, nx-01, pinned dind, no host access or API token), the docker-ride egress
legs, and a namespace-scoped ServiceAccount whose ≤4h token subagents hold. Mechanism:
[`jail-clusters.md`](jail-clusters.md).
**Considered:** a Docker daemon in the jail (rejected: a 16 GB laptop, several subagents at once);
waiting for CI after a push (kept as the fallback, too slow as the only loop); runc pods (rejected:
privileged runc is root on the node); a PriorityClass for rides first (rejected: ADR-159 deferred it;
one class below the default 0 ranks jail pods last and changes nothing else).
**Why:** the island test tier needs a pre-merge cluster run from the seat's own loop, and nx-01 has
the memory the jail host lacks. **The rig is OPTIONAL (ADR-108: the jail must be able to fix the
cluster, so nothing in its toolchain may require it):** no pre-push gate and no required check may
depend on a jail cluster; push and wait for CI stays the fallback.
**Consequences:** that kata contains a privileged container is ASSUMED until the smoke's device probe
passes — no token before it; ~4 GiB per pod is an estimate; the dind pin lives twice, test-held equal.

### ADR-168 — Stack namespaces read Infisical through a per-namespace key allowlist enforced at admission (2026-11-25)
**Status:** Accepted (operator, 2026-11-25: "Urgent: ESO/Infisical").
**Decision:** two ValidatingAdmissionPolicies bound what an ExternalSecret may pull.
`eso-infisical-guard`: outside a short platform namespace list, an ExternalSecret reads from the
`infisical` ClusterSecretStore only the keys on its namespace's allowlist (a common list + a
`perNamespace` map, in the policy file), never via `dataFrom`, and a PushSecret names no
ClusterSecretStore. Default-deny: an unlisted namespace gets only the common list.
`eso-clusterstore-scoped`: every other ClusterSecretStore lists its namespaces explicitly in
`spec.conditions[].namespaces`. Mechanism: [secrets.md §Boundaries](secrets.md#boundaries).
**Considered:** ESO `conditions` on `infisical` (rejected: stack namespaces legitimately read a few
keys each, and a condition admits whole namespaces); per-stack Infisical folders + identities + stores
(the vendor-shaped end state, deferred: it moves keys in Infisical); Kyverno (no controller here).
**Why:** a stack's workbench token and its ArgoCD app could mirror ANY key of the homelab/prod project
(proven 2026-11-25: `oracle-workbench` synced `DEMO_PING` into `oracle-fleet`), and four
kubernetes-provider stores had no `conditions`.
**Consequences:** a stack's new Infisical key is one allowlist line in a platform PR. A new platform
namespace that reads arbitrary keys joins the list. A stack's ExternalSecret outside its allowlist
fails at sync, visibly.

### ADR-169 — Stacks stop authoring Terraform: buckets, keys and generated passwords come from an AgentStack `repos[].provision` entry (2026-11-25)
**Status:** Accepted (operator ruling 2026-11-25, option (a); the additive half — the whitelist removal follows the migration).
Supersedes ADR-076's "a `Workspace` CR in the app's own repo" for stacks; platform-authored Workspaces stay.
**Decision:** a stack declares what it needs as `repos[].provision` entries on its AgentStack (names,
quotas, grants, password lengths, Infisical key names); the Composition renders one Workspace per
entry from FIXED Terraform and checks per-stack bounds it holds (alias space, adoptable legacy
Workspaces, publishable Infisical keys, namespaces). Legacy Workspaces move by adopting their
Terraform state, observe-mode first. Then `tf.upbound.io/Workspace` leaves the stack AppProjects.
Mechanism + migration: [patterns/app-owned-resources.md](patterns/app-owned-resources.md#buckets-keys-and-passwords-reposprovision-adr-169),
[stack-workspace-migration.md](stack-workspace-migration.md).
**Considered:** a namespaced claim kind per bucket (the PublicRoute shape — rejected for now: a stack's
claim already lives in AgentStack and #3724 set that shape); a least-privilege ProviderConfig per stack
(still runs stack-written code in the provider pod, whose SA reads every Secret); recreate-not-adopt
(rotates every key and password).
**Why:** a merged stack-repo Workspace runs arbitrary Terraform in provider-terraform, whose SA reads
`secrets` cluster-wide and whose ProviderConfig carries the Garage admin, Infisical writer and
Cloudflare-proxy providers — it bypasses ADR-168 (found by the #3768 review, 2026-11-25).
**Consequences:** a stack's new bucket is a claim edit; a new alias prefix, adoption or Infisical key is a
line in the Composition (platform PR). Removing a whole entry orphans (no Delete);
removing one item from an entry that stays destroys that item (an ordinary apply). The Infisical project is the Composition's constant.

### ADR-170 — The automerge stamp runs in-cluster and trusts author + content, never labels (2026-12-04)
**Status:** Accepted (operator ruling 2026-12-04, "stamp in-cluster"); phase 2 done 2026-12-05 (the hosted reusable, its callers and the `REVIEWER_APP_*` org secrets retired).
Supersedes the hosted `renovate-approve` reusable as the approver of the `automerge` lane.
**Decision:** the mechanical lane's approval is a deterministic in-cluster pass
(`agents/automerge-stamp.sh`, exporter edge + `*/15` CronWorkflow, the `homelab-reviewer` token ESO
already mints) that approves a labelled PR only on a trust arm — a Renovate/deploy App author, a
byte-for-byte revert restore by the agents App, or the box's lease revert — pinned to the judged head.
Predicate, arms and phases: [agents/merge-path.md §The automerge stamp](agents/merge-path.md#the-automerge-stamp-mp-t15-adr-170) (FSM MP-T15).
**Considered:** keep the hosted reusable and tighten its predicate (rejected — an approver key in the
Actions plane and a rule a branch can edit are what the merge path keeps in-cluster everywhere else); require the
`iac-sentinel` status for reverts (rejected — four repos only, and green for any head that touches no
CI-gate path); stamp on the agents App author alone (rejected — that identity is every worker's).
**Why:** an approval identity belongs where the other merge-path identities already live (ADR-093,
ADR-111): in-cluster, behind ESO, judged by code only master carries.
**Consequences:** phase 2 retires the reusable, its callers and the reviewer org Actions secrets
(operator admin-merges + a `github-tofu` apply). The trust anchor moves to the producer Apps' keys.

### ADR-171 — Live pages: requirement pages whose numbers come from Prometheus, synced into the checkout (2026-12-05)
**Status:** Accepted for a POC (operator, 2026-12-05 second-jail session, "go"); first page: storage.
**Decision:** a page that states requirements about live state is a markdown TEMPLATE in git holding
each requirement's PromQL and target, never its numbers. A renderer evaluates every block at one
instant each minute and writes the result to a Garage bucket; agent pods sync it into
`<checkout>/live/<page>.md` (gitignored; re-included for ripgrep by `.ignore`), so a reader that only
greps finds the requirement and its live value side by side. Mechanism: [`live-pages.md`](live-pages.md).
**Considered:** a hand-typed table with a read date (rejected — the storage ledger's went a month
stale and fed homelab#4034 a wrong total); a generator committing the numbers to git (rejected — a
master push per minute resets every open PR); a render-on-request URL (rejected — an agent greps
the filesystem and never fetches a URL it cannot find); a ConfigMap rewritten every minute (rejected —
an etcd write per minute); an S3 CSI/FUSE mount (rejected — a privileged node driver Garage's own docs
advise against, cache-window freshness, and a mount inside the clone path breaks `git clone`).
**Why:** requirements, test evidence and live metrics are the three sources a decision needs; the
third only helps if the reader meets it where it already looks.
**Consequences:** the storage ledger's numbers leave the doc (FU-211's generator, done this way);
each consumer pod gains a small sync sidecar (intake first); a stale page is an alert (`LivePagesStale`).

### ADR-172 — A role's boundary is its permission: a brief's explicit rule binds, silence forbids nothing, and "read-only" means no write to a shared system (2026-11-23)
**Status:** Accepted (operator, 2026-11-23, oracle jail: "read-only means you dont push. What you do
in your own pod is your own business … anything not allowed is forbidden. It should be in the
platform principles.").
**Decision:** three statements bound how every role reads its brief. An explicit rule in a brief
binds even where no mechanism enforces it. What neither a mechanism nor an explicit brief rule
forbids is allowed: the platform blocks what it does not allow, so a step the boundary lets through
is an allowed step. "Read-only" on a role means no push, merge, label or other write to a shared
system, and says nothing about the role's own pod. The statement's home:
[`agents/roles.md`](agents/roles.md) §What a role is (the fourth design rule). First consumer:
island intake makes a deciding fact by a bounded experiment in its pod
([`intake.md`](../islands/intake/rules/intake.md) §A fact nothing holds).
**Considered:** reading a brief's narrow words ("read-only", "every live read is a GET") as a ban on
anything they do not name (rejected: an intake sitting ruled an item `standing` on a fact ten minutes
of experiment in its own pod would have made); a mechanism for every rule (rejected: GitHub and
Kubernetes permissions are too coarse, and a proxy per rule is not wanted).
**Why:** the boundary (namespace, credentials, egress, write scope) is already built and reviewed per
role; a second, unwritten boundary inferred from silence makes roles stop where nothing stops them.
**Consequences:** a role may write in its own pod, install through the pod's egress and fetch what
it reaches; a refused step is reported, not routed around. Briefs keep their explicit prohibitions.
A boundary that is wider than intended is fixed at the boundary, not by a reader's caution.

### ADR-176 — Intake pins the outcome and the worker owns implementation (2026-12-21)
**Status:** Accepted.
**Decision:** [Island intake](../islands/intake/rules/intake.md) (FU-320) states the problem,
resolves facts and choices that determine what to build (ADR-164), and supplies observable
acceptance criteria. The worker designs the implementation, writes tests and runs the checks.
**Considered:** spelling out a patch for the cheapest worker, or leaving behavioural choices open.
**Why:** intake used the previous issue as a template for #4785. By #4789 it had built the
change and made copying 29 edits and a test file a condition of acceptance. This duplicates
work and lets a reviewer reject a correct solution solely because its implementation differs.
Leaving behaviour open would also deprive the reviewer of an independent standard.
**Consequences:** earlier issues supply evidence only. Scratch probes (ADR-172) stop when the
deciding question is answered. Required spec rows and literal text requirements stay exact.

### ADR-177 — A build island's queued item is one requirement, and a ride may build it with subagents (2026-12-22)
**Status:** Accepted.
**Decision:** [Island intake](../islands/intake/rules/intake.md) step 4 queues up to one whole
requirement per item on a build island — its tables, rows and the code and tests that prove them.
A cut is taken only where a part could not be built in one ride, must land separately for master
to stay correct, or belongs to another requirement that can ride in parallel; parallel parts are
children of one Goal on its own base, never a serial `blockedBy` chain on master. The platform
worker ([`.agents/fix.yaml`](../.agents/fix.yaml)) may build a deliverable's independent parts with
subagents inside its ride and lands them as one branch and one PR. Spec-first stays (ADR-176).
**Considered:** keeping small slices (rejected: cost per line and serial wall clock); dropping
spec-first and porting by replay comparison (rejected by the operator: it copies the old bugs).
**Why:** scan-island rides on #4867/#4858/#4844/#4818 took 3–19 min and 14–28 turns for +135..+260
lines on claude/sonnet — far under a ride's capacity. Cut one slice per hourly tick, the scan
decision became a multi-week chain, and every ~150-line slice paid an intake sitting, two lens
reviews, a ride and two PR reviews.
**Consequences:** fewer, larger PRs and fewer review passes per line. The specs reviewer's pack
grows (watch `SpecsReviewPartialRead`). A ride that runs out of budget leaves a resumable branch,
as today.

### ADR-178 — The old launcher takes only changes that cannot wait, and each carries the launch island's page (2026-12-23)
**Status:** Accepted (operator, 2026-12-23).
**Decision:** a change to a file the [launch island](../islands/launch/README.md) replaces (§What this
replaces is the list) needs a reason on the record: an outage, the old proxy's retirement, a
switch-over step, or an operator ruling, each with its issue. The same change updates the page under
`islands/launch/specs/` that holds the behaviour, or says why no page does. Anything else is work for
the island. `scripts/old-launcher-lint.sh` enforces both in `ci` (the pull request description) and in
`githooks/pre-push` (the commit messages), and `scripts/pr-open-check` tells a worker before its PR opens; [island intake](intake/agent-loop.md) forwards an item with
no reason; the code reviewer checks that the reason is true.
**Considered:** an intake rule alone (rejected: 10 of the 15 commits to these files between 2026-12-09
and 2026-12-23 came from seat sessions, which intake mostly never sees); a full freeze (rejected: the old
launcher runs every ride until the switch-overs); a second list of files in the lint (rejected: it
would outlive the switch-overs).
**Why:** the same behaviour was being built twice. #5099 and #5107 changed the old launcher and left the
island's pages stating the old rule, which a build from those pages would have brought back.
**Consequences:** a known fault that can wait stays until the island takes that part over. A fix that edits a page gets a
specs review, and can conflict with a launch Goal's branch on that page. A member that retires leaves the
table, and the check with it.

### ADR-179 — The fleet's Claude Code version comes from Anthropic's release pointer, not nixpkgs (2026-12-24)
**Status:** Accepted (operator, 2026-12-24). Amends the claude-code member of the version sets
([dependency-upgrades.md §Version SETS](dependency-upgrades.md#version-sets--what-must-move-together-operator-ruling-2026-09-27-owner-2014)).
**Decision:** the weekly `devbox-update` writes the stamp's `claude-code@latest` entry from
Anthropic's `latest` pointer and that release's manifest (version + the linux-x64 binary's sha256);
claude-code leaves `version-sets/devbox.json`. The entry keeps its key and `version` field, so every
reader of the stamp is unchanged. The worker image downloads that binary and checks the sum; the
coordinator image and the seat keep installing the stamped version from Anthropic (npm, the
installer). A model launch mid-week is handled by running the job again. Mechanism:
`scripts/devbox-update.sh` (`stamp_claude_code`).
**Considered:** staying on the devbox index (rejected: nixpkgs only re-fetches Anthropic's binary,
and the unstable channel sat on 2.1.347 for a week while Opus 5.6 and Sonnet 5.6 needed 2.1.354);
a nixpkgs-master rev pin (rejected: a hand pin someone must remove); Anthropic's `stable` pointer
(rejected: it trails by about a week, the same gap on every model launch); a separate stamp file
(rejected: four readers to change for no gain).
**Why:** the harness has to be at least as new as the models the gateway offers; the only source
that is never behind is the publisher's.
**Consequences:** no soak — a bad release reaches the fleet on the next run; the cluster pin
stays the revert and `version-sets/claude-code.pin` holds a version back. An unreadable pointer
keeps the committed entry on the schedule and fails a hand run. Nothing yet ties the gateway's
model list to the stamped version: a model moved before a re-stamp still runs on an old harness.

### ADR-180 — Substrate bumps merge only in a fixed window, and `management-sentinel` is what withholds them (2026-12-27)
**Status:** Accepted (operator, 2026-12-27: the five founding rulings and the rulings on the design's questions, both
quoted in [management-box.md §MB6](management-box.md)). Built: the classifier (build order 1), the slot's policy block, calendar
and Renovate-cron lint (2) and the shadow status, hold ledger, metrics and alerts (3) — nothing is withheld yet. Still open: `max_releases` above 1. Tracker: FU-319.
**Decision:** the sentinel classifies a head from its PLAN, by what the head changes beyond master's own pending plan (a
Talos version move, the Cilium chart version, the Kubernetes version), and posts `pending` — "plan ok, held" — on its
one existing context. Inside the window the box releases one PR at a time, each when the previous one is done by the
box's own evidence and its estimate fits (or the window is under 30 min old); only a patch of a component with a proven unattended box path
is released by the clock — Talos alone at first, Cilium once its apply row is `on`. Minors, and every Kubernetes bump,
are released by a person. The slot is declared once, in `policy/mgmt/plan-input.yaml`: the night after the 1st and 3rd
Saturday, Sunday 00:00–06:00 Europe/Tallinn.
**Considered:** Renovate's `schedule` as the gate (our merges are GitHub auto-merge, which it does not hold); merge at
once and let the box wait (ruled out: PRs stay open); a separate required context (ruled out: no third check);
un-arming until the window (no reader); a path rule for "substrate" (holds comment edits, misses overrides).
**Why:** a substrate merge is the one merge that drains nodes, and nothing decided when it happens; the sentinel already
plans every head and owns the required status. The slot is the measured quietest weekend night (table in §MB6).
**Consequences:** a required status that stays `pending` for up to three weeks: of sixteen readers seven need a change,
all ruled (the agent loop's four review predicates, `pr-wait`, the scan's PR cap, the updater's leg 1).
Every writer of the status classifies, `mgmt-human-plan` included; the apply loop defers a substrate change that reached
master unreleased. `MgmtSubstrateBehind` turns window-aware; two new alerts; the Kubernetes draft convention becomes a hold.

### ADR-181 — A coordinator session judges and ends; the launcher lives as long as its ride (2026-12-30)
**Status:** Accepted (operator, 2026-12-30: "decoupling coordination from a launch solves the root of the problem";
a coordinator may still "run a short worker and then look at its outcome", and "everything is known, go work" is
"a fire and forget"). Built: `agents/coordinator-session.sh` and the dispatch step of the
[coordinator brief](../agents/coordinator/README.md). Tracker: homelab#3967.
**Decision:** a dispatch is run in one of two ways. **Hand over:** the item session asks its pod to start the
launcher (`$COORD_LAUNCH`), follows it through pre-flight and admission, and ends once the worker pod exists; the
pod then runs the launcher for as long as it rides, with no model session alive. **Hold:** the session runs the
launcher itself and acts on the result, inside its own hour. Three bounds replace the pod's one-hour deadline: the
session's whole process tree ends at one hour, a session pod still `Pending` after an hour is deleted (the scan's
pod stage, and the old scan's janitor), and the pod's deadline (13.5 h: the hour, three rides of 4 h, 30 min) is last.
**Considered:** the session holds every launcher (homelab#3895's wording, never a ruling: an idle model session per
ride); a detached launcher (it dies with the pod); the session writes the arguments and ends at once (a defer or a
refusal then has no reader, and an `arbitrate` round that defers is never asked again); a separate launch pod (it
would take the session pod's own name, or needs a directive the scan reads a pass later).
**Why:** the outcome report, the re-admission after a strike and the doorbell need a launcher that outlives the
ride ([outcome.md](../islands/launch/specs/outcome.md), LAUNCH-OUTCOME-GATEWAY). ADR-094 never said how long a
session lives beside its ride; after the worker pod exists nothing is a coordinator turn.
**Consequences:** the session still sees every refusal and defer. The pod holds the item's name for the whole ride,
and its session leaves the doorbell to the launcher. The late report (homelab#5130) becomes a net for a killed pod.
A coordinator island inherits the two ways.
